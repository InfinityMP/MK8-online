"""Execute exclusive timing and candidate accounting without changing rendering."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'toolchain'))
import draw_packets
from host import prepare_host_sources


class DrawProfileTests(unittest.TestCase):
    def test_compiled_scopes_and_passes(self):
        compiler = shutil.which('clang') or shutil.which('gcc')
        if not compiler:
            self.skipTest('Native C compiler required')
        fixture = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <pthread.h>
static _Thread_local uint64_t clock_ns, clock_calls;
static uint64_t stat_upload_bytes, stat_feedback_copies;
static unsigned logs;
static uint64_t SDL_GetTicksNS(void) { clock_calls++; return clock_ns; }
#define LOG(...) do { logs++; assert(snprintf(NULL, 0, __VA_ARGS__) > 0); } while (0)
#include "draw_profile.inc"
static int copy(void) { MK8_DP_SCOPE(MK8_DP_COPY); clock_ns += 7; return 42; }
static void resource(void) {
    MK8_DP_SCOPE(MK8_DP_RESOURCE);
    clock_ns += 4;
    assert(copy() == 42);
    clock_ns += 5;
}
static void execute(void) {
    MK8_DP_SCOPE(MK8_DP_EXEC);
    clock_ns += 3;
    resource();
    clock_ns += 2;
}
static void *thread(void *unused) {
    (void)unused;
    assert(!mk8_dp_top && !mk8_dp.ns[MK8_DP_EXEC]);
    execute();
    assert(mk8_dp.ns[MK8_DP_EXEC] == 5 && mk8_dp.ns[MK8_DP_RESOURCE] == 9);
    assert(mk8_dp.ns[MK8_DP_COPY] == 7 && !mk8_dp_top);
    return NULL;
}
static void phases(void) {
    MK8_DP_SCOPE(MK8_DP_EXEC);
    clock_ns += 2;
    mk8_dp_phase(&mk8_dp_scope, MK8_DP_DYNAMIC);
    clock_ns += 3;
    assert(MK8_DP_CALL(MK8_DP_RECORD, copy()) == 42);
    clock_ns += 4;
}
static void changed(void) {
    MK8_DP_SCOPE(MK8_DP_EXEC);
    stat_upload_bytes++;
    stat_feedback_copies++;
}
int main(void) {
    execute();
    assert(!clock_calls && !mk8_dp_top && !mk8_dp.ns[MK8_DP_EXEC]);
    mk8_dp_enabled = true;
    copy();
    assert(!clock_calls);
    execute();
    assert(mk8_dp.ns[MK8_DP_EXEC] == 5 && mk8_dp.ns[MK8_DP_RESOURCE] == 9);
    assert(mk8_dp.ns[MK8_DP_COPY] == 7 && !mk8_dp_top);
    pthread_t a, b;
    assert(!pthread_create(&a, NULL, thread, NULL));
    assert(!pthread_create(&b, NULL, thread, NULL));
    assert(!pthread_join(a, NULL) && !pthread_join(b, NULL));
    assert(mk8_dp.ns[MK8_DP_COPY] == 7);
    phases();
    assert(mk8_dp.ns[MK8_DP_DYNAMIC] == 7 && mk8_dp.ns[MK8_DP_EXEC] == 7);
    assert(mk8_dp.ns[MK8_DP_COPY] == 14 && !mk8_dp_top);
    mk8_dp_pass_begin(); mk8_dp_draw(0); mk8_dp_draw(0); mk8_dp_pass_end();
    mk8_dp_pass_end();
    assert(mk8_dp.passes == 1 && mk8_dp.candidate_draws == 2 && mk8_dp.longest == 2);
    mk8_dp_pass_begin(); mk8_dp_draw(0); mk8_dp_draw(MK8_DP_QUERY); mk8_dp_pass_end();
    assert(mk8_dp.rejected[0] == 2 && mk8_dp.candidate_passes == 1);
    mk8_dp_pass_begin(); changed(); mk8_dp_draw(0); mk8_dp_pass_end();
    assert(mk8_dp.rejected[3] == 1 && mk8_dp.rejected[4] == 1);
    mk8_dp_reject(MK8_DP_MUTATION);
    mk8_dp_pass_begin(); mk8_dp_draw(0); mk8_dp_pass_end();
    assert(mk8_dp.rejected[5] == 1 && mk8_dp.candidate_passes == 1);
    mk8_dp_pass_begin(); mk8_dp_draw(MK8_DP_STORE | MK8_DP_SPECIAL); mk8_dp_pass_end();
    assert(mk8_dp.rejected[1] == 1 && mk8_dp.rejected[2] == 1);
    for (unsigned i = 0; i < 119; i++) mk8_dp_frame(i);
    assert(logs == 0);
    mk8_dp_frame(119);
    assert(logs == 2 && mk8_dp.draws == 7);
    mk8_dp_enabled = false;
    uint64_t calls = clock_calls;
    execute(); mk8_dp_pass_begin(); mk8_dp_draw(0); mk8_dp_pass_end(); mk8_dp_frame(120);
    assert(clock_calls == calls && logs == 2 && mk8_dp.draws == 7);
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='mk8-draw-profile-') as folder:
            source = Path(folder) / 'profile.c'
            exe = Path(folder) / 'profile'
            source.write_text(fixture, encoding='utf-8')
            command = [compiler, '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror', '-pthread',
                       '-I' + str(ROOT / 'runtime/mk8/graphics'), str(source), '-o', str(exe)]
            built = subprocess.run(command, capture_output=True, text=True, timeout=60)
            self.assertEqual(built.returncode, 0, built.stderr)
            result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_prepared_boundaries_and_disabled_default(self):
        with tempfile.TemporaryDirectory(prefix='mk8-profile-prepare-') as folder:
            runtime = prepare_host_sources(ROOT / 'upstream/smm2recomp/recomp', Path(folder) / 'host')
            source = (runtime / 'nvn/vulkan/exec.c').read_text(encoding='utf-8')
            self.assertIn('mk8_dp_mode && strcmp(mk8_dp_mode, "0") != 0', source)
            self.assertIn('MK8_DP_SCOPE(MK8_DP_EXEC)', source)
            self.assertIn('MK8_DP_CALL(MK8_DP_UPDATE, vkUpdateDescriptorSets', source)
            self.assertIn('MK8_DP_CALL(MK8_DP_RECORD, vkCmdDrawIndexed', source)
            self.assertIn('mk8_dp_pass_end();', source)
            self.assertNotIn('mk8_dp_emit(', source)
            self.assertTrue((runtime / 'nvn/vulkan/mk8_draw_profile.inc').is_file())
            with self.assertRaises(ValueError):
                draw_packets.patch(source)
            with self.assertRaises(ValueError):
                draw_packets.function_span(source, 'missing_function')

    def test_call_wrapper_preserves_strings_comments_and_nested_arguments(self):
        text = '/* vkCmdDraw(x) */\nconst char *s="vkCmdDraw(y)"; vkCmdDraw(a, f(b, c));'
        wrapped = draw_packets.wrap_calls(text, 'vkCmdDraw', 'MK8_DP_RECORD')
        self.assertEqual(wrapped, '/* vkCmdDraw(x) */\nconst char *s="vkCmdDraw(y)"; '
                         'MK8_DP_CALL(MK8_DP_RECORD, vkCmdDraw(a, f(b, c)));')
        self.assertEqual(
            draw_packets.wrap_calls('vkCmdDraw(vkCmdDraw(a), b)', 'vkCmdDraw', 'MK8_DP_RECORD'),
            'MK8_DP_CALL(MK8_DP_RECORD, vkCmdDraw(MK8_DP_CALL(MK8_DP_RECORD, vkCmdDraw(a)), b))')
        with self.assertRaises(ValueError):
            draw_packets.wrap_calls('vkCmdDraw(a, b', 'vkCmdDraw', 'MK8_DP_RECORD')


if __name__ == '__main__':
    unittest.main()

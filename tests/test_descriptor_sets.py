"""Check zero-uniform reuse and submission lifetime in the prepared renderer."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'toolchain'))
from host import prepare_host_sources
from native import DEFAULT_COMPILER, TARGET_FLAGS, WINDOWS, cc, compiler_env


class DescriptorSetTests(unittest.TestCase):
    @unittest.skipUnless(DEFAULT_COMPILER.is_file(), 'Native compiler required')
    def test_zero_uniforms_grow_and_survive_only_their_submission(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            runtime = prepare_host_sources(ROOT / 'upstream/smm2recomp/recomp', output / 'host')
            text = (runtime / 'nvn/vulkan/exec.c').read_text(encoding='utf-8')
            start = text.index('uint64_t mk8_zero_uniform_seq')  # (thread_local_statics.py may make it _Thread_local)
            start = text.rindex('\n', 0, start) + 1
            cache = text[start:text.index('// Constant buffer k of a stage', start)]
            self.assertIn('if (size <= base) return ubo_span(mk8_zero_uniform(size), size);', text)
            self.assertIn('if (!r.addr) return ubo_span(mk8_zero_uniform(size), size);', text)
            self.assertIn('    mk8_zero_uniform_seq = 0;', text)
            stage_start = text.index('static VkDescriptorSet stage_set(')
            stage = text[stage_start:text.index('\n}\n', stage_start)]
            # MK8 merge adaptation: descriptor_scan.py partitions the late bindings
            # (scan_n2) instead of descriptor_sets.py's late[] collection.
            self.assertEqual(stage.count('j < p->scan_n2[sset]'), 1)
            self.assertLess(stage.index('texture_info('), stage.index('j < p->scan_n2[sset]'))
            source = output / 'zero_uniform.c'
            source.write_text(r'''
#include <assert.h>
#include <stdint.h>

typedef struct { uint64_t offset; } VkSpan;
static int prof = 1;
static uint64_t seq = 1, copies;
static uint64_t mk8_zero_uniform_calls, mk8_zero_uniform_hits;
static uint64_t vk_pending_seq(void) { return seq; }
static VkSpan vk_transient_copy(const void *data, uint64_t size, uint64_t align) {
    const uint8_t *p = data;
    assert(align == 256);
    for (uint64_t i = 0; i < size; i++) assert(p[i] == 0);
    return (VkSpan){++copies};
}
''' + cache + r'''
int main(void) {
    assert(mk8_zero_uniform(256).offset == 1);
    assert(mk8_zero_uniform(16).offset == 1);
    assert(mk8_zero_uniform(512).offset == 2);
    assert(mk8_zero_uniform(256).offset == 2);
    seq += 32;
    assert(mk8_zero_uniform(128).offset == 3);
    mk8_zero_uniform_seq = 0;  // Executor reset after the guest reboots.
    assert(mk8_zero_uniform(128).offset == 4);
    assert(mk8_zero_uniform_calls == 6 && mk8_zero_uniform_hits == 2);
}
''', encoding='utf-8')
            executable = output / ('zero_uniform.exe' if WINDOWS else 'zero_uniform')
            subprocess.run([*cc(), *TARGET_FLAGS, '-O2', '-UNDEBUG', source, '-o', executable],
                           env=compiler_env(), check=True)
            subprocess.run([executable], env=compiler_env(), check=True, timeout=15)

"""Texture entry points take one recursive lock while translation is threaded, and none otherwise."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'toolchain'))
from native import DEFAULT_COMPILER
import texture_threads

UPSTREAM = ROOT/'upstream/smm2recomp/recomp'

HARNESS = r'''
#include <pthread.h>
#include <stdbool.h>
#include <stdio.h>
%(declarations)s
%(lock)s
static long counter, inner_calls, unguarded_depth_seen;
static void inner(void) { MK8_TEX_GUARD(); inner_calls++; }
static void outer(void) {
    MK8_TEX_GUARD();
    long v = counter;
    inner();  /* (recursive: the same thread takes it again) */
    for (volatile int spin = 0; spin < 20; spin++) {}
    counter = v + 1;
}
static void *worker(void *arg) { (void)arg; for (int i = 0; i < 20000; i++) outer(); return NULL; }
int main(void) {
    outer();  /* not threaded: no lock taken, depth untouched */
    if (counter != 1 || mk8_tex_depth != 0) return 1;
    mk8_tex_set_threaded(true);
    pthread_t th[4];
    for (int i = 0; i < 4; i++) pthread_create(&th[i], NULL, worker, NULL);
    for (int i = 0; i < 4; i++) pthread_join(th[i], NULL);
    if (counter != 1 + 4 * 20000 || inner_calls != counter) { printf("%%ld %%ld\n", counter, inner_calls); return 2; }
    if (mk8_tex_depth != 0) return 3;
    mk8_tex_set_threaded(false);
    if (pthread_mutex_trylock(&mk8_tex_mutex) != 0) return 4;  /* released after the last worker */
    return 0;
}
'''


@unittest.skipUnless(DEFAULT_COMPILER.is_file(), 'Native compiler required')
class TextureThreadsLockTests(unittest.TestCase):
    def test_recursive_lock_only_while_threaded(self):
        source = HARNESS % {'declarations': texture_threads.DECLARATIONS, 'lock': texture_threads.LOCK}
        with tempfile.TemporaryDirectory() as folder:
            c = Path(folder)/'lock.c'
            exe = Path(folder)/'lock'
            c.write_text(source, encoding='utf-8')
            build = subprocess.run([str(DEFAULT_COMPILER), 'cc', '-target', 'x86_64-windows-gnu', '-std=gnu11', '-O2', '-pthread', str(c), '-o', str(exe)],
                                   capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


@unittest.skipUnless((UPSTREAM/'runtime/nvn/vulkan/textures.c').is_file(), 'Upstream sources required')
class TextureThreadsPatchTests(unittest.TestCase):
    def test_every_entry_point_is_guarded(self):
        from host import prepare_host_sources
        with tempfile.TemporaryDirectory() as folder:
            runtime = prepare_host_sources(UPSTREAM, Path(folder))
            vulkan = runtime/'nvn/vulkan'
            self.assertIn('int mk8_tex_enter(void);', (vulkan/'vk.h').read_text(encoding='utf-8'))
            for file, names in (('textures.c', texture_threads.TEXTURE_FUNCTIONS), ('exec.c', texture_threads.EXEC_FUNCTIONS)):
                text = (vulkan/file).read_text(encoding='utf-8')
                for name in names:
                    if name == 'mk8_tex_entry' and 'MK8 (px_tex_fast.py)' in text:
                        # (px_tex_fast.py: the pool read needs no lock; only its cube fallback takes it)
                        body = text[text.index('static const NvnTexEntry *mk8_tex_entry('):]
                        body = body[:body.index('\n}\n')]
                        self.assertIn('    MK8_TEX_GUARD();  // MK8 (toolchain/px_tex_fast.py): only the cube fallback', body)
                        self.assertLess(body.index('MK8_TEX_GUARD();'), body.index('mk8_texpool_cube('))
                        continue
                    if name == 'resolved_texture_info' and 'toolchain/px_tex_fast.py): no outer lock' in text:
                        # (px_tex_fast.py: the textures.c entry points it calls take the lock themselves)
                        self.assertEqual(text.count('VkImageView prepared_depth) {  // MK8 (toolchain/px_tex_fast.py): no outer lock'), 1)
                        continue
                    self.assertEqual(len(re.findall(r'\b' + name + r'\([^)]*\) \{ MK8_TEX_GUARD\(\);', text)), 1, (file, name))
            textures = (vulkan/'textures.c').read_text(encoding='utf-8')
            # every non-static function definition in textures.c is either guarded or known not to need it
            # (format tables: pure; scale: set between frames; init_layout: records into the caller's command buffer;
            # upload_rgba: its own pending_lock, from the video thread)
            unguarded = {'renderer_format_is_depth', 'renderer_format_has_stencil', 'vk_format', 'vk_format_alpha_one',
                         'renderer_format_alpha_one', 'renderer_get_scale', 'renderer_set_scale', 'vk_image_init_layout',
                         'backend_pool_written', 'renderer_upload_rgba', 'mk8_tex_enter', 'mk8_tex_exit',
                         'mk8_tex_set_threaded'}
            for name in re.findall(r'^(?!static )[A-Za-z_][^\n;(=]*?\b([a-z_0-9]+)\([^)]*\) \{(?! MK8_TEX_GUARD)', textures, re.M):
                self.assertIn(name, unguarded)
            # preparing twice changes nothing
            before = {f: (vulkan/f).read_text(encoding='utf-8') for f in ('vk.h', 'textures.c', 'exec.c')}
            texture_threads.prepare(runtime)
            self.assertEqual(before, {f: (vulkan/f).read_text(encoding='utf-8') for f in before})


if __name__ == '__main__':
    unittest.main()

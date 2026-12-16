"""Per-thread chunk state and guarded shared state are applied once; seed/capture cover the carried values."""
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'toolchain'))
import px_thread_state

UPSTREAM = ROOT/'upstream/smm2recomp/recomp'


@unittest.skipUnless((UPSTREAM/'runtime/nvn/vulkan/exec.c').is_file(), 'Upstream sources required')
class PxThreadStateTests(unittest.TestCase):
    def test_applied(self):
        from host import prepare_host_sources
        with tempfile.TemporaryDirectory() as folder:
            runtime = prepare_host_sources(UPSTREAM, Path(folder))
            text = (runtime/'nvn/vulkan/exec.c').read_text(encoding='utf-8')
            shared = list(px_thread_state.SHARED)
            if 'toolchain/pending_box.py' in text:  # (the box form of gpu_read_mark)
                shared[0] = (px_thread_state.GPU_READ_BOX_OLD, px_thread_state.GPU_READ_BOX_NEW)
            for _, new in px_thread_state.TLS + shared:
                if new.startswith('static VkDescriptorBufferInfo gmem_info(void) {') and 'px_tex_fast.py' in text:
                    # (px_tex_fast.py puts its lock-free read for a phase ahead of the guard: the guard stays inside)
                    body = text[text.index('static VkDescriptorBufferInfo gmem_info(void) {'):]
                    self.assertIn('    MK8PX_SHARED();', body[:body.index('\n}\n')])
                    continue
                self.assertEqual(text.count(new), 1, new[:80])
            # st's defaults are taken by the thread that executes or scans a list, not where they are asked for
            self.assertIn('static _Thread_local ExecState st;', text)
            self.assertEqual(text.count('__atomic_fetch_add(&mk8px_st_gen, 1, __ATOMIC_RELEASE);'), 2)
            for entry in ('void backend_execute(uint64_t handle) {\n    mk8px_st_ready();',
                          'void backend_prefetch(const uint64_t *handles, int n) {',
                          'bool backend_prefetch_async(const uint64_t *handles, int n) {'):
                body = text[text.index(entry):]
                body = body[:body.index('\n}\n')]
                self.assertIn('mk8px_st_ready();', body, entry)
                if 'prefetch' in entry:
                    self.assertLess(body.index('mk8px_st_ready();'), body.index('g_shadow = st;'))
            for owner in ('void vk_exec_init(void) {', 'void vk_exec_reset(void) {'):
                body = text[text.index(owner):]
                body = body[:body.index('\n}\n')]
                self.assertLess(body.index('st_defaults();'), body.index('mk8px_st_gen'), owner)
            self.assertLess(text.index('static void mk8px_st_ready(void) {'), text.index('void vk_exec_init(void) {'))
            # draw_'s wide_frame is the seeded per-thread one, and only that
            self.assertNotIn('static uint64_t wide_frame', text)
            code = '\n'.join(line.split('//')[0] for line in text.splitlines())  # (comments may name it)
            self.assertEqual(len(re.findall(r'(?<![\w.>])wide_frame\s*==?', code)), 0)  # (no use of the old static)
            self.assertGreaterEqual(text.count('mk8px_wide_frame'), 5)
            # everything seeded is captured, and the seed runs before the list does (defined ahead of exec_list)
            seed = text[text.index('void mk8px_tls_seed(void) {'):]
            seed = seed[:seed.index('\n}\n')]
            for name in ('mk8_blur_sequence', 'g_mirror_w', 'pass_sx', 'vp_oy', 'mk8px_wide_frame', 'snap_ok', 'naliases', 'in_pass'):
                self.assertIn(name, seed)
            self.assertLess(text.index('void mk8px_tls_seed(void) {'), text.index('static void exec_list(uint64_t handle, int depth) {'))
            before = text
            px_thread_state.prepare(runtime)
            self.assertEqual(before, (runtime/'nvn/vulkan/exec.c').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()

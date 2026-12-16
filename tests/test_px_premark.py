"""MK8_PX_PREMARK collects the frame's targets in the pre-pass walk and marks them before the list runs."""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'toolchain'))
import px_premark

UPSTREAM = ROOT/'upstream/smm2recomp/recomp'


@unittest.skipUnless((UPSTREAM/'runtime/nvn/vulkan/exec.c').is_file(), 'Upstream sources required')
class PxPremarkTests(unittest.TestCase):
    def test_hooks(self):
        from host import prepare_host_sources
        with tempfile.TemporaryDirectory() as folder:
            runtime = prepare_host_sources(UPSTREAM, Path(folder))
            text = (runtime/'nvn/vulkan/exec.c').read_text(encoding='utf-8')
            for _, new in px_premark.HOOKS:
                self.assertEqual(text.count(new.splitlines()[0] + '\n'), 1, new[:80])
            prep = text[text.index('static void mk8px_prepare(uint64_t handle) {'):]
            prep = prep[:prep.index('\n}\n')]
            # marked after the walk (every target noted), before backend_execute runs the list
            # (the one-walk plan shadows each called list inside its loop: the last of those comes first)
            self.assertLess(prep.rindex('mk8px_shadow('), prep.index('mk8pm_apply();'))
            body = text[text.index('void backend_execute(uint64_t handle) {'):]
            self.assertLess(body.index('mk8px_prepare(handle);'), body.index('exec_list(handle, 0);'))
            # the first-write / fresh clear decisions stay in begin_pass, untouched by the pre-pass
            self.assertNotIn('renderer_texture_first_write', prep)
            self.assertNotIn('renderer_texture_first_write', text[text.index('static void mk8pm_collect('):text.index('static void mk8pm_render(')])
            before = text
            px_premark.prepare(runtime)
            self.assertEqual(before, (runtime/'nvn/vulkan/exec.c').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()

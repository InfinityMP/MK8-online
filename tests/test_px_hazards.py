"""MK8_PX_HAZARDS hooks each order link once and keeps the decisions it observes unchanged."""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'toolchain'))
import px_hazards

UPSTREAM = ROOT/'upstream/smm2recomp/recomp'


@unittest.skipUnless((UPSTREAM/'runtime/nvn/vulkan/exec.c').is_file(), 'Upstream sources required')
class PxHazardsTests(unittest.TestCase):
    def test_hooks(self):
        from host import prepare_host_sources
        with tempfile.TemporaryDirectory() as folder:
            runtime = prepare_host_sources(UPSTREAM, Path(folder))
            text = (runtime/'nvn/vulkan/exec.c').read_text(encoding='utf-8')
            # (toolchain/px_thread_state.py renames draw_'s wide_frame to the per-thread one)
            text = text.replace('mk8px_wide_frame', 'wide_frame')
            for _, new in px_hazards.HOOKS:
                self.assertEqual(text.count(new), 1, new[:80])
            # the first-write test still runs once per target, before the clear decision, as before
            self.assertEqual(text.count('renderer_texture_first_write(t)'), 1)
            self.assertIn('if (mk8hz_first || fresh) {', text)
            body = text[text.index('void backend_execute(uint64_t handle) {'):]
            self.assertLess(body.index('mk8px_prepare(handle);'), body.index('mk8hz_frame_begin();'))
            before = text
            px_hazards.prepare(runtime)
            self.assertEqual(before, (runtime/'nvn/vulkan/exec.c').read_text(encoding='utf-8').replace('mk8px_wide_frame', 'wide_frame'))


if __name__ == '__main__':
    unittest.main()

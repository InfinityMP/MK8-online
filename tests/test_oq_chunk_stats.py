"""MK8_OQ_CHUNK_STATS hooks every occlusion decision path, report and top-level unit once, after the planner."""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'toolchain'))
import oq_chunk_stats

UPSTREAM = ROOT/'upstream/smm2recomp/recomp'


@unittest.skipUnless((UPSTREAM/'runtime/nvn/vulkan/exec.c').is_file(), 'Upstream sources required')
class OqChunkStatsTests(unittest.TestCase):
    def test_hooks(self):
        from host import prepare_host_sources
        with tempfile.TemporaryDirectory() as folder:
            runtime = prepare_host_sources(UPSTREAM, Path(folder))
            text = (runtime/'nvn/vulkan/exec.c').read_text(encoding='utf-8')
            for path in range(5):
                self.assertEqual(text.count(f'mk8oq_cond(q, {path})') + text.count('? 3 : 4);') * (path in (3, 4)), 1, path)
            self.assertEqual(text.count('mk8oq_at(r, ~0u);'), 1)
            self.assertEqual(text.count('mk8oq_at(r, (uint32_t)i);'), 1)
            self.assertEqual(text.count('mk8oq_report(out);'), 1)
            # after the plan, before the list runs
            body = text[text.index('void backend_execute(uint64_t handle) {'):]
            self.assertLess(body.index('mk8px_plan(handle);'), body.index('mk8oq_frame_begin(handle);'))
            self.assertLess(body.index('mk8oq_frame_begin(handle);'), body.index('exec_list(handle, 0);'))
            before = text
            oq_chunk_stats.prepare(runtime)
            self.assertEqual(before, (runtime/'nvn/vulkan/exec.c').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()

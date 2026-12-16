"""The draw path's scratch and pure caches become per-thread; their invalidation generations stay global."""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'toolchain'))
import thread_local_statics

UPSTREAM = ROOT/'upstream/smm2recomp/recomp'


@unittest.skipUnless((UPSTREAM/'runtime/nvn/vulkan/exec.c').is_file(), 'Upstream sources required')
class ThreadLocalStaticsTests(unittest.TestCase):
    def test_applied_once(self):
        from host import prepare_host_sources
        with tempfile.TemporaryDirectory() as folder:
            runtime = prepare_host_sources(UPSTREAM, Path(folder))
            text = (runtime/'nvn/vulkan/exec.c').read_text(encoding='utf-8')
            for _, new in thread_local_statics.REPLACEMENTS:
                if 'toolchain/px_tex_fast.py' in text:  # (the view memo then also carries the texture's scale)
                    new = new.replace('VkImageView view; } memo[4096];', 'VkImageView view; float sc0, sc1; } memo[4096];')
                self.assertEqual(text.count(new), 1, new[:80])
            self.assertIn('static _Atomic uint64_t gcopy_gen;', text)
            self.assertIn('static _Atomic uint64_t mk8_uw_gen = 1;', text)
            self.assertNotIn('static uint64_t mk8_uw_page[1 << 16];'.replace('static', 'static _Thread_local'), text)
            before = text
            thread_local_statics.prepare(runtime)
            self.assertEqual(before, (runtime/'nvn/vulkan/exec.c').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()

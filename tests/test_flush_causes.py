"""MK8_FLUSH_CAUSES names every renderer_flush/renderer_submit call in exec.c and counts only inside the list."""
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'toolchain'))
import flush_causes

UPSTREAM = ROOT/'upstream/smm2recomp/recomp'


@unittest.skipUnless((UPSTREAM/'runtime/nvn/vulkan/exec.c').is_file(), 'Upstream sources required')
class FlushCausesTests(unittest.TestCase):
    def test_every_call_site_is_named(self):
        from host import prepare_host_sources
        with tempfile.TemporaryDirectory() as folder:
            runtime = prepare_host_sources(UPSTREAM, Path(folder))
            text = (runtime/'nvn/vulkan/exec.c').read_text(encoding='utf-8')
            calls = re.findall(r'(.{0,16})\brenderer_(?:flush|submit)\(\);', text)
            self.assertGreaterEqual(len(calls), 10)
            for before, in ((c,) for c in calls):
                self.assertTrue(before.endswith('MK8FL_NOTE(); '), before)
            body = text[text.index('void backend_execute(uint64_t handle) {'):]
            self.assertLess(body.index('mk8fl_in_frame = mk8fl_on > 0;'), body.index('exec_list(handle, 0);'))
            self.assertLess(body.index('exec_list(handle, 0);'), body.index('mk8fl_in_frame = false;'))
            submit = text[text.index('void vk_submit_extra('):]
            # the note is taken (and cleared) before the early return, counted only after it
            self.assertLess(submit.index('mk8fl_func = NULL;'), submit.index('&& !wait && !signal) return;'))
            self.assertLess(submit.index('&& !wait && !signal) return;'), submit.index('mk8fl_count('))
            before = text
            flush_causes.prepare(runtime)
            self.assertEqual(before, (runtime/'nvn/vulkan/exec.c').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()

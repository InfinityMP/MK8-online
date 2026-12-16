"""Occlusion conditions evaluated on the GPU (toolchain/conditional_gpu.py)."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'toolchain'))
import conditional_gpu
from host import prepare_host_sources

CLANG = shutil.which('clang-18') or shutil.which('clang')
LAVAPIPE = Path('/usr/share/vulkan/icd.d/lvp_icd.x86_64.json')
UPSTREAM = ROOT/'upstream/smm2recomp/recomp'
TOOLS = Path(os.environ.get('MK8_NATIVE_TOOLS') or ROOT/'local/native-tools')  # (a worktree may use the main checkout's)


@unittest.skipUnless((UPSTREAM/'runtime').is_dir(), 'Upstream runtime sources required')
class PreparedSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.runtime = prepare_host_sources(UPSTREAM, Path(cls.folder.name))
        cls.exec = (cls.runtime/'nvn/vulkan/exec.c').read_text(encoding='utf-8')
        cls.device = (cls.runtime/'nvn/vulkan/device.c').read_text(encoding='utf-8')

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_conditional_enable_tries_gpu_before_waiting(self):
        cond = self.exec[self.exec.index('        case CMD_SET_RENDER_ENABLE:'):self.exec.index('        case CMD_REPORT_VALUE:')]
        self.assertLess(cond.index('mk8_cr_try(q, r->x[0])'), cond.index('mk8_oq_wait_pair(q);'))
        self.assertIn('mk8_cr_live = false;\n                st.render_off = !r->x[0];', cond)

    def test_draws_are_predicated_and_clears_decide_on_cpu(self):
        draw = self.exec[self.exec.index('const bool mk8_cr_on = mk8_cr_draw_begin(cb);'):]
        loop_end = draw.index('mk8_blur_sequence = pending_blur;\n    }\n')
        self.assertIn('vkCmdDraw', draw[:loop_end])
        self.assertTrue(draw[loop_end:].split('\n')[2].strip() == 'if (mk8_cr_on) mk8_cr_pend(cb);')
        for case in ('        case CMD_CLEAR_COLOR: {\n', '        case CMD_CLEAR_DEPTH_STENCIL:\n'):
            body = self.exec[self.exec.index(case):]
            self.assertTrue(body.split('\n')[1].strip().startswith('st.render_off = mk8_cr_cpu_render_off(st.render_off);'))
        self.assertIn('mk8_cr_slot_begin(s->main, cur_sub);', self.exec)
        self.assertIn('    memset(&st, 0, sizeof st);\n    st.pipe_revision = pipe_revision;\n    mk8_cr_live = false;\n', self.exec)

    def test_mode_mapping_matches_cpu_path(self):
        # CPU path: render_off = mode == 0 ? !eq : eq. GPU: mode 0 is inverted (render when no samples passed).
        self.assertIn('mk8_cr_inv = mode == 0;', self.exec)
        self.assertIn('return mk8_cr_inv ? !eq : eq;', self.exec)
        self.assertIn('mk8_cr_inv ? VK_CONDITIONAL_RENDERING_INVERTED_BIT_EXT : 0', self.exec)

    def test_only_one_query_between_reports_is_eligible(self):
        body = self.exec[self.exec.index('static bool mk8_cr_try('):self.exec.index('static bool mk8_cr_draw_begin(')]
        self.assertIn('o->rep_after[hi] == query + 1 && query < o->n', body)
        self.assertIn('if (!o->rep_out[k]) reset = true;', body)
        self.assertIn('if (!pending) return false;', body)

    def test_known_difference_skips_the_wait(self):
        cond = self.exec[self.exec.index('        case CMD_SET_RENDER_ENABLE:'):self.exec.index('        case CMD_REPORT_VALUE:')]
        self.assertLess(cond.index('if (mk8_cr_known(q))'), cond.index('mk8_cr_try(q, r->x[0])'))
        # (oq_chunk_stats.py may count the decision after it, inside the same block)
        self.assertRegex(cond, r'if \(mk8_cr_known\(q\)\) \{ mk8_cr_live = false; st\.render_off = r->x\[0\] == 0;( if \(mk8oq_on > 0\) mk8oq_cond\(q, 0\);)? \}')
        self.assertIn('*mk8_cr_seen_at(o->rep_out[k]) = (Mk8CrSeen){o->rep_out[k], base + sum, mk8_cr_resets};', self.exec)
        self.assertIn('} else { base = 0; sum = 0; mk8_cr_resets++; }', self.exec)
        body = self.exec[self.exec.index('static bool mk8_cr_known('):]
        self.assertIn('mk8_ck_state = mode ? strcmp(mode, "0") != 0 : (eight && *eight && strcmp(eight, "0") != 0);', body)
        self.assertLess(self.exec.index('static Mk8CrSeen mk8_cr_seen['), self.exec.index('static void mk8_oq_resolve(Mk8Oq *o)'))

    def test_off_unless_requested(self):
        body = self.exec[self.exec.index('static bool mk8_cr_enabled(void)'):]
        self.assertIn('bool want = mode && *mode && strcmp(mode, "0") != 0;', body)
        self.assertIn('ext[n_ext++] = VK_EXT_CONDITIONAL_RENDERING_EXTENSION_NAME;', self.device)
        self.assertIn('const char *ext[24];', self.device)

    def test_prepare_refuses_twice(self):
        with self.assertRaises(ValueError):
            conditional_gpu.prepare(self.runtime)

    @unittest.skipUnless(CLANG and (TOOLS/'deps/linux/include').is_dir(), 'Clang and Linux SDK headers required')
    def test_prepared_executor_and_device_compile(self):
        flags = ['-fsyntax-only', '-std=gnu11', '-Werror=implicit-function-declaration', '-Wno-format', '-pthread',
                 '-D_FILE_OFFSET_BITS=64', '-DGAME_ID="mk8d"', '-DGAMELIB_ID="x"',
                 *('-I'+str(p) for p in (self.runtime, self.runtime/'nvn', self.runtime/'net',
                                         TOOLS/'deps/linux/include', TOOLS/'linux-sdk/include'))]
        for name in ('exec.c', 'device.c'):
            result = subprocess.run([CLANG, *flags, str(self.runtime/'nvn/vulkan'/name)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr[-4000:])


@unittest.skipUnless(CLANG and LAVAPIPE.is_file(), 'Clang and Mesa lavapipe required')
class LavapipeTests(unittest.TestCase):
    def test_query_predicate_modes_and_carry(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'local' if (ROOT/'local').is_dir() else None) as folder:
            binary = Path(folder)/'conditional_gpu'
            build = subprocess.run([CLANG, '-std=gnu11', '-Wall', '-O1', str(ROOT/'tests/native_conditional_gpu.c'),
                                    '-o', str(binary), '-lvulkan'], capture_output=True, text=True)
            if build.returncode:
                self.skipTest('Vulkan loader/headers unavailable: ' + build.stderr[-400:])
            env = dict(os.environ, VK_ICD_FILENAMES=str(LAVAPIPE))
            result = subprocess.run([str(binary)], capture_output=True, text=True, env=env, timeout=120)
            if result.returncode == 77:
                self.skipTest('No device with conditional rendering')
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('samples 4 0 pixels ffffffff 00000000 00000000 ffffffff', result.stdout)


if __name__ == '__main__':
    unittest.main()

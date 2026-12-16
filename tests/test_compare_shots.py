"""tools/compare_shots.py flags a frame with a local defect and not ordinary run-to-run noise."""
from pathlib import Path
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
import compare_shots


def make(path, extra=''):
    # a gradient scene; extra draws on top of it (drawbox)
    vf = 'geq=r=X/8:g=Y/5:b=128' + (',' + extra if extra else '')
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'lavfi', '-i', 'color=c=black:s=1920x1080:d=1',
                    '-vf', vf, '-frames:v', '1', str(path)], check=True)


@unittest.skipUnless(shutil.which('ffmpeg'), 'ffmpeg required')
class CompareShotsTests(unittest.TestCase):
    def test_flags_a_missing_texture_not_noise(self):
        with tempfile.TemporaryDirectory() as folder:
            a, a2, b, out = (Path(folder)/n for n in ('a', 'a2', 'b', 'out'))
            for d in (a, a2, b): d.mkdir()
            for f in (1000, 2000):
                make(a/f'frame-{f:05d}.png')
                make(a2/f'frame-{f:05d}.png', 'drawbox=x=100:y=100:w=8:h=8:c=white:t=fill')  # (a little noise)
            make(b/'frame-01000.png', 'drawbox=x=100:y=100:w=8:h=8:c=white:t=fill')
            make(b/'frame-02000.png', 'drawbox=x=600:y=300:w=200:h=200:c=black:t=fill')  # a black patch
            text = io.StringIO()
            with redirect_stdout(text):
                code = compare_shots.main([str(a), str(b), '--floor', str(a2), '--out', str(out)])
            lines = text.getvalue().splitlines()
            self.assertEqual(code, 1, text.getvalue())
            self.assertNotIn('CHECK', next(l for l in lines if l.startswith(' 1000')))
            self.assertIn('CHECK', next(l for l in lines if l.startswith(' 2000')))
            self.assertTrue((out/'cmp-02000.png').is_file())

    def test_identical_runs_pass(self):
        with tempfile.TemporaryDirectory() as folder:
            a, b = Path(folder)/'a', Path(folder)/'b'
            a.mkdir(); b.mkdir()
            make(a/'frame-00400.png'); make(b/'frame-00400.png')
            text = io.StringIO()
            with redirect_stdout(text):
                code = compare_shots.main([str(a), str(b), '--floor', str(b)])
            self.assertEqual(code, 0, text.getvalue())
            self.assertIn('1.0000', text.getvalue())

    def test_match_absorbs_a_frame_offset_and_grid_finds_the_view(self):
        # a moving box: B and A2 run the same animation a few frames late (a longer load), B loses one view
        def scene(path, pos, extra=''):
            make(path, f'drawbox=x={200 + pos * 6}:y=300:w=120:h=120:c=red:t=fill' + (',' + extra if extra else ''))
        with tempfile.TemporaryDirectory() as folder:
            a, a2, b = (Path(folder)/n for n in ('a', 'a2', 'b'))
            for d in (a, a2, b): d.mkdir()
            for f in range(100, 160, 4):
                scene(a/f'frame-{f:05d}.png', f - 100)
                scene(a2/f'frame-{f + 4:05d}.png', f - 100)
                scene(b/f'frame-{f + 8:05d}.png', f - 100,
                      'drawbox=x=1440:y=540:w=480:h=540:c=black:t=fill' if f == 120 else '')
            text = io.StringIO()
            with redirect_stdout(text):
                code = compare_shots.main([str(a), str(b), '--floor', str(a2), '--match', '12', '--grid', '4x2'])
            out = text.getvalue()
            self.assertEqual(code, 1, out)
            flagged = [l for l in out.splitlines() if 'CHECK' in l]
            self.assertEqual(len(flagged), 1, out)
            self.assertTrue(flagged[0].startswith('  128'), out)  # (B frame 128 shows A's 120)
            self.assertIn('@7', flagged[0])                       # the bottom right view of 4x2
            self.assertIn('(A 120)', flagged[0])

    def test_stable_lists_ranges(self):
        with tempfile.TemporaryDirectory() as folder:
            a, a2 = Path(folder)/'a', Path(folder)/'a2'
            a.mkdir(); a2.mkdir()
            for f in (100, 120, 140, 160):
                make(a/f'frame-{f:05d}.png')
                make(a2/f'frame-{f:05d}.png', 'drawbox=x=0:y=0:w=1920:h=700:c=green:t=fill' if f == 140 else '')
            text = io.StringIO()
            with redirect_stdout(text):
                code = compare_shots.main(['--stable', str(a), str(a2)])
            self.assertEqual(code, 0)
            self.assertIn('stable ranges (SSIM >= 0.97): 100-120, 160', text.getvalue())


if __name__ == '__main__':
    unittest.main()

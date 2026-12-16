"""Compare window captures of two builds frame by frame (visual regression check for renderer changes).

    python3 tools/compare_shots.py A_DIR B_DIR [--floor A2_DIR] [--match N] [--grid 4x2] [--out DIFF_DIR]
    python3 tools/compare_shots.py --stable A_DIR A2_DIR [--match N] [--min-ssim 0.97]

Each directory holds one run's captures (run_race.sh: frame-NNNNN.png, LARECOMP_WINDOW_SHOT). Frames are compared
at 960x540:
  - SSIM over the whole image (ffmpeg's ssim filter),
  - block differences: both images averaged down to 192x108 blocks (one block = 1/192 of the width), the mean absolute
    RGB difference per block; the largest block and the number of blocks over 24 (of 255) show local defects (a
    missing texture, a black view, a wrong colour) that a whole-image score averages away,
  - --grid CxR (split screen, e.g. 4x2 for eight players): the mean difference of each view; the worst view is shown.

Runs are not frame-exact (load times shift the frame count; mid-race, item luck and CPU racers diverge). So:
  - --match N compares each B frame with the A capture within N frames that looks most alike (capture densely, e.g.
    every 4 frames, around a stretch that repeats: course intro, countdown),
  - --floor A2 (a second run of A) gives each frame's run-to-run noise. A frame whose A/A2 SSIM is below --min-ssim
    is "noisy" and never flagged; a usable frame of B is flagged when it differs from A clearly more than A2 does there
    (SSIM more than 0.02 below, its worst block over 1.5x A2's and over 40, or with --grid a view over 3x A2's worst
    view and over 6),
  - --stable A A2 lists the captured frames where two runs of one build agree (and their ranges): where to capture.
--out writes A | B | difference (x4) per frame. Exit code 1 when a frame is flagged.

Needs only python3 and ffmpeg.
"""
import argparse
from pathlib import Path
import re
import subprocess
import sys

W, H = 960, 540         # compared size
BW, BH = 192, 108       # blocks
BLOCK_BAD = 24          # mean absolute difference (0-255) for a block to count as changed
FRAME = re.compile(r'(\d+)\.png$')


def frames(folder):
    out = {}
    for p in Path(folder).glob('*.png'):
        m = FRAME.search(p.name)
        if m: out[int(m.group(1))] = p
    return out


def ssim(a, b):
    r = subprocess.run(['ffmpeg', '-v', 'info', '-nostdin', '-i', str(a), '-i', str(b), '-lavfi',
                        f'[0]scale={W}:{H},format=rgb24[a];[1]scale={W}:{H},format=rgb24[b];[a][b]ssim', '-f', 'null', '-'],
                       capture_output=True, text=True)
    m = re.search(r'SSIM .*All:([0-9.]+)', r.stderr)
    if not m: raise RuntimeError(f'ffmpeg ssim failed for {a} / {b}:\n{r.stderr[-1500:]}')
    return float(m.group(1))


_blocks = {}
def blocks(path):
    if path in _blocks: return _blocks[path]
    r = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-i', str(path), '-vf', f'scale={BW}:{BH}:flags=area,format=rgb24',
                        '-f', 'rawvideo', '-'], capture_output=True)
    if r.returncode or len(r.stdout) != BW * BH * 3: raise RuntimeError(f'ffmpeg could not read {path}: {r.stderr[-500:]!r}')
    _blocks[path] = r.stdout
    return r.stdout


def block_diffs(a, b):
    pa, pb = blocks(a), blocks(b)
    return [(abs(pa[i] - pb[i]) + abs(pa[i + 1] - pb[i + 1]) + abs(pa[i + 2] - pb[i + 2])) / 3 for i in range(0, len(pa), 3)]


def views(diffs, grid):
    """mean difference per split-screen view (grid: columns, rows)"""
    if not grid: return []
    cols, rows = grid
    out = []
    for r in range(rows):
        for c in range(cols):
            x0, x1, y0, y1 = BW * c // cols, BW * (c + 1) // cols, BH * r // rows, BH * (r + 1) // rows
            v = [diffs[y * BW + x] for y in range(y0, y1) for x in range(x0, x1)]
            out.append(sum(v) / len(v))
    return out


def compare(a, b, grid=None):
    d = block_diffs(a, b)
    v = views(d, grid)
    return {'ssim': ssim(a, b), 'worst': max(d), 'changed': sum(x > BLOCK_BAD for x in d), 'mean': sum(d) / len(d),
            'views': v, 'worst_view': max(range(len(v)), key=v.__getitem__) if v else -1}


def nearest(f, pool, ref, window):
    """the frame of pool within window of f that looks most like ref (overall block difference)"""
    if f in pool and window == 0: return f
    cands = [g for g in pool if abs(g - f) <= window]
    if not cands: return None
    def score(g):
        d = block_diffs(ref, pool[g])
        return sum(d) / len(d)
    return min(cands, key=lambda g: (score(g), abs(g - f)))


def side_by_side(a, b, out):
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', str(a), '-i', str(b), '-lavfi',
                    f'[0]scale={W}:{H},format=rgb24,split[a][a2];[1]scale={W}:{H},format=rgb24,split[b][b2];'
                    '[a2][b2]blend=all_mode=difference,lutrgb=r=val*4:g=val*4:b=val*4[d];[a][b][d]hstack=3', str(out)],
                   check=True)


def flagged(row, floor, min_ssim):
    if floor is None or floor['ssim'] < min_ssim: return False
    if row['ssim'] < floor['ssim'] - 0.02: return True
    if row['worst'] > 40 and row['worst'] > 1.5 * floor['worst']: return True
    if row['views'] and floor['views']:
        fv = max(floor['views'])
        if max(row['views']) > 6 and max(row['views']) > 3 * fv: return True
    return False


def stable(args):
    fa, fb = frames(args.a), frames(args.b)
    rows = []
    for f in sorted(fa):
        g = nearest(f, fb, fa[f], args.match)
        if g is None: continue
        rows.append((f, g, ssim(fa[f], fb[g])))
    if not rows:
        print('no frame of the first run has a capture of the second within --match', file=sys.stderr)
        return 2
    print('frame  matched  ssim')
    ranges, last_ok = [], -2  # (ranges of consecutive captures that agree)
    for i, (f, g, s) in enumerate(rows):
        ok = s >= args.min_ssim
        print(f'{f:5d}  {g:7d}  {s:.4f}{"" if ok else "   noisy"}')
        if not ok: continue
        if last_ok == i - 1: ranges[-1][1] = f
        else: ranges.append([f, f])
        last_ok = i
    print('stable ranges (SSIM >= %.2f): %s' % (args.min_ssim, ', '.join(f'{a}-{b}' if a != b else f'{a}' for a, b in ranges) or 'none'))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('a'); ap.add_argument('b')
    ap.add_argument('--floor', help='a second run of A (noise of identical builds)')
    ap.add_argument('--out', help='folder for A | B | difference images')
    ap.add_argument('--match', type=int, default=0, help='compare with the most alike capture within N frames')
    ap.add_argument('--grid', help='split-screen layout CxR (4x2: eight players), for per-view scores')
    ap.add_argument('--min-ssim', type=float, default=0.97, help='A/A2 SSIM below which a frame is too noisy to judge')
    ap.add_argument('--stable', action='store_true', help='A and B are two runs of one build: where do they agree?')
    args = ap.parse_args(argv)
    if args.stable: return stable(args)
    grid = tuple(int(x) for x in args.grid.lower().split('x')) if args.grid else None
    fa, fb = frames(args.a), frames(args.b)
    ff = frames(args.floor) if args.floor else {}
    common = [f for f in sorted(fb) if nearest(f, fa, fb[f], args.match) is not None]
    if not common:
        print('no frame captured in both runs', file=sys.stderr)
        return 2
    if args.out: Path(args.out).mkdir(parents=True, exist_ok=True)
    print('frame   ssim(A,B)  worst block  blocks>%d  view   | ssim(A,A2)  worst  view   flag' % BLOCK_BAD)
    bad = usable = 0
    for f in common:
        ga = nearest(f, fa, fb[f], args.match)
        row = compare(fa[ga], fb[f], grid)
        floor = None
        gf = nearest(ga, ff, fa[ga], args.match) if ff else None
        if gf is not None: floor = compare(fa[ga], ff[gf], grid)
        noisy = floor is not None and floor['ssim'] < args.min_ssim
        usable += floor is not None and not noisy
        flag = flagged(row, floor, args.min_ssim)
        bad += flag
        if args.out: side_by_side(fa[ga], fb[f], Path(args.out)/f'cmp-{f:05d}.png')
        vw = f"{max(row['views']):5.1f}@{row['worst_view']}" if row['views'] else '     -'
        fl = '|'
        if floor:
            fvw = f"{max(floor['views']):5.1f}" if floor['views'] else '    -'
            fl = f"| {floor['ssim']:.4f}     {floor['worst']:5.1f}  {fvw}"
        shift = f' (A {ga})' if ga != f else ''
        print(f"{f:5d}   {row['ssim']:.4f}     {row['worst']:5.1f}        {row['changed']:6d}   {vw}  {fl}   "
              f"{'CHECK' if flag else 'noisy' if noisy else ''}{shift}")
    if ff:
        print(f'{bad} of {usable} usable frames differ from A clearly more than a second run of A does '
              f'({len(common) - usable} too noisy to judge: A/A2 SSIM below {args.min_ssim})')
    else:
        print('no floor run: the numbers above include the ordinary run-to-run differences')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())

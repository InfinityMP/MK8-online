"""Feedback snapshots: 64 snapshot images instead of 16, so eight views' snapshots stop being destroyed and re-made.

A draw that samples a texture it renders to reads a snapshot (a copy made before the draw). The copies live in a
table of images keyed by texture, replaced round-robin once full, and an image is destroyed and created again when its
new texture's size or format differs. With eight views each view has its own targets: in a Windows RTX 2060
eight-player race (2026-12-07) the 16 images were reassigned constantly, and creating and destroying them took ~3%
of the translation thread. The table now holds 64. It is only an allocation cache (a reuse still requires the
snapshot to be valid for the same texture and source image), so contents are unchanged; with fewer than 16
snapshotted textures (one to four players) nothing differs at all.

(Tried: 64 validity slots as well. Copies stayed the same, ~85 a frame, because they follow real writes; the larger
invalidation scan cost ~2%. Validity stays at 8 slots.)
"""

EDITS = [
    ('static Snap snaps[16];\n', 'static Snap snaps[64];  // MK8 (toolchain/snapshot_slots.py)\n', 'image table'),
    ('        if (nsnaps == 16) { static int rr; s = &snaps[rr++ & 15]; } else s = &snaps[nsnaps++];\n',
     '        if (nsnaps == 64) { static int rr; s = &snaps[rr++ & 63]; } else s = &snaps[nsnaps++];\n', 'image claim'),
]


def patch_exec(text):
    if 'snapshot_slots.py' in text:
        raise ValueError('Snapshot slots already prepared')
    for old, new, name in EDITS:
        if text.count(old) != 1:
            raise ValueError(f'Snapshot slots boundary changed: {name}')
        text = text.replace(old, new)
    return text


def prepare(runtime):
    path = runtime/'nvn/vulkan/exec.c'
    path.write_text(patch_exec(path.read_text(encoding='utf-8')), encoding='utf-8')

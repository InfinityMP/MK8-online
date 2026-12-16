"""Feedback snapshots stay valid through writes that cannot reach them.

A draw that samples a texture bound as its own render target reads a snapshot (a copy) of it, kept until the
texture may have changed. Clears and compute dispatches dropped every snapshot. On MK8 the main 1440x810 depth
buffer is sampled again after a compute dispatch, a depth clear of another target and a colour clear, so it was
copied three more times per frame for nothing. Each copy is ~0.5-0.9 ms on an Intel UHD 620 at native 1080p,
close to that laptop's memory bandwidth.

Now a colour, texture or depth clear drops only the snapshot of the texture it clears, and a compute dispatch
leaves depth snapshots alone: depth formats cannot be storage images, so a dispatch cannot write a depth texture.
Copies and uploads into textures still drop every snapshot. MK8_SNAP_PRECISE=0 restores the old behaviour.
"""
from pathlib import Path

ASPECT_OLD = 'static VkImage mk8_snap_sources[8];'
ASPECT_NEW = ('static VkImage mk8_snap_sources[8];\n'
              '// MK8 (toolchain/snapshot_precise.py): per thread, like the slots it describes (px_thread_state.py makes them\n'
              '// thread-local for the parallel translation; with one translation thread it is a plain array)\n'
              'static _Thread_local VkImageAspectFlags mk8_snap_aspect[8];')

INVALIDATE_OLD = 'static void snapshots_invalidate(NvnTexture *t) {'
INVALIDATE_NEW = '''static bool mk8_snap_precise(void) {  // MK8 (toolchain/snapshot_precise.py)
    static int on = -1;
    if (on < 0) {
        const char *e = getenv("MK8_SNAP_PRECISE");
        on = !e || atoi(e) != 0;
        if (!on) LOG("[mk8] feedback snapshots dropped by every clear and dispatch (MK8_SNAP_PRECISE=0)\\n");
    }
    return on;
}
static void snapshots_invalidate(NvnTexture *t);
// A clear of t (NULL: unknown target) drops t's snapshot only.
static void mk8_snap_cleared(NvnTexture *t) { snapshots_invalidate(mk8_snap_precise() ? t : NULL); }
// A compute dispatch can write storage images and buffers, never a depth texture: depth snapshots stay.
static void mk8_snap_dispatched(void) {
    if (!mk8_snap_precise()) { snapshots_invalidate(NULL); return; }
    mk8_shadow_array_written(VK_NULL_HANDLE);
    for (int i = 0; i < 8; i++)
        if (snap_ok[i] && !(mk8_snap_aspect[i] & VK_IMAGE_ASPECT_DEPTH_BIT)) { snap_ok[i] = false; snap_why[i] = snap_reason; }
}
static void snapshots_invalidate(NvnTexture *t) {'''

RECORD_OLD = '            mk8_snap_sources[si] = src->image;\n'
RECORD_NEW = RECORD_OLD + '            mk8_snap_aspect[si] = src->aspect;  // MK8 (toolchain/snapshot_precise.py)\n'

COMPUTE_OLD = '    snap_reason = "compute"; snapshots_invalidate(NULL);\n'
COMPUTE_NEW = '    snap_reason = "compute"; mk8_snap_dispatched();  // MK8 (toolchain/snapshot_precise.py)\n'

COLOR_OLD = '            snap_reason = "clear-color"; snapshots_invalidate(NULL);\n'
COLOR_NEW = ('            snap_reason = "clear-color";  // MK8 (toolchain/snapshot_precise.py)\n'
             '            mk8_snap_cleared((int)r->x[0] < st.rt.ncolor ? st.rt.color[(int)r->x[0]] : NULL);\n')

TEXTURE_OLD = '            snap_reason = "clear-texture"; snapshots_invalidate(NULL);\n'
TEXTURE_NEW = '            snap_reason = "clear-texture"; mk8_snap_cleared(t);  // MK8 (toolchain/snapshot_precise.py)\n'

DEPTH_OLD = '            snap_reason = "clear-depth"; snapshots_invalidate(NULL);\n'
DEPTH_NEW = '            snap_reason = "clear-depth"; mk8_snap_cleared(st.rt.depth);  // MK8 (toolchain/snapshot_precise.py)\n'

EDITS = ((ASPECT_OLD, ASPECT_NEW, 'snapshot sources'), (INVALIDATE_OLD, INVALIDATE_NEW, 'invalidation'),
         (RECORD_OLD, RECORD_NEW, 'snapshot record'), (COMPUTE_OLD, COMPUTE_NEW, 'compute dispatch'),
         (COLOR_OLD, COLOR_NEW, 'colour clear'), (TEXTURE_OLD, TEXTURE_NEW, 'texture clear'),
         (DEPTH_OLD, DEPTH_NEW, 'depth clear'))


def prepare(runtime: Path):
    ex = runtime/'nvn/vulkan/exec.c'
    text = ex.read_text(encoding='utf-8')
    if 'toolchain/snapshot_precise.py' in text:
        return
    for old, _, what in EDITS:
        if text.count(old) != 1:
            raise ValueError('snapshot precision boundary changed: ' + what)
    for old, new, _ in EDITS:
        text = text.replace(old, new, 1)
    ex.write_text(text, encoding='utf-8')

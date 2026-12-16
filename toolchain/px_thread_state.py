"""The translation state each parallel chunk needs for itself, and the shared state guarded (MK8_PX_RUN).

From the inventory (.ai/mk8-par-exec-statics.md):
  (c)1  the execution state carried from command to command: st, in_pass, ss (the command buffer's state shadow),
        pass_* / vp_*, g_pass_*, mk8_pass_*, g_pass_last_prog, g_mirror_w, the blur and reduce state
  (c)2  links between draws of a frame: draw_'s wide_frame, the feedback snapshots (snaps, snap_*, the feedback list),
        copy aliases, BC render shadows
are per thread (_Thread_local). A worker starts each phase from the main thread's values (mk8px_tls_capture on the
main thread before the phase, mk8px_tls_seed in each chunk's thread, the main thread's chunk too): the values carried
over frames (blur sequence, wide_frame, scales) are copied; snapshots start invalid (a worker's snapshot cache would
otherwise outlive invalidations made on other threads) and no alias exists (aliases are made only outside phases:
alias_make declines inside one, so the copy is made instead). st is the caller's (the pre-pass snapshot).

  (c)3  shared tables: gpu_read_mark sets its bits atomically; the vertex cache, the clear pipelines, the
        push-constant layout, the shader compile budget and the guest heap import are taken under one lock while a
        phase runs (mk8px_shared, recursive per thread); the heap import does not grow inside a phase (guest_direct
        copies instead, as for ranges above the import).
  g_fsr_*  (FSR / DLSS inputs, read by fsr.cpp/dlss.cpp): inside a phase, written under a lock by the chunk latest in
        list order (last writer of the list wins, not of the clock).

mk8px_tls_safe(): false when a frame can't run in parallel for this state: an alias exists, compute results are
pending (a draw that reads them would flush), or the heap import is due to grow.

One thread (no phase): the same code, with thread-local storage and one more branch at the guarded entry points.
"""

EARLY = r'''
// MK8 (toolchain/px_thread_state.py): which thread is translating a parallel chunk, and the shared-state lock
static _Thread_local bool mk8px_in_phase;  // (par_exec_run.py's flag; declared here for the code ahead of it)
static bool mk8px_phase_now(void) { return mk8px_in_phase || mk8oq_ctx; }
static pthread_mutex_t mk8px_shared_mutex = PTHREAD_MUTEX_INITIALIZER;
static _Thread_local int mk8px_shared_depth;
static int mk8px_shared_enter(void) {
    if (!mk8px_phase_now()) return 0;
    if (mk8px_shared_depth++ == 0) pthread_mutex_lock(&mk8px_shared_mutex);
    return 1;
}
static void mk8px_shared_leave(int *taken) { if (*taken && --mk8px_shared_depth == 0) pthread_mutex_unlock(&mk8px_shared_mutex); }
#define MK8PX_SHARED() __attribute__((cleanup(mk8px_shared_leave))) int mk8px_shared_ = mk8px_shared_enter()
static _Thread_local uint64_t mk8px_wide_frame = ~0ull;  // (draw_'s wide_frame)
'''
EARLY_ANCHOR = '#define MK8PX_OSEGS(o) ((o) >= mk8_oq && (o) < mk8_oq + SUBS ? &mk8px_oseg[(o) - mk8_oq] : NULL)\n'

LATE = r'''
// MK8 (toolchain/px_thread_state.py): FSR / DLSS inputs written inside a phase: the chunk latest in the list wins
static pthread_mutex_t mk8px_fsr_mutex = PTHREAD_MUTEX_INITIALIZER;
static int mk8px_fsr_writer = -1;  // (this phase's latest chunk that wrote them)
static int mk8px_chunk_index(void) { return mk8oq_ctx ? (int)(mk8oq_ctx - mk8px_ctx) : MK8PX_MAXCH; }
static bool mk8px_fsr_begin(void) {  // true: write (then mk8px_fsr_end)
    if (!mk8px_phase_now()) return true;
    pthread_mutex_lock(&mk8px_fsr_mutex);
    int c = mk8px_chunk_index();
    if (c < mk8px_fsr_writer) { pthread_mutex_unlock(&mk8px_fsr_mutex); return false; }
    mk8px_fsr_writer = c;
    return true;
}
static void mk8px_fsr_end(void) { if (mk8px_phase_now()) pthread_mutex_unlock(&mk8px_fsr_mutex); }
'''
LATE_ANCHOR = '#include "mk8_parallel_record.inc"  // MK8 (toolchain/parallel_record.py)\n'

API = r'''
// MK8 (toolchain/px_thread_state.py): the per-thread state at a phase's start
typedef struct {
    Mk8BlurSequence blur_sequence;
    unsigned blur_target;
    int blur_lod;
    bool reduce_linear;
    float mirror_w, pass_sx, pass_sy, vp_sx, vp_sy, vp_ox, vp_oy;
    uint64_t wide_frame;
} Mk8PxTls;
static Mk8PxTls mk8px_tls_start;
static uint64_t mk8px_tls_unsafe[3];
// Main thread, before the phase: false when this frame must run serially (see the module notes).
bool mk8px_tls_safe(void) {
    if (naliases) { mk8px_tls_unsafe[0]++; return false; }
    if (mk8_cw_any) { mk8px_tls_unsafe[1]++; return false; }
    if (kernel_heap_size() != gmem_tried && gmem_buf) { mk8px_tls_unsafe[2]++; return false; }
    return true;
}
// Main thread, before the phase: the values the chunks start from.
void mk8px_tls_capture(void) {
    mk8px_tls_start = (Mk8PxTls){mk8_blur_sequence, mk8_blur_target, mk8_blur_lod, mk8_reduce_linear, g_mirror_w,
                                 pass_sx, pass_sy, vp_sx, vp_sy, vp_ox, vp_oy, mk8px_wide_frame};
    mk8px_fsr_writer = -1;
}
// In each chunk's thread (the main thread's chunk too) before its first command; st is set by the caller.
void mk8px_tls_seed(void) {
    const Mk8PxTls *s = &mk8px_tls_start;
    mk8_blur_sequence = s->blur_sequence; mk8_blur_target = s->blur_target; mk8_blur_lod = s->blur_lod;
    mk8_reduce_linear = s->reduce_linear; g_mirror_w = s->mirror_w;
    pass_sx = s->pass_sx; pass_sy = s->pass_sy; vp_sx = s->vp_sx; vp_sy = s->vp_sy; vp_ox = s->vp_ox; vp_oy = s->vp_oy;
    mk8px_wide_frame = s->wide_frame;
    in_pass = false;
    ss_forget();                       // (a new command buffer segment: no state known)
    g_pass_last_prog = NULL;
    nfeedback = 0;
    mk8_bc_ncopies = 0;
    for (int i = 0; i < 8; i++) snap_ok[i] = false;  // (made again where needed: never stale across threads)
    naliases = 0;
}
'''
API_ANCHOR = 'static void exec_list(uint64_t handle, int depth) {\n'

TLS = [
    ('static bool in_pass;\n', 'static _Thread_local bool in_pass;  // MK8 (toolchain/px_thread_state.py)\n'),
    ('static ExecState st;\n', 'static _Thread_local ExecState st;  // MK8 (toolchain/px_thread_state.py)\n'),
    ('static float pass_sx = 1, pass_sy = 1;\n', 'static _Thread_local float pass_sx = 1, pass_sy = 1;\n'),
    ('static float vp_sx = 1, vp_sy = 1, vp_ox = 0, vp_oy = 0;\n', 'static _Thread_local float vp_sx = 1, vp_sy = 1, vp_ox = 0, vp_oy = 0;\n'),
    ('static VkFormat pass_color[8], pass_depth, pass_stencil;\n', 'static _Thread_local VkFormat pass_color[8], pass_depth, pass_stencil;\n'),
    ('static uint32_t pass_ncolor, pass_samples = 1, pass_w, pass_h;\n', 'static _Thread_local uint32_t pass_ncolor, pass_samples = 1, pass_w, pass_h;\n'),
    ('static int debug_pass_no;\n', 'static _Thread_local int debug_pass_no;\n'),
    ('static struct {\n    uint32_t known;  // SS_* bits', 'static _Thread_local struct {\n    uint32_t known;  // SS_* bits'),
    ('static uint32_t mk8_pass_mip[8];\n', 'static _Thread_local uint32_t mk8_pass_mip[8];\n'),
    ('static uint64_t mk8_pass_shader, mk8_pass_shader_hash;\n', 'static _Thread_local uint64_t mk8_pass_shader, mk8_pass_shader_hash;\n'),
    ('static NvnTexture *g_pass_color[8];', 'static _Thread_local NvnTexture *g_pass_color[8];'),
    ('static int g_pass_ncolor;\n', 'static _Thread_local int g_pass_ncolor;\n'),
    ('static NvnTexture *g_pass_depth;\n', 'static _Thread_local NvnTexture *g_pass_depth;\n'),
    ('static const void *g_pass_last_prog;', 'static _Thread_local const void *g_pass_last_prog;'),
    ('static Mk8BcShadow mk8_bc_shadows[32];\n', 'static _Thread_local Mk8BcShadow mk8_bc_shadows[32];\n'),
    ('static int mk8_bc_nshadows;\n', 'static _Thread_local int mk8_bc_nshadows;\n'),
    ('static struct { TexBackend *dst; VkImage src; uint32_t level, layer, w, h; } mk8_bc_copies[8];\n',
     'static _Thread_local struct { TexBackend *dst; VkImage src; uint32_t level, layer, w, h; } mk8_bc_copies[8];\n'),
    ('static int mk8_bc_ncopies;\n', 'static _Thread_local int mk8_bc_ncopies;\n'),
    ('static NvnTexture *feedback_tex[4];\n', 'static _Thread_local NvnTexture *feedback_tex[4];\n'),
    ('static TexBackend *feedback_copy[4];\n', 'static _Thread_local TexBackend *feedback_copy[4];\n'),
    ('static int nfeedback;\n', 'static _Thread_local int nfeedback;\n'),
    ('static Mk8BlurSequence mk8_blur_sequence;\n', 'static _Thread_local Mk8BlurSequence mk8_blur_sequence;\n'),
    ('static unsigned mk8_blur_target;\n', 'static _Thread_local unsigned mk8_blur_target;\n'),
    ('static int mk8_blur_lod;\n', 'static _Thread_local int mk8_blur_lod;\n'),
    ('static bool mk8_reduce_linear;\n', 'static _Thread_local bool mk8_reduce_linear;\n'),
    ('static NvnTexture *snap_tex[8];\n', 'static _Thread_local NvnTexture *snap_tex[8];\n'),
    ('static bool snap_ok[8];\n', 'static _Thread_local bool snap_ok[8];\n'),
    ('static VkImage mk8_snap_sources[8];\n', 'static _Thread_local VkImage mk8_snap_sources[8];\n'),
    ('static const char *snap_why[8];\n', 'static _Thread_local const char *snap_why[8];\n'),
    ('static const char *snap_reason = "?";\n', 'static _Thread_local const char *snap_reason = "?";\n'),
    ('static Snap snaps[64];', 'static _Thread_local Snap snaps[64];'),
    ('static int nsnaps;\n', 'static _Thread_local int nsnaps;\n'),
    ('static CopyAlias aliases[8];\n', 'static _Thread_local CopyAlias aliases[8];\n'),
    ('static int naliases;\n', 'static _Thread_local int naliases;\n'),
    ('static float g_mirror_w;', 'static _Thread_local float g_mirror_w;'),
    ('        if (nsnaps == 64) { static int rr; s = &snaps[rr++ & 63]; } else s = &snaps[nsnaps++];\n',
     '        if (nsnaps == 64) { static _Thread_local int rr; s = &snaps[rr++ & 63]; } else s = &snaps[nsnaps++];\n'),
    ('            if (si < 0) { static int rr; si = rr++ & 7; snap_tex[si] = t; }\n',
     '            if (si < 0) { static _Thread_local int rr; si = rr++ & 7; snap_tex[si] = t; }\n'),
]

SHARED = [
    # gpu_read_mark: bits from several threads
    ('        gpu_read_bits[pg >> 6] |= 1ull << (pg & 63);\n    gpu_read_any = true;\n',
     '        __atomic_fetch_or(&gpu_read_bits[pg >> 6], 1ull << (pg & 63), __ATOMIC_RELAXED);  // MK8 (toolchain/px_thread_state.py)\n'
     '    __atomic_store_n(&gpu_read_any, true, __ATOMIC_RELAXED);\n'),
    ('static bool vcache_lookup(uint64_t addr, uint64_t size, VkBuffer *buf, VkDeviceSize *off) {\n',
     'static bool vcache_lookup(uint64_t addr, uint64_t size, VkBuffer *buf, VkDeviceSize *off) {\n    MK8PX_SHARED();  // MK8 (toolchain/px_thread_state.py)\n'),
    ('static VkPipeline clear_pipeline(int index, int kind, uint32_t mask, bool depth, bool stencil) {\n',
     'static VkPipeline clear_pipeline(int index, int kind, uint32_t mask, bool depth, bool stencil) {\n    MK8PX_SHARED();  // MK8 (toolchain/px_thread_state.py)\n'),
    ('static VkPipelineLayout pc_layout(void) {  // push constants only (clears)\n',
     'static VkPipelineLayout pc_layout(void) {  // push constants only (clears)\n    MK8PX_SHARED();  // MK8 (toolchain/px_thread_state.py)\n'),
    ('static double mk8_shader_budget_ms(void) {\n', 'static double mk8_shader_budget_ms(void) {\n    MK8PX_SHARED();  // MK8 (toolchain/px_thread_state.py)\n'),
    ('static bool mk8_job_ready(JobQueue *q, BuildJob *j) {\n', 'static bool mk8_job_ready(JobQueue *q, BuildJob *j) {\n    MK8PX_SHARED();  // MK8 (toolchain/px_thread_state.py)\n'),
    ('static VkDescriptorBufferInfo gmem_info(void) {\n', 'static VkDescriptorBufferInfo gmem_info(void) {\n    MK8PX_SHARED();  // MK8 (toolchain/px_thread_state.py)\n'),
    ('    if (addr + size > HEAP_BASE + gmem_size && kernel_heap_size() != gmem_tried) { gmem_tried = kernel_heap_size(); gmem_info(); }\n',
     '    if (addr + size > HEAP_BASE + gmem_size && kernel_heap_size() != gmem_tried && !mk8px_phase_now()) { gmem_tried = kernel_heap_size(); gmem_info(); }  // MK8 (toolchain/px_thread_state.py): not inside a phase\n'),
    # aliases: made outside phases only
    ('    if (!copy_opt() || src == dst) return false;\n',
     '    if (!copy_opt() || src == dst) return false;\n    if (mk8px_phase_now()) return false;  // MK8 (toolchain/px_thread_state.py): a real copy inside a phase\n'),
    # FSR / DLSS inputs: the chunk latest in the list wins
    ('            g_fsr_captured = cap;\n', '            if (mk8px_fsr_begin()) { g_fsr_captured = cap; mk8px_fsr_end(); }  // MK8 (toolchain/px_thread_state.py)\n'),
    ('    if (st.rt.depth) g_fsr_depth = st.rt.depth;\n',
     '    if (st.rt.depth && mk8px_fsr_begin()) { g_fsr_depth = st.rt.depth; mk8px_fsr_end(); }  // MK8 (toolchain/px_thread_state.py)\n'),
    ('            memcpy(g_fsr_view, u, sizeof g_fsr_view);\n            memcpy(g_fsr_proj, u + 28, sizeof g_fsr_proj);\n            g_fsr_vp_valid = 1;\n',
     '            if (mk8px_fsr_begin()) {  // MK8 (toolchain/px_thread_state.py)\n'
     '                memcpy(g_fsr_view, u, sizeof g_fsr_view);\n                memcpy(g_fsr_proj, u + 28, sizeof g_fsr_proj);\n'
     '                g_fsr_vp_valid = 1;\n                mk8px_fsr_end();\n            }\n'),
]


# gpu_read_mark after pending_box.py (it runs first): its box bounds are marked from several threads too. A plain
# update could lose a wider bound to a narrower one from another thread, and a read the box no longer covered would
# be missed; they become atomic min/max, so the box keeps covering every set bit.
GPU_READ_BOX_OLD = ('        gpu_read_bits[pg >> 6] |= 1ull << (pg & 63);\n'
                    '    if (first < gpu_read_lo) gpu_read_lo = first;\n'
                    '    if (last > gpu_read_hi) gpu_read_hi = last;\n'
                    '    gpu_read_any = true;\n')
GPU_READ_BOX_NEW = ('        __atomic_fetch_or(&gpu_read_bits[pg >> 6], 1ull << (pg & 63), __ATOMIC_RELAXED);  // MK8 (toolchain/px_thread_state.py)\n'
                    '    for (uint64_t o = __atomic_load_n(&gpu_read_lo, __ATOMIC_RELAXED);\n'
                    '         first < o && !__atomic_compare_exchange_n(&gpu_read_lo, &o, first, true, __ATOMIC_RELAXED, __ATOMIC_RELAXED);)\n'
                    '        ;\n'
                    '    for (uint64_t o = __atomic_load_n(&gpu_read_hi, __ATOMIC_RELAXED);\n'
                    '         last > o && !__atomic_compare_exchange_n(&gpu_read_hi, &o, last, true, __ATOMIC_RELAXED, __ATOMIC_RELAXED);)\n'
                    '        ;\n'
                    '    __atomic_store_n(&gpu_read_any, true, __ATOMIC_RELAXED);\n')

# st is per thread, but vk_exec_init (the UI thread) and vk_exec_reset (the main thread, at a reboot) take its
# defaults on their own threads: the queue worker that executes the lists would start from a zeroed state (a 0x0
# viewport, channel mask 0: the track is not drawn). Those two bump a generation instead, and the thread that runs
# or scans a list takes the defaults itself when it sees a new one. After a reset its references were released with
# the pools and textures (backend_reset), so they are dropped, not released again.
ST_READY_ANCHOR = 'void vk_exec_init(void) {\n'
ST_READY = r"""
static unsigned mk8px_st_gen;  // MK8 (toolchain/px_thread_state.py): bumped where st's defaults are asked for
static void mk8px_st_ready(void) {
    static _Thread_local unsigned seen;
    unsigned gen = __atomic_load_n(&mk8px_st_gen, __ATOMIC_ACQUIRE);
    if (seen == gen) return;
    if (seen) { st.tpool = st.spool = NULL; memset(&st.rt, 0, sizeof st.rt); }  // (released by the reset)
    seen = gen;
    st_defaults();
}

"""
ST_GEN_BUMPS = [
    ('        if (vkCreateQueryPool(g_vk.dev, &qi, NULL, &prof_qp) != VK_SUCCESS) prof_qp = VK_NULL_HANDLE;\n    }\n    st_defaults();\n}\n',
     '        if (vkCreateQueryPool(g_vk.dev, &qi, NULL, &prof_qp) != VK_SUCCESS) prof_qp = VK_NULL_HANDLE;\n    }\n    st_defaults();\n'
     '    __atomic_fetch_add(&mk8px_st_gen, 1, __ATOMIC_RELEASE);  // (the executing thread takes them: mk8px_st_ready)\n}\n'),
    ('    vc_epoch++;\n    st_defaults();\n}\n',
     '    vc_epoch++;\n    st_defaults();\n'
     '    __atomic_fetch_add(&mk8px_st_gen, 1, __ATOMIC_RELEASE);  // (the executing thread takes them: mk8px_st_ready)\n}\n'),
    ('void backend_execute(uint64_t handle) {\n',
     'void backend_execute(uint64_t handle) {\n    mk8px_st_ready();  // MK8 (toolchain/px_thread_state.py)\n'),
]
ST_SHADOW = '    g_shadow = st;\n'  # (backend_prefetch and backend_prefetch_async: the scan starts from this thread's st)


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'Per-thread translation state boundary changed: {old[:90]!r} ({text.count(old)})')
    return text.replace(old, new)


def prepare(runtime):
    path = runtime/'nvn/vulkan/exec.c'
    text = path.read_text(encoding='utf-8')
    if '\nvoid mk8px_tls_seed(void) {' in text:  # (par_exec_run.py already calls it)
        return
    text = replace(text, EARLY_ANCHOR, EARLY_ANCHOR + EARLY)
    text = replace(text, LATE_ANCHOR, LATE.lstrip('\n') + LATE_ANCHOR)
    shared = list(SHARED)
    if 'toolchain/pending_box.py' in text:  # (the box form of gpu_read_mark)
        shared[0] = (GPU_READ_BOX_OLD, GPU_READ_BOX_NEW)
    for old, new in TLS + shared:
        text = replace(text, old, new)
    # draw_'s wide_frame: per thread at file scope (seeded at a phase's start)
    decl = '        static uint64_t wide_frame = ~0ull;\n'
    i = replace(text, decl, decl) and text.index(decl)
    end = text.index('if (!composite) wide_frame = ~0ull;', i) + len('if (!composite) wide_frame = ~0ull;')
    body = text[i + len(decl):end]
    if body.count('wide_frame') < 3:
        raise ValueError("Per-thread translation state boundary changed: draw_'s wide_frame")
    import re
    text = text[:i] + re.sub(r'\bwide_frame\b', 'mk8px_wide_frame', body) + text[end:]
    text = replace(text, API_ANCHOR, API.lstrip('\n') + API_ANCHOR)
    text = replace(text, ST_READY_ANCHOR, ST_READY.lstrip('\n') + ST_READY_ANCHOR)
    for old, new in ST_GEN_BUMPS:
        text = replace(text, old, new)
    if text.count(ST_SHADOW) != 2:
        raise ValueError(f'Per-thread translation state boundary changed: prefetch shadow ({text.count(ST_SHADOW)})')
    text = text.replace(ST_SHADOW, '    mk8px_st_ready();\n' + ST_SHADOW)
    path.write_text(text, encoding='utf-8')

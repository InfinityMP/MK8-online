"""Order hazards of parallel translation, counted per chunk (MK8_PX_HAZARDS=1 with MK8_PAR_EXEC=K; diagnostic only).

Parallel translation runs a frame's chunks (the pre-pass cuts of toolchain/par_exec_check.py: mk8px_cuts, chunk =
mk8px_next) at the same time. Some draw-path state links a draw to earlier ones of the same frame; where the earlier
one sits in another chunk, a parallel run could see it too late (or not yet). This counts, per frame, how often each
link occurs and how often it crosses a chunk boundary:
  - wide_frame: a scene-reading draw switches the composite on for later full-screen fills (set / used / used from an
    earlier chunk's set),
  - feedback snapshots (resolve_feedback): made / reused / reused from an earlier chunk; invalidations of a snapshot
    made in another chunk,
  - copy aliases: made / resolved (read, copied or renamed) / resolved in a later chunk than made,
  - render targets: drawn in more than one chunk (with the frame's first-write or fresh clear), textures becoming
    GPU-owned this frame and sampled in a later chunk, or sampled in an earlier chunk than the one that made them
    GPU-owned (a parallel run could upload guest memory over a target, or skip the upload),
  - vertex cache: inserts, evictions, first uses per submission (shared table: lock contention, not order),
  - BC render shadows: passes drawn through one.
MK8_TRACE_RT / MK8_TEX_STATS (mk8_rtt_*, mk8_ts_*) are traces that are off in play: not counted.
One [mk8:pxhazards] line every 300 frames. No behaviour change; MK8_PX_HAZARDS turns the pre-pass cuts on
(as MK8_PX_CHECK does).
"""

DECLS = '''// MK8 (toolchain/px_hazards.py): MK8_PX_HAZARDS=1
static int mk8hz_on = -1;
static void mk8hz_wide(bool set, bool used);
static void mk8hz_fb(int si, bool made);
static void mk8hz_snap_inval(int i);
static void mk8hz_alias(const NvnTexture *dst, int what);  // 0 made, 1 resolved
static void mk8hz_rt(NvnTexture *t);
static void mk8hz_clear(NvnTexture *t);
static void mk8hz_sample(NvnTexture *t);
static uint64_t mk8hz_vc[4], mk8hz_bc;  // vcache inserts, evictions, first uses; BC shadow passes
'''
DECLS_ANCHOR = 'static Mk8BcShadow mk8_bc_shadows[32];'

HOOKS = [
    ('        bool composite = reads_scene || fade_fill || (fullscreen_fill && wide_frame == renderer_present_count());\n',
     '        bool composite = reads_scene || fade_fill || (fullscreen_fill && wide_frame == renderer_present_count());\n'
     '        if (mk8hz_on > 0) mk8hz_wide(reads_scene, !reads_scene && !fade_fill && fullscreen_fill && wide_frame == renderer_present_count());  // MK8 (toolchain/px_hazards.py)\n'),
    ('                feedback_copy[nfeedback++] = &existing->copy;\n',
     '                feedback_copy[nfeedback++] = &existing->copy;\n                if (mk8hz_on > 0) mk8hz_fb(si, false);  // MK8 (toolchain/px_hazards.py)\n'),
    ('            snap_ok[si] = true;\n', '            snap_ok[si] = true;\n            if (mk8hz_on > 0) mk8hz_fb(si, true);  // MK8 (toolchain/px_hazards.py)\n'),
    ('            snap_ok[i] = false;\n', '            snap_ok[i] = false;\n            if (mk8hz_on > 0) mk8hz_snap_inval(i);  // MK8 (toolchain/px_hazards.py)\n'),
    ('    aliases[naliases++] = (CopyAlias){src, dst, s->image, d->image};\n',
     '    aliases[naliases++] = (CopyAlias){src, dst, s->image, d->image};\n    if (mk8hz_on > 0) mk8hz_alias(dst, 0);  // MK8 (toolchain/px_hazards.py)\n'),
    ('            if (alias_valid(&aliases[i])) return aliases[i].src;\n',
     '            if (alias_valid(&aliases[i])) { if (mk8hz_on > 0) mk8hz_alias(t, 1); return aliases[i].src; }  // MK8 (toolchain/px_hazards.py)\n'),
    ('static void alias_copy(CopyAlias *a, VkImageAspectFlags aspects, const char *why) {\n',
     'static void alias_copy(CopyAlias *a, VkImageAspectFlags aspects, const char *why) {\n    if (mk8hz_on > 0) mk8hz_alias(a->dst, 1);  // MK8 (toolchain/px_hazards.py)\n'),
    ('        stat_alias_renamed++;\n', '        stat_alias_renamed++;\n        if (mk8hz_on > 0) mk8hz_alias(a->dst, 1);  // MK8 (toolchain/px_hazards.py)\n'),
    ('        renderer_mark_gpu_owned(t);\n', '        if (mk8hz_on > 0) mk8hz_rt(t);  // MK8 (toolchain/px_hazards.py)\n        renderer_mark_gpu_owned(t);\n'),
    ('        if (renderer_texture_first_write(t) || fresh) {\n',
     '        bool mk8hz_first = renderer_texture_first_write(t);  // MK8 (toolchain/px_hazards.py)\n'
     '        if (mk8hz_on > 0 && (mk8hz_first || fresh)) mk8hz_clear(t);\n'
     '        if (mk8hz_first || fresh) {\n'),
    ('        renderer_mark_gpu_owned(st.rt.depth);\n',
     '        if (mk8hz_on > 0) mk8hz_rt(st.rt.depth);  // MK8 (toolchain/px_hazards.py)\n        renderer_mark_gpu_owned(st.rt.depth);\n'),
    ('        const NvnTexEntry *e = mk8_tex_entry(st.tpool, tic, st_->type);\n',
     '        const NvnTexEntry *e = mk8_tex_entry(st.tpool, tic, st_->type);\n        if (mk8hz_on > 0 && e->tex) mk8hz_sample(e->tex);  // MK8 (toolchain/px_hazards.py)\n'),
    ('        e->lo = lo; e->hi = hi;\n', '        e->lo = lo; e->hi = hi;\n        mk8hz_vc[0]++;  // MK8 (toolchain/px_hazards.py)\n'),
    ('            free_slot = old_slot;\n', '            free_slot = old_slot;\n            mk8hz_vc[1]++;  // MK8 (toolchain/px_hazards.py)\n'),
    ('            if (lru < 0 || !vc_drop(&vc_tab[lru])) return false;\n',
     '            if (lru < 0 || !vc_drop(&vc_tab[lru])) return false;\n            mk8hz_vc[1]++;  // MK8 (toolchain/px_hazards.py)\n'),
    ('        if (!(mk8_vc_item && e->gen && e->mk8_item == mk8_vc_item)) vc_pend[vc_npend++] = (uint32_t)(e - vc_tab);\n',
     '        if (!(mk8_vc_item && e->gen && e->mk8_item == mk8_vc_item)) vc_pend[vc_npend++] = (uint32_t)(e - vc_tab);\n'
     '        mk8hz_vc[2]++;  // MK8 (toolchain/px_hazards.py)\n'),
    ('    mk8_bc_copies[mk8_bc_ncopies++] =', '    mk8hz_bc++;  // MK8 (toolchain/px_hazards.py)\n    mk8_bc_copies[mk8_bc_ncopies++] ='),
    ('    if (mk8px_check < 0) { const char *e = getenv("MK8_PX_CHECK"); mk8px_check = e && atoi(e) != 0; }\n',
     '    if (mk8px_check < 0) { const char *e = getenv("MK8_PX_CHECK"); mk8px_check = e && atoi(e) != 0; }\n'
     '    if (mk8px_check < 0 || !mk8px_check) { const char *h = getenv("MK8_PX_HAZARDS"); if (h && atoi(h) != 0) mk8px_check = 1; }  // MK8 (toolchain/px_hazards.py)\n'),
]

FUNCS = r'''
// MK8 (toolchain/px_hazards.py): the counters. Chunk = mk8px_next (cuts passed so far this frame).
#define MK8HZ_TEX 8192
static struct { const NvnTexture *t; uint64_t frame; int8_t rt, owned, sampled, cleared; } mk8hz_tex[MK8HZ_TEX];
static struct { const NvnTexture *t; uint64_t frame; int8_t chunk; } mk8hz_al[256];
static int8_t mk8hz_snap_chunk[8];
static uint64_t mk8hz_snap_frame[8], mk8hz_frame, mk8hz_frames, mk8hz_wide_frame;
static int mk8hz_wide_chunk;
enum { HZ_WIDE_SET, HZ_WIDE_USE, HZ_WIDE_X, HZ_FB_NEW, HZ_FB_REUSE, HZ_FB_REUSE_X, HZ_SNAP_INVAL, HZ_SNAP_INVAL_X,
       HZ_AL_MADE, HZ_AL_RES, HZ_AL_RES_X, HZ_RT_MULTI, HZ_RT_MULTI_CLEAR, HZ_OWNED, HZ_OWNED_SAMPLED_LATER,
       HZ_SAMPLED_BEFORE_OWNED, HZ_N };
static uint64_t mk8hz_n[HZ_N], mk8hz_frames_with[HZ_N], mk8hz_this[HZ_N];
static int mk8hz_chunk(void) { return mk8px_next; }
static unsigned mk8hz_slot(const void *p, unsigned mask) { return (unsigned)(((uintptr_t)p >> 4) * 0x9E3779B1u) & mask; }
static typeof(mk8hz_tex[0]) *mk8hz_texent(const NvnTexture *t) {
    unsigned s = mk8hz_slot(t, MK8HZ_TEX - 1);
    for (int probe = 0; probe < 32; probe++, s = (s + 1) & (MK8HZ_TEX - 1)) {
        if (mk8hz_tex[s].frame != mk8hz_frame) {
            mk8hz_tex[s].t = t; mk8hz_tex[s].frame = mk8hz_frame;
            mk8hz_tex[s].rt = mk8hz_tex[s].owned = mk8hz_tex[s].sampled = mk8hz_tex[s].cleared = -1;
            return &mk8hz_tex[s];
        }
        if (mk8hz_tex[s].t == t) return &mk8hz_tex[s];
    }
    return NULL;
}
static void mk8hz_count(int k) { mk8hz_this[k]++; }
static void mk8hz_wide(bool set, bool used) {
    if (set) { mk8hz_count(HZ_WIDE_SET); mk8hz_wide_frame = mk8hz_frame; mk8hz_wide_chunk = mk8hz_chunk(); }
    if (used) { mk8hz_count(HZ_WIDE_USE); if (mk8hz_wide_frame == mk8hz_frame && mk8hz_wide_chunk != mk8hz_chunk()) mk8hz_count(HZ_WIDE_X); }
}
static void mk8hz_fb(int si, bool made) {
    if (si < 0 || si >= 8) return;
    if (made) { mk8hz_count(HZ_FB_NEW); mk8hz_snap_chunk[si] = (int8_t)mk8hz_chunk(); mk8hz_snap_frame[si] = mk8hz_frame; return; }
    mk8hz_count(HZ_FB_REUSE);
    // (made in an earlier frame: ordered by submission, not a chunk question)
    if (mk8hz_snap_frame[si] == mk8hz_frame && mk8hz_snap_chunk[si] != mk8hz_chunk()) mk8hz_count(HZ_FB_REUSE_X);
}
static void mk8hz_snap_inval(int i) {
    mk8hz_count(HZ_SNAP_INVAL);
    if (i >= 0 && i < 8 && mk8hz_snap_frame[i] == mk8hz_frame && mk8hz_snap_chunk[i] != mk8hz_chunk()) mk8hz_count(HZ_SNAP_INVAL_X);
}
static void mk8hz_alias(const NvnTexture *dst, int what) {
    unsigned s = mk8hz_slot(dst, 255);
    for (int probe = 0; probe < 16; probe++, s = (s + 1) & 255) {
        if (what == 0 && (mk8hz_al[s].frame != mk8hz_frame || mk8hz_al[s].t == dst)) {
            mk8hz_al[s].t = dst; mk8hz_al[s].frame = mk8hz_frame; mk8hz_al[s].chunk = (int8_t)mk8hz_chunk();
            mk8hz_count(HZ_AL_MADE);
            return;
        }
        if (what == 1 && mk8hz_al[s].t == dst) {
            mk8hz_count(HZ_AL_RES);
            // (made in an earlier frame counts as another chunk too: the alias lives across frames)
            if (mk8hz_al[s].frame != mk8hz_frame || mk8hz_al[s].chunk != mk8hz_chunk()) mk8hz_count(HZ_AL_RES_X);
            return;
        }
    }
    if (what == 1) { mk8hz_count(HZ_AL_RES); mk8hz_count(HZ_AL_RES_X); }
}
static void mk8hz_rt(NvnTexture *t) {
    if (!t) return;
    typeof(mk8hz_tex[0]) *e = mk8hz_texent(t);
    if (!e) return;
    int c = mk8hz_chunk();
    if (e->rt < 0) e->rt = (int8_t)c;
    else if (e->rt != c && e->rt != 127) { mk8hz_count(HZ_RT_MULTI); if (e->cleared >= 0) mk8hz_count(HZ_RT_MULTI_CLEAR); e->rt = 127; }
    const TexBackend *b = t->backend;
    if (!b || !b->gpu_owned) {
        mk8hz_count(HZ_OWNED);
        if (e->owned < 0) e->owned = (int8_t)c;
        if (e->sampled >= 0 && e->sampled != c) mk8hz_count(HZ_SAMPLED_BEFORE_OWNED);
    }
}
static void mk8hz_clear(NvnTexture *t) {
    typeof(mk8hz_tex[0]) *e = mk8hz_texent(t);
    if (e && e->cleared < 0) e->cleared = (int8_t)mk8hz_chunk();
}
static void mk8hz_sample(NvnTexture *t) {
    typeof(mk8hz_tex[0]) *e = mk8hz_texent(t);
    if (!e) return;
    int c = mk8hz_chunk();
    if (e->sampled < 0) e->sampled = (int8_t)c;
    if (e->owned >= 0 && e->owned != c) { mk8hz_count(HZ_OWNED_SAMPLED_LATER); e->owned = (int8_t)c; }  // (once per chunk)
}
static void mk8hz_frame_begin(void) {
    if (mk8hz_on < 0) {
        const char *e = getenv("MK8_PX_HAZARDS");
        mk8hz_on = e && atoi(e) != 0;
        if (mk8hz_on) LOG("[mk8:pxhazards] order hazards per chunk: on (cuts need MK8_PAR_EXEC >= 2)\n");
    }
    if (mk8hz_on <= 0) return;
    if (mk8hz_frame) {
        for (int k = 0; k < HZ_N; k++) { mk8hz_n[k] += mk8hz_this[k]; mk8hz_frames_with[k] += mk8hz_this[k] != 0; }
        mk8hz_frames++;
    }
    memset(mk8hz_this, 0, sizeof mk8hz_this);
    mk8hz_frame++;
    if (mk8hz_frames < 300) return;
    double f = (double)mk8hz_frames;
#define HZ(k) mk8hz_n[k] / f
#define HZF(k) (unsigned long long)mk8hz_frames_with[k]
    LOG("[mk8:pxhazards] K=%d, per frame over %llu frames (frames with any): wide_frame set %.2f, used %.2f, from an earlier chunk %.2f (%llu); "
        "feedback snapshots made %.2f, reused %.2f, reused from another chunk %.2f (%llu), invalidated %.2f, of another chunk %.2f (%llu); "
        "copy aliases made %.2f, resolved %.2f, in another chunk or frame %.2f (%llu); targets drawn in several chunks %.2f (%llu), "
        "of them cleared %.2f (%llu); became GPU-owned %.2f, sampled in a later chunk %.2f (%llu), sampled in an earlier chunk %.2f (%llu); "
        "vcache inserts %.2f, evictions %.2f, first uses %.1f; BC shadow passes %.2f\n",
        mk8px_k, (unsigned long long)mk8hz_frames, HZ(HZ_WIDE_SET), HZ(HZ_WIDE_USE), HZ(HZ_WIDE_X), HZF(HZ_WIDE_X),
        HZ(HZ_FB_NEW), HZ(HZ_FB_REUSE), HZ(HZ_FB_REUSE_X), HZF(HZ_FB_REUSE_X), HZ(HZ_SNAP_INVAL), HZ(HZ_SNAP_INVAL_X), HZF(HZ_SNAP_INVAL_X),
        HZ(HZ_AL_MADE), HZ(HZ_AL_RES), HZ(HZ_AL_RES_X), HZF(HZ_AL_RES_X), HZ(HZ_RT_MULTI), HZF(HZ_RT_MULTI),
        HZ(HZ_RT_MULTI_CLEAR), HZF(HZ_RT_MULTI_CLEAR), HZ(HZ_OWNED), HZ(HZ_OWNED_SAMPLED_LATER), HZF(HZ_OWNED_SAMPLED_LATER),
        HZ(HZ_SAMPLED_BEFORE_OWNED), HZF(HZ_SAMPLED_BEFORE_OWNED), mk8hz_vc[0] / f, mk8hz_vc[1] / f, mk8hz_vc[2] / f, mk8hz_bc / f);
#undef HZ
#undef HZF
    memset(mk8hz_n, 0, sizeof mk8hz_n); memset(mk8hz_frames_with, 0, sizeof mk8hz_frames_with);
    memset(mk8hz_vc, 0, sizeof mk8hz_vc);
    mk8hz_bc = 0; mk8hz_frames = 0;
}
'''
FUNCS_ANCHOR = 'static void mk8px_report(void) {'
FRAME = '    mk8px_prepare(handle);  // MK8 (toolchain/par_exec_check.py)\n'
FRAME_NEW = FRAME + '    mk8hz_frame_begin();  // MK8 (toolchain/px_hazards.py)\n'


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'Parallel translation hazard boundary changed: {old[:90]!r} ({text.count(old)})')
    return text.replace(old, new)


def prepare(runtime):
    path = runtime/'nvn/vulkan/exec.c'
    text = path.read_text(encoding='utf-8')
    if 'mk8hz_frame_begin' in text:
        return
    text = replace(text, DECLS_ANCHOR, DECLS + DECLS_ANCHOR)
    for old, new in HOOKS:
        text = replace(text, old, new)
    text = replace(text, FUNCS_ANCHOR, FUNCS.lstrip('\n') + FUNCS_ANCHOR)
    text = replace(text, FRAME, FRAME_NEW)
    path.write_text(text, encoding='utf-8')

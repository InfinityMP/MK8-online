"""Mark a frame's render targets GPU-owned in the pre-pass (MK8_PX_PREMARK=1, for parallel translation).

A texture first drawn to (begin_pass), cleared alone (CMD_CLEAR_TEXTURE) or copied into (copy_texture) becomes
GPU-owned: renderer_mark_gpu_owned runs first_render_use (its guest memory uploaded, or the image zeroed, into the
submission's upload commands) and from then on the texture is never uploaded from guest memory again. In an
eight-player race ~75 textures a frame turn GPU-owned and ~24 of them are sampled in a later chunk (MK8_PX_HAZARDS,
Berlin); none is sampled in an earlier chunk. Run in parallel, a later chunk could sample such a texture before the
earlier chunk has marked it, and upload guest memory over what the GPU draws.

The pre-pass (mk8px_prepare's walk) now notes every texture the frame will draw to, clear or copy into, with the same
conditions the executor applies (a draw with rendering on, a colour clear of a bound target, a depth clear with a
depth target, a texture clear, a texture copy or downsample), and marks those not yet GPU-owned before the first chunk
runs: the same renderer_mark_gpu_owned, so the same upload or zeroing lands in the same upload commands, only earlier.
first_write / fresh (the clears at a pass's start) stay where they are: begin_pass still decides them.
Buffer -> texture copies are left to the executor: they upload the guest contents first (vk_tex(t, false)).

Statistics ([mk8:pxpremark], every 300 frames): textures marked ahead, textures still turning GPU-owned while the
list runs (by pass / texture copy / buffer copy: missed by the pre-pass), and premarked textures sampled before their
first draw this frame (where the order differs from a serial run: those would have been uploaded from guest memory).
MK8_PX_PREMARK turns the pre-pass on (as MK8_PX_CHECK does).
"""

DECLS = '''// MK8 (toolchain/px_premark.py): MK8_PX_PREMARK=1
static int mk8pm_on = -1;
static void mk8pm_render(NvnTexture *t, int kind);  // 0 pass, 1 texture copy, 2 buffer copy
static void mk8pm_sample(NvnTexture *t);
'''
DECLS_ANCHOR = 'static Mk8BcShadow mk8_bc_shadows[32];'

HOOKS = [
    ('        renderer_mark_gpu_owned(t);\n',
     '        if (mk8pm_on > 0) mk8pm_render(t, 0);  // MK8 (toolchain/px_premark.py)\n        renderer_mark_gpu_owned(t);\n'),
    ('        renderer_mark_gpu_owned(st.rt.depth);\n',
     '        if (mk8pm_on > 0) mk8pm_render(st.rt.depth, 0);  // MK8 (toolchain/px_premark.py)\n        renderer_mark_gpu_owned(st.rt.depth);\n'),
    ('    TexBackend *s = vk_tex(st_, false), *d = vk_tex(dt, true);\n',
     '    if (mk8pm_on > 0) mk8pm_render(dt, 1);  // MK8 (toolchain/px_premark.py)\n    TexBackend *s = vk_tex(st_, false), *d = vk_tex(dt, true);\n'),
    ('    TexBackend *b = vk_tex(t, false);  // prior CPU contents uploaded first\n',
     '    if (mk8pm_on > 0) mk8pm_render(t, 2);  // MK8 (toolchain/px_premark.py)\n    TexBackend *b = vk_tex(t, false);  // prior CPU contents uploaded first\n'),
    ('        const NvnTexEntry *e = mk8_tex_entry(st.tpool, tic, st_->type);\n',
     '        const NvnTexEntry *e = mk8_tex_entry(st.tpool, tic, st_->type);\n        if (mk8pm_on > 0 && e->tex) mk8pm_sample(e->tex);  // MK8 (toolchain/px_premark.py)\n'),
    ('static void mk8px_shadow_rec(ExecState *s, const CmdRec *r) {\n',
     'static void mk8px_shadow_rec(ExecState *s, const CmdRec *r) {\n    if (mk8pm_on > 0) mk8pm_collect(s, r);  // MK8 (toolchain/px_premark.py)\n'),
    ('    mk8px_ncut = c;\n', '    mk8px_ncut = c;\n    if (mk8pm_on > 0) mk8pm_apply();  // MK8 (toolchain/px_premark.py)\n'),
    ('    if (mk8px_check < 0 || !mk8px_check) { const char *h = getenv("MK8_PX_HAZARDS"); if (h && atoi(h) != 0) mk8px_check = 1; }  // MK8 (toolchain/px_hazards.py)\n',
     '    if (mk8px_check < 0 || !mk8px_check) { const char *h = getenv("MK8_PX_HAZARDS"); if (h && atoi(h) != 0) mk8px_check = 1; }  // MK8 (toolchain/px_hazards.py)\n'
     '    if (mk8pm_on < 0) { const char *e = getenv("MK8_PX_PREMARK"); mk8pm_on = e && atoi(e) != 0;  // MK8 (toolchain/px_premark.py)\n'
     '        if (mk8pm_on) LOG("[mk8:pxpremark] render targets marked GPU-owned in the pre-pass: on\\n"); }\n'
     '    if (mk8pm_on > 0) { mk8px_check = 1; mk8pm_frame_begin(); }\n'),
]

FUNCS = r'''
// MK8 (toolchain/px_premark.py): the frame's render targets, noted by the pre-pass walk
#define MK8PM_TAB 4096
static struct { const NvnTexture *t; uint64_t frame; bool premarked, rendered; } mk8pm_tab[MK8PM_TAB];
static NvnTexture *mk8pm_list[MK8PM_TAB];
static int mk8pm_n;
static uint64_t mk8pm_frame, mk8pm_frames, mk8pm_marked, mk8pm_late[3], mk8pm_early, mk8pm_early_frames, mk8pm_early_now, mk8pm_full;
static typeof(mk8pm_tab[0]) *mk8pm_ent(const NvnTexture *t, bool add) {
    unsigned s = (unsigned)(((uintptr_t)t >> 4) * 0x9E3779B1u) & (MK8PM_TAB - 1);
    for (int probe = 0; probe < 64; probe++, s = (s + 1) & (MK8PM_TAB - 1)) {
        if (mk8pm_tab[s].frame != mk8pm_frame) {
            if (!add) return NULL;
            mk8pm_tab[s] = (typeof(mk8pm_tab[0])){t, mk8pm_frame, false, false};
            return &mk8pm_tab[s];
        }
        if (mk8pm_tab[s].t == t) return &mk8pm_tab[s];
    }
    return NULL;
}
static void mk8pm_note(NvnTexture *t) {
    if (!t) return;
    typeof(mk8pm_tab[0]) *e = mk8pm_ent(t, true);
    if (!e) { mk8pm_full++; return; }
    if (e->premarked) return;
    e->premarked = true;  // (noted: marked in mk8pm_apply when not GPU-owned yet)
    if (mk8pm_n < MK8PM_TAB) mk8pm_list[mk8pm_n++] = t;
}
static void mk8pm_targets(const ExecState *s) {
    for (int i = 0; i < s->rt.ncolor && i < 8; i++) mk8pm_note(s->rt.color[i]);
    mk8pm_note(s->rt.depth);
}
// (the executor's conditions: exec_list's CMD_* cases, clear(), begin_pass, copy_texture)
static void mk8pm_collect(const ExecState *s, const CmdRec *r) {
    switch (r->op) {
    case CMD_DRAW_ARRAYS: case CMD_DRAW_ELEMENTS:
        if (!s->render_off) mk8pm_targets(s);
        break;
    case CMD_CLEAR_COLOR: {
        int index = (int)r->x[0];
        if (!s->render_off && index < s->rt.ncolor && s->rt.color[index]) mk8pm_targets(s);
        break;
    }
    case CMD_CLEAR_DEPTH_STENCIL:
        if (!s->render_off && s->rt.depth) mk8pm_targets(s);
        break;
    case CMD_CLEAR_TEXTURE:
        mk8pm_note((NvnTexture *)(uintptr_t)*(const uint64_t *)r->extra);
        break;
    case CMD_COPY_TEXTURE_TO_TEXTURE: case CMD_DOWNSAMPLE: {
        const TexRefRec *t = (const void *)r->extra;
        if (t[0].tex) mk8pm_note((NvnTexture *)(uintptr_t)t[1].tex);
        break;
    }
    default: break;
    }
}
static void mk8pm_frame_begin(void) {
    if (mk8pm_frame) {
        mk8pm_frames++;
        mk8pm_early_frames += mk8pm_early_now != 0;
    }
    mk8pm_early_now = 0;
    mk8pm_frame++;
    mk8pm_n = 0;
    if (mk8pm_frames < 300) return;
    double f = (double)mk8pm_frames;
    LOG("[mk8:pxpremark] per frame over %llu frames: %.2f textures marked GPU-owned ahead; still turning GPU-owned while the "
        "list runs: %.2f in passes, %.2f by texture copies, %.2f by buffer copies; premarked textures sampled before their "
        "first draw %.2f (in %llu frames); table full %llu\n", (unsigned long long)mk8pm_frames, mk8pm_marked / f,
        mk8pm_late[0] / f, mk8pm_late[1] / f, mk8pm_late[2] / f, mk8pm_early / f, (unsigned long long)mk8pm_early_frames,
        (unsigned long long)mk8pm_full);
    mk8pm_frames = mk8pm_marked = mk8pm_early = mk8pm_early_frames = mk8pm_full = 0;
    memset(mk8pm_late, 0, sizeof mk8pm_late);
}
// After the walk, before the first chunk: the same marking begin_pass / copy_texture would do at the first draw.
static void mk8pm_apply(void) {
    for (int i = 0; i < mk8pm_n; i++) {
        NvnTexture *t = mk8pm_list[i];
        const TexBackend *b = t->backend;
        typeof(mk8pm_tab[0]) *e = mk8pm_ent(t, false);
        if (b && b->gpu_owned) { if (e) e->premarked = false; continue; }  // (already: nothing changes)
        renderer_mark_gpu_owned(t);
        mk8pm_marked++;
    }
}
static void mk8pm_render(NvnTexture *t, int kind) {
    if (!t) return;
    const TexBackend *b = t->backend;
    if (!b || !b->gpu_owned) mk8pm_late[kind]++;
    typeof(mk8pm_tab[0]) *e = mk8pm_ent(t, false);
    if (e) e->rendered = true;
}
static void mk8pm_sample(NvnTexture *t) {
    typeof(mk8pm_tab[0]) *e = mk8pm_ent(t, false);
    if (e && e->premarked && !e->rendered) { mk8pm_early++; mk8pm_early_now++; e->rendered = true; }  // (once per texture)
}
'''
FUNCS_ANCHOR = 'static void mk8px_shadow_rec(ExecState *s, const CmdRec *r) {\n'


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'Pre-pass marking boundary changed: {old[:90]!r} ({text.count(old)})')
    return text.replace(old, new)


def prepare(runtime):
    path = runtime/'nvn/vulkan/exec.c'
    text = path.read_text(encoding='utf-8')
    if 'mk8pm_apply' in text:
        return
    text = replace(text, DECLS_ANCHOR, DECLS + DECLS_ANCHOR)
    for old, new in HOOKS:
        # (begin_pass: in front of px_hazards' line for the same target, which stays next to the marking it watches)
        hz = {'        renderer_mark_gpu_owned(t);\n': '        if (mk8hz_on > 0) mk8hz_rt(t);  // MK8 (toolchain/px_hazards.py)\n',
              '        renderer_mark_gpu_owned(st.rt.depth);\n':
              '        if (mk8hz_on > 0) mk8hz_rt(st.rt.depth);  // MK8 (toolchain/px_hazards.py)\n'}.get(old)
        if hz and text.count(hz + old) == 1:
            old, new = hz + old, new.replace(old, hz + old)
        # (texture lookup: after px_hazards' line that follows it)
        hz_after = '        if (mk8hz_on > 0 && e->tex) mk8hz_sample(e->tex);  // MK8 (toolchain/px_hazards.py)\n'
        if old.startswith('        const NvnTexEntry *e = mk8_tex_entry(') and text.count(old + hz_after) == 1:
            old, new = old + hz_after, new.replace(old, old + hz_after, 1)
        text = replace(text, old, new)
    # (the functions go ahead of the pre-pass walk that calls them; the walk's anchor now carries the collect hook)
    text = replace(text, FUNCS_ANCHOR + '    if (mk8pm_on > 0) mk8pm_collect(s, r);',
                   FUNCS.lstrip('\n') + FUNCS_ANCHOR + '    if (mk8pm_on > 0) mk8pm_collect(s, r);')
    path.write_text(text, encoding='utf-8')

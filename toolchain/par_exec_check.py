"""Parallel translation step 1a (MK8_PX_CHECK=1 with MK8_PAR_EXEC=K): does the pre-pass predict each chunk's start state?

Every frame the plan cuts the top-level list into K chunks (at elements of top-level CALLs, nearest to equal draw
shares) and runs a state-only walk (apply_state, plain/conditional render enables) to a snapshot at each cut. While the
list executes, the real state at each cut is compared with the snapshot; mismatching fields are counted and logged.
Runs after oq_chunk_stats/flush_causes (hooks their CALL loop).
"""

CODE = r'''
// MK8 (toolchain/par_exec_check.py): the pre-pass's chunk start states against the real ones
typedef struct { const CmdRec *rec; uint32_t call; uint32_t upd; ExecState s; } Mk8pxCut;  // (upd: inline uniform updates before it)
static int mk8px_cut_unit[MK8PX_MAXK], mk8px_nunits;
static void mk8px_collect(const CmdRec *r);  // (par_exec_run.py)
static void mk8px_collect_reset(void);
static uint32_t mk8px_collected(void);
static bool mk8px_run_wanted(void);
static Mk8pxCut mk8px_cuts[MK8PX_MAXK];
static int mk8px_ncut, mk8px_next, mk8px_check = -1;
static uint64_t mk8px_t_start, mk8px_t_last, mk8px_chunk_ns, mk8px_max_ns, mk8px_list_ns;
static uint64_t mk8px_split, mk8px_frames, mk8px_checked, mk8px_bad, mk8px_field_bad[24], mk8px_plan_ns;
static void mk8px_shadow_rec(ExecState *s, const CmdRec *r) {
    mk8px_collect(r);  // (par_exec_run.py: updates, serial-only commands)
    switch (r->op) {
    case CMD_SET_RENDER_ENABLE: s->render_off = r->x[2] ? false : !r->x[0]; break;  // (conditional: all "visible" in practice)
    case CMD_CLEAR_TEXTURE: break;  // (puts the targets back)
    default: apply_state(s, r); break;
    }
}
static uint32_t mk8px_draws;
static int mk8px_walk_unit;  // (the unit the pre-pass walks now)
static void mk8px_shadow(uint64_t handle, int depth, ExecState *s) {
    uint64_t p = handle;
    for (int guard = 0; guard < 10000000; guard++) {
        const CmdRec *r = (const CmdRec *)(uintptr_t)p;
        if (r->op == CMD_END) return;
        if (r->op == CMD_JUMP) { p = r->x[0]; continue; }
        if (r->op == CMD_CALL) {
            const uint64_t *h = (const uint64_t *)r->extra;
            for (uint64_t i = 0; i < r->x[0] && depth < 8; i++) if (h[i]) mk8px_shadow(h[i], depth + 1, s);
        } else {
            if (r->op == CMD_DRAW_ARRAYS || r->op == CMD_DRAW_ELEMENTS || r->op == CMD_DRAW_ARRAYS_INDIRECT ||
                r->op == CMD_DRAW_ELEMENTS_INDIRECT) mk8px_draws++;
            mk8px_shadow_rec(s, r);
        }
        p += r->size;
    }
}
static void mk8px_prepare(uint64_t handle) {
    mk8px_ncut = mk8px_next = 0;
    if (mk8px_check < 0) { const char *e = getenv("MK8_PX_CHECK"); mk8px_check = e && atoi(e) != 0; }
    if (!(mk8px_check || mk8px_run_wanted()) || mk8px_k < 2) return;
    mk8px_collect_reset();
    uint64_t t0 = SDL_GetTicksNS();
    // one walk: units, the shadow state, draw counts; cuts placed from the previous frame's draw counts per unit
    // (the list's structure repeats from frame to frame: same units in the same order)
    static uint32_t prev_draws[MK8PX_MAXU], prev_total;
    static int prev_nu;
    ExecState s = st;
    int nu = 0, c = 0, k = 1, kc = mk8px_kc();
    uint32_t acc = 0;
    uint64_t p = handle;
    for (int guard = 0; guard < 10000000 && nu < MK8PX_MAXU; guard++) {
        const CmdRec *r = (const CmdRec *)(uintptr_t)p;
        if (r->op == CMD_END) break;
        if (r->op == CMD_JUMP) { p = r->x[0]; continue; }
        if (r->op == CMD_CALL) {
            const uint64_t *h = (const uint64_t *)r->extra;
            for (uint64_t i = 0; i < r->x[0] && nu < MK8PX_MAXU; i++) {
                uint32_t guess = nu < prev_nu ? prev_draws[nu] : 0;
                if (k < kc && prev_total && acc > 0 && acc + guess / 2 >= (uint64_t)prev_total * k / kc) {
                    mk8px_cuts[c] = (Mk8pxCut){r, (uint32_t)i, mk8px_collected(), s};
                    mk8px_cut_unit[c] = nu;
                    c++;
                    while (k < kc && acc + guess / 2 >= (uint64_t)prev_total * k / kc) k++;
                }
                mk8px_draws = 0;
                mk8px_walk_unit = nu;
                if (h[i]) mk8px_shadow(h[i], 1, &s);
                mk8px_units[nu++] = (Mk8pxUnit){r, (uint32_t)i, mk8px_draws};
                acc += mk8px_draws;
            }
        } else {
            mk8px_walk_unit = nu;
            mk8px_shadow_rec(&s, r);
            mk8px_units[nu++] = (Mk8pxUnit){r, ~0u, 0};
        }
        p += r->size;
    }
    for (int i = 0; i < nu; i++) prev_draws[i] = mk8px_units[i].draws;
    prev_nu = nu;
    prev_total = acc;
    mk8px_ncut = c;
    mk8px_nunits = nu;
    mk8px_t_start = mk8px_t_last = SDL_GetTicksNS();
    mk8px_chunk_ns = 0;
    mk8px_plan_ns += SDL_GetTicksNS() - t0;
    mk8px_frames++;
}
#define MK8PX_FIELD(i, f) if (memcmp(&a->f, &b->f, sizeof a->f)) { bad |= 1u << i; mk8px_field_bad[i]++; }
static void mk8px_at(const CmdRec *r, uint32_t call) {
    if (mk8px_next >= mk8px_ncut) return;
    const Mk8pxCut *c = &mk8px_cuts[mk8px_next];
    if (c->rec != r || c->call != call) return;
    mk8px_next++;
    { uint64_t now = SDL_GetTicksNS(), d = now - mk8px_t_last; mk8px_t_last = now; if (d > mk8px_chunk_ns) mk8px_chunk_ns = d; }
    const ExecState *a = &st, *b = &c->s;
    uint32_t bad = 0;
    MK8PX_FIELD(0, rt) MK8PX_FIELD(1, program) MK8PX_FIELD(2, blend) MK8PX_FIELD(3, channel_mask) MK8PX_FIELD(4, color_state)
    MK8PX_FIELD(5, ds) MK8PX_FIELD(6, ms) MK8PX_FIELD(7, poly) MK8PX_FIELD(8, attrib) MK8PX_FIELD(9, stream)
    MK8PX_FIELD(10, vbuf) MK8PX_FIELD(11, ubuf) MK8PX_FIELD(12, sbuf) MK8PX_FIELD(13, tex) MK8PX_FIELD(14, img)
    MK8PX_FIELD(15, tpool) MK8PX_FIELD(16, spool) MK8PX_FIELD(17, viewport) MK8PX_FIELD(18, scissor)
    MK8PX_FIELD(19, depth_range) MK8PX_FIELD(20, render_off) MK8PX_FIELD(21, stencil_ref)
    MK8PX_FIELD(22, copy_row_stride) MK8PX_FIELD(23, nstream)
    mk8px_checked++;
    if (bad) mk8px_bad++;
    // step 1b (MK8_PX_SPLIT=1): start the chunk as a parallel one would: its own segment, no pass, the planned state
    static int split = -1;
    if (split < 0) { const char *e = getenv("MK8_PX_SPLIT"); split = e && atoi(e) != 0; }
    if (split && !bad) {
        vk_end_pass();
        if (mk8r_state > 0 && mk8r_cur && !mk8r_cur->direct) mk8r_cut(false);
        st.rt_dirty = true;
        st.pipe_revision++;
        mk8px_split++;
    }
    if (bad && mk8px_bad <= 5) LOG("[mk8:pxcheck] cut %d: state differs, fields %#x\n", mk8px_next - 1, bad);
}
static void mk8px_report(void) {
    { uint64_t now = SDL_GetTicksNS(), d = now - mk8px_t_last; if (d > mk8px_chunk_ns) mk8px_chunk_ns = d;
      mk8px_max_ns += mk8px_chunk_ns; mk8px_list_ns += now - mk8px_t_start; }
    if (!mk8px_check || mk8px_frames == 0 || mk8px_frames % 300) return;
    static const char *names[24] = {"rt", "program", "blend", "channel_mask", "color_state", "ds", "ms", "poly", "attrib",
        "stream", "vbuf", "ubuf", "sbuf", "tex", "img", "tpool", "spool", "viewport", "scissor", "depth_range",
        "render_off", "stencil_ref", "copy_stride", "nstream"};
    char line[1024]; size_t n = 0;
    for (int i = 0; i < 24; i++)
        if (mk8px_field_bad[i]) n += (size_t)snprintf(line + n, sizeof line - n, " %s %llu", names[i], (unsigned long long)mk8px_field_bad[i]);
    LOG("[mk8:pxcheck] %llu frames: %llu cuts checked, %llu differ (%s ), %llu split; plan %.2f ms/frame; list %.2f ms/frame, largest chunk %.2f ms\n", (unsigned long long)mk8px_frames,
        (unsigned long long)mk8px_checked, (unsigned long long)mk8px_bad, n ? line : " none", (unsigned long long)mk8px_split, mk8px_plan_ns / 1e6 / mk8px_frames,
        mk8px_list_ns / 1e6 / mk8px_frames, mk8px_max_ns / 1e6 / mk8px_frames);
}

'''

DECL = 'static int mk8px_ncut;\nstatic void mk8px_at(const CmdRec *r, uint32_t call);\n'
EXEC_LIST = 'static void exec_list(uint64_t handle, int depth) {\n'
CALL = '                if (mk8oq_on > 0 && depth == 0) mk8oq_at(r, (uint32_t)i);  // MK8 (toolchain/oq_chunk_stats.py)\n'
CALL_NEW = '                if (depth == 0 && mk8px_ncut) mk8px_at(r, (uint32_t)i);  // MK8 (toolchain/par_exec_check.py)\n' + CALL
BACKEND = 'void backend_execute(uint64_t handle) {\n'
BACKEND_NEW = BACKEND + '    mk8px_prepare(handle);  // MK8 (toolchain/par_exec_check.py)\n'
AFTER = '    PROF_ADD(prof_exec);\n'
AFTER_NEW = AFTER + '    if (mk8px_ncut) mk8px_report();\n'


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError('par_exec_check boundary changed: ' + old.strip()[:60])
    return text.replace(old, new)


def prepare(runtime):
    path = runtime/'nvn/vulkan/exec.c'
    text = path.read_text(encoding='utf-8')
    text = replace(text, EXEC_LIST, DECL + EXEC_LIST)
    text = replace(text, CALL, CALL_NEW)
    text = replace(text, BACKEND, CODE.lstrip('\n') + BACKEND_NEW)
    text = replace(text, AFTER, AFTER_NEW)
    path.write_text(text, encoding='utf-8')

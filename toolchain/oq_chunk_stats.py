"""Occlusion work per parallel-translation chunk (MK8_OQ_CHUNK_STATS=1, diagnostic only; no behaviour change).

Parallel translation (toolchain/par_exec.py) cuts each frame's top-level list into K chunks of about equal draw
counts at top-level units (each element of a top-level CALL, or a top-level record). Occlusion is the part that
assumes one in-order executor: a conditional render reads the reports recorded before it, a GPU predicate reaches
until the next render enable, and a wait can submit the current submission. This counts, with the planner's own cuts
(K from MK8_PAR_EXEC, 4 when that is unset or below 2):
  - SAMPLES_PASSED reports per frame and per chunk,
  - conditional render enables by how they were decided (known, GPU predicate, visible, waited on a pending report,
    final values without a wait), and by where their reports come from: the same chunk, an earlier chunk of this
    frame, or an older frame,
  - GPU predicates still live when a chunk ends (they would reach into the next chunk),
  - submissions made inside the frame's chunks (a flush or chunk submit changes the submission slot mid-list).
One line every 300 frames: [mk8:oqchunks].
"""

DECLS = '''// MK8 (toolchain/oq_chunk_stats.py): MK8_OQ_CHUNK_STATS=1
static int mk8oq_on = -1;
static void mk8oq_at(const CmdRec *r, uint32_t call);
static void mk8oq_report(const uint64_t *out);
static void mk8oq_cond(const uint64_t *q, int path);
'''
EXEC_LIST = 'static void exec_list(uint64_t handle, int depth) {\n'

TOP = '        void *x = r->extra;\n        if (r->op < CMD_COUNT) op_counts[r->op]++;\n'
TOP_NEW = TOP + '        if (mk8oq_on > 0 && depth == 0) mk8oq_at(r, ~0u);  // MK8 (toolchain/oq_chunk_stats.py)\n'

CALL = '            for (uint64_t i = 0; i < r->x[0] && depth < 8; i++) exec_list(h[i], depth + 1);\n'
CALL_NEW = ('            for (uint64_t i = 0; i < r->x[0] && depth < 8; i++) {\n'
            '                if (mk8oq_on > 0 && depth == 0) mk8oq_at(r, (uint32_t)i);  // MK8 (toolchain/oq_chunk_stats.py)\n'
            '                exec_list(h[i], depth + 1);\n'
            '            }\n')

COND = '''                if (mk8_cr_known(q)) { mk8_cr_live = false; st.render_off = r->x[0] == 0; }
                else if (mk8_cr_try(q, r->x[0])) st.render_off = false;
                else if (mk8_ov_pending_visible(q, r->x[0])) { mk8_cr_live = false; st.render_off = false; }
                else {
                mk8_oq_wait_pair(q);
'''
COND_NEW = '''                if (mk8_cr_known(q)) { mk8_cr_live = false; st.render_off = r->x[0] == 0; if (mk8oq_on > 0) mk8oq_cond(q, 0); }
                else if (mk8_cr_try(q, r->x[0])) { st.render_off = false; if (mk8oq_on > 0) mk8oq_cond(q, 1); }
                else if (mk8_ov_pending_visible(q, r->x[0])) { mk8_cr_live = false; st.render_off = false; if (mk8oq_on > 0) mk8oq_cond(q, 2); }
                else {
                if (mk8oq_on > 0) mk8oq_cond(q, q && mk8_oq_pending_pair(q, q + 2) ? 3 : 4);
                mk8_oq_wait_pair(q);
'''

REPORT = '                        o->rep_out[o->nrep] = reset_samples ? NULL : out;\n'
REPORT_NEW = REPORT + '                        if (mk8oq_on > 0 && !reset_samples) mk8oq_report(out);  // MK8 (toolchain/oq_chunk_stats.py)\n'

STATS = r'''
// MK8 (toolchain/oq_chunk_stats.py): occlusion work per parallel-translation chunk
#define MK8OQ_TAB 8192
static struct { const uint64_t *at; uint64_t frame; uint8_t chunk; } mk8oq_tab[MK8OQ_TAB];  // this frame's reports
static struct { const CmdRec *rec; uint32_t call; } mk8oq_start[MK8PX_MAXK];  // first unit of chunks 1..K-1
static int mk8oq_k, mk8oq_cur, mk8oq_nstart;
static uint64_t mk8oq_frame, mk8oq_seq0;
static uint32_t mk8oq_frame_reports[MK8PX_MAXK];
// totals over the logging window
static uint64_t mk8oq_frames, mk8oq_reports, mk8oq_conds, mk8oq_path_from[5][3], mk8oq_cross, mk8oq_subs, mk8oq_sub_chunks,
                mk8oq_max_chunk_reports, mk8oq_max_frame_reports, mk8oq_unplanned;
static unsigned mk8oq_slot(const uint64_t *at) { return (unsigned)(((uintptr_t)at >> 4) * 0x9E3779B1u) & (MK8OQ_TAB - 1); }

static void mk8oq_chunk_end(void) {  // the current chunk ends here
    if (mk8_cr_live) mk8oq_cross++;
    if (submit_seq != mk8oq_seq0) { mk8oq_subs += submit_seq - mk8oq_seq0; mk8oq_sub_chunks++; }
    mk8oq_seq0 = submit_seq;
}
static void mk8oq_at(const CmdRec *r, uint32_t call) {
    while (mk8oq_cur < mk8oq_nstart && mk8oq_start[mk8oq_cur].rec == r && mk8oq_start[mk8oq_cur].call == call) {
        mk8oq_chunk_end();
        mk8oq_cur++;
    }
}
static void mk8oq_report(const uint64_t *out) {
    if (!out) return;
    mk8oq_reports++;
    mk8oq_frame_reports[mk8oq_cur]++;
    unsigned s = mk8oq_slot(out);
    for (int probe = 0; probe < 64; probe++, s = (s + 1) & (MK8OQ_TAB - 1))
        if (mk8oq_tab[s].frame != mk8oq_frame || mk8oq_tab[s].at == out) {
            mk8oq_tab[s].at = out; mk8oq_tab[s].frame = mk8oq_frame; mk8oq_tab[s].chunk = (uint8_t)mk8oq_cur;
            return;
        }
}
static int mk8oq_from(const uint64_t *at) {  // 0 this chunk, 1 an earlier chunk, 2 an older frame
    unsigned s = mk8oq_slot(at);
    for (int probe = 0; probe < 64; probe++, s = (s + 1) & (MK8OQ_TAB - 1)) {
        if (mk8oq_tab[s].frame != mk8oq_frame) return 2;
        if (mk8oq_tab[s].at == at) return mk8oq_tab[s].chunk == mk8oq_cur ? 0 : 1;
    }
    return 2;
}
static void mk8oq_cond(const uint64_t *q, int path) {
    mk8oq_conds++;
    int a = q ? mk8oq_from(q) : 2, b = q ? mk8oq_from(q + 2) : 2;
    int from = a == 1 || b == 1 ? 1 : a == 0 || b == 0 ? 0 : 2;  // (an earlier chunk outweighs this one)
    mk8oq_path_from[path][from]++;
}
static void mk8oq_frame_end(void) {
    if (!mk8oq_frame) return;
    mk8oq_chunk_end();
    uint32_t sum = 0;
    for (int c = 0; c < mk8oq_k; c++) {
        sum += mk8oq_frame_reports[c];
        if (mk8oq_frame_reports[c] > mk8oq_max_chunk_reports) mk8oq_max_chunk_reports = mk8oq_frame_reports[c];
    }
    if (sum > mk8oq_max_frame_reports) mk8oq_max_frame_reports = sum;
    mk8oq_frames++;
    if (mk8oq_frames < 300) return;
    double f = (double)mk8oq_frames;
    static const char *path[5] = {"known", "gpu", "visible", "wait", "final"};
    char line[768]; size_t n = 0;
    for (int p = 0; p < 5; p++)
        n += (size_t)snprintf(line + n, sizeof line - n, " %s %.1f [same %.1f earlier %.1f older %.1f]", path[p],
                              (mk8oq_path_from[p][0] + mk8oq_path_from[p][1] + mk8oq_path_from[p][2]) / f,
                              mk8oq_path_from[p][0] / f, mk8oq_path_from[p][1] / f, mk8oq_path_from[p][2] / f);
    LOG("[mk8:oqchunks] K=%d, per frame over %llu frames: %.1f reports (max %llu, max per chunk %llu), %.1f conditionals:%s; "
        "GPU predicates live at a chunk end %.2f; submissions inside the frame %.2f in %.2f chunks; frames not planned %llu\n",
        mk8oq_k, (unsigned long long)mk8oq_frames, mk8oq_reports / f, (unsigned long long)mk8oq_max_frame_reports,
        (unsigned long long)mk8oq_max_chunk_reports, mk8oq_conds / f, line, mk8oq_cross / f, mk8oq_subs / f,
        mk8oq_sub_chunks / f, (unsigned long long)mk8oq_unplanned);
    mk8oq_frames = mk8oq_reports = mk8oq_conds = mk8oq_cross = mk8oq_subs = mk8oq_sub_chunks = 0;
    mk8oq_max_chunk_reports = mk8oq_max_frame_reports = mk8oq_unplanned = 0;
    memset(mk8oq_path_from, 0, sizeof mk8oq_path_from);
}
// The planner's cuts (mk8px_plan): K chunks of about equal draw counts at top-level units.
static void mk8oq_frame_begin(uint64_t handle) {
    if (mk8oq_on < 0) {
        const char *e = getenv("MK8_OQ_CHUNK_STATS");
        mk8oq_on = e && *e && strcmp(e, "0") != 0;
        const char *k = getenv("MK8_PAR_EXEC");
        mk8oq_k = k ? atoi(k) : 0;
        if (mk8oq_k < 2) mk8oq_k = 4;
        if (mk8oq_k > MK8PX_MAXK) mk8oq_k = MK8PX_MAXK;
        if (mk8oq_on) LOG("[mk8:oqchunks] occlusion per chunk: on, K=%d\n", mk8oq_k);
    }
    if (mk8oq_on <= 0) return;
    mk8oq_frame_end();
    mk8oq_frame++;
    mk8oq_cur = 0; mk8oq_nstart = 0; mk8oq_seq0 = submit_seq;
    memset(mk8oq_frame_reports, 0, sizeof mk8oq_frame_reports);
    int nu = 0;
    uint32_t total = 0;
    uint64_t p = handle;
    for (int guard = 0; guard < 10000000 && nu < MK8PX_MAXU; guard++) {
        const CmdRec *r = (const CmdRec *)(uintptr_t)p;
        if (r->op == CMD_END) break;
        if (r->op == CMD_JUMP) { p = r->x[0]; continue; }
        if (r->op == CMD_CALL) {
            const uint64_t *h = (const uint64_t *)r->extra;
            for (uint64_t i = 0; i < r->x[0] && nu < MK8PX_MAXU; i++) {
                uint32_t d = h[i] ? mk8px_count(h[i], 1) : 0;
                mk8px_units[nu++] = (Mk8pxUnit){r, (uint32_t)i, d};
                total += d;
            }
        } else {
            uint32_t d = r->op == CMD_DRAW_ARRAYS || r->op == CMD_DRAW_ELEMENTS ? 1 : 0;
            mk8px_units[nu++] = (Mk8pxUnit){r, ~0u, d};
            total += d;
        }
        p += r->size;
    }
    if (nu >= MK8PX_MAXU) { mk8oq_unplanned++; return; }
    uint32_t acc = 0;
    int k = 1;
    for (int i = 0; i < nu && k < mk8oq_k; i++) {
        acc += mk8px_units[i].draws;
        if (acc >= (uint64_t)total * k / mk8oq_k && i + 1 < nu) {
            mk8oq_start[mk8oq_nstart].rec = mk8px_units[i + 1].rec;
            mk8oq_start[mk8oq_nstart].call = mk8px_units[i + 1].call;
            mk8oq_nstart++;
            k++;
        }
    }
}
'''
BACKEND = 'void backend_execute(uint64_t handle) {\n    mk8px_plan(handle);\n'
BACKEND_NEW = STATS.lstrip('\n') + '\n' + BACKEND + '    mk8oq_frame_begin(handle);  // MK8 (toolchain/oq_chunk_stats.py)\n'


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'Occlusion chunk statistics boundary changed: {old[:80]!r}')
    return text.replace(old, new)


def prepare(runtime):
    path = runtime/'nvn/vulkan/exec.c'
    text = path.read_text(encoding='utf-8')
    if 'mk8oq_frame_begin' in text:
        return
    text = replace(text, EXEC_LIST, DECLS + EXEC_LIST)
    text = replace(text, TOP, TOP_NEW)
    text = replace(text, CALL, CALL_NEW)
    text = replace(text, COND, COND_NEW)
    text = replace(text, REPORT, REPORT_NEW)
    text = replace(text, BACKEND, BACKEND_NEW)
    path.write_text(text, encoding='utf-8')

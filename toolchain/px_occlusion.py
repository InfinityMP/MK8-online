"""Occlusion queries and timing counters while chunks of one list are translated in parallel (for MK8_PAR_EXEC).

Serially, each submission slot has one occlusion query pool (mk8_oq[slot]: queries begun and ended between
SAMPLES_PASSED reports, rep_after = the queries before each report) and one timestamp pool (cq[slot]). Chunks running
at once can't share them: query indices are baked into each chunk's commands as they are recorded, and the reports'
order is the list's. So for the length of a parallel phase each chunk has a context of its own (Mk8PxCtx: an Mk8Oq and
a CounterQ over pools of its own, counted from 0), and the phase's end merges them in chunk order:

  mk8oq_px_begin(n)   main thread, before the workers start: ends the slot's open query (the chunks reopen one each),
                      resets the chunks' pools in the main stream (ahead of their segments in GPU order)
  mk8oq_px_enter(c)   in the chunk's thread before its first command: the chunk's context (opens query 0 if one was
                      open), every occlusion / counter path of exec.c and parallel_record.inc then uses it
  mk8oq_px_leave()    in the chunk's thread after its last command: ends its open query
  mk8oq_px_end()      main thread after the join, before anything else is recorded: the chunks' queries become ordinal
                      ranges of the slot (Mk8PxSegs: pool, first, count), their reports are appended in order with
                      rep_after in those ordinals, their timestamps likewise, frame pacing (the pair start) is applied
                      in list order, and the slot's query is reopened when one was open

mk8_oq[slot].n and cq[slot].n count ordinals; the slot pool's own index of an ordinal is mk8px_mi() (the same number
until a phase inserted chunk ranges). Resolution reads every range in order (mk8px_gather). Outside a phase nothing
changes: no ranges, mk8px_mi() is the identity, the context pointer is NULL.

Inside a phase: a report pending in the chunk's own context is pending (draws: "visible", as serially); one that
would need this submission flushed (a wait, mode 0) can't be: the draw renders (counted: forced). GPU predicates
(MK8_OCCL_GPU, off by default) and conditions decided from resolved reports are left to serial runs. Conditions a chunk
read from memory as final, but whose report an earlier chunk of the same phase wrote, are counted at the merge
(cross: 0 in races so far). One [mk8:pxocc] line every 300 phases.
"""

SEGS = r'''
// MK8 (toolchain/px_occlusion.py): a slot's queries as ordinal ranges over several pools (parallel phases)
#define MK8PX_MAXCH 8   // chunks per phase
#define MK8PX_MAXPH 4   // phases per submission slot
#define MK8PX_MAXSEG (MK8PX_MAXPH * (MK8PX_MAXCH + 1) + 1)
#define MK8PX_CHQ 4096  // queries per chunk (segment cuts open one each)
typedef struct { VkQueryPool pool; uint32_t first, count; } Mk8PxSeg;
// ordinals [0, covered) lie in seg[]; from covered on, the slot's own pool from index main_from
typedef struct { Mk8PxSeg seg[MK8PX_MAXSEG]; int nseg; uint32_t covered, main_from; } Mk8PxSegs;
static Mk8PxSegs mk8px_oseg[SUBS], mk8px_tseg[SUBS];
static int mk8px_slot_phases[SUBS];
static uint32_t mk8px_mi(const Mk8PxSegs *s, uint32_t ord) { return s ? s->main_from + ord - s->covered : ord; }
static void mk8px_segs_reset(Mk8PxSegs *s) { s->nseg = 0; s->covered = s->main_from = 0; }
static bool mk8px_gather(const Mk8PxSegs *s, VkQueryPool main, uint32_t total, uint64_t *r) {
    uint32_t pos = 0;
    for (int i = 0; i < s->nseg; i++) {
        const Mk8PxSeg *g = &s->seg[i];
        if (g->count && vkGetQueryPoolResults(g_vk.dev, g->pool, g->first, g->count, (size_t)g->count * 8, r + pos, 8,
                                              VK_QUERY_RESULT_64_BIT) != VK_SUCCESS) return false;
        pos += g->count;
    }
    if (total > pos && vkGetQueryPoolResults(g_vk.dev, main, s->main_from, total - pos, (size_t)(total - pos) * 8, r + pos, 8,
                                             VK_QUERY_RESULT_64_BIT) != VK_SUCCESS) return false;
    return true;
}
static void mk8px_seg_add(Mk8PxSegs *s, VkQueryPool pool, uint32_t first, uint32_t count) {
    if (!count) return;
    if (s->nseg == MK8PX_MAXSEG) FATAL("[mk8] parallel phase: query ranges of one submission full\n");
    s->seg[s->nseg++] = (Mk8PxSeg){pool, first, count};
    s->covered += count;
}
static uint64_t *mk8px_prev_out;  // (frame pacing: the previous counter in list order, the pair's start)
#define MK8PX_TSEGS(q) ((q) >= cq && (q) < cq + SUBS ? &mk8px_tseg[(q) - cq] : NULL)
'''
SEGS_ANCHOR = 'static void cq_resolve(int i) {  // (cq_lock held) submission slot i is done: its counters get their GPU times\n'

CTX = r'''
// MK8 (toolchain/px_occlusion.py): a chunk's own occlusion and counter context during a parallel phase
typedef struct {
    Mk8Oq oq;                      // its queries (own pool, counted from 0) and reports
    CounterQ ts;                   // its GPU timestamps (own pool)
    uint64_t *counters[CQ_MAX];    // every counter it wrote, for pacing in list order at the merge
    int ncounters;
    const uint64_t *final_q[64];   // conditions it decided from memory (no report pending): checked at the merge
    int nfinal;
    bool forced_now;               // a condition needed this submission flushed: rendered instead
} Mk8PxCtx;
static _Thread_local Mk8PxCtx *mk8oq_ctx;
static uint64_t mk8px_forced;
#define MK8PX_OSEGS(o) ((o) >= mk8_oq && (o) < mk8_oq + SUBS ? &mk8px_oseg[(o) - mk8_oq] : NULL)
#define MK8PX_RMAX (mk8oq_ctx ? MK8PX_REPMAX : MK8_OQ_MAX)  // reports: a phase's chunk / serial
#define MK8PX_QMAX(o) (MK8PX_OSEGS(o) ? MK8_OQ_MAX : MK8PX_CHQ)  // (a slot's pool / a chunk's pool)
'''
CTX_ANCHOR = '// MK8 (toolchain/conditional_gpu.py): reports resolved so far (cq_lock held), keyed by guest address, with the\n'

API = r'''
// MK8 (toolchain/px_occlusion.py): the phase API (see the module's notes)
static Mk8PxCtx mk8px_ctx[MK8PX_MAXCH];
static VkQueryPool mk8px_opool[SUBS][MK8PX_MAXPH][MK8PX_MAXCH], mk8px_tpool[SUBS][MK8PX_MAXPH][MK8PX_MAXCH];
static int mk8px_nch, mk8px_slot = -1;
static bool mk8px_reopen;
static uint64_t mk8px_phases, mk8px_cross, mk8px_ts_dropped, mk8px_pred_dropped;
static VkQueryPool mk8px_pool(VkQueryPool *p, VkQueryType type, uint32_t n) {
    if (!*p) {
        VkQueryPoolCreateInfo qi = {.sType = VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO, .queryType = type, .queryCount = n};
        if (vkCreateQueryPool(g_vk.dev, &qi, NULL, p) != VK_SUCCESS) *p = VK_NULL_HANDLE;
    }
    return *p;
}
static void mk8oq_px_begin(int nchunks) {
    if (nchunks < 1 || nchunks > MK8PX_MAXCH) FATAL("[mk8] parallel phase: %d chunks (at most %d)\n", nchunks, MK8PX_MAXCH);
    vk_end_pass();  // (queries are reset, begun and ended outside render passes)
    VkCommandBuffer cb = vk_cmd();
    int slot = cur_sub, ph = mk8px_slot_phases[slot]++;
    if (ph >= MK8PX_MAXPH) FATAL("[mk8] parallel phase: more than %d phases in one submission\n", MK8PX_MAXPH);
    Mk8Oq *o = &mk8_oq[slot];
    bool ts = vk_counter_mode() == 2;
    pthread_mutex_lock(&cq_lock);
    mk8px_reopen = o->active && o->pool;
    if (mk8px_reopen) { vkCmdEndQuery(cb, o->pool, mk8px_mi(&mk8px_oseg[slot], o->n - 1)); o->active = false; }
    pthread_mutex_unlock(&cq_lock);
    if (mk8_cr_live) { mk8_cr_live = false; mk8px_pred_dropped++; }  // (a GPU predicate does not reach into a phase)
    for (int c = 0; c < nchunks; c++) {
        Mk8PxCtx *x = &mk8px_ctx[c];
        memset(x, 0, sizeof *x);
        x->oq.pool = mk8px_pool(&mk8px_opool[slot][ph][c], VK_QUERY_TYPE_OCCLUSION, MK8PX_CHQ);
        x->oq.seq = o->seq;
        if (x->oq.pool) vkCmdResetQueryPool(cb, x->oq.pool, 0, MK8PX_CHQ);
        if (ts) {
            x->ts.pool = mk8px_pool(&mk8px_tpool[slot][ph][c], VK_QUERY_TYPE_TIMESTAMP, CQ_MAX);
            x->ts.seq = cq[slot].seq;
            if (x->ts.pool) vkCmdResetQueryPool(cb, x->ts.pool, 0, CQ_MAX);
        }
    }
    mk8px_nch = nchunks;
    mk8px_slot = slot;
}
static void mk8oq_px_enter(int chunk) {
    Mk8PxCtx *x = &mk8px_ctx[chunk];
    mk8oq_ctx = x;
    mk8_cr_live = false;
    if (mk8px_reopen && x->oq.pool) {  // (samples between two reports go on counting: one query open at all times)
        vk_end_pass();
        vkCmdBeginQuery(vk_cmd(), x->oq.pool, 0, mk8_occlusion_flags);
        x->oq.n = 1;
        x->oq.active = true;
    }
}
static void mk8oq_px_leave(void) {
    Mk8PxCtx *x = mk8oq_ctx;
    if (!x) return;
    if (x->oq.active) {
        vk_end_pass();
        vkCmdEndQuery(vk_cmd(), x->oq.pool, x->oq.n - 1);
        x->oq.active = false;
    }
    mk8oq_ctx = NULL;
}
static void mk8oq_px_end(void) {
    if (mk8px_slot < 0) return;
    if (cur_sub != mk8px_slot) FATAL("[mk8] parallel phase: submitted during the phase (slot %d, now %d)\n", mk8px_slot, cur_sub);
    vk_end_pass();
    VkCommandBuffer cb = vk_cmd();
    int slot = mk8px_slot;
    Mk8Oq *o = &mk8_oq[slot];
    Mk8PxSegs *os = &mk8px_oseg[slot], *ts = &mk8px_tseg[slot];
    CounterQ *q = &cq[slot];
    int mode = vk_counter_mode();
    pthread_mutex_lock(&cq_lock);
    uint32_t tail = o->n - os->covered;  // (the slot's own queries since the last range: a range of their own)
    mk8px_seg_add(os, o->pool, os->main_from, tail);
    os->main_from += tail;
    tail = q->n - ts->covered;
    mk8px_seg_add(ts, q->pool, ts->main_from, tail);
    ts->main_from += tail;
    for (int c = 0; c < mk8px_nch; c++) {
        Mk8PxCtx *x = &mk8px_ctx[c];
        for (int k = 0; k < x->nfinal; k++)  // (a report of an earlier chunk read as final: not how a serial run decides)
            for (int e = 0; e < c; e++)
                for (uint32_t j = 0; j < mk8px_ctx[e].oq.nrep; j++)
                    if (mk8px_ctx[e].oq.rep_out[j] && (mk8px_ctx[e].oq.rep_out[j] == x->final_q[k] ||
                                                       mk8px_ctx[e].oq.rep_out[j] == x->final_q[k] + 2)) mk8px_cross++;
        if (o->nrep + x->oq.nrep > MK8PX_REPMAX) FATAL("[mk8] parallel phase: %u occlusion reports in one submission\n", o->nrep + x->oq.nrep);
        for (uint32_t k = 0; k < x->oq.nrep; k++) {
            o->rep_out[o->nrep] = x->oq.rep_out[k];
            o->rep_after[o->nrep++] = os->covered + x->oq.rep_after[k];
        }
        mk8px_seg_add(os, x->oq.pool, 0, x->oq.n);
        o->n += x->oq.n;
        if (x->ts.n && q->n + x->ts.n <= CQ_MAX) {
            for (uint32_t k = 0; k < x->ts.n; k++) q->out[q->n + k] = x->ts.out[k];
            mk8px_seg_add(ts, x->ts.pool, 0, x->ts.n);
            q->n += x->ts.n;
        } else if (x->ts.n) mk8px_ts_dropped += x->ts.n;  // (their provisional host times stay)
        for (int k = 0; k < x->ncounters; k++) {
            uint64_t *out = x->counters[k];
            if (mode == 0 || mode == 2) out[1] = pace_end_counter(mk8px_prev_out, out, out[1]);
            mk8px_prev_out = out;
        }
    }
    if (mk8px_reopen && o->pool && mk8px_mi(os, o->n) < MK8_OQ_MAX) {
        vkCmdBeginQuery(cb, o->pool, mk8px_mi(os, o->n), mk8_occlusion_flags);
        o->n++;
        o->dirty = mk8px_mi(os, o->n);
        o->active = true;
    }
    pthread_mutex_unlock(&cq_lock);
    mk8px_slot = -1;
    mk8px_nch = 0;
    if (++mk8px_phases % 300 == 0)
        LOG("[mk8:pxocc] %llu parallel phases: conditions rendered instead of a flush %llu, decided from memory over an "
            "earlier chunk's report %llu, timestamps without room %llu, GPU predicates dropped at a phase %llu\n",
            (unsigned long long)mk8px_phases, (unsigned long long)mk8px_forced, (unsigned long long)mk8px_cross,
            (unsigned long long)mk8px_ts_dropped, (unsigned long long)mk8px_pred_dropped);
}
'''
API_ANCHOR = '#include "mk8_parallel_record.inc"  // MK8 (toolchain/parallel_record.py)\n'

EXEC = [
    # timestamps: resolution over the ranges, reset with the slot
    ('    if (vkGetQueryPoolResults(g_vk.dev, q->pool, 0, q->n, sizeof t, t, 8, VK_QUERY_RESULT_64_BIT) == VK_SUCCESS) {\n',
     '    if (mk8px_tseg[i].nseg ? mk8px_gather(&mk8px_tseg[i], q->pool, q->n, t)  // MK8 (toolchain/px_occlusion.py)\n'
     '                           : vkGetQueryPoolResults(g_vk.dev, q->pool, 0, q->n, sizeof t, t, 8, VK_QUERY_RESULT_64_BIT) == VK_SUCCESS) {\n'),
    ('        stat_counters_gpu += q->n;\n    }\n    q->n = 0;\n}\n',
     '        stat_counters_gpu += q->n;\n    }\n    q->n = 0;\n    mk8px_segs_reset(&mk8px_tseg[i]);  // MK8 (toolchain/px_occlusion.py)\n}\n'),
    ('            q->n = 0;  // (resolved when the slot was freed: sub())\n',
     '            q->n = 0;  // (resolved when the slot was freed: sub())\n            mk8px_segs_reset(&mk8px_tseg[cur_sub]);  // MK8 (toolchain/px_occlusion.py)\n'),
    # occlusion: resolution over the ranges, reset with the slot
    ('    uint64_t r[MK8_OQ_MAX] = {0};\n    bool ok = o->n && o->pool &&\n'
     '              vkGetQueryPoolResults(g_vk.dev, o->pool, 0, o->n, sizeof r, r, 8, VK_QUERY_RESULT_64_BIT) == VK_SUCCESS;\n',
     '    static uint64_t r[MK8_OQ_MAX + MK8PX_MAXPH * MK8PX_MAXCH * MK8PX_CHQ];  // (cq_lock held) MK8 (toolchain/px_occlusion.py)\n'
     '    const Mk8PxSegs *segs = &mk8px_oseg[o - mk8_oq];\n'
     '    bool ok = o->n && o->pool && (segs->nseg ? mk8px_gather(segs, o->pool, o->n, r) :\n'
     '              vkGetQueryPoolResults(g_vk.dev, o->pool, 0, o->n, (size_t)o->n * 8, r, 8, VK_QUERY_RESULT_64_BIT) == VK_SUCCESS);\n'),
    ('    o->n = o->nrep = 0;\n    o->active = false;\n}\nstatic void mk8_oq_resolve_done(',
     '    o->n = o->nrep = 0;\n    o->active = false;\n    mk8px_segs_reset(&mk8px_oseg[o - mk8_oq]);  // MK8 (toolchain/px_occlusion.py)\n}\nstatic void mk8_oq_resolve_done('),
    ('            o->n = o->nrep = 0;\n            o->active = false;\n            o->seq = s->seq;\n',
     '            o->n = o->nrep = 0;\n            o->active = false;\n            o->seq = s->seq;\n'
     '            mk8px_segs_reset(&mk8px_oseg[cur_sub]);  // MK8 (toolchain/px_occlusion.py)\n            mk8px_slot_phases[cur_sub] = 0;\n'),
    ('        if (o->active) { vkCmdEndQuery(s->main, o->pool, o->n - 1); o->active = false; mk8_oq_carry = true; }\n',
     '        if (o->active) { vkCmdEndQuery(s->main, o->pool, mk8px_mi(MK8PX_OSEGS(o), o->n - 1)); o->active = false; mk8_oq_carry = true; }\n'),
    # pending reports: the chunk's own context too; a wait on this submission can't flush in a phase
    ('    pthread_mutex_unlock(&cq_lock);\n    return seq;\n}\n',
     '    if (mk8oq_ctx)  // MK8 (toolchain/px_occlusion.py): the chunk\'s own reports are in this submission\n'
     '        for (uint32_t k = 0; k < mk8oq_ctx->oq.nrep; k++)\n'
     '            if (mk8oq_ctx->oq.rep_out[k] && (mk8oq_ctx->oq.rep_out[k] == a || mk8oq_ctx->oq.rep_out[k] == b)) seq = vk_pending_seq();\n'
     '    pthread_mutex_unlock(&cq_lock);\n    return seq;\n}\n'),
    ('    if (!seq) return;  // no report dependency: no submission or wait\n',
     '    if (!seq) {  // no report dependency: no submission or wait\n'
     '        if (mk8oq_ctx && mk8oq_ctx->nfinal < 64) mk8oq_ctx->final_q[mk8oq_ctx->nfinal++] = q;  // MK8 (toolchain/px_occlusion.py)\n'
     '        return;\n    }\n'
     '    if (mk8oq_ctx && seq >= vk_pending_seq()) { mk8oq_ctx->forced_now = true; mk8px_forced++; return; }  // (no flush in a phase)\n'),
    ('static bool mk8_cr_live;', 'static _Thread_local bool mk8_cr_live;'),
    ('static bool mk8_cr_inv;', 'static _Thread_local bool mk8_cr_inv;'),
    ('static VkBuffer mk8_cr_src;', 'static _Thread_local VkBuffer mk8_cr_src;'),
    ('static uint32_t mk8_cr_off;', 'static _Thread_local uint32_t mk8_cr_off;'),
    ('static const uint64_t *mk8_cr_q;', 'static _Thread_local const uint64_t *mk8_cr_q;'),
    ('static bool mk8_cr_known(const uint64_t *q) {\n',
     'static bool mk8_cr_known(const uint64_t *q) {\n    if (mk8oq_ctx) return false;  // MK8 (toolchain/px_occlusion.py): serial runs only\n'),
    ('    mk8_cr_live = false;\n    if (!q || !mk8_cr_enabled()) return false;\n',
     '    mk8_cr_live = false;\n    if (!q || !mk8_cr_enabled()) return false;\n'
     '    if (mk8oq_ctx) return false;  // MK8 (toolchain/px_occlusion.py): serial runs only, and over the slot pool\'s own\n'
     '    for (int i = 0; i < SUBS; i++) if (mk8px_oseg[i].nseg) return false;  // indices (a query\'s ordinal is its index there)\n'),
    ('                mk8_oq_wait_pair(q);\n                bool eq = q ? q[0] == q[2] : true;\n                st.render_off = r->x[0] == 0 ? !eq : eq;\n',
     '                mk8_oq_wait_pair(q);\n                bool eq = q ? q[0] == q[2] : true;\n                st.render_off = r->x[0] == 0 ? !eq : eq;\n'
     '                if (mk8oq_ctx && mk8oq_ctx->forced_now) { mk8oq_ctx->forced_now = false; st.render_off = false; }  // MK8 (toolchain/px_occlusion.py)\n'),
    # SAMPLES_PASSED reports: the chunk's context in a phase; the slot pool's indices
    ('                    Mk8Oq *o = &mk8_oq[cur_sub];\n                    // Preserve',
     '                    Mk8Oq *o = mk8oq_ctx ? &mk8oq_ctx->oq : &mk8_oq[cur_sub];  // MK8 (toolchain/px_occlusion.py)\n                    // Preserve'),
    ('                    if (o->n >= MK8_OQ_MAX || o->nrep >= MK8_OQ_MAX) {\n',
     '                    if (mk8px_mi(MK8PX_OSEGS(o), o->n) >= MK8PX_QMAX(o) || o->nrep >= MK8PX_RMAX) {\n'
     '                        if (mk8oq_ctx) FATAL("[mk8] parallel phase: a chunk\'s occlusion queries (%d) or reports (%d) are full\\n", MK8PX_CHQ, MK8PX_REPMAX);\n'),
    ('                    if (!o->pool || o->n >= MK8_OQ_MAX || o->nrep >= MK8_OQ_MAX)\n',
     '                    if (!o->pool || mk8px_mi(MK8PX_OSEGS(o), o->n) >= MK8PX_QMAX(o) || o->nrep >= MK8PX_RMAX)\n'),
    ('                    if (o->pool && o->nrep < MK8_OQ_MAX) {\n',
     '                    if (o->pool && o->nrep < MK8PX_RMAX) {\n'),
    # reports: a slot takes its chunks' reports together (serial runs keep MK8_OQ_MAX)
    ('    uint64_t *rep_out[MK8_OQ_MAX];\n    uint32_t rep_after[MK8_OQ_MAX];',
     '    uint64_t *rep_out[MK8PX_REPMAX];  // MK8 (toolchain/px_occlusion.py)\n    uint32_t rep_after[MK8PX_REPMAX];'),
    ('#define MK8_OQ_MAX 256\n',
     '#define MK8_OQ_MAX 256\n#define MK8PX_REPMAX 4096  // MK8 (toolchain/px_occlusion.py): reports per submission slot / chunk in a phase\n'),
    ('                        if (o->active) { vkCmdEndQuery(qcb, o->pool, o->n - 1); o->active = false; }\n',
     '                        if (o->active) { vkCmdEndQuery(qcb, o->pool, mk8px_mi(MK8PX_OSEGS(o), o->n - 1)); o->active = false; }\n'),
    ('                        if (o->n < MK8_OQ_MAX) {\n                            vkCmdBeginQuery(qcb, o->pool, o->n++, mk8_occlusion_flags);\n'
     '                            o->dirty = o->n;\n',
     '                        if (mk8px_mi(MK8PX_OSEGS(o), o->n) < MK8PX_QMAX(o)) {\n'
     '                            vkCmdBeginQuery(qcb, o->pool, mk8px_mi(MK8PX_OSEGS(o), o->n), mk8_occlusion_flags);\n'
     '                            o->n++;\n                            o->dirty = mk8px_mi(MK8PX_OSEGS(o), o->n);\n'),
    ('                    if (eager) { MK8FL_NOTE(); renderer_submit(); }\n',
     '                    if (eager && !mk8oq_ctx) { MK8FL_NOTE(); renderer_submit(); }\n'),
    # other counters: pacing in list order (chunks: at the merge), timestamps in the chunk's pool
    ("            static uint64_t *prev_out;  // (frame pacing: the pair's start)\n"
     "            if (mode == 0 || mode == 2) out[1] = pace_end_counter(prev_out, out, out[1]);\n            prev_out = out;\n",
     "            if (mk8oq_ctx) {  // MK8 (toolchain/px_occlusion.py): paced at the merge, in list order\n"
     "                if (mk8oq_ctx->ncounters < CQ_MAX) mk8oq_ctx->counters[mk8oq_ctx->ncounters++] = out;\n"
     "            } else {\n"
     "                if (mode == 0 || mode == 2) out[1] = pace_end_counter(mk8px_prev_out, out, out[1]);\n"
     "                mk8px_prev_out = out;\n            }\n"),
    ('                CounterQ *q = &cq[cur_sub];\n',
     '                CounterQ *q = mk8oq_ctx ? &mk8oq_ctx->ts : &cq[cur_sub];  // MK8 (toolchain/px_occlusion.py)\n'),
    ('                                         q->pool, q->n);\n                    q->out[q->n++] = out;\n',
     '                                         q->pool, mk8px_mi(MK8PX_TSEGS(q), q->n));\n                    q->out[q->n++] = out;\n'),
]

RECORD = [  # mk8_parallel_record.inc: segment cuts end and reopen the open query
    ('    Mk8Oq *o = &mk8_oq[slot];\n',
     '    Mk8Oq *o = mk8oq_ctx ? &mk8oq_ctx->oq : &mk8_oq[slot];  // MK8 (toolchain/px_occlusion.py)\n'),
    ('    if (o->active) { vkCmdEndQuery(MK8R_FAKE, o->pool, o->n - 1); o->active = false; }\n',
     '    if (o->active) { vkCmdEndQuery(MK8R_FAKE, o->pool, mk8px_mi(MK8PX_OSEGS(o), o->n - 1)); o->active = false; }\n'),
    ('        if (o->n < MK8_OQ_MAX) {\n            vkCmdBeginQuery(MK8R_FAKE, o->pool, o->n++, mk8_occlusion_flags);\n            o->dirty = o->n;\n',
     '        if (mk8px_mi(MK8PX_OSEGS(o), o->n) < MK8PX_QMAX(o)) {\n'
     '            vkCmdBeginQuery(MK8R_FAKE, o->pool, mk8px_mi(MK8PX_OSEGS(o), o->n), mk8_occlusion_flags);\n'
     '            o->n++;\n            o->dirty = mk8px_mi(MK8PX_OSEGS(o), o->n);\n'),
    ('    if (mk8_oq[g->slot].active && mk8_oq[g->slot].n >= MK8_OQ_MAX - 4) return;  // (query capacity: keep the open one)\n',
     '    {   // (query capacity: keep the open one) MK8 (toolchain/px_occlusion.py): the chunk\'s context in a phase\n'
     '        const Mk8Oq *o = mk8oq_ctx ? &mk8oq_ctx->oq : &mk8_oq[g->slot];\n'
     '        if (o->active && mk8px_mi(MK8PX_OSEGS(o), o->n) >= MK8PX_QMAX(o) - 4) return;\n    }\n'),
]


def replace(text, old, new, file):
    if text.count(old) != 1:
        raise ValueError(f'{file}: parallel occlusion boundary changed: {old[:90]!r} ({text.count(old)})')
    return text.replace(old, new)


def prepare(runtime):
    vulkan = runtime/'nvn/vulkan'
    path = vulkan/'exec.c'
    text = path.read_text(encoding='utf-8')
    if 'mk8oq_px_begin' in text:
        return
    text = replace(text, SEGS_ANCHOR, SEGS.lstrip('\n') + SEGS_ANCHOR, 'exec.c')
    text = replace(text, CTX_ANCHOR, CTX.lstrip('\n') + CTX_ANCHOR, 'exec.c')
    text = replace(text, API_ANCHOR, API.lstrip('\n') + API_ANCHOR, 'exec.c')
    for old, new in EXEC:
        text = replace(text, old, new, 'exec.c')
    path.write_text(text, encoding='utf-8')
    inc = vulkan/'mk8_parallel_record.inc'
    text = inc.read_text(encoding='utf-8')
    for old, new in RECORD:
        text = replace(text, old, new, 'mk8_parallel_record.inc')
    inc.write_text(text, encoding='utf-8')

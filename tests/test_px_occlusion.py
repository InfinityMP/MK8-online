"""Occlusion reports and timestamps recorded by chunks on several threads resolve as a serial run would.

The prepared exec.c's own code (query ranges, the chunk contexts, the phase API, mk8_oq_resolve) is compiled with a
simulated GPU: commands go to per-thread streams, the streams run in GPU order (before the phase, the chunks in
order, after the phase), a draw adds its samples to the open query. Each report must then hold exactly the samples
drawn before it in list order, and the timestamps must come back in list order.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'toolchain'))
sys.path.insert(0, str(ROOT/'tests'))
from native import DEFAULT_COMPILER
from test_transient_threads import include_dirs, has_headers

UPSTREAM = ROOT/'upstream/smm2recomp/recomp'


def between(text, start, end, include_end=False):
    i = text.index(start)
    j = text.index(end, i)
    return text[i:j + (len(end) if include_end else 0)]


HARNESS = r'''
#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vulkan/vulkan.h>
#define SUBS 3
#define FATAL(...) (fprintf(stderr, __VA_ARGS__), exit(9))
#define LOG(...) ((void)0)
static struct { VkDevice dev; } g_vk;
static int cur_sub;
static uint64_t plat_now_ns(void) { return 1000; }
static int vk_counter_mode(void) { return 2; }
static uint64_t vk_pending_seq(void) { return 7; }
static bool pace_slow;
#define PACE_SLOW_NS 0
VkQueryControlFlags mk8_occlusion_flags;
static _Thread_local bool mk8_cr_live;
static void vk_end_pass(void) {}

/* the simulated GPU: one stream per recording context, replayed in GPU order */
enum { EV_RESET, EV_BEGIN, EV_END, EV_DRAW, EV_TS };
typedef struct { int ev; uintptr_t pool; uint32_t idx, n; uint64_t samples; } Ev;
typedef struct { Ev ev[20000]; int n; } Stream;
static Stream streams[16];
static _Thread_local int cur_stream;
VkCommandBuffer vk_cmd(void) { return (VkCommandBuffer)(uintptr_t)(cur_stream + 1); }
static void emit(Ev e) {
    if (e.pool >= 64) exit(16); Stream *s = &streams[cur_stream]; if (s->n == 20000) exit(10); s->ev[s->n++] = e; }
static uintptr_t npools;
VKAPI_ATTR VkResult VKAPI_CALL vkCreateQueryPool(VkDevice d, const VkQueryPoolCreateInfo *ci, const VkAllocationCallbacks *a, VkQueryPool *p) {
    (void)d; (void)ci; (void)a; *p = (VkQueryPool)(++npools); return VK_SUCCESS;
}
VKAPI_ATTR void VKAPI_CALL vkCmdResetQueryPool(VkCommandBuffer cb, VkQueryPool p, uint32_t first, uint32_t n) {
    (void)cb; emit((Ev){EV_RESET, (uintptr_t)p, first, n, 0});
}
VKAPI_ATTR void VKAPI_CALL vkCmdBeginQuery(VkCommandBuffer cb, VkQueryPool p, uint32_t i, VkQueryControlFlags f) {
    (void)cb; (void)f; emit((Ev){EV_BEGIN, (uintptr_t)p, i, 0, 0});
}
VKAPI_ATTR void VKAPI_CALL vkCmdEndQuery(VkCommandBuffer cb, VkQueryPool p, uint32_t i) {
    (void)cb; emit((Ev){EV_END, (uintptr_t)p, i, 0, 0});
}
VKAPI_ATTR void VKAPI_CALL vkCmdWriteTimestamp2(VkCommandBuffer cb, VkPipelineStageFlags2 st, VkQueryPool p, uint32_t i) {
    (void)cb; (void)st; emit((Ev){EV_TS, (uintptr_t)p, i, 0, 0});
}
static uint64_t result[64][1024];
static bool written[64][1024], open_q[64][1024];
static uint64_t gpu_clock;
static void replay(int s) {
    static uintptr_t act_pool; static uint32_t act_idx; static bool act;
    for (int k = 0; k < streams[s].n; k++) {
        Ev *e = &streams[s].ev[k];
        switch (e->ev) {
        case EV_RESET: for (uint32_t i = e->idx; i < e->idx + e->n; i++) { result[e->pool][i] = 0; written[e->pool][i] = false; } break;
        case EV_BEGIN: if (act || written[e->pool][e->idx]) exit(11); act = true; act_pool = e->pool; act_idx = e->idx; result[e->pool][e->idx] = 0; break;
        case EV_END: if (!act || act_pool != e->pool || act_idx != e->idx) exit(12); act = false; written[e->pool][e->idx] = true; break;
        case EV_DRAW: if (act) result[act_pool][act_idx] += e->samples; else exit(13); break;  /* every draw is measured */
        case EV_TS: result[e->pool][e->idx] = ++gpu_clock; written[e->pool][e->idx] = true; break;
        }
    }
}
VKAPI_ATTR VkResult VKAPI_CALL vkGetQueryPoolResults(VkDevice d, VkQueryPool p, uint32_t first, uint32_t n, size_t size, void *data,
                                                      VkDeviceSize stride, VkQueryResultFlags f) {
    (void)d; (void)f; (void)stride;
    if (size < (size_t)n * 8) exit(14);
    for (uint32_t i = 0; i < n; i++) { if (!written[(uintptr_t)p][first + i]) exit(15); ((uint64_t *)data)[i] = result[(uintptr_t)p][first + i]; }
    return VK_SUCCESS;
}

%(cq)s
%(pace)s
%(segs)s
%(oq)s
%(api)s

/* the recording paths, as exec.c's SAMPLES_PASSED report and timestamp counter write them */
static void report(uint64_t *out) {
    Mk8Oq *o = mk8oq_ctx ? &mk8oq_ctx->oq : &mk8_oq[cur_sub];
    VkCommandBuffer qcb = vk_cmd();
    pthread_mutex_lock(&cq_lock);
    if (o->active) { vkCmdEndQuery(qcb, o->pool, mk8px_mi(MK8PX_OSEGS(o), o->n - 1)); o->active = false; }
    o->rep_out[o->nrep] = out;
    o->rep_after[o->nrep++] = o->n;
    if (mk8px_mi(MK8PX_OSEGS(o), o->n) < MK8_OQ_MAX) {
        vkCmdBeginQuery(qcb, o->pool, mk8px_mi(MK8PX_OSEGS(o), o->n), mk8_occlusion_flags);
        o->n++;
        o->dirty = mk8px_mi(MK8PX_OSEGS(o), o->n);
        o->active = true;
    }
    pthread_mutex_unlock(&cq_lock);
}
static void counter(uint64_t *out) {
    if (mk8oq_ctx) { if (mk8oq_ctx->ncounters < CQ_MAX) mk8oq_ctx->counters[mk8oq_ctx->ncounters++] = out; }
    else mk8px_prev_out = out;
    VkCommandBuffer cb = vk_cmd();
    CounterQ *q = mk8oq_ctx ? &mk8oq_ctx->ts : &cq[cur_sub];
    pthread_mutex_lock(&cq_lock);
    if (q->pool && q->n < CQ_MAX) { vkCmdWriteTimestamp2(cb, 0, q->pool, mk8px_mi(MK8PX_TSEGS(q), q->n)); q->out[q->n++] = out; }
    pthread_mutex_unlock(&cq_lock);
}
static void draw(uint64_t samples) { emit((Ev){EV_DRAW, 0, 0, 0, samples}); }

/* a frame's list: draws, reports and counters, in list order */
#define N 600
#define K 4
typedef struct { int op; uint64_t samples; } Item;  /* op 0 draw, 1 report, 2 counter */
static Item items[N];
static uint64_t outs[N][2], expect[N];
static int cut[K + 1];
static void run_items(int from, int to) {
    for (int i = from; i < to; i++) {
        if (items[i].op == 0) draw(items[i].samples);
        else if (items[i].op == 1) report(outs[i]);
        else counter(outs[i]);
    }
}
static void *worker(void *arg) {
    int c = (int)(intptr_t)arg;
    cur_stream = 1 + c;
    mk8oq_px_enter(c);
    run_items(cut[c], cut[c + 1]);
    mk8oq_px_leave();
    return NULL;
}
int main(void) {
    for (int round = 0; round < 50; round++) {
        memset(streams, 0, sizeof streams); memset(outs, 0, sizeof outs);
        memset(mk8_oq, 0, sizeof mk8_oq); memset(cq, 0, sizeof cq); mk8_samples_total = 0;
        for (int s = 0; s < SUBS; s++) { mk8px_segs_reset(&mk8px_oseg[s]); mk8px_segs_reset(&mk8px_tseg[s]); mk8px_slot_phases[s] = 0; }
        srand(round * 7919 + 1);
        uint64_t sum = 0;
        for (int i = 0; i < N; i++) {
            int r = rand() %% 20;  /* (about 30 counters: within the slot's CQ_MAX timestamps) */
            items[i].op = i == 0 ? 1 : r < 14 ? 0 : r < 19 ? 1 : 2;
            items[i].samples = 1 + rand() %% 1000;
            if (items[i].op == 0) sum += items[i].samples;
            if (items[i].op == 1) expect[i] = sum;
        }
        /* the slot: its own pools (as vk_cmd's slot setup) */
        cur_stream = 0;
        static VkQueryPool opool, tpool;  /* (made once, as the slot's pools are) */
        if (!opool) { vkCreateQueryPool(0, 0, 0, &opool); vkCreateQueryPool(0, 0, 0, &tpool); }
        mk8_oq[0].pool = opool; cq[0].pool = tpool;
        vkCmdResetQueryPool(vk_cmd(), mk8_oq[0].pool, 0, MK8_OQ_MAX); vkCmdResetQueryPool(vk_cmd(), cq[0].pool, 0, CQ_MAX);
        /* serial head, the phase (K chunks on K threads), serial tail */
        int head = 40 + rand() %% 40, tail = N - 40 - rand() %% 40;
        run_items(0, head);
        for (int c = 0; c <= K; c++) cut[c] = head + (tail - head) * c / K + (c && c < K ? rand() %% 20 - 10 : 0);
        mk8oq_px_begin(K);
        pthread_t th[K];
        for (int c = 0; c < K; c++) pthread_create(&th[c], NULL, worker, (void *)(intptr_t)c);
        for (int c = 0; c < K; c++) pthread_join(th[c], NULL);
        cur_stream = 15;
        mk8oq_px_end();
        run_items(tail, N);
        /* the submission ends (vk_submit_extra), the GPU runs the streams in order, the slot resolves */
        Mk8Oq *o = &mk8_oq[0];
        if (o->active) { vkCmdEndQuery(vk_cmd(), o->pool, mk8px_mi(MK8PX_OSEGS(o), o->n - 1)); o->active = false; }
        replay(0); for (int c = 1; c <= K; c++) replay(c); replay(15);
        uint64_t t[CQ_MAX];
        int nts = (int)cq[0].n;
        if (!mk8px_gather(&mk8px_tseg[0], cq[0].pool, cq[0].n, t)) return 20;
        pthread_mutex_lock(&cq_lock);
        mk8_oq_resolve(o);
        pthread_mutex_unlock(&cq_lock);
        for (int i = 0; i < N; i++)
            if (items[i].op == 1 && outs[i][0] != expect[i]) { printf("round %%d item %%d: %%llu, serial %%llu\n", round, i,
                (unsigned long long)outs[i][0], (unsigned long long)expect[i]); return 21; }
        /* timestamps: GPU order is list order, and the slot's outs follow it */
        int k = 0;
        for (int i = 0; i < N && k < nts; i++) if (items[i].op == 2) {
            if (cq[0].out[k] != outs[i]) return 22;
            if (k && t[k] <= t[k - 1]) return 23;
            k++;
        }
        if (mk8px_prev_out && items[N - 1].op != 2) { /* pacing order: the last counter of the list */
            int last = -1; for (int i = 0; i < N; i++) if (items[i].op == 2) last = i;
            if (last >= 0 && mk8px_prev_out != outs[last]) return 24;
        }
    }
    return 0;
}
'''


@unittest.skipUnless(DEFAULT_COMPILER.is_file() and (UPSTREAM/'runtime/nvn/vulkan/exec.c').is_file() and has_headers(),
                     'Native compiler, upstream sources and Vulkan headers required')
class PxOcclusionTests(unittest.TestCase):
    def test_chunks_resolve_as_serial(self):
        from host import prepare_host_sources
        with tempfile.TemporaryDirectory() as folder:
            runtime = prepare_host_sources(UPSTREAM, Path(folder)/'out')
            text = (runtime/'nvn/vulkan/exec.c').read_text(encoding='utf-8')
            parts = {
                'cq': between(text, '#define CQ_MAX 64', 'static bool cq_calibrated;'),
                'pace': between(text, 'static uint64_t pace_end_counter(', '\n}\n', True),
                'segs': between(text, '// MK8 (toolchain/px_occlusion.py): a slot\'s queries as ordinal ranges', 'static void cq_resolve(int i)'),
                'oq': between(text, '#define MK8_OQ_MAX', 'static void mk8_oq_resolve_done('),
                'api': between(text, '// MK8 (toolchain/px_occlusion.py): the phase API', '#include "mk8_parallel_record.inc"'),
            }
            parts['cq'] = parts['cq'].replace('static uint64_t ns_to_gpu_ticks', 'static __attribute__((unused)) uint64_t ns_to_gpu_ticks')
            c = Path(folder)/'occ.c'
            exe = Path(folder)/'occ'
            c.write_text(HARNESS % parts, encoding='utf-8')
            flags = [f'-I{d}' for d in include_dirs() if (d/'vulkan/vulkan.h').is_file()]
            build = subprocess.run([str(DEFAULT_COMPILER), '-std=gnu11', '-O1', '-pthread', '-Wno-unused-function', *flags,
                                    str(c), '-o', str(exe)], capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr[-4000:])
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=120)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


if __name__ == '__main__':
    unittest.main()

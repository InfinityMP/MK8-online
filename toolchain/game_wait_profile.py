"""MK8_GAME_WAITS=1: log where the game's render thread waits for the translation thread or the GPU.

With asynchronous translation (toolchain/async_submit.py) the game thread blocks in three places: nvnSyncWait waits
for the translation to reach the fence and then for the GPU, and a present waits while more than MK8_ASYNC_AHEAD
presents are queued. Every two seconds the totals are logged as "[mk8:waits]", so a run shows whether frames are
limited by the translation thread, the GPU or the game itself.
"""

COUNTERS = '''// MK8 (toolchain/game_wait_profile.py): game-thread waits, logged every 2 s with MK8_GAME_WAITS=1
static int mk8_gw_on = -1;
static uint64_t mk8_gw_t0, mk8_gw_q, mk8_gw_gpu, mk8_gw_present, mk8_gw_nq, mk8_gw_ngpu, mk8_gw_npresent;
static uint64_t mk8_gw_now(void) { struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts); return (uint64_t)ts.tv_sec * 1000000000ull + (uint64_t)ts.tv_nsec; }
static bool mk8_gw(void) {
    if (mk8_gw_on < 0) { const char *e = getenv("MK8_GAME_WAITS"); mk8_gw_on = e && atoi(e) != 0; }
    return mk8_gw_on;
}
static void mk8_gw_report(void) {
    uint64_t now = mk8_gw_now();
    if (!mk8_gw_t0) { mk8_gw_t0 = now; return; }
    if (now - mk8_gw_t0 < 2000000000ull) return;
    LOG("[mk8:waits] %.2f s: translation %.0f ms (%llu), gpu %.0f ms (%llu), present ahead %.0f ms (%llu)\\n",
        (now - mk8_gw_t0) / 1e9, mk8_gw_q / 1e6, (unsigned long long)mk8_gw_nq, mk8_gw_gpu / 1e6,
        (unsigned long long)mk8_gw_ngpu, mk8_gw_present / 1e6, (unsigned long long)mk8_gw_npresent);
    mk8_gw_t0 = now;
    mk8_gw_q = mk8_gw_gpu = mk8_gw_present = mk8_gw_nq = mk8_gw_ngpu = mk8_gw_npresent = 0;
}

'''

SYNC_OLD = '''        if (flush || whole) mk8_q_drain();
        else mk8_q_wait(sync_of(A(0))->mk8_ticket);
    }
    if (flush) renderer_flush();
    else if (whole) renderer_sync();
    else renderer_wait_seq(sync_of(A(0))->seq);  // only the submission that holds this fence
'''

SYNC_NEW = '''        uint64_t gw0 = mk8_gw() ? mk8_gw_now() : 0;
        if (flush || whole) mk8_q_drain();
        else mk8_q_wait(sync_of(A(0))->mk8_ticket);
        if (gw0) { mk8_gw_q += mk8_gw_now() - gw0; mk8_gw_nq++; }
    }
    uint64_t gw1 = mk8_gw() ? mk8_gw_now() : 0;
    if (flush) renderer_flush();
    else if (whole) renderer_sync();
    else renderer_wait_seq(sync_of(A(0))->seq);  // only the submission that holds this fence
    if (gw1) { mk8_gw_gpu += mk8_gw_now() - gw1; mk8_gw_ngpu++; }
'''

PRESENT_OLD = '''            pthread_mutex_lock(&mk8_q_lock);
            while (mk8_q_presents > ahead) pthread_cond_wait(&mk8_q_cond, &mk8_q_lock);
            pthread_mutex_unlock(&mk8_q_lock);
'''

PRESENT_NEW = '''            uint64_t gw0 = mk8_gw() ? mk8_gw_now() : 0;
            pthread_mutex_lock(&mk8_q_lock);
            while (mk8_q_presents > ahead) pthread_cond_wait(&mk8_q_cond, &mk8_q_lock);
            pthread_mutex_unlock(&mk8_q_lock);
            if (gw0) { mk8_gw_present += mk8_gw_now() - gw0; mk8_gw_npresent++; mk8_gw_report(); }
'''

BOUNDARY = 'static int mk8_q_presents;'


def prepare(runtime):
    path = runtime/'nvn/objects.c'
    text = path.read_text(encoding='utf-8')
    for old in (SYNC_OLD, PRESENT_OLD, BOUNDARY):
        if text.count(old) != 1:
            raise ValueError(f'Game wait profile boundary changed: {old.strip()[:80]}')
    text = text.replace(SYNC_OLD, SYNC_NEW).replace(PRESENT_OLD, PRESENT_NEW).replace(BOUNDARY, COUNTERS + BOUNDARY)
    path.write_text(text, encoding='utf-8')

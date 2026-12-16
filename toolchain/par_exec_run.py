"""Parallel command translation, step 2 (MK8_PX_RUN=1 with MK8_PAR_EXEC=K): the chunks run on K threads.

The pre-pass (par_exec_check.py) cuts the frame's top-level list into K chunks and predicts each chunk's start state.
Chunks 0..K-2 run on worker threads, the last on the translation thread itself (so its end state is the state the
next list continues from). Each chunk records its own parallel-record segments (mk8r, thread-local current segment);
after the join their order is put together chunk by chunk, so the submission's command buffers keep the list order.

Inline uniform updates (CMD_UPDATE_UNIFORM_BUFFER, ~150 per eight-player frame) are not written to guest memory while
the chunks run: guest_copy lays every update before the copying thread's position over its copy (in list order), and
the main thread writes all of them in order after the join. Frames with commands that need the serial order across
chunks (compute dispatches, buffer copies/clears, fences, counter reports other than samples-passed, aliases) run
serially as before. Needs the thread-safe textures/transient/thread-local statics patches (applied before this one).
"""

# ---------------------------------------------------------------- before guest_copy: overlay state and the overlay
OVERLAY = r'''
// MK8 (toolchain/par_exec_run.py): inline uniform updates while chunks translate in parallel
#define MK8PX_MAXUPD 8192
static struct { uint64_t addr, size; const void *data; } mk8px_upd[MK8PX_MAXUPD];
static uint32_t mk8px_nupd;
static uint64_t mk8px_upd_pages[1024];  // (page bucket bits of every update this frame: a quick no)
static _Thread_local bool mk8px_in_phase, mk8px_single;
static _Thread_local uint32_t mk8px_upd_pos;  // (updates before this thread's position in the list)
static void mk8px_overlay(uint64_t addr, uint64_t size, void *dst) {
    if (!mk8px_in_phase || !mk8px_upd_pos || !size || !dst) return;
    bool any = false;
    for (uint64_t pg = addr >> 12, last = (addr + size - 1) >> 12, n = 0; pg <= last && n < 65536; pg++, n++)
        if (mk8px_upd_pages[(pg & 0xFFFF) >> 6] & (1ull << (pg & 63))) { any = true; break; }
    if (!any) return;
    for (uint32_t i = 0; i < mk8px_upd_pos; i++) {
        uint64_t a = mk8px_upd[i].addr, e = a + mk8px_upd[i].size;
        if (e <= addr || a >= addr + size) continue;
        uint64_t lo = a > addr ? a : addr, hi = e < addr + size ? e : addr + size;
        memcpy((uint8_t *)dst + (lo - addr), (const uint8_t *)mk8px_upd[i].data + (lo - a), hi - lo);
    }
}
'''
GUEST_COPY = 'static VkSpan guest_copy(uint64_t addr, uint64_t size) {\n'
COPY = '    VkSpan s = vk_transient_copy((const void *)(uintptr_t)addr, size, 256);\n'
COPY_NEW = COPY + '    mk8px_overlay(addr, size, s.ptr);  // MK8 (toolchain/par_exec_run.py)\n'

# ---------------------------------------------------------------- exec_list: one top-level record; deferred updates
LOOP = '        CmdRec *r = (CmdRec *)(uintptr_t)p;\n        void *x = r->extra;\n'
LOOP_NEW = ('        if (depth == 0 && mk8px_single && guard > 0) return;  // MK8 (toolchain/par_exec_run.py): one record\n'
            + LOOP)
UPDATE = '            if (gpu_read_pending(r->x[0] + r->x[2], r->x[3])) { wait_why = "uniform update under recorded draws";'
UPDATE_NEW = ('            if (mk8px_in_phase) { mk8px_upd_pos++; mk8_uw_note(r->x[0] + r->x[2], r->x[3]); break; }  // MK8 (par_exec_run.py)\n'
              + UPDATE)

# ---------------------------------------------------------------- before backend_execute: collection and the run
RUN = r'''
// MK8 (toolchain/par_exec_run.py): the chunks on threads
static int mk8px_run_on = -1;
static bool mk8px_run_wanted(void) {
    if (mk8px_run_on < 0) {
        const char *e = getenv("MK8_PX_RUN");
        mk8px_run_on = e && atoi(e) != 0;
        if (mk8px_run_on) LOG("[mk8] parallel translation: on\n");
    }
    return mk8px_run_on;
}
static const char *mk8px_serial_why;  // (this frame must run serially: the first reason)
static uint64_t mk8px_why_n[9], mk8px_cw_cleared, mk8px_gsubs;
static const char *mk8px_why_name[9] = {"dispatch / compute results pending", "buffer copy/clear", "fence", "counter report", "aliases", "too many updates",
                                        "update under recorded draws", "heap import grows", "no cut"};
static void mk8px_serial(int why) {
    if (!mk8px_serial_why) { mk8px_serial_why = mk8px_why_name[why]; mk8px_why_n[why]++; }
}
static int mk8px_disp_first = -1, mk8px_disp_last = -1;
static void mk8px_collect_reset(void) {
    mk8px_disp_first = mk8px_disp_last = -1;
    mk8px_nupd = 0;
    memset(mk8px_upd_pages, 0, sizeof mk8px_upd_pages);
    mk8px_serial_why = NULL;
    if (naliases) mk8px_serial(4);
}
static uint32_t mk8px_collected(void) { return mk8px_nupd; }
static void mk8px_collect(const CmdRec *r) {
    switch (r->op) {
    case CMD_UPDATE_UNIFORM_BUFFER: {
        uint64_t addr = r->x[0] + r->x[2], size = r->x[3];
        if (mk8px_nupd >= MK8PX_MAXUPD) { mk8px_serial(5); break; }
        if (gpu_read_pending(addr, size)) mk8px_serial(6);
        mk8px_upd[mk8px_nupd++] = (typeof(mk8px_upd[0])){addr, size, r->extra};
        for (uint64_t pg = addr >> 12, last = size ? (addr + size - 1) >> 12 : pg, n = 0; pg <= last && n < 65536; pg++, n++)
            mk8px_upd_pages[(pg & 0xFFFF) >> 6] |= 1ull << (pg & 63);
        break;
    }
    case CMD_DISPATCH: case CMD_DISPATCH_INDIRECT:
        mk8px_serial(0);
        if (mk8px_disp_first < 0) mk8px_disp_first = mk8px_walk_unit;
        mk8px_disp_last = mk8px_walk_unit;
        break;
    case CMD_COPY_BUFFER_TO_BUFFER: case CMD_CLEAR_BUFFER: case CMD_COPY_TEXTURE_TO_BUFFER: mk8px_serial(1); break;
    case CMD_FENCE_SYNC: mk8px_serial(2); break;
    default: break;
    }
}

extern void mk8_tex_set_threaded(bool on);
extern void mk8_transient_set_threaded(bool on);
void mk8px_tls_capture(void);  // (px_thread_state.py: thread-local execution state carried over frames)
void mk8px_tls_seed(void);
bool mk8px_tls_safe(void);
static pthread_mutex_t mk8px_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t mk8px_go = PTHREAD_COND_INITIALIZER, mk8px_done = PTHREAD_COND_INITIALIZER;
static uint64_t mk8px_gen;
static int mk8px_pending, mk8px_nthreads;
static uint64_t mk8px_gen0[MK8PX_MAXK];
static int mk8px_base, mk8px_glast;  // (the running group: chunks base..glast, glast on the translation thread)
static ExecState mk8px_start;  // (chunk 0's state: the list's start)
static int mk8px_lorder[MK8PX_MAXK][MK8R_MAXSEG], mk8px_nlorder[MK8PX_MAXK];
static uint64_t mk8px_par, mk8px_ser, mk8px_cns[MK8PX_MAXK], mk8px_phase_ns, mk8px_t0;

static pthread_mutex_t mk8px_ser_lock = PTHREAD_MUTEX_INITIALIZER;
static int mk8px_serialize = -1;  // (MK8_PX_SERIALIZE=1: chunks on their threads but one at a time: a race test)
static void mk8px_exec_chunk_(int c, bool worker);
static void mk8px_exec_chunk(int c, bool worker) {
    if (mk8px_serialize < 0) { const char *e = getenv("MK8_PX_SERIALIZE"); mk8px_serialize = e && atoi(e) != 0; }
    if (mk8px_serialize) pthread_mutex_lock(&mk8px_ser_lock);
    mk8px_exec_chunk_(c, worker);
    if (mk8px_serialize) pthread_mutex_unlock(&mk8px_ser_lock);
}
static void mk8px_exec_chunk_(int c, bool worker) {
    uint64_t t0 = SDL_GetTicksNS();
    int nchunks = mk8px_ncut + 1;
    int from = c == 0 ? 0 : mk8px_cut_unit[c - 1], to = c + 1 < nchunks ? mk8px_cut_unit[c] : mk8px_nunits;
    const ExecState *s0 = c == 0 ? &mk8px_start : &mk8px_cuts[c - 1].s;
    if (worker) {
        mk8px_tls_seed();
        st = *s0;
        mk8_rt_retain(&st.rt); mk8_descriptor_retain(st.tpool); mk8_descriptor_retain(st.spool);
    } else {
        mk8px_tls_seed();  // (the translation thread: its own references move to the planned state)
        RtState old_rt = st.rt; NvnDescPool *old_t = st.tpool, *old_s = st.spool;
        st = *s0;
        mk8_rt_retain(&st.rt); mk8_descriptor_retain(st.tpool); mk8_descriptor_retain(st.spool);
        mk8_rt_release(&old_rt); mk8_descriptor_release(old_t); mk8_descriptor_release(old_s);
    }
    st.rt_dirty = true;
    // (pipe_key_cached is per thread, keyed by the state's address and revision: a revision this thread may have seen
    // for another state must not come back. Every chunk start takes a revision range of its own.)
    static uint64_t px_rev;
    st.pipe_revision += __atomic_add_fetch(&px_rev, 1, __ATOMIC_RELAXED) << 40;
    ss_forget();
    mk8px_in_phase = true;
    mk8px_upd_pos = c == 0 ? 0 : mk8px_cuts[c - 1].upd;
    mk8r_lorder = mk8px_lorder[c];
    mk8r_nlorder = 0;
    if (mk8r_state > 0) mk8r_open(cur_sub, false);
    mk8oq_px_enter(c - mk8px_base);  // (index within the group)
    for (int i = from; i < to; i++) {
        const Mk8pxUnit *u = &mk8px_units[i];
        if (u->call != ~0u) {
            uint64_t h = ((const uint64_t *)u->rec->extra)[u->call];
            if (h) exec_list(h, 1);
        } else if (u->rec->op != CMD_JUMP && u->rec->op != CMD_END) {
            mk8px_single = true;
            exec_list((uint64_t)(uintptr_t)u->rec, 0);
            mk8px_single = false;
        }
    }
    vk_end_pass();
    mk8oq_px_leave();
    if (mk8r_state > 0 && mk8r_cur) { mk8r_close(mk8r_cur); mk8r_cur = NULL; }
    mk8px_nlorder[c] = mk8r_nlorder;
    mk8r_lorder = NULL;
    mk8px_in_phase = false;
    if (worker) { mk8_rt_release(&st.rt); mk8_descriptor_release(st.tpool); mk8_descriptor_release(st.spool); st.tpool = st.spool = NULL; memset(&st.rt, 0, sizeof st.rt); }
    mk8px_cns[c] += SDL_GetTicksNS() - t0;
}
static void *mk8px_worker(void *arg) {
    int c = (int)(intptr_t)arg;
    char name[16]; snprintf(name, sizeof name, "mk8-px%d", c);
    (void)name;  // (pthread_setname_np needs _GNU_SOURCE here)
    pthread_mutex_lock(&mk8px_lock);
    uint64_t seen = mk8px_gen0[c];  // (the phase count when it was made: it waits for the next one)
    for (;;) {
        while (mk8px_gen == seen) pthread_cond_wait(&mk8px_go, &mk8px_lock);
        seen = mk8px_gen;
        int ch = mk8px_base + c;
        bool mine = ch < mk8px_glast;  // (a group's chunks on workers, its last one on the translation thread)
        pthread_mutex_unlock(&mk8px_lock);
        if (mine) mk8px_exec_chunk(ch, true);
        pthread_mutex_lock(&mk8px_lock);
        if (mine && --mk8px_pending == 0) pthread_cond_broadcast(&mk8px_done);
    }
    return NULL;
}
static void mk8px_tick(void) {
    uint64_t t1 = SDL_GetTicksNS();
    if (!mk8px_t0) mk8px_t0 = t1;
    if (t1 - mk8px_t0 >= 5000000000ull) {
        char line[256]; size_t n = 0;
        for (int c = 0; c <= mk8px_ncut && n < sizeof line - 16; c++)
            n += (size_t)snprintf(line + n, sizeof line - n, " %.2f", mk8px_par ? mk8px_cns[c] / 1e6 / mk8px_par : 0.0);
        char why[256]; size_t m = 0; why[0] = 0;
        for (int i = 0; i < 9 && m < sizeof why - 40; i++)
            if (mk8px_why_n[i]) m += (size_t)snprintf(why + m, sizeof why - m, " %s %llu", mk8px_why_name[i], (unsigned long long)mk8px_why_n[i]);
        LOG("[mk8:px] last frame: dispatches in units %d..%d of %d, cuts at units %d %d %d; compute marks cleared %llu, group submits %llu\n", mk8px_disp_first, mk8px_disp_last,
            mk8px_nunits, mk8px_ncut > 0 ? mk8px_cut_unit[0] : -1, mk8px_ncut > 1 ? mk8px_cut_unit[1] : -1, mk8px_ncut > 2 ? mk8px_cut_unit[2] : -1, (unsigned long long)mk8px_cw_cleared, (unsigned long long)mk8px_gsubs);
        LOG("[mk8:px] %llu frames parallel, %llu serial (%s ); phase %.2f ms/frame, chunks (ms/frame):%s\n",
            (unsigned long long)mk8px_par, (unsigned long long)mk8px_ser, m ? why : " -",
            mk8px_par ? mk8px_phase_ns / 1e6 / mk8px_par : 0.0, line);
        mk8px_par = mk8px_ser = mk8px_phase_ns = 0;
        memset(mk8px_cns, 0, sizeof mk8px_cns);
        memset(mk8px_why_n, 0, sizeof mk8px_why_n);
        mk8px_t0 = t1;
    }
}
static bool mk8px_run(uint64_t handle) {
    (void)handle;
    if (!mk8px_run_wanted()) return false;
    if (mk8px_ncut < 1) { mk8px_why_n[8]++; mk8px_ser++; mk8px_tick(); return false; }
    // compute results pending since an earlier submission the GPU has finished: they are in guest memory now
    if (!mk8px_serial_why && mk8_cw_any && mk8px_cw_seq && vk_completed_seq() >= mk8px_cw_seq) { mk8_cw_clear(); mk8px_cw_cleared++; }
    if (!mk8px_serial_why && !mk8px_tls_safe()) mk8px_serial(naliases ? 4 : mk8_cw_any ? 0 : 7);
    if (mk8px_serial_why) { mk8px_ser++; mk8px_tick(); return false; }
    uint64_t t0 = SDL_GetTicksNS();
    int nch = mk8px_ncut + 1, kk = mk8px_k < 2 ? 2 : mk8px_k;
    int nw = kk - 1 < mk8px_ncut ? kk - 1 : mk8px_ncut;
    while (mk8px_nthreads < nw) {
        pthread_t t;
        mk8px_gen0[mk8px_nthreads] = mk8px_gen;  // (this thread's lock: the phase starts after)
        if (pthread_create(&t, NULL, mk8px_worker, (void *)(intptr_t)mk8px_nthreads)) FATAL("[mk8] parallel translation: no thread\n");
        pthread_detach(t);
        mk8px_nthreads++;
    }
    uint32_t written = 0;
    for (int base = 0; base < nch; base += kk) {
        int last = base + kk - 1 < nch - 1 ? base + kk - 1 : nch - 1;
        if (base > 0) { MK8FL_NOTE(); renderer_submit(); mk8px_gsubs++; }  // (the GPU starts on the groups before)
        vk_cmd();  // (the submission's main buffer begun on this thread)
        vk_end_pass();
        mk8oq_px_begin(last - base + 1);  // (px_occlusion.py: chunk pools reset in the main stream)
        if (mk8r_state > 0 && mk8r_cur) { mk8r_close(mk8r_cur); mk8r_cur = NULL; }
        if (base == 0) { mk8px_start = st; mk8px_tls_capture(); }
        mk8_tex_set_threaded(true);
        mk8_transient_set_threaded(true);
        atomic_store(&mk8px_phase_live, 1);
        pthread_mutex_lock(&mk8px_lock);
        mk8px_base = base;
        mk8px_glast = last;
        mk8px_pending = last - base;
        mk8px_gen++;
        pthread_cond_broadcast(&mk8px_go);
        pthread_mutex_unlock(&mk8px_lock);
        mk8px_exec_chunk(last, false);
        pthread_mutex_lock(&mk8px_lock);
        while (mk8px_pending) pthread_cond_wait(&mk8px_done, &mk8px_lock);
        pthread_mutex_unlock(&mk8px_lock);
        atomic_store(&mk8px_phase_live, 0);
        mk8_transient_set_threaded(false);
        mk8_tex_set_threaded(false);
        // the segments in list order, then the group's updates in list order
        int slot = cur_sub;
        for (int c = base; c <= last; c++)
            for (int i = 0; i < mk8px_nlorder[c]; i++) mk8r_order[slot][mk8r_norder[slot]++] = mk8px_lorder[c][i];
        if (mk8r_state > 0) mk8r_open(cur_sub, mk8r_direct_mode);
        mk8oq_px_end();  // (queries and reports merged in chunk order, the slot's query reopened)
        uint32_t end = last < nch - 1 ? mk8px_cuts[last].upd : mk8px_nupd;
        for (; written < end && written < mk8px_nupd; written++) {
            memcpy((void *)(uintptr_t)mk8px_upd[written].addr, mk8px_upd[written].data, mk8px_upd[written].size);
            mk8_uw_note(mk8px_upd[written].addr, mk8px_upd[written].size);
        }
    }
    mk8px_par++;
    { static int logged; if (logged++ < 3) LOG("[mk8:px] phase done on thread %lu: slot %d, cur %p, main begun %d\n",
        (unsigned long)pthread_self(), cur_sub, (void *)mk8r_cur, (int)subs[cur_sub].main_begun); }
    mk8px_phase_ns += SDL_GetTicksNS() - t0;
    mk8px_tick();
    return true;
}

'''
BACKEND = 'void backend_execute(uint64_t handle) {\n'
EXEC = '    exec_list(handle, 0);\n'
EXEC_NEW = '    if (!mk8px_run(handle)) exec_list(handle, 0);  // MK8 (toolchain/par_exec_run.py)\n'

# ---------------------------------------------------------------- parallel record: segments per chunk, in order
INC_REPL = [
    ('    if (!mk8r_cur) FATAL("[mk8] parallel record: a command after its submission ended\\n");\n',
     '    if (!mk8r_cur) FATAL("[mk8] parallel record: a command after its submission ended (thread %lu, slot %d, main begun %d, seq %llu/%llu)\\n",\n'
     '                         (unsigned long)pthread_self(), cur_sub, (int)subs[cur_sub].main_begun,\n'
     '                         (unsigned long long)subs[cur_sub].seq, (unsigned long long)submit_seq);\n'),
    ('static Mk8rSeg *mk8r_cur;\n',
     'static _Thread_local Mk8rSeg *mk8r_cur;  // MK8 (par_exec_run.py): per translating thread\n'
     'static int mk8r_order[SUBS][MK8R_MAXSEG], mk8r_norder[SUBS];  // (the submission order of the segments)\n'
     'static _Thread_local int *mk8r_lorder, mk8r_nlorder;  // (a parallel chunk\'s own order, joined after)\n'),
    ('    if (mk8r_nseg[slot] >= MK8R_MAXSEG) FATAL("[mk8] parallel record: segments exhausted\\n");\n'
     '    Mk8rSeg *g = &mk8r_segs[slot][mk8r_nseg[slot]++];\n',
     '    int idx = __atomic_fetch_add(&mk8r_nseg[slot], 1, __ATOMIC_RELAXED);\n'
     '    if (idx >= MK8R_MAXSEG) FATAL("[mk8] parallel record: segments exhausted\\n");\n'
     '    Mk8rSeg *g = &mk8r_segs[slot][idx];\n'
     '    if (mk8r_lorder) mk8r_lorder[mk8r_nlorder++] = idx;\n'
     '    else mk8r_order[slot][mk8r_norder[slot]++] = idx;\n'),
    ('    g->serial = ++mk8r_serial;\n', '    g->serial = __atomic_add_fetch(&mk8r_serial, 1, __ATOMIC_RELAXED);\n'),
    ('    for (int i = 0; i < mk8r_nseg[slot]; i++) {\n        Mk8rSeg *g = &mk8r_segs[slot][i];\n',
     '    for (int i = 0; i < mk8r_norder[slot]; i++) {\n        Mk8rSeg *g = &mk8r_segs[slot][mk8r_order[slot][i]];\n'),
    ('        for (int i = 0; i < mk8r_nseg[j.slot]; i++)\n', '        for (int i = 0; i < mk8r_norder[j.slot]; i++)\n'),
    ('.commandBuffer = mk8r_segs[j.slot][i].cb};', '.commandBuffer = mk8r_segs[j.slot][mk8r_order[j.slot][i]].cb};'),
    ('    mk8r_nseg[slot] = 0;\n', '    mk8r_nseg[slot] = 0;\n    mk8r_norder[slot] = 0;\n'),
    ('    mk8r_blk_free(mk8r_set_first[slot]);\n    mk8r_set_first[slot] = mk8r_set_last[slot] = NULL;\n',
     '    mk8r_blk_free(mk8r_set_first[slot]);\n    mk8r_set_first[slot] = mk8r_set_last[slot] = NULL;\n    __atomic_add_fetch(&mk8r_set_gen[slot], 1, __ATOMIC_RELEASE);  // (par_exec_run.py: threads\' blocks dropped)\n'),
    ('static Mk8rSet *mk8r_vring[64];\nstatic unsigned mk8r_vnext;\n',
     'static _Thread_local Mk8rSet *mk8r_vring[64];\nstatic _Thread_local unsigned mk8r_vnext;\n'),
    ('static void *mk8r_set_mem(int slot, size_t size) {\n    size = (size + 15) & ~(size_t)15;\n',
     'static pthread_mutex_t mk8r_setmem_lock = PTHREAD_MUTEX_INITIALIZER;\n'
     'static void *mk8r_set_mem_locked(int slot, size_t size);\n'
     '// (each thread fills a block of its own: blocks are linked into the slot under the lock, filled without it;\n'
     '// a slot reset bumps its generation, which drops every thread\'s block)\n'
     'static uint64_t mk8r_set_gen[SUBS];\n'
     'static _Thread_local Mk8rBlk *mk8r_tl_blk[SUBS];\n'
     'static _Thread_local uint64_t mk8r_tl_gen[SUBS];\n'
     'static void *mk8r_set_mem(int slot, size_t size) {\n'
     '    size = (size + 15) & ~(size_t)15;\n'
     '    uint64_t gen = __atomic_load_n(&mk8r_set_gen[slot], __ATOMIC_ACQUIRE);\n'
     '    Mk8rBlk *b = mk8r_tl_blk[slot];\n'
     '    if (!b || mk8r_tl_gen[slot] != gen || b->used + size > MK8R_BLK) {\n'
     '        b = mk8r_blk_new();\n'
     '        pthread_mutex_lock(&mk8r_setmem_lock);\n'
     '        if (mk8r_set_last[slot]) mk8r_set_last[slot]->next = b; else mk8r_set_first[slot] = b;\n'
     '        mk8r_set_last[slot] = b;\n'
     '        pthread_mutex_unlock(&mk8r_setmem_lock);\n'
     '        mk8r_tl_blk[slot] = b;\n'
     '        mk8r_tl_gen[slot] = gen;\n'
     '    }\n'
     '    void *p = b->data + b->used;\n'
     '    b->used += (uint32_t)size;\n'
     '    return p;\n'
     '}\n'
     'static void *mk8r_set_mem_locked(int slot, size_t size) {\n    size = (size + 15) & ~(size_t)15;\n'),
]


CHUNK = '    if (!mk8_chunk_size || ++mk8_chunk_count < (unsigned)mk8_chunk_size) return;\n'
CHUNK_NEW = '    if (mk8px_in_phase) return;  // MK8 (par_exec_run.py): no submission while chunks run in parallel\n' + CHUNK


ALLOC = 'VkDescriptorSet vk_alloc_set(VkDescriptorSetLayout layout) {\n'
ALLOC_NEW = (
    '// MK8 (toolchain/par_exec_run.py): the submission\'s descriptor pools are shared by the translating threads\n'
    'static pthread_mutex_t mk8px_alloc_lock = PTHREAD_MUTEX_INITIALIZER;\n'
    'static VkDescriptorSet vk_alloc_set_locked(VkDescriptorSetLayout layout);\n'
    'VkDescriptorSet vk_alloc_set(VkDescriptorSetLayout layout) {\n'
    '    pthread_mutex_lock(&mk8px_alloc_lock);\n'
    '    VkDescriptorSet ds = vk_alloc_set_locked(layout);\n'
    '    pthread_mutex_unlock(&mk8px_alloc_lock);\n'
    '    return ds;\n'
    '}\n'
    'static VkDescriptorSet vk_alloc_set_locked(VkDescriptorSetLayout layout) {\n')


SUBMIT_FN = 'void vk_submit_extra(VkSemaphore wait, VkSemaphore signal, VkCommandBuffer extra) {\n'
SUBMIT_FN_NEW = ('static _Atomic int mk8px_phase_live;  // MK8 (toolchain/par_exec_run.py): chunks are translating right now\n'
                 + SUBMIT_FN)
SUBMIT_IN = '    mk8fl_func = NULL;\n'
SUBMIT_IN_NEW = SUBMIT_IN + ('    if (atomic_load(&mk8px_phase_live))  // MK8 (toolchain/par_exec_run.py)\n'
                             '        FATAL("[mk8] parallel phase: a submission inside it (%s:%d, %s; MK8_FLUSH_CAUSES=1 names the site)\\n",\n'
                             '              mk8fl_f ? mk8fl_f : "?", mk8fl_l, wait_why ? wait_why : "-");\n')


WAIT = 'void vk_wait_seq(uint64_t seq) {\n    MK8_DP_SCOPE(MK8_DP_WAIT);\n'
WAIT_NEW = ('static _Atomic int mk8px_phase_live;\n' + WAIT +
            '    if (seq > submit_seq && atomic_load(&mk8px_phase_live))  // MK8 (par_exec_run.py): nobody can submit it now\n'
            '        FATAL("[mk8] parallel phase: a wait on the submission being recorded (%llu, %s)\\n", (unsigned long long)seq,\n'
            '              wait_why ? wait_why : "-");\n')


CW_MARK = '    mk8_cw_any = true;\n}\nstatic bool mk8_cw_pending('
CW_MARK_NEW = ('    mk8_cw_any = true;\n    mk8px_cw_seq = submit_seq + 1;  // MK8 (par_exec_run.py): the submission that writes them\n}\n'
               'static bool mk8_cw_pending(')
CW_DECL = 'static void mk8_cw_mark(uint64_t addr, uint64_t size) {\n'
CW_DECL_NEW = 'static uint64_t mk8px_cw_seq;\n' + CW_DECL


def replace(text, old, new, count=1):
    if text.count(old) != count:
        raise ValueError('par_exec_run boundary changed (%d): %s' % (text.count(old), old.strip()[:70]))
    return text.replace(old, new)


def prepare(runtime):
    inc = runtime/'nvn/vulkan/mk8_parallel_record.inc'
    text = inc.read_text(encoding='utf-8')
    for old, new in INC_REPL:
        text = replace(text, old, new, 2 if old.startswith('    for (int i = 0; i < mk8r_nseg[slot]') else 1)
    inc.write_text(text, encoding='utf-8')

    path = runtime/'nvn/vulkan/exec.c'
    text = path.read_text(encoding='utf-8')
    text = replace(text, GUEST_COPY, OVERLAY.lstrip('\n') + GUEST_COPY)
    text = replace(text, COPY, COPY_NEW)
    text = replace(text, LOOP, LOOP_NEW)
    text = replace(text, UPDATE, UPDATE_NEW)
    text = replace(text, BACKEND, RUN.lstrip('\n') + BACKEND)
    text = replace(text, EXEC, EXEC_NEW)
    text = replace(text, CHUNK, CHUNK_NEW)
    text = replace(text, ALLOC, ALLOC_NEW)
    text = replace(text, SUBMIT_FN, SUBMIT_FN_NEW)
    text = replace(text, SUBMIT_IN, SUBMIT_IN_NEW)
    text = replace(text, WAIT, WAIT_NEW)
    text = replace(text, CW_DECL, CW_DECL_NEW)
    text = replace(text, CW_MARK, CW_MARK_NEW)
    path.write_text(text, encoding='utf-8')

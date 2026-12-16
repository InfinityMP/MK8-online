"""Eight-player races: run the shader/pipeline prefetch scan on its own thread, alongside the execution of the same lists.

The translation thread scanned every submitted command list (scan_list: state tracking, program and pipeline keys,
builds started early) before executing it. In a Windows RTX 2060 eight-player race (2026-12-07) that scan took
~3.5 ms of a ~35 ms translation frame. The scan only reads its own state copy (g_shadow, copied from the executor's
state at the item's start) and starts builds; it now runs on a second thread while the translation thread executes
the same item, and the item ends only after both are done (the lists and the descriptor pools they name stay alive
as before). The shared program and pipeline tables (which can grow) are guarded by one lock, taken around program
lookups and pipeline table probes on both threads; waits for translations and compiles happen outside it.

MK8_PREFETCH_THREAD=1/0 forces it on/off; the default is on with MK8_EIGHT_PLAYERS, off otherwise (1-4 players keep
the serial scan).
"""

LOCK_OLD = 'static pthread_mutex_t g_wait_lock = PTHREAD_MUTEX_INITIALIZER;'
LOCK_NEW = (LOCK_OLD + '\n'
            '// MK8 (toolchain/prefetch_thread.py): program / pipeline / compute tables, shared with the prefetch scan thread\n'
            'static pthread_mutex_t mk8_tab_lock = PTHREAD_MUTEX_INITIALIZER;')

PROG_OLD = 'static Prog *get_program(NvnProgram *np, ShaderKey *vkey, ShaderKey *fkey) {\n'
PROG_NEW = 'static Prog *get_program_unlocked(NvnProgram *np, ShaderKey *vkey, ShaderKey *fkey) {\n'
PROG_WRAP_ANCHOR = '// A program draws can use now:'
PROG_WRAP = '''static Prog *get_program(NvnProgram *np, ShaderKey *vkey, ShaderKey *fkey) {  // (toolchain/prefetch_thread.py)
    pthread_mutex_lock(&mk8_tab_lock);
    Prog *p = get_program_unlocked(np, vkey, fkey);
    pthread_mutex_unlock(&mk8_tab_lock);
    return p;
}

'''

CS_OLD = 'static CsProg *compute_program(NvnProgram *np) {\n'
CS_NEW = 'static CsProg *compute_program_unlocked(NvnProgram *np) {\n'
CS_WRAP_ANCHOR = '// MK8: CPU copies at a command boundary wait for the pending dispatches they read'
CS_WRAP = '''static CsProg *compute_program(NvnProgram *np) {  // (toolchain/prefetch_thread.py)
    pthread_mutex_lock(&mk8_tab_lock);
    CsProg *cp = compute_program_unlocked(np);
    pthread_mutex_unlock(&mk8_tab_lock);
    return cp;
}

'''

DRAW_PIPE_OLD = '''    uint32_t pslot = mk8_pipe_tab_slot(ph);
    Pipe *pp = pipe_tab[pslot].pipe;
    if (!pp) {
'''
DRAW_PIPE_NEW = '''    pthread_mutex_lock(&mk8_tab_lock);  // (toolchain/prefetch_thread.py)
    uint32_t pslot = mk8_pipe_tab_slot(ph);
    Pipe *pp = pipe_tab[pslot].pipe;
    if (!pp) {
'''
DRAW_PIPE_END_OLD = '''        pipe_tab[pslot].pipe = pp;
    }
    if (shader_mode() == SHADERS_PREFETCH && atomic_load(&pp->state) == BUILD_PENDING) {
'''
DRAW_PIPE_END_NEW = '''        pipe_tab[pslot].pipe = pp;
    }
    pthread_mutex_unlock(&mk8_tab_lock);
    if (shader_mode() == SHADERS_PREFETCH && atomic_load(&pp->state) == BUILD_PENDING) {
'''

SCAN_DECL_ANCHOR = 'static void scan_draw(const CmdRec *r) {\n'
SCAN_DECL = 'static void mk8_scan_pipe(Prog *pr, uint64_t ph, PipeKey k);  // (toolchain/prefetch_thread.py)\n'
SCAN_TAIL_START = '    uint32_t pslot = mk8_pipe_tab_slot(ph);\n    if (pipe_tab[pslot].key) return;\n'
SCAN_TAIL_END = '    run_build(false, &pp->job, build_pipeline, pp);\n    g_prefetch.pipes++;\n}\n'

THREAD_ANCHOR = '// LARECOMP_PREFETCH_VERIFY=1: after a submission ran, the scan\'s final state should be the executor\'s\n'
THREAD = '''// MK8 (toolchain/prefetch_thread.py): the scan of a queued submission on its own thread, alongside its execution.
static pthread_mutex_t mk8_scan_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t mk8_scan_cond = PTHREAD_COND_INITIALIZER;
static const uint64_t *mk8_scan_handles;
static int mk8_scan_n, mk8_scan_on = -1;
static bool mk8_scan_go;
static void *mk8_scan_main(void *arg) {
    (void)arg;
    pthread_mutex_lock(&mk8_scan_lock);
    for (;;) {
        while (!mk8_scan_go) pthread_cond_wait(&mk8_scan_cond, &mk8_scan_lock);
        pthread_mutex_unlock(&mk8_scan_lock);
        uint64_t t0 = SDL_GetTicksNS();
        for (int i = 0; i < mk8_scan_n; i++) if (mk8_scan_handles[i]) scan_list(mk8_scan_handles[i], 0);
        g_prefetch.submits++;
        g_prefetch.scan_ns += SDL_GetTicksNS() - t0;
        pthread_mutex_lock(&mk8_scan_lock);
        mk8_scan_go = false;
        pthread_cond_broadcast(&mk8_scan_cond);
    }
    return NULL;
}
static int mk8_scan_setting(const char *value, const char *eight) {
    if (value) return strcmp(value, "0") != 0;
    return eight && *eight && strcmp(eight, "0") != 0;
}
// Starts the scan of handles[0..n) on the scan thread (state: the executor's now); false: scan serially instead.
bool backend_prefetch_async(const uint64_t *handles, int n) {
    if (shader_mode() != SHADERS_PREFETCH) return true;  // (nothing to scan)
    if (mk8_scan_on < 0) {
        mk8_scan_on = mk8_scan_setting(getenv("MK8_PREFETCH_THREAD"), getenv("MK8_EIGHT_PLAYERS"));
        pthread_t t;
        if (mk8_scan_on && pthread_create(&t, NULL, mk8_scan_main, NULL) != 0) mk8_scan_on = 0;
        else if (mk8_scan_on) pthread_detach(t);
        LOG("[mk8] prefetch scan thread: %s\\n", mk8_scan_on ? "on" : "off");
    }
    if (!mk8_scan_on) return false;
    g_shadow = st;
    mk8_scan_handles = handles;
    mk8_scan_n = n;
    pthread_mutex_lock(&mk8_scan_lock);
    mk8_scan_go = true;
    pthread_cond_broadcast(&mk8_scan_cond);
    pthread_mutex_unlock(&mk8_scan_lock);
    return true;
}
// The item's execution is done: wait for its scan (its lists and state must outlive it).
void backend_prefetch_join(void) {
    if (mk8_scan_on <= 0) return;
    pthread_mutex_lock(&mk8_scan_lock);
    while (mk8_scan_go) pthread_cond_wait(&mk8_scan_cond, &mk8_scan_lock);
    pthread_mutex_unlock(&mk8_scan_lock);
}

'''

WORKER_OLD = '''            backend_prefetch(it->handles, it->n);
            for (int i = 0; i < it->n; i++) backend_execute(it->handles[i]);
            renderer_prefetch_verify();
'''
WORKER_NEW = '''            extern bool backend_prefetch_async(const uint64_t *handles, int n);  // MK8 (toolchain/prefetch_thread.py)
            extern void backend_prefetch_join(void);
            if (!backend_prefetch_async(it->handles, it->n)) backend_prefetch(it->handles, it->n);
            for (int i = 0; i < it->n; i++) backend_execute(it->handles[i]);
            backend_prefetch_join();
            renderer_prefetch_verify();
'''

# With pipe_memo.py (it runs first) the probe starts at its memo check and the insert ends with its memo fill; the
# lock covers the same span: the memo lookup, the table probe and the insert.
MEMO_PIPE_OLD = '''    Pipe *pp;  // MK8 (toolchain/pipe_memo.py): ph comes from pipe_key_cached (pipeline_key_cache.py runs first)
'''
MEMO_PIPE_NEW = '''    pthread_mutex_lock(&mk8_tab_lock);  // (toolchain/prefetch_thread.py)
    Pipe *pp;  // MK8 (toolchain/pipe_memo.py): ph comes from pipe_key_cached (pipeline_key_cache.py runs first)
'''
MEMO_PIPE_END_OLD = '''        memcpy(&mk8_pmem[mslot].k, &k, sizeof k);
    }
    if (shader_mode() == SHADERS_PREFETCH && atomic_load(&pp->state) == BUILD_PENDING) {
'''
MEMO_PIPE_END_NEW = '''        memcpy(&mk8_pmem[mslot].k, &k, sizeof k);
    }
    pthread_mutex_unlock(&mk8_tab_lock);
    if (shader_mode() == SHADERS_PREFETCH && atomic_load(&pp->state) == BUILD_PENDING) {
'''


def replace(text, old, new, name):
    if text.count(old) != 1:
        raise ValueError(f'Prefetch thread boundary changed: {name}')
    return text.replace(old, new)


def patch_exec(text):
    if 'mk8_tab_lock' in text:
        raise ValueError('Prefetch thread already prepared')
    text = replace(text, LOCK_OLD, LOCK_NEW, 'wait lock')
    text = replace(text, PROG_OLD, PROG_NEW, 'program lookup')
    text = replace(text, PROG_WRAP_ANCHOR, PROG_WRAP + PROG_WRAP_ANCHOR, 'program lookup wrapper')
    text = replace(text, CS_OLD, CS_NEW, 'compute program lookup')
    text = replace(text, CS_WRAP_ANCHOR, CS_WRAP + CS_WRAP_ANCHOR, 'compute program wrapper')
    if 'toolchain/pipe_memo.py' in text:
        text = replace(text, MEMO_PIPE_OLD, MEMO_PIPE_NEW, 'draw pipeline probe')
        text = replace(text, MEMO_PIPE_END_OLD, MEMO_PIPE_END_NEW, 'draw pipeline insert')
    else:
        text = replace(text, DRAW_PIPE_OLD, DRAW_PIPE_NEW, 'draw pipeline probe')
        text = replace(text, DRAW_PIPE_END_OLD, DRAW_PIPE_END_NEW, 'draw pipeline insert')
    # The scan's pipeline probe and insert: moved into mk8_scan_pipe, called under the table lock.
    start = text.index(SCAN_DECL_ANCHOR)
    tail = text.index(SCAN_TAIL_START, start)
    end = text.index(SCAN_TAIL_END, tail) + len(SCAN_TAIL_END)
    if text.count(SCAN_TAIL_START) != 1 or text.count(SCAN_TAIL_END) != 1:
        raise ValueError('Prefetch thread boundary changed: scan pipeline')
    body = text[tail:end]
    call = ('    pthread_mutex_lock(&mk8_tab_lock);\n'
            '    mk8_scan_pipe(pr, ph, k);\n'
            '    pthread_mutex_unlock(&mk8_tab_lock);\n'
            '}\n'
            'static void mk8_scan_pipe(Prog *pr, uint64_t ph, PipeKey k) {\n')
    text = text[:tail] + call + body + text[end:]
    text = replace(text, SCAN_DECL_ANCHOR, SCAN_DECL + SCAN_DECL_ANCHOR, 'scan draw')
    text = replace(text, THREAD_ANCHOR, THREAD + THREAD_ANCHOR, 'prefetch verify')
    return text


def prepare(runtime):
    path = runtime/'nvn/vulkan/exec.c'
    path.write_text(patch_exec(path.read_text(encoding='utf-8')), encoding='utf-8')
    path = runtime/'nvn/objects.c'
    text = path.read_text(encoding='utf-8')
    path.write_text(replace(text, WORKER_OLD, WORKER_NEW, 'translation worker'), encoding='utf-8')

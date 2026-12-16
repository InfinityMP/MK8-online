"""Parallel command translation (MK8_PAR_EXEC=K), step 0: plan only.

The game submits one top-level command list per frame (eight-player race: ~5,000 draws in ~4,000 called lists). The
plan walks it once, cuts it into K chunks of about equal draw counts at top-level call boundaries, and logs how even
the chunks are and what the walk costs. No behaviour changes yet.
"""

PLAN = r'''
// MK8 (toolchain/par_exec.py): parallel translation plan
#define MK8PX_MAXK 32
#define MK8PX_MAXU 32768
typedef struct { const CmdRec *rec; uint32_t call; uint32_t draws; } Mk8pxUnit;  // (call: index in a CALL, ~0u: the record)
static Mk8pxUnit mk8px_units[MK8PX_MAXU];
static int mk8px_k = -1;
static int mk8px_groups = -1;  // MK8_PX_GROUPS=S (default 4): S parallel phases per list, submitted in between (the GPU starts early)
static int mk8px_kc(void) {   // chunks per list
    if (mk8px_groups < 0) { const char *e = getenv("MK8_PX_GROUPS"); mk8px_groups = e ? (atoi(e) > 1 ? atoi(e) : 1) : 4; }
    int kc = mk8px_k * mk8px_groups;
    return kc > MK8PX_MAXK ? MK8PX_MAXK : kc;
}
static uint32_t mk8px_count(uint64_t handle, int depth) {
    uint32_t draws = 0;
    uint64_t p = handle;
    for (int guard = 0; guard < 10000000; guard++) {
        const CmdRec *r = (const CmdRec *)(uintptr_t)p;
        switch (r->op) {
        case CMD_END: return draws;
        case CMD_JUMP: p = r->x[0]; continue;
        case CMD_CALL: {
            const uint64_t *h = (const uint64_t *)r->extra;
            for (uint64_t i = 0; i < r->x[0] && depth < 8; i++) if (h[i]) draws += mk8px_count(h[i], depth + 1);
            break;
        }
        case CMD_DRAW_ARRAYS: case CMD_DRAW_ELEMENTS: case CMD_DRAW_ARRAYS_INDIRECT: case CMD_DRAW_ELEMENTS_INDIRECT: draws++; break;
        default: break;
        }
        p += r->size;
    }
    return draws;
}
static void mk8px_plan(uint64_t handle) {
    if (mk8px_k < 0) { const char *e = getenv("MK8_PAR_EXEC"); mk8px_k = e ? atoi(e) : 0; if (mk8px_k > MK8PX_MAXK) mk8px_k = MK8PX_MAXK; }
    if (mk8px_k < 2) return;
    extern uint64_t renderer_present_count(void);
    uint64_t frame = renderer_present_count();
    if (frame % 300 != 150) return;
    uint64_t t0 = SDL_GetTicksNS();
    int nu = 0;
    uint32_t total = 0, biggest = 0;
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
                if (d > biggest) biggest = d;
            }
        } else {
            uint32_t d = r->op == CMD_DRAW_ARRAYS || r->op == CMD_DRAW_ELEMENTS ? 1 : 0;
            mk8px_units[nu++] = (Mk8pxUnit){r, ~0u, d};
            total += d;
        }
        p += r->size;
    }
    uint64_t t1 = SDL_GetTicksNS();
    char line[512]; size_t n = 0;
    uint32_t acc = 0, chunk = 0; int k = 1;
    for (int i = 0; i < nu; i++) {
        acc += mk8px_units[i].draws; chunk += mk8px_units[i].draws;
        if (k < mk8px_k && acc >= (uint64_t)total * k / mk8px_k) {
            n += (size_t)snprintf(line + n, sizeof line - n, " %u", chunk);
            chunk = 0; k++;
        }
    }
    n += (size_t)snprintf(line + n, sizeof line - n, " %u", chunk);
    LOG("[mk8:px] frame %llu: %u draws in %d units (largest %u), chunks:%s; count walk %.2f ms\n",
        (unsigned long long)frame, total, nu, biggest, line, (t1 - t0) / 1e6);
}

void backend_execute(uint64_t handle) {
    mk8px_plan(handle);
'''

OLD = 'void backend_execute(uint64_t handle) {\n'


def prepare(runtime):
    path = runtime/'nvn/vulkan/exec.c'
    text = path.read_text(encoding='utf-8')
    if text.count(OLD) != 1:
        raise ValueError('Parallel translation boundary changed: backend_execute')
    path.write_text(text.replace(OLD, PLAN.lstrip('\n')), encoding='utf-8')

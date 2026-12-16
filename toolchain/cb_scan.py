"""MK8_CB_SCAN=1: log the structure of the game's command buffers for one frame in every 600.

For each executed command list: its draws, fences, nested calls, and which state the list sets before its first draw
(program, render targets, texture/sampler pools, viewports, uniform/vertex buffers, textures). Lists that set all of
it themselves do not depend on the state left behind by the previous list, so they could be translated side by side.
"""

SCAN = r'''
// MK8 (toolchain/cb_scan.py): command list structure diagnostics
typedef struct { uint32_t draws, fences, calls, cmds, before, ubo_updates, reports, render_enables, copies, dispatches, clears, nrt, nested_rt, rt_draws[512]; bool drawn; } Mk8CbInfo;
enum { MK8_CB_PROG = 1, MK8_CB_RT = 2, MK8_CB_TPOOL = 4, MK8_CB_SPOOL = 8, MK8_CB_VP = 16, MK8_CB_UBUF = 32,
       MK8_CB_VBUF = 64, MK8_CB_TEX = 128, MK8_CB_BLEND = 256, MK8_CB_DS = 512 };
static void mk8_cb_walk(uint64_t handle, int depth, Mk8CbInfo *in) {
    uint64_t p = handle;
    for (int guard = 0; guard < 10000000; guard++) {
        const CmdRec *r = (const CmdRec *)(uintptr_t)p;
        in->cmds++;
        uint32_t bit = 0;
        switch (r->op) {
        case CMD_END: return;
        case CMD_JUMP: p = r->x[0]; continue;
        case CMD_CALL: {
            const uint64_t *h = (const uint64_t *)r->extra;
            in->calls++;
            for (uint64_t i = 0; i < r->x[0] && depth < 8; i++) mk8_cb_walk(h[i], depth + 1, in);
            break;
        }
        case CMD_BIND_PROGRAM: bit = MK8_CB_PROG; break;
        case CMD_SET_RENDER_TARGETS: bit = MK8_CB_RT; break;
        case CMD_SET_TEXTURE_POOL: bit = MK8_CB_TPOOL; break;
        case CMD_SET_SAMPLER_POOL: bit = MK8_CB_SPOOL; break;
        case CMD_SET_VIEWPORTS: bit = MK8_CB_VP; break;
        case CMD_BIND_UNIFORM_BUFFERS: bit = MK8_CB_UBUF; break;
        case CMD_BIND_VERTEX_BUFFERS: bit = MK8_CB_VBUF; break;
        case CMD_BIND_TEXTURES: bit = MK8_CB_TEX; break;
        case CMD_BIND_BLEND: bit = MK8_CB_BLEND; break;
        case CMD_BIND_DEPTH_STENCIL: bit = MK8_CB_DS; break;
        case CMD_DRAW_ARRAYS: case CMD_DRAW_ELEMENTS: case CMD_DRAW_ARRAYS_INDIRECT: case CMD_DRAW_ELEMENTS_INDIRECT:
            in->draws++; in->drawn = true; break;
        case CMD_FENCE_SYNC: in->fences++; break;
        case CMD_UPDATE_UNIFORM_BUFFER: in->ubo_updates++; break;
        case CMD_REPORT_COUNTER: case CMD_REPORT_VALUE: in->reports++; break;
        case CMD_SET_RENDER_ENABLE: in->render_enables++; break;
        case CMD_COPY_TEXTURE_TO_TEXTURE: case CMD_DOWNSAMPLE: case CMD_COPY_BUFFER_TO_TEXTURE:
        case CMD_COPY_TEXTURE_TO_BUFFER: case CMD_COPY_BUFFER_TO_BUFFER: in->copies++; break;
        case CMD_DISPATCH: case CMD_DISPATCH_INDIRECT: in->dispatches++; break;
        case CMD_CLEAR_COLOR: case CMD_CLEAR_DEPTH_STENCIL: case CMD_CLEAR_TEXTURE: case CMD_CLEAR_BUFFER: in->clears++; break;
        default: break;
        }
        if (depth == 0 && r->op == CMD_SET_RENDER_TARGETS) {
            if (in->nrt < 512) in->rt_draws[in->nrt++] = in->draws;
        } else if (depth > 0 && r->op == CMD_SET_RENDER_TARGETS) in->nested_rt++;
        if (!in->drawn) in->before |= bit;
        p += r->size ? r->size : sizeof *r;
    }
}
static void mk8_cb_scan(uint64_t handle) {
    static int on = -1;
    if (on < 0) { const char *e = getenv("MK8_CB_SCAN"); on = e && atoi(e) != 0; }
    if (!on) return;
    extern uint64_t renderer_present_count(void);
    uint64_t frame = renderer_present_count();
    static uint64_t last_frame, idx;
    if (frame % 600 != 300) return;
    if (frame != last_frame) { last_frame = frame; idx = 0; LOG("[mk8:cb] frame %llu\n", (unsigned long long)frame); }
    Mk8CbInfo in = {0};
    mk8_cb_walk(handle, 0, &in);
    LOG("[mk8:cb] list %llu handle %llx: %u cmds, %u draws, %u calls, %u fences, set before first draw %#x; %u ubo updates, "
        "%u reports, %u render enables, %u copies, %u dispatches, %u clears; %u top-level / %u nested render target sets\n",
        (unsigned long long)idx++, (unsigned long long)handle, in.cmds, in.draws, in.calls, in.fences, in.before,
        in.ubo_updates, in.reports, in.render_enables, in.copies, in.dispatches, in.clears, in.nrt, in.nested_rt);
    char line[4096]; size_t n = 0;
    for (uint32_t i = 0; i < in.nrt && n < sizeof line - 16; i++)
        n += (size_t)snprintf(line + n, sizeof line - n, " %u", (i + 1 < in.nrt ? in.rt_draws[i + 1] : in.draws) - in.rt_draws[i]);
    LOG("[mk8:cb]   draws per top-level render target section:%s\n", line);
}

void backend_execute(uint64_t handle) {
    mk8_cb_scan(handle);
'''

OLD = 'void backend_execute(uint64_t handle) {\n'


def prepare(runtime):
    path = runtime/'nvn/vulkan/exec.c'
    text = path.read_text(encoding='utf-8')
    if text.count(OLD) != 1:
        raise ValueError('Command list scan boundary changed: backend_execute')
    path.write_text(text.replace(OLD, SCAN.lstrip('\n')), encoding='utf-8')

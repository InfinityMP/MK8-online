"""Why a frame's command list is submitted in parts (MK8_FLUSH_CAUSES=1, diagnostic only; no behaviour change).

Parallel translation needs each chunk to stay in one submission slot; every submit or flush made while the frame's
top-level list runs is a point where the chunks must meet. Every renderer_flush() / renderer_submit() call in exec.c
now names itself (function and line of the prepared exec.c) before it submits; vk_submit_extra counts the
submissions made while backend_execute runs the list, by that call site, the command being executed (CmdRec op) and
the wait cause the caller set (wait_why). Calls from other files count as "elsewhere". One line every 300 frames:
[mk8:flushes], the call sites by count per frame.
"""
import re

DECLS = '''// MK8 (toolchain/flush_causes.py): MK8_FLUSH_CAUSES=1
static int mk8fl_on = -1;
static bool mk8fl_in_frame;
static __thread const char *mk8fl_func;
static __thread int mk8fl_line, mk8fl_op = -1;
#define MK8FL_NOTE() do { if (mk8fl_on > 0 && !mk8fl_func) { mk8fl_func = __func__; mk8fl_line = __LINE__; } } while (0)
'''
DECLS_ANCHOR = '// (LARECOMP_VK_PROF) waits on the GPU by cause'

COUNT = r'''
// MK8 (toolchain/flush_causes.py)
#define MK8FL_TAB 48
static struct { const char *func, *why; int line, op; uint64_t n; } mk8fl_tab[MK8FL_TAB];
static uint64_t mk8fl_frames, mk8fl_total, mk8fl_other;
static void mk8fl_count(const char *func, int line, const char *why, int op) {
    if (!func) { mk8fl_other++; return; }
    mk8fl_total++;
    for (int i = 0; i < MK8FL_TAB; i++) {
        if (!mk8fl_tab[i].func) { mk8fl_tab[i].func = func; mk8fl_tab[i].line = line; mk8fl_tab[i].why = why; mk8fl_tab[i].op = op; }
        if (mk8fl_tab[i].func == func && mk8fl_tab[i].line == line && mk8fl_tab[i].why == why && mk8fl_tab[i].op == op) {
            mk8fl_tab[i].n++;
            return;
        }
    }
    mk8fl_other++;  // (table full)
}
static void mk8fl_frame_done(void) {
    if (++mk8fl_frames < 300) return;
    double f = (double)mk8fl_frames;
    char line[1536]; size_t n = 0;
    line[0] = 0;
    for (int shown = 0; shown < 12; shown++) {
        int best = -1;
        for (int i = 0; i < MK8FL_TAB; i++)
            if (mk8fl_tab[i].n && (best < 0 || mk8fl_tab[i].n > mk8fl_tab[best].n)) best = i;
        if (best < 0) break;
        n += (size_t)snprintf(line + n, sizeof line - n, "; %.2f %s:%d op %d (%s)", mk8fl_tab[best].n / f, mk8fl_tab[best].func,
                              mk8fl_tab[best].line, mk8fl_tab[best].op, mk8fl_tab[best].why ? mk8fl_tab[best].why : "-");
        if (n >= sizeof line - 1) { n = sizeof line - 1; break; }
        mk8fl_tab[best].n = 0;
    }
    LOG("[mk8:flushes] per frame over %llu frames: %.2f submissions inside the list, %.2f from elsewhere%s\n",
        (unsigned long long)mk8fl_frames, mk8fl_total / f, mk8fl_other / f, line);
    memset(mk8fl_tab, 0, sizeof mk8fl_tab);
    mk8fl_frames = mk8fl_total = mk8fl_other = 0;
}
'''
SUBMIT_FN = 'void vk_submit_extra(VkSemaphore wait, VkSemaphore signal, VkCommandBuffer extra) {\n'

ENTRY = '    (void)extra;\n'
ENTRY_NEW = ENTRY + ('    const char *mk8fl_f = mk8fl_func; int mk8fl_l = mk8fl_line;  // MK8 (toolchain/flush_causes.py)\n'
                     '    mk8fl_func = NULL;\n')
EARLY = '    if (!s->main_begun && !s->upload_begun && !wait && !signal) return;\n'
EARLY_NEW = EARLY + '    if (mk8fl_on > 0 && mk8fl_in_frame) mk8fl_count(mk8fl_f, mk8fl_l, wait_why, mk8fl_op);  // MK8 (toolchain/flush_causes.py)\n'

OP = '        if (r->op < CMD_COUNT) op_counts[r->op]++;\n'
OP_NEW = OP + '        if (mk8fl_on > 0) mk8fl_op = (int)r->op;  // MK8 (toolchain/flush_causes.py)\n'

RUN = '    exec_list(handle, 0);\n'
RUN_NEW = '''    if (mk8fl_on < 0) {  // MK8 (toolchain/flush_causes.py)
        const char *e = getenv("MK8_FLUSH_CAUSES");
        mk8fl_on = e && *e && strcmp(e, "0") != 0;
        if (mk8fl_on) LOG("[mk8:flushes] submissions inside the frame's list by call site: on\\n");
    }
    mk8fl_in_frame = mk8fl_on > 0;
    exec_list(handle, 0);
    mk8fl_in_frame = false;
    mk8fl_op = -1;
    if (mk8fl_on > 0) mk8fl_frame_done();
'''
CALL = re.compile(r'\brenderer_(flush|submit)\(\);')


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'Flush cause boundary changed: {old[:80]!r}')
    return text.replace(old, new)


def prepare(runtime):
    path = runtime/'nvn/vulkan/exec.c'
    text = path.read_text(encoding='utf-8')
    if 'mk8fl_count' in text:
        return
    calls = len(CALL.findall(text))
    if calls < 10:
        raise ValueError(f'Flush cause boundary changed: {calls} renderer_flush/renderer_submit calls')
    text = CALL.sub(lambda m: '{ MK8FL_NOTE(); renderer_' + m.group(1) + '(); }', text)
    text = replace(text, DECLS_ANCHOR, DECLS + DECLS_ANCHOR)
    text = replace(text, SUBMIT_FN, COUNT.lstrip('\n') + SUBMIT_FN)
    text = replace(text, ENTRY, ENTRY_NEW)
    text = replace(text, EARLY, EARLY_NEW)
    text = replace(text, OP, OP_NEW)
    text = replace(text, RUN, RUN_NEW)
    path.write_text(text, encoding='utf-8')

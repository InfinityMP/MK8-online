"""Submissions: the fence scan skips the command lists that cannot hold a fence (eight-player frames).

Before queuing a submission, the game's thread walks every command list in it, following calls, to tag the fences
recorded in them with the submission's ticket (toolchain/async_submit.py, mk8_scan_fences). An eight-player race
frame is one list that calls ~10,000 small lists (two per draw), so that walk read ~75,000 records spread over
10,000 separate allocations: 0.74 ms per frame on a Windows RTX 2060 laptop, measured between the game's SyncWait
return and the queuing (2026-12-08). The translation thread was idle for all of it, and the eight-player frame rate
follows the translation thread's busy time: about 4% of each frame.

Recording now marks what the scan needs to know, while the list is in cache. In x[6] of a list's first record (the
BARRIER that BeginRecording always records first: zeroed by raw_rec, read by nobody else):
- MK8_LIST_LEAF_NO_FENCE: the list recorded no FENCE_SYNC, no JUMP and no CALL (directly or copied by
  CopyCommands). The scan touches it and returns: the walk would find nothing.
- MK8_LIST_TREE_NO_FENCE: no FENCE_SYNC or JUMP, and every CALL was recorded by CallCommands with only such leaves
  as targets. EndRecording stores the called lists, in order, after the list's END record (x[4]: how many, x[5]:
  their byte offset; the list's own records end at END for every reader). The scan touches each of them
  (mk8_list_touch: the read that keeps a retired list alive, toolchain/list_graveyard.py) without walking anything.
- CallCommands also writes MK8_LIST_LEAF_NO_FENCE in x[6] of its CALL record (0 otherwise: it held the guest's x7
  register, which nothing reads) when every called list is a leaf, so a list that is not a tree still skips them.
The fences found and the lists touched are exactly those of the full walk, with its depth limit: a leaf has no fence
and calls nothing. Lists recorded any other way carry no mark and are walked as before. MK8_FENCE_SCAN_FULL=1 walks
everything (comparisons). Eight-player race: 0.74 -> ~0.05 ms per frame (2026-12-08 docs graphics log).
"""

MARK = '''
// MK8 (toolchain/leaf_lists.py): x[6] of a list's first record (its BARRIER): a leaf records no FENCE_SYNC, JUMP or
// CALL; a tree records no FENCE_SYNC or JUMP and only calls leaves, listed after its END record (x[4] of them at byte
// offset x[5]). A CALL record whose lists are all leaves carries the leaf mark too. The fence scan need not walk them.
#define MK8_LIST_LEAF_NO_FENCE 0x4d4b384c45414631ull
#define MK8_LIST_TREE_NO_FENCE 0x4d4b385452454531ull
static inline bool mk8_list_leaf_no_fence(uint64_t handle) {
    const CmdRec *r = (const CmdRec *)(uintptr_t)handle;
    return handle && r->op == CMD_BARRIER && r->x[6] == MK8_LIST_LEAF_NO_FENCE;
}
'''
ENUM_END = '    CMD_COUNT\n};\n'

FIELD = '    bool recording;\n'
FIELD_NEW = FIELD + '''    // MK8 (toolchain/leaf_lists.py): what the fence scan needs, kept while recording
    bool mk8_no_fence;            // no FENCE_SYNC or JUMP so far
    uint64_t mk8_calls_unchecked; // CALLs whose targets are not known leaves
    uint64_t *mk8_callees, mk8_ncallees, mk8_callees_cap;  // targets of the checked CALLs, in order
'''

REC = '    if (op != CMD_CALL && op != CMD_BARRIER && op != CMD_END) cb->ncmd++;  // (see "recording" above)\n'
REC_NEW = REC + '''    if (op == CMD_FENCE_SYNC || op == CMD_JUMP) cb->mk8_no_fence = false;  // MK8 (toolchain/leaf_lists.py)
    if (op == CMD_CALL) cb->mk8_calls_unchecked++;
'''

BEGIN = '''    cb->rec_start = cb->cmd_mem + cmd_used(cb);
    rec(c, cb, CMD_BARRIER, 0);  // (a list is never empty)
'''
BEGIN_NEW = '''    cb->rec_start = cb->cmd_mem + cmd_used(cb);
    cb->mk8_no_fence = true, cb->mk8_calls_unchecked = cb->mk8_ncallees = 0;  // MK8 (toolchain/leaf_lists.py)
    rec(c, cb, CMD_BARRIER, 0);  // (a list is never empty)
'''

ALLOC = '    uint8_t *list = malloc(cb->buf_used);\n'
ALLOC_NEW = '''    // MK8 (toolchain/leaf_lists.py): a tree's called lists follow its END record
    bool mk8_marked = cb->mk8_no_fence && !cb->mk8_calls_unchecked && cb->buf_used >= sizeof(CmdRec) &&
                      ((CmdRec *)cb->buf)->op == CMD_BARRIER;
    uint64_t mk8_tail = mk8_marked ? cb->mk8_ncallees * 8 : 0;
    uint8_t *list = malloc(cb->buf_used + mk8_tail);
'''

END = '''    memcpy(list, cb->buf, cb->buf_used);
    uint64_t start = cb->rec_start, end = cb->cmd_mem + cmd_used(cb);
'''
END_NEW = '''    memcpy(list, cb->buf, cb->buf_used);
    if (mk8_marked) {  // MK8 (toolchain/leaf_lists.py)
        CmdRec *first = (CmdRec *)list;
        if (cb->mk8_ncallees) {
            memcpy(list + cb->buf_used, cb->mk8_callees, mk8_tail);
            first->x[4] = cb->mk8_ncallees, first->x[5] = cb->buf_used, first->x[6] = MK8_LIST_TREE_NO_FENCE;
        } else first->x[6] = MK8_LIST_LEAF_NO_FENCE;
    }
    uint64_t start = cb->rec_start, end = cb->cmd_mem + cmd_used(cb);
'''

CALL = 'NVN(nvnCommandBufferCallCommands) { trace_call(c, "CallCommands"); record_copy(c, CMD_CALL, 2, (uint32_t)A(1) * 8); }\n'
CALL_NEW = '''NVN(nvnCommandBufferCallCommands) {
    trace_call(c, "CallCommands");
    CmdRec *r = record_copy(c, CMD_CALL, 2, (uint32_t)A(1) * 8);
    // MK8 (toolchain/leaf_lists.py): a call of leaves only is marked, and its lists noted for the tree mark
    NvnCmdBuf *cb = cb_of(A(0));
    const uint64_t *h = (const uint64_t *)r->extra;
    bool leaves = A(2) != 0;
    for (uint64_t i = 0; leaves && i < r->x[0]; i++) leaves = mk8_list_leaf_no_fence(h[i]);
    r->x[6] = leaves ? MK8_LIST_LEAF_NO_FENCE : 0;
    if (!leaves) return;
    if (cb->mk8_ncallees + r->x[0] > cb->mk8_callees_cap) {
        uint64_t cap = (cb->mk8_ncallees + r->x[0]) * 2;
        uint64_t *grown = realloc(cb->mk8_callees, (size_t)(cap < 256 ? 256 : cap) * 8);
        if (!grown) return;  // (stays unchecked: walked)
        cb->mk8_callees = grown, cb->mk8_callees_cap = cap < 256 ? 256 : cap;
    }
    memcpy(cb->mk8_callees + cb->mk8_ncallees, h, (size_t)r->x[0] * 8);
    cb->mk8_ncallees += r->x[0];
    cb->mk8_calls_unchecked--;
}
'''

FINALIZE = '    if (cb) { mk8_retire_command_buffer(cb); mk8_release_records(cb->buf, cb->buf_used); free(cb->buf); }\n'
FINALIZE_NEW = ('    if (cb) { mk8_retire_command_buffer(cb); mk8_release_records(cb->buf, cb->buf_used); free(cb->buf);'
                ' free(cb->mk8_callees); }  // (toolchain/leaf_lists.py)\n')
RESET = '        free(cb->buf);\n        for (int i = 0; i < 64; i++) if (cb->calls_only[i]) mk8_free_list(cb->calls_only[i]);\n'
RESET_NEW = '        free(cb->buf);\n        free(cb->mk8_callees);  // MK8 (toolchain/leaf_lists.py)\n' + RESET[len('        free(cb->buf);\n'):]

SCAN_FN = 'static int mk8_scan_fences(uint64_t p, int depth, NvnSync **out, int n, int cap) {\n'
SCAN_FN_NEW = '''static bool mk8_fence_scan_full(void) {  // MK8 (toolchain/leaf_lists.py): MK8_FENCE_SCAN_FULL=1 walks every list
    static int full = -1;
    if (full < 0) { const char *e = getenv("MK8_FENCE_SCAN_FULL"); full = e && atoi(e) != 0; }
    return full;
}
''' + SCAN_FN
ENTRY = '    if (mk8_list_touch) mk8_list_touch(p);\n    for (int guard = 0; guard < 10000000; guard++) {\n'
ENTRY_NEW = '''    if (mk8_list_touch) mk8_list_touch(p);
    const CmdRec *mk8_first = (const CmdRec *)(uintptr_t)p;  // MK8 (toolchain/leaf_lists.py): marked lists
    if (!mk8_fence_scan_full() && mk8_first->op == CMD_BARRIER) {
        if (mk8_first->x[6] == MK8_LIST_LEAF_NO_FENCE) return n;
        if (mk8_first->x[6] == MK8_LIST_TREE_NO_FENCE) {
            const uint64_t *h = (const uint64_t *)(uintptr_t)(p + mk8_first->x[5]);
            for (uint64_t i = 0; i < mk8_first->x[4] && depth < 8; i++) if (mk8_list_touch) mk8_list_touch(h[i]);
            return n;
        }
    }
    for (int guard = 0; guard < 10000000; guard++) {
'''
SCAN = '''        case CMD_CALL: {
            const uint64_t *h = (const uint64_t *)r->extra;
            for (uint64_t i = 0; i < r->x[0] && depth < 8; i++) n = mk8_scan_fences(h[i], depth + 1, out, n, cap);
            break;
        }
        case CMD_FENCE_SYNC:'''
SCAN_NEW = '''        case CMD_CALL: {
            const uint64_t *h = (const uint64_t *)r->extra;
            if (!mk8_fence_scan_full() && r->x[6] == MK8_LIST_LEAF_NO_FENCE) {  // MK8 (toolchain/leaf_lists.py)
                for (uint64_t i = 0; i < r->x[0] && depth < 8; i++) if (mk8_list_touch) mk8_list_touch(h[i]);
                break;
            }
            for (uint64_t i = 0; i < r->x[0] && depth < 8; i++) n = mk8_scan_fences(h[i], depth + 1, out, n, cap);
            break;
        }
        case CMD_FENCE_SYNC:'''


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'Leaf list boundary changed: {old[:90]}')
    return text.replace(old, new)


def prepare(runtime):
    edits = {
        'nvn/nvn.h': ((FIELD, FIELD_NEW), (ENUM_END, ENUM_END + MARK)),
        'nvn/cmdbuf.c': ((REC, REC_NEW), (BEGIN, BEGIN_NEW), (ALLOC, ALLOC_NEW), (END, END_NEW), (CALL, CALL_NEW),
                         (FINALIZE, FINALIZE_NEW), (RESET, RESET_NEW)),
        'nvn/objects.c': ((SCAN_FN, SCAN_FN_NEW), (ENTRY, ENTRY_NEW), (SCAN, SCAN_NEW)),
    }
    if (runtime/'nvn/nvn.h').read_text(encoding='utf-8').count('MK8_LIST_LEAF_NO_FENCE'):
        raise ValueError('Leaf list boundary changed: already prepared')
    patched = {}
    for name, pairs in edits.items():  # (every boundary checked before any file is written)
        text = (runtime/name).read_text(encoding='utf-8')
        for old, new in pairs:
            text = replace(text, old, new)
        patched[name] = text
    for name, text in patched.items():
        (runtime/name).write_text(text, encoding='utf-8', newline='\n')

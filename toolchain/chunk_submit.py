"""Eight-player races: submit the recorded work every few hundred draws, so the GPU runs while the rest is recorded.

The translation thread records a whole frame and submits it at the game's fence; the game then waits for that fence
(nvnSyncWait) before it submits the next frame. With one view, recording (~5 ms) and the GPU (~3 ms) are short and
the chain fits a 16.7 ms frame. With eight views, a Windows RTX 2060 race (i5-9300HF, 2026-12-07) recorded ~27 ms and
then waited ~19 ms for the GPU, one after the other: about 50 ms a frame. Submitting in chunks lets the GPU execute
each part while the next one is recorded, so the frame takes about the longer of the two instead of their sum.

renderer_submit() does not wait; the eager occlusion reports (toolchain/occlusion.py) already submit between draws.
MK8_SUBMIT_DRAWS=<n> sets the chunk (default 300 with MK8_EIGHT_PLAYERS, off otherwise); 0 disables it.

The vertex cache asked the OS for written pages at every submission (vc_flush), so chunks repeated that query (and the
copies' bookkeeping) for ranges an earlier chunk of the same list had already refreshed: ~20 times a frame instead of
about once. With chunking on, a range refreshed for the list being executed is not queried again until the next list:
the game writes a list's vertex data before submitting it and fences later writes, as on the Switch.
"""

DRAWS_OLD = ('        case CMD_DRAW_ARRAYS: if (!st.render_off) draw(r, false); break;\n'
             '        case CMD_DRAW_ELEMENTS: if (!st.render_off) draw(r, true); break;\n')
DRAWS_NEW = ('        case CMD_DRAW_ARRAYS: if (!st.render_off) { draw(r, false); mk8_chunk_drawn(); } break;\n'
             '        case CMD_DRAW_ELEMENTS: if (!st.render_off) { draw(r, true); mk8_chunk_drawn(); } break;\n')

ANCHOR = 'static void exec_list(uint64_t handle, int depth) {\n'
HELPER = '''// MK8 (toolchain/chunk_submit.py): eight-player frames submit every few hundred draws (GPU runs while recording).
void renderer_submit(void);
static int mk8_chunk_size = -1;
static unsigned mk8_chunk_count;
static uint64_t mk8_chunk_submits;
static int mk8_chunk_setting(const char *value, const char *eight) {
    if (value) return atoi(value) > 0 ? atoi(value) : 0;
    return eight && *eight && strcmp(eight, "0") != 0 ? 300 : 0;
}
static void mk8_chunk_drawn(void) {
    if (mk8_chunk_size < 0) {
        mk8_chunk_size = mk8_chunk_setting(getenv("MK8_SUBMIT_DRAWS"), getenv("MK8_EIGHT_PLAYERS"));
        LOG("[mk8] chunked submission: %d draws\\n", mk8_chunk_size);
    }
    if (!mk8_chunk_size || ++mk8_chunk_count < (unsigned)mk8_chunk_size) return;
    mk8_chunk_count = 0;
    mk8_chunk_submits++;
    renderer_submit();
}

'''


VC_STRUCT_OLD = 'VmaAllocation mem; bool gpu; } VcEnt;\n'
VC_STRUCT_NEW = ('VmaAllocation mem; bool gpu; uint64_t mk8_item; } VcEnt;\n'
                 'static uint64_t mk8_vc_item;  // MK8 (toolchain/chunk_submit.py): the list being executed (0: chunking off)\n')
VC_PEND_OLD = ('        e->used_seq = pend;\n'
               '        vc_pend[vc_npend++] = (uint32_t)(e - vc_tab);\n')
VC_PEND_NEW = ('        e->used_seq = pend;\n'
               '        // MK8 (toolchain/chunk_submit.py): an earlier chunk of this list already brought it up to date\n'
               '        if (!(mk8_vc_item && e->gen && e->mk8_item == mk8_vc_item)) vc_pend[vc_npend++] = (uint32_t)(e - vc_tab);\n')
VC_FLUSH_OLD = '        e->gen = g;\n    }\n    vc_npend = 0;\n'
VC_FLUSH_NEW = '        e->gen = g;\n        e->mk8_item = mk8_vc_item;\n    }\n    vc_npend = 0;\n'
EXEC_OLD = '    PROF_T0();\n    exec_list(handle, 0);\n'
EXEC_NEW = '    PROF_T0();\n    if (mk8_chunk_size > 0) mk8_vc_item++;  // MK8 (toolchain/chunk_submit.py)\n    exec_list(handle, 0);\n'

def replace(text, old, new, name):
    if text.count(old) != 1:
        raise ValueError(f'Chunked submission boundary changed: {name}')
    return text.replace(old, new)


def prepare(runtime):
    path = runtime/'nvn/vulkan/exec.c'
    text = path.read_text(encoding='utf-8')
    if 'mk8_chunk_drawn' in text:
        raise ValueError('Chunked submission already prepared')
    text = replace(text, DRAWS_OLD, DRAWS_NEW, 'draw commands')
    text = replace(text, ANCHOR, HELPER + ANCHOR, 'command list execution')
    text = replace(text, VC_STRUCT_OLD, VC_STRUCT_NEW, 'vertex cache entry')
    text = replace(text, VC_PEND_OLD, VC_PEND_NEW, 'vertex cache use')
    text = replace(text, VC_FLUSH_OLD, VC_FLUSH_NEW, 'vertex cache flush')
    text = replace(text, EXEC_OLD, EXEC_NEW, 'list execution')
    path.write_text(text, encoding='utf-8')

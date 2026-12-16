"""Per-draw scratch and pure caches of the draw path, one per translation thread (for parallel translation).

Inventory: tools/static_reach.py over the prepared exec.c from exec_list (see .ai notes of 2026-12-09). The variables
below are written and read within one draw (scratch), or cache a value that any thread can recompute from shared
inputs and that is checked against those inputs on every use (pure caches). Per thread they are as correct as shared,
with one thread exactly as before; shared, two threads would tear each other's entries.

  scratch:  tex_sc, tex_wh (texture scales of the draw being built), g_cur_fs_hash (its fragment shader),
            gx_tab, gx_fast (its storage-buffer table, gfx_gmap)
  caches:   gcopy (guest copies per submission), copy_dedupe's last[], mk8_zero_uniform_* (per submission),
            mk8_fs_hashes and draw_'s last_fs/last_hash (shader hashes by address and code), mk8_cw_before_draw's
            ok_* (bindings already checked against pending compute writes), vcache_lookup's vc_memo (the slot a range
            was found at: re-checked against vc_tab), resolved_texture_info's memo (views by texture; also under the
            texture lock, toolchain/texture_threads.py)

The invalidations stay global: gcopy_gen (guest_copy_flush) and mk8_uw_gen are atomic and every thread's table
compares against them, so a flush or an inline uniform update drops every thread's copies. (mk8_uw_page itself is
written by UPDATE_UNIFORM_BUFFER: with parallel chunks those writes belong to the serial part or the overlay.)

Thread-local memory: about 1 MB per thread that touches these tables (mk8_fs_hashes 540 KB, gcopy 230 KB, memo
200 KB); pages a thread never touches cost nothing.
"""

REPLACEMENTS = [
    ('static struct { uint64_t addr, size, seq, uw; VkSpan span; } gcopy[GCOPY_TAB];',
     'static _Thread_local struct { uint64_t addr, size, seq, uw; VkSpan span; } gcopy[GCOPY_TAB];  // MK8 (toolchain/thread_local_statics.py)'),
    ('static uint64_t gcopy_gen;', 'static _Atomic uint64_t gcopy_gen;'),
    ('static uint64_t mk8_uw_gen = 1, mk8_uw_page[1 << 16];', 'static _Atomic uint64_t mk8_uw_gen = 1;\nstatic uint64_t mk8_uw_page[1 << 16];'),
    ('static float tex_sc[2][64][2];', 'static _Thread_local float tex_sc[2][64][2];'),
    ('static uint32_t tex_wh[2][64][2];', 'static _Thread_local uint32_t tex_wh[2][64][2];'),
    ('static uint64_t g_cur_fs_hash;', 'static _Thread_local uint64_t g_cur_fs_hash;'),
    ('static uint32_t gx_tab[', 'static _Thread_local uint32_t gx_tab['),
    ('static VkDescriptorBufferInfo gx_fast;', 'static _Thread_local VkDescriptorBufferInfo gx_fast;'),
    ('static uint64_t mk8_zero_uniform_seq, mk8_zero_uniform_size;', 'static _Thread_local uint64_t mk8_zero_uniform_seq, mk8_zero_uniform_size;'),
    ('static VkSpan mk8_zero_uniform_span;', 'static _Thread_local VkSpan mk8_zero_uniform_span;'),
    ('static Mk8FsHash mk8_fs_hashes[1024];', 'static _Thread_local Mk8FsHash mk8_fs_hashes[1024];'),
    ('    static struct { uint64_t seq, size; uint8_t data[0x800]; VkSpan span; } last[DEDUPE_SLOTS];',
     '    static _Thread_local struct { uint64_t seq, size; uint8_t data[0x800]; VkSpan span; } last[DEDUPE_SLOTS];'),
    ('        static uint64_t last_fs, last_hash;', '        static _Thread_local uint64_t last_fs, last_hash;'),
    ('    static uint64_t ok_gen[7], ok_rev[7], ok_size[7];', '    static _Thread_local uint64_t ok_gen[7], ok_rev[7], ok_size[7];'),
    ('    static VkBuffer ok_buf[7];', '    static _Thread_local VkBuffer ok_buf[7];'),
    ('    static bool ok_valid[7];', '    static _Thread_local bool ok_valid[7];'),
    ('    static struct { uint64_t lo, hi; uint32_t slot; } vc_memo[1024];',
     '    static _Thread_local struct { uint64_t lo, hi; uint32_t slot; } vc_memo[1024];'),
    ('            static struct { NvnTexture *tex; uint64_t vh, frame; uint32_t gen; uint8_t type, has_view; VkImageView view; } memo[4096];',
     '            static _Thread_local struct { NvnTexture *tex; uint64_t vh, frame; uint32_t gen; uint8_t type, has_view; VkImageView view; } memo[4096];'),
]


def prepare(runtime):
    path = runtime/'nvn/vulkan/exec.c'
    text = path.read_text(encoding='utf-8')
    if 'static _Atomic uint64_t gcopy_gen;' in text:
        return
    for old, new in REPLACEMENTS:
        if text.count(old) != 1:
            raise ValueError(f'Thread-local statics boundary changed: {old[:90]!r} ({text.count(old)})')
        text = text.replace(old, new)
    path.write_text(text, encoding='utf-8')

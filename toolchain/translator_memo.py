"""Per-draw work the translation thread repeated with the same inputs, now cached exactly (not gated).

- Pipeline key cache: toolchain/pipeline_key_cache.py keeps the per-draw pipeline key until a bind that pipe_key
  reads bumps the executor's pipe_revision. The game re-binds blend, color, channel-mask, polygon, multisample and
  vertex layout state before most draws, usually with the same bytes, so in a Windows RTX 2060 eight-player race
  (2026-12-07) the key was rebuilt and hashed for nearly every draw. These binds now compare first and bump the
  revision only when the stored state changes; the state after each bind is the same, so every key is the same.
- Fragment-shader hash: draw_ hashes 512 bytes of the fragment shader's code (byte-wise FNV) whenever the shader
  differs from the previous draw's, ~3% of the thread with eight views alternating shaders. A 1,024-entry cache
  keyed by code address keeps the hash with a copy of the 512 bytes it was computed from; a hit requires the code to
  be byte-for-byte the same, so the hash is always the one hmix would return. pipe_key_cached keeps its last 8 keys.
- Program lookup: get_program hashes the stage code addresses and the whole vertex shader key byte by byte and
  probes the shared program table under the lock it shares with the prefetch thread, for every draw (~6%). Each
  thread now keeps its last 8 lookups; a hit needs the same stage mask, the same code addresses and byte-identical
  keys (everything the table's key is hashed from), and returns the table's own entry. Entries are never removed
  from the table except by vk_exec_reset (in-place reboot), which bumps a generation that empties these caches.
- The runtime is built with zig, whose memcmp compares one byte per loop iteration: these caches compare with
  mk8_memeq (8 bytes at a time) instead.
- stage_set zero-filled its 66-row texture scale table (1 KB) for every descriptor set; rows 2-64 are only read
  when the set has binding 18, so they are now zeroed there. The table it copies is the same.

2026-12-08 (same race):
- mk8_cw_before_draw scanned ~100 uniform/vertex ranges per draw for pending compute writes. A stage's uniform
  buffers (or the vertex buffers) that found nothing are skipped until one of their binds (counted in apply_state
  and st_defaults, the only writers of st.ubuf / st.vbuf), a new mk8_cw_mark or a change of the gmem import.
- mk8_list_touch (cmdbuf.c) probed the 8 MB graveyard map for every list read, nearly all of them lists that are not
  buried: mk8_grave_homes counts buried lists per home slot (under the map lock), and a zero count returns at once.
- guest_copy: an inline uniform update dropped every copy shared within the submission; it now drops only copies
  of the 4 KB pages it writes (newest update per page bucket; buckets shared by pages only invalidate more).
- vcache_lookup remembers the slot each range was last found in (a range has at most one entry); the per-frame
  texture view memo has 4,096 entries instead of 1,024.
"""

RS_OLD = '    float rs[66][4] = {{1, 1, 0, 0}};  // ([65]: mirror mode, renderer.m)\n'
RS_NEW = ('    float rs[66][4];  // ([65]: mirror mode, renderer.m)\n'
          '    // MK8 (toolchain/translator_memo.py): rows 0, 1 and 65 now; rows 2-64 only when binding 18 is written\n'
          '    memset(rs[0], 0, sizeof rs[0] * 2); memset(rs[65], 0, sizeof rs[65]); rs[0][0] = rs[0][1] = 1;\n')
RS_USE_OLD = '            for (int t = 0; t < si->ntex && t < 64; t++) { rs[1 + t][0] = tex_sc[sg][t][0]; rs[1 + t][1] = tex_sc[sg][t][1]; }\n'
RS_USE_NEW = '            memset(rs[2], 0, sizeof rs[0] * 63);  // MK8 (toolchain/translator_memo.py): as zero-initialised\n' + RS_USE_OLD

MEMCMP_ANCHOR = '#include <sys/stat.h>\n'
MEMCMP_NEW = MEMCMP_ANCHOR + '''// MK8 (toolchain/translator_memo.py): equality 8 bytes at a time (zig's memcmp compares bytes one by one).
static inline bool mk8_memeq(const void *a, const void *b, size_t n) {
    const unsigned char *p = a, *q = b;
    size_t i = 0;
    for (; i + 8 <= n; i += 8) {
        uint64_t x, y;
        memcpy(&x, p + i, 8);
        memcpy(&y, q + i, 8);
        if (x != y) return false;
    }
    for (; i < n; i++)
        if (p[i] != q[i]) return false;
    return true;
}
'''

PROG_OLD = '''static Prog *get_program(NvnProgram *np, ShaderKey *vkey, ShaderKey *fkey) {  // (toolchain/prefetch_thread.py)
    pthread_mutex_lock(&mk8_tab_lock);
    Prog *p = get_program_unlocked(np, vkey, fkey);
    pthread_mutex_unlock(&mk8_tab_lock);
    return p;
}
'''
PROG_NEW = '''// MK8 (toolchain/translator_memo.py): each thread's last program lookups (same inputs: the table's own entry).
typedef struct { uint64_t code[3], gen; uint32_t mask; Prog *p; ShaderKey vkey, fkey; } Mk8ProgMemo;
static _Atomic uint64_t mk8_prog_memo_gen = 1;
static _Thread_local Mk8ProgMemo mk8_prog_memo[8];
static Prog *get_program(NvnProgram *np, ShaderKey *vkey, ShaderKey *fkey) {  // (toolchain/prefetch_thread.py)
    uint64_t gen = atomic_load(&mk8_prog_memo_gen);
    Mk8ProgMemo *m = &mk8_prog_memo[(np->stages[1].code_addr >> 6 ^ np->stages[0].code_addr >> 9) & 7];
    if (m->p && m->gen == gen && m->mask == np->stage_mask && m->code[0] == np->stages[0].code_addr &&
        m->code[1] == np->stages[1].code_addr && m->code[2] == np->stages[2].code_addr &&
        mk8_memeq(m->fkey.rt_kind, fkey->rt_kind, sizeof fkey->rt_kind) && mk8_memeq(&m->vkey, vkey, sizeof *vkey))
        return m->p;
    pthread_mutex_lock(&mk8_tab_lock);
    Prog *p = get_program_unlocked(np, vkey, fkey);
    pthread_mutex_unlock(&mk8_tab_lock);
    if (p) {
        m->p = p; m->gen = gen; m->mask = np->stage_mask;
        for (int i = 0; i < 3; i++) m->code[i] = np->stages[i].code_addr;
        m->vkey = *vkey;
        memcpy(m->fkey.rt_kind, fkey->rt_kind, sizeof fkey->rt_kind);
    }
    return p;
}
'''
RESET_OLD = '    if (prog_tab) memset(prog_tab, 0, prog_tab_capacity * sizeof *prog_tab);\n'
RESET_NEW = '    atomic_fetch_add(&mk8_prog_memo_gen, 1);  // MK8 (toolchain/translator_memo.py): program lookup caches emptied\n' + RESET_OLD

FS_ANCHOR = 'static void draw_(CmdRec *r, bool indexed) {\n'
FS_HELPER = '''// MK8 (toolchain/translator_memo.py): hmix over a fragment shader's 512 code bytes, cached by address and content.
typedef struct { uint64_t fs, hash; uint8_t code[0x200]; } Mk8FsHash;
static Mk8FsHash mk8_fs_hashes[1024];
static uint64_t mk8_fs_hash(uint64_t fs) {
    const uint8_t *code = (const uint8_t *)(uintptr_t)(fs + 0x30);
    Mk8FsHash *e = &mk8_fs_hashes[(fs >> 4) * 0x9E3779B97F4A7C15ull >> 54];
    if (e->fs == fs && mk8_memeq(e->code, code, sizeof e->code)) return e->hash;
    e->fs = fs;
    memcpy(e->code, code, sizeof e->code);
    e->hash = hmix(1469598103934665603ull, e->code, sizeof e->code);
    return e->hash;
}

'''
FS_OLD = '            last_hash = fs ? hmix(1469598103934665603ull, (const void *)(uintptr_t)(fs + 0x30), 0x200) : 0;\n'
FS_NEW = '            last_hash = fs ? mk8_fs_hash(fs) : 0;  // MK8 (toolchain/translator_memo.py)\n'

VC_OLD = ('    VcEnt *e = NULL;\n'
          '    for (int probe = 0; probe < 16; probe++, slot = (slot + 1) & (VC_TAB - 1)) {\n')
VC_NEW = ('    VcEnt *e = NULL;\n'
          '    // MK8 (toolchain/translator_memo.py): where this range was found last (a range has at most one entry)\n'
          '    static struct { uint64_t lo, hi; uint32_t slot; } vc_memo[1024];\n'
          '    const uint32_t vc_mi = (uint32_t)((h ^ (h >> 32)) >> 22) & 1023;\n'
          '    if (vc_memo[vc_mi].lo == lo && vc_memo[vc_mi].hi == hi) {\n'
          '        VcEnt *c = &vc_tab[vc_memo[vc_mi].slot];\n'
          '        if (c->buf && c->lo == lo && c->hi == hi) e = c;\n'
          '    }\n'
          '    for (int probe = 0; !e && probe < 16; probe++, slot = (slot + 1) & (VC_TAB - 1)) {\n')
VC_KEEP_OLD = '    if (e->epoch != vc_epoch) {  // (pages turned GPU-written since: is this range one of them?)\n'
VC_KEEP_NEW = ('    vc_memo[vc_mi].lo = lo; vc_memo[vc_mi].hi = hi; vc_memo[vc_mi].slot = (uint32_t)(e - vc_tab);  // MK8 (toolchain/translator_memo.py)\n'
               + VC_KEEP_OLD)

GCOPY_OLD = '''static struct { uint64_t addr, size, seq; VkSpan span; } gcopy[GCOPY_TAB];
static uint64_t gcopy_gen;  // bumped to drop every shared copy (guest memory written mid-list)
static void guest_copy_flush(void) { gcopy_gen++; }
static VkSpan guest_copy(uint64_t addr, uint64_t size) {
    MK8_DP_SCOPE(MK8_DP_COPY);
    uint64_t seq = vk_pending_seq() + (gcopy_gen << 40), h = (addr * 0x9E3779B97F4A7C15ull) ^ (size * 0xC2B2AE3D27D4EB4Full);
    uint32_t slot = (uint32_t)(h ^ (h >> 32)) & (GCOPY_TAB - 1);
    if (gcopy[slot].seq == seq && gcopy[slot].addr == addr && gcopy[slot].size == size) return gcopy[slot].span;
    VkSpan s = vk_transient_copy((const void *)(uintptr_t)addr, size, 256);
    gcopy[slot].addr = addr; gcopy[slot].size = size; gcopy[slot].seq = seq; gcopy[slot].span = s;
    return s;
}
'''
GCOPY_NEW = '''static struct { uint64_t addr, size, seq, uw; VkSpan span; } gcopy[GCOPY_TAB];
static uint64_t gcopy_gen;  // bumped to drop every shared copy (guest memory written mid-list)
static void guest_copy_flush(void) { gcopy_gen++; }
// MK8 (toolchain/translator_memo.py): inline uniform updates (about one per two draws in an eight-player race) drop
// only the shared copies of the 4 KB pages they write: mk8_uw_page holds the newest update per page bucket (pages
// sharing a bucket count as written too), and a shared copy is used while no update since it touched its pages.
static uint64_t mk8_uw_gen = 1, mk8_uw_page[1 << 16];
static void mk8_uw_note(uint64_t addr, uint64_t size) {
    mk8_uw_gen++;
    if (!size) return;
    for (uint64_t pg = addr >> 12, last = (addr + size - 1) >> 12, n = 0; pg <= last && n <= (1u << 16); pg++, n++)
        mk8_uw_page[pg & 0xFFFF] = mk8_uw_gen;
}
static bool mk8_uw_since(uint64_t addr, uint64_t size, uint64_t gen) {
    if (!size) return false;
    uint64_t first = addr >> 12, last = (addr + size - 1) >> 12;
    if (last - first >= (1u << 16)) return true;
    for (uint64_t pg = first; pg <= last; pg++)
        if (mk8_uw_page[pg & 0xFFFF] > gen) return true;
    return false;
}
static VkSpan guest_copy(uint64_t addr, uint64_t size) {
    MK8_DP_SCOPE(MK8_DP_COPY);
    uint64_t seq = vk_pending_seq() + (gcopy_gen << 40), h = (addr * 0x9E3779B97F4A7C15ull) ^ (size * 0xC2B2AE3D27D4EB4Full);
    uint32_t slot = (uint32_t)(h ^ (h >> 32)) & (GCOPY_TAB - 1);
    if (gcopy[slot].seq == seq && gcopy[slot].addr == addr && gcopy[slot].size == size &&
        !mk8_uw_since(addr, size, gcopy[slot].uw)) return gcopy[slot].span;
    VkSpan s = vk_transient_copy((const void *)(uintptr_t)addr, size, 256);
    gcopy[slot].addr = addr; gcopy[slot].size = size; gcopy[slot].seq = seq; gcopy[slot].span = s; gcopy[slot].uw = mk8_uw_gen;
    return s;
}
'''
UPDATE_OLD = '''            memcpy((void *)(uintptr_t)(r->x[0] + r->x[2]), x, r->x[3]);
            guest_copy_flush();  // (cbuf copies shared within the submission are stale now)
'''
UPDATE_NEW = '''            memcpy((void *)(uintptr_t)(r->x[0] + r->x[2]), x, r->x[3]);
            mk8_uw_note(r->x[0] + r->x[2], r->x[3]);  // MK8 (toolchain/translator_memo.py): its pages' shared copies are stale
'''

PKC_OLD = '''static _Thread_local PipeKeyCache pipe_key_cache;

static uint64_t pipe_key_cached(const ExecState *s, const PassLayout *pl, Prog *pr, int topo_class, PipeKey *out) {
    PipeKeyCache *c = &pipe_key_cache;
    if (c->valid && c->state == s && c->revision == s->pipe_revision && c->prog == pr &&
        c->topo_class == topo_class && !memcmp(&c->layout, pl, sizeof *pl)) {
        *out = c->key;
        return c->hash;
    }
    pipe_key(s, pl, pr, topo_class, out);
'''
PKC_NEW = '''// MK8 (toolchain/translator_memo.py): the last 8 keys (draws alternating programs under the same state hit).
static _Thread_local PipeKeyCache pipe_key_cache[8];
static _Thread_local unsigned pipe_key_cache_next;

static uint64_t pipe_key_cached(const ExecState *s, const PassLayout *pl, Prog *pr, int topo_class, PipeKey *out) {
    for (int i = 0; i < 8; i++) {
        PipeKeyCache *c = &pipe_key_cache[i];
        if (c->valid && c->prog == pr && c->state == s && c->revision == s->pipe_revision &&
            c->topo_class == topo_class && mk8_memeq(&c->layout, pl, sizeof *pl)) {
            *out = c->key;
            return c->hash;
        }
    }
    PipeKeyCache *c = &pipe_key_cache[pipe_key_cache_next++ & 7];
    pipe_key(s, pl, pr, topo_class, out);
'''

CW_BITS_OLD = '        mk8_cw_bits[pg >> 6] |= 1ull << (pg & 63);\n'
CW_BITS_NEW = CW_BITS_OLD + '    mk8_cw_gen++;  // MK8 (toolchain/translator_memo.py): pending pages added\n'
CW_DECL_OLD = 'static bool mk8_cw_any;\n'
CW_DECL_NEW = CW_DECL_OLD + '''// MK8 (toolchain/translator_memo.py): mk8_cw_gen counts compute-write marks; mk8_cw_bind_rev counts binds of the
// executor's state (st) and its resets: [0-5] uniform buffers of each stage, [6] vertex buffers.
static uint64_t mk8_cw_gen, mk8_cw_bind_rev[7];
'''
CW_DRAW_OLD = '''    if (!mk8_cw_any) return;
    int why = -1;
    for (int s = 0; s < 5 && why < 0; s++) if (mk8_cw_stage_pending(s)) why = 0;
    for (int i = 0; i < 16 && why < 0; i++) {
        Range v = st.vbuf[i];
        if (v.addr && mk8_cw_pending(v.addr, v.size ? v.size : 1u << 20) && !(v.size && mk8_vtx_direct_ok(v.addr, v.size))) why = 1;
    }
'''
CW_DRAW_NEW = '''    if (!mk8_cw_any) return;
    int why = -1;
    // MK8 (toolchain/translator_memo.py): a stage's uniform buffers (k = stage) or the vertex buffers (k = 6) found
    // nothing for the same bindings, the same pending pages and the same guest-memory import: still nothing.
    static uint64_t ok_gen[7], ok_rev[7], ok_size[7];
    static VkBuffer ok_buf[7];
    static bool ok_valid[7];
#define MK8_CW_SAME(k) (ok_valid[k] && ok_gen[k] == mk8_cw_gen && ok_rev[k] == mk8_cw_bind_rev[k] && ok_size[k] == gmem_size && ok_buf[k] == gmem_buf)
#define MK8_CW_OK(k) (ok_valid[k] = true, ok_gen[k] = mk8_cw_gen, ok_rev[k] = mk8_cw_bind_rev[k], ok_size[k] = gmem_size, ok_buf[k] = gmem_buf)
    for (int s = 0; s < 5 && why < 0; s++) {
        if (MK8_CW_SAME(s)) continue;
        if (mk8_cw_stage_pending(s)) why = 0; else MK8_CW_OK(s);
    }
    if (why < 0 && !MK8_CW_SAME(6)) {
        for (int i = 0; i < 16 && why < 0; i++) {
            Range v = st.vbuf[i];
            if (v.addr && mk8_cw_pending(v.addr, v.size ? v.size : 1u << 20) && !(v.size && mk8_vtx_direct_ok(v.addr, v.size))) why = 1;
        }
        if (why < 0) MK8_CW_OK(6);
    }
#undef MK8_CW_SAME
#undef MK8_CW_OK
'''
CW_VBUF_OLD = '''        case CMD_BIND_VERTEX_BUFFERS:
            for (uint64_t i = 0; i < r->x[1] && r->x[0] + i < 16; i++) memcpy(&s->vbuf[r->x[0] + i], (uint8_t *)x + i * 16, 16);
'''
CW_VBUF_NEW = CW_VBUF_OLD + '            if (s == &st) mk8_cw_bind_rev[6]++;  // MK8 (toolchain/translator_memo.py)\n'
CW_UBUF_OLD = '''        case CMD_BIND_UNIFORM_BUFFERS:
            for (uint64_t i = 0; i < r->x[2] && r->x[1] + i < 18 && r->x[0] < 6; i++)
                memcpy(&s->ubuf[r->x[0]][r->x[1] + i], (uint8_t *)x + i * 16, 16);
'''
CW_UBUF_NEW = CW_UBUF_OLD + '            if (s == &st && r->x[0] < 6) mk8_cw_bind_rev[r->x[0]]++;  // MK8 (toolchain/translator_memo.py)\n'
CW_RESET_OLD = '    uint64_t pipe_revision = st.pipe_revision + 1;\n'
CW_RESET_NEW = CW_RESET_OLD + '    for (int k = 0; k < 7; k++) mk8_cw_bind_rev[k]++;  // MK8 (toolchain/translator_memo.py)\n'

EDITS = [
    ('        case CMD_BIND_BLEND: { uint8_t *b = x; memcpy(s->blend[b[0] & 7], b, 8); s->pipe_revision++; return true; }\n',
     '        case CMD_BIND_BLEND: { uint8_t *b = x; if (!mk8_memeq(s->blend[b[0] & 7], b, 8)) { memcpy(s->blend[b[0] & 7], b, 8); s->pipe_revision++; } return true; }  // MK8 (toolchain/translator_memo.py)\n',
     'blend'),
    ('        case CMD_BIND_CHANNEL_MASK: memcpy(&s->channel_mask, x, 4); s->pipe_revision++; return true;\n',
     '        case CMD_BIND_CHANNEL_MASK: if (!mk8_memeq(&s->channel_mask, x, 4)) { memcpy(&s->channel_mask, x, 4); s->pipe_revision++; } return true;\n',
     'channel mask'),
    ('        case CMD_BIND_COLOR: memcpy(s->color_state, x, 4); s->pipe_revision++; return true;\n',
     '        case CMD_BIND_COLOR: if (!mk8_memeq(s->color_state, x, 4)) { memcpy(s->color_state, x, 4); s->pipe_revision++; } return true;\n',
     'color'),
    ('        case CMD_BIND_MULTISAMPLE: memcpy(s->ms, x, 0x18); s->pipe_revision++; return true;\n',
     '        case CMD_BIND_MULTISAMPLE: if (!mk8_memeq(s->ms, x, 0x18)) { memcpy(s->ms, x, 0x18); s->pipe_revision++; } return true;\n',
     'multisample'),
    ('        case CMD_BIND_POLYGON: memcpy(s->poly, x, 4); s->pipe_revision++; return true;\n',
     '        case CMD_BIND_POLYGON: if (!mk8_memeq(s->poly, x, 4)) { memcpy(s->poly, x, 4); s->pipe_revision++; } return true;\n',
     'polygon'),
    ('''        case CMD_BIND_VERTEX_ATTRIB:
            s->nattrib = (int)r->x[0] > 16 ? 16 : (int)r->x[0];
            memcpy(s->attrib, x, s->nattrib * 4);
            s->pipe_revision++;
            return true;
''', '''        case CMD_BIND_VERTEX_ATTRIB: {
            int n = (int)r->x[0] > 16 ? 16 : (int)r->x[0];
            if (n == s->nattrib && mk8_memeq(s->attrib, x, n * 4)) return true;  // (same layout)
            s->nattrib = n;
            memcpy(s->attrib, x, s->nattrib * 4);
            s->pipe_revision++;
            return true;
        }
''', 'vertex attributes'),
    ('''        case CMD_BIND_VERTEX_STREAM:
            s->nstream = (int)r->x[0] > 16 ? 16 : (int)r->x[0];
            memcpy(s->stream, x, s->nstream * 8);
            s->pipe_revision++;
            return true;
''', '''        case CMD_BIND_VERTEX_STREAM: {
            int n = (int)r->x[0] > 16 ? 16 : (int)r->x[0];
            if (n == s->nstream && mk8_memeq(s->stream, x, n * 8)) return true;  // (same streams)
            s->nstream = n;
            memcpy(s->stream, x, s->nstream * 8);
            s->pipe_revision++;
            return true;
        }
''', 'vertex streams'),
    ("            static struct { NvnTexture *tex; uint64_t vh, frame; uint32_t gen; uint8_t type, has_view; VkImageView view; } memo[1024];\n",
     "            static struct { NvnTexture *tex; uint64_t vh, frame; uint32_t gen; uint8_t type, has_view; VkImageView view; } memo[4096];  // MK8 (toolchain/translator_memo.py): 1024 thrashed with eight views\n",
     'texture view memo'),
    ("            uint32_t ms = (uint32_t)((((uintptr_t)e->tex >> 4) ^ vh ^ (uint64_t)st_->type * 0x9E3779B97F4A7C15ull) & 1023);\n",
     "            uint32_t ms = (uint32_t)((((uintptr_t)e->tex >> 4) ^ vh ^ (uint64_t)st_->type * 0x9E3779B97F4A7C15ull) & 4095);\n",
     'texture view memo slot'),
]


TOUCH_OLD = '''void mk8_list_touch(uint64_t handle) {  // any reader of a list: a buried one is still in use
    if (!handle) return;
'''
TOUCH_NEW = TOUCH_OLD + '''    // MK8 (toolchain/translator_memo.py): no buried list has this home slot: not buried, nothing to record (most
    // reads are of live lists; the map is 8 MB, so the probe missed the cache once per list).
    if (!__atomic_load_n(&mk8_grave_homes[mk8_grave_slot((uintptr_t)handle)], __ATOMIC_RELAXED)) return;
'''
HOMES_OLD = '''static uint32_t mk8_grave_find(uintptr_t p) {'''
HOMES_NEW = '''// MK8 (toolchain/translator_memo.py): buried lists per home slot (255: sticky), changed under the map lock.
static uint8_t mk8_grave_homes[MK8_GRAVE_MAP];
static void mk8_grave_home(uintptr_t p, int d) {
    uint8_t *c = &mk8_grave_homes[mk8_grave_slot(p)];
    if (*c != 255) __atomic_store_n(c, (uint8_t)(*c + d), __ATOMIC_RELAXED);
}
''' + HOMES_OLD
REMEMBER_OLD = '''    mk8_grave_map[i].mem = (uintptr_t)mem, mk8_grave_map[i].at = mk8_grave_map[i].read = at;
'''
REMEMBER_NEW = '''    if (!mk8_grave_map[i].mem) mk8_grave_home((uintptr_t)mem, 1);  // MK8 (toolchain/translator_memo.py)
''' + REMEMBER_OLD
FORGET_OLD = '''    if (mk8_grave_map[i].mem) {  // backward-shift deletion keeps every other entry reachable
'''
FORGET_NEW = FORGET_OLD + '''        mk8_grave_home(mk8_grave_map[i].mem, -1);  // MK8 (toolchain/translator_memo.py)
'''


def patch_cmdbuf(text):
    if 'translator_memo.py' in text:
        raise ValueError('Translator memo already prepared (cmdbuf.c)')
    for old, new, name in ((TOUCH_OLD, TOUCH_NEW, 'mk8_list_touch'), (HOMES_OLD, HOMES_NEW, 'mk8_grave_find'),
                           (REMEMBER_OLD, REMEMBER_NEW, 'mk8_grave_remember'), (FORGET_OLD, FORGET_NEW, 'mk8_grave_forget')):
        if text.count(old) != 1:
            raise ValueError(f'Translator memo boundary changed: {name}')
        text = text.replace(old, new)
    return text


def patch_exec(text):
    if "translator_memo.py" in text:
        raise ValueError('Translator memo already prepared')
    for old, new, name in EDITS:
        if text.count(old) != 1:
            raise ValueError(f'Translator memo boundary changed: {name}')
        text = text.replace(old, new)
    for old, new, name in ((CW_DECL_OLD, CW_DECL_NEW, 'compute-write state'), (CW_BITS_OLD, CW_BITS_NEW, 'mk8_cw_mark'),
                           (CW_DRAW_OLD, CW_DRAW_NEW, 'mk8_cw_before_draw'), (CW_VBUF_OLD, CW_VBUF_NEW, 'vertex buffer binds'),
                           (CW_UBUF_OLD, CW_UBUF_NEW, 'uniform buffer binds'), (CW_RESET_OLD, CW_RESET_NEW, 'st_defaults'),
                           (VC_OLD, VC_NEW, 'vcache_lookup'), (VC_KEEP_OLD, VC_KEEP_NEW, 'vcache_lookup entry'),
                           (GCOPY_OLD, GCOPY_NEW, 'guest_copy'), (UPDATE_OLD, UPDATE_NEW, 'inline uniform update'),
                           (PKC_OLD, PKC_NEW, 'pipe_key_cached'),
                           (PROG_OLD, PROG_NEW, 'get_program'), (RESET_OLD, RESET_NEW, 'vk_exec_reset'),
                           (RS_OLD, RS_NEW, 'stage_set scale rows'), (RS_USE_OLD, RS_USE_NEW, 'stage_set binding 18'),
                           (MEMCMP_ANCHOR, MEMCMP_NEW, 'includes')):
        if text.count(old) != 1:
            raise ValueError(f'Translator memo boundary changed: {name}')
        text = text.replace(old, new)
    for old, name in ((FS_ANCHOR, 'draw_'), (FS_OLD, 'fragment shader hash')):
        if text.count(old) != 1:
            raise ValueError(f'Translator memo boundary changed: {name}')
    text = text.replace(FS_ANCHOR, FS_HELPER + FS_ANCHOR)
    return text.replace(FS_OLD, FS_NEW)


def prepare(runtime):
    path = runtime/'nvn/vulkan/exec.c'
    path.write_text(patch_exec(path.read_text(encoding='utf-8')), encoding='utf-8')
    path = runtime/'nvn/cmdbuf.c'
    path.write_text(patch_cmdbuf(path.read_text(encoding='utf-8')), encoding='utf-8')

"""Transient memory for several translation threads at once (for parallel translation, MK8_PAR_EXEC).

vk_transient hands out per-submission GPU memory from 64 MB chunks: one active chunk is bump-allocated, and a chunk
is reused once every submission that allocated from it has completed. Parallel translation allocates from every
worker (vertex and index copies, uniforms, descriptor tables: about every draw), so one shared active chunk would need
a lock per allocation.

While `mk8_transient_threaded` is set, each thread bump-allocates from a chunk of its own instead and takes the lock
only to pick its next chunk. A chunk keeps the same lifetime as before: its seq is the pending submission of its
last allocation, and it is picked again only when that submission is done and no thread owns it. Clearing the
switch (mk8_transient_set_threaded(false), only once no worker allocates any more) gives the workers' chunks back:
their thread-local picks belong to an older generation and are never used again.

With the switch clear (one translation thread) vk_transient runs as before; the only change there is that the chunk
table no longer moves (a fixed table instead of realloc, so a worker's chunk stays put while another thread adds one).
The texture lock (toolchain/texture_threads.py) no longer covers vk_transient: it is thread-safe on its own now.
"""

DECLARATIONS = '''
// MK8 (toolchain/transient_threads.py): per-thread transient chunks while translation is threaded
extern bool mk8_transient_threaded;
void mk8_transient_set_threaded(bool on);  // only while no other thread allocates
'''
VK_H_ANCHOR = 'VkSpan vk_transient(uint64_t size, uint64_t align);'

STRUCT = 'typedef struct { VkBuffer buf; VmaAllocation mem; uint8_t *ptr; uint64_t size, used, seq; } Chunk;\nstatic Chunk *chunks;\n'
STRUCT_NEW = '''typedef struct { VkBuffer buf; VmaAllocation mem; uint8_t *ptr; uint64_t size, used, seq; bool owned; } Chunk;
#define MK8TR_MAX_CHUNKS 1024  // MK8 (toolchain/transient_threads.py): a fixed table (workers keep pointers into it)
static Chunk chunks[MK8TR_MAX_CHUNKS];
'''
GROW = '    chunks = realloc(chunks, (nchunks + 1) * sizeof *chunks);\n'
GROW_NEW = '    if (nchunks == MK8TR_MAX_CHUNKS) FATAL("[vk] transient ring: %d chunks in use\\n", nchunks);\n'

THREADED = r'''
// MK8 (toolchain/transient_threads.py)
bool mk8_transient_threaded;
static pthread_mutex_t mk8tr_lock = PTHREAD_MUTEX_INITIALIZER;
static uint32_t mk8tr_gen = 1;              // a thread's pick is its own only within one threaded period
static __thread int mk8tr_active = -1;
static __thread uint32_t mk8tr_active_gen;
void mk8_transient_set_threaded(bool on) {
    if (on == __atomic_load_n(&mk8_transient_threaded, __ATOMIC_ACQUIRE)) return;
    pthread_mutex_lock(&mk8tr_lock);
    for (int i = 0; i < nchunks; i++) chunks[i].owned = false;  // (the workers' chunks: free once their seq is done)
    __atomic_add_fetch(&mk8tr_gen, 1, __ATOMIC_RELEASE);
    __atomic_store_n(&mk8_transient_threaded, on, __ATOMIC_RELEASE);
    pthread_mutex_unlock(&mk8tr_lock);
}
static VkSpan mk8tr_alloc(uint64_t size, uint64_t align) {
    uint64_t pending = vk_pending_seq();  // (constant while the chunks run: they never submit)
    uint32_t gen = __atomic_load_n(&mk8tr_gen, __ATOMIC_ACQUIRE);
    if (mk8tr_active >= 0 && mk8tr_active_gen == gen) {
        Chunk *c = &chunks[mk8tr_active];
        uint64_t off = (c->used + align - 1) & ~(align - 1);
        if (off + size <= c->size) {
            c->used = off + size;
            c->seq = pending;
            __atomic_add_fetch(&stat_upload_bytes, size, __ATOMIC_RELAXED);
            return (VkSpan){c->buf, off, c->ptr + off};
        }
    }
    pthread_mutex_lock(&mk8tr_lock);
    if (mk8tr_active >= 0 && mk8tr_active_gen == gen) chunks[mk8tr_active].owned = false;
    uint64_t done = vk_completed_seq();
    int pick = -1;
    for (int i = 0; i < nchunks; i++)
        if (i != active && !chunks[i].owned && chunks[i].seq <= done && chunks[i].size >= size) { pick = i; break; }
    if (pick < 0) pick = new_chunk(size > CHUNK_SIZE ? size : CHUNK_SIZE);
    chunks[pick].owned = true;
    chunks[pick].used = size;
    chunks[pick].seq = pending;
    pthread_mutex_unlock(&mk8tr_lock);
    mk8tr_active = pick;
    mk8tr_active_gen = gen;
    __atomic_add_fetch(&stat_upload_bytes, size, __ATOMIC_RELAXED);
    return (VkSpan){chunks[pick].buf, 0, chunks[pick].ptr};
}
'''
RETIRE = 'static void ring_retire(void) {}  // chunks are recycled lazily in vk_transient\n'

ENTRY = 'VkSpan vk_transient(uint64_t size, uint64_t align) {\n    if (align < 16) align = 16;\n'
ENTRY_NEW = ENTRY + ('    if (__atomic_load_n(&mk8_transient_threaded, __ATOMIC_ACQUIRE)) return mk8tr_alloc(size, align);  '
                     '// MK8 (toolchain/transient_threads.py)\n')
# (one thread: chunks a threaded period left behind are free again; the single-thread pick never sees owned ones)
PICK = '        if (i != active && chunks[i].seq <= done && chunks[i].size >= size) { pick = i; break; }\n'


def replace(text, old, new, file):
    if text.count(old) != 1:
        raise ValueError(f'{file}: transient ring boundary changed: {old[:80]!r}')
    return text.replace(old, new)


def prepare(runtime):
    vulkan = runtime/'nvn/vulkan'
    vk_h = vulkan/'vk.h'
    text = vk_h.read_text(encoding='utf-8')
    if 'mk8_transient_threaded' not in text:
        vk_h.write_text(replace(text, VK_H_ANCHOR, VK_H_ANCHOR + DECLARATIONS, 'vk.h'), encoding='utf-8')
    path = vulkan/'exec.c'
    text = path.read_text(encoding='utf-8')
    if 'mk8tr_alloc' in text:
        return
    if text.count(PICK) != 1:
        raise ValueError('exec.c: transient ring boundary changed: chunk pick')
    text = replace(text, STRUCT, STRUCT_NEW, 'exec.c')
    text = replace(text, GROW, GROW_NEW, 'exec.c')
    text = replace(text, RETIRE, RETIRE + THREADED, 'exec.c')
    text = replace(text, ENTRY, ENTRY_NEW, 'exec.c')
    path.write_text(text, encoding='utf-8')

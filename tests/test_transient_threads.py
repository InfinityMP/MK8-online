"""Threads allocating transient memory at once get disjoint spans; afterwards one thread allocates as before."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'toolchain'))
from native import DEFAULT_COMPILER

UPSTREAM = ROOT/'upstream/smm2recomp/recomp'


def include_dirs():
    """Vulkan and VMA headers: MK8_TEST_INCLUDE (os.pathsep-separated), else the build's dependency folders."""
    import host
    dirs = [Path(p) for p in os.environ.get('MK8_TEST_INCLUDE', '').split(os.pathsep) if p]
    dirs += [host.DEPS/'include', host.TOOLS/'deps/linux/include', Path('/opt/homebrew/include'), Path('/usr/include')]
    return [d for d in dirs if d.is_dir()]


def has_headers():
    dirs = include_dirs()
    return any((d/'vk_mem_alloc.h').is_file() for d in dirs) and any((d/'vulkan/vulkan.h').is_file() for d in dirs)


HARNESS = r'''
#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vulkan/vulkan.h>
#include "vk_mem_alloc.h"
#define FATAL(...) (fprintf(stderr, __VA_ARGS__), exit(9))
#define LOG(...) ((void)0)
#define VK_CHECK(x) do { if ((x) != VK_SUCCESS) exit(8); } while (0)
#define MK8_DP_SCOPE(x) ((void)0)
typedef struct { VkBuffer buf; uint64_t off; void *ptr; } VkSpan;
static struct { VmaAllocator vma; } g_vk;
static uint64_t stat_upload_bytes, pending_seq = 1, completed_seq = 0;
static uint64_t vk_pending_seq(void) { return pending_seq; }
static uint64_t vk_completed_seq(void) { return completed_seq; }
static int buffers;
VkResult vmaCreateBuffer(VmaAllocator a, const VkBufferCreateInfo *bi, const VmaAllocationCreateInfo *ai, VkBuffer *buf,
                         VmaAllocation *mem, VmaAllocationInfo *info) {
    (void)a; (void)ai;
    *buf = (VkBuffer)(uintptr_t)++buffers; *mem = NULL;
    info->pMappedData = calloc(1, bi->size); info->memoryType = 0;
    return info->pMappedData ? VK_SUCCESS : VK_ERROR_OUT_OF_HOST_MEMORY;
}
void vmaGetMemoryTypeProperties(VmaAllocator a, uint32_t t, VkMemoryPropertyFlags *f) { (void)a; (void)t; *f = 0; }
%(ring)s
#define N 4
#define PER 200000
static void *worker(void *arg) {
    uintptr_t id = (uintptr_t)arg;
    for (int i = 0; i < PER; i++) {
        uint64_t size = 16 + (uint64_t)((i * 7919 + id * 31) %% 600);
        VkSpan s = vk_transient(size, i & 1 ? 256 : 16);
        memset(s.ptr, (int)(0x10 + id), size);
        if (s.off & ((i & 1 ? 256 : 16) - 1)) return (void *)1;  /* aligned */
    }
    return NULL;
}
int main(void) {
    VkSpan a = vk_transient(100, 16), b = vk_transient(100, 16);  /* one thread: bump allocation in one chunk */
    if (a.buf != b.buf || b.off != 112) return 1;
    mk8_transient_set_threaded(true);
    pthread_t th[N];
    for (uintptr_t i = 0; i < N; i++) pthread_create(&th[i], NULL, worker, (void *)i);
    for (int i = 0; i < N; i++) { void *r; pthread_join(th[i], &r); if (r) return 2; }
    mk8_transient_set_threaded(false);
    /* every chunk a worker used holds that worker's byte only (no span handed to two threads) */
    int used = 0;
    for (int c = 0; c < nchunks; c++) {
        if (chunks[c].owned) return 3;
        if (c == active) continue;
        uint8_t first = chunks[c].ptr[0];
        if (!first) continue;
        used++;
        for (uint64_t k = 0; k < chunks[c].used; k++) {
            uint8_t v = chunks[c].ptr[k];
            if (v && v != first) { printf("chunk %%d mixes %%02x and %%02x at %%llu\n", c, first, v, (unsigned long long)k); return 4; }
        }
    }
    if (used < N) return 5;
    /* the workers' chunks are free again once their submission is done; until then a new one is made */
    int before = nchunks;
    VkSpan big = vk_transient(70ull << 20, 16);
    if (nchunks != before + 1) return 6;
    completed_seq = pending_seq; pending_seq++;
    VkSpan c = vk_transient(80ull << 20, 16);  /* bigger than every chunk but the last: a new one again */
    (void)big; (void)c;
    if (nchunks != before + 2) return 7;
    VkSpan d = vk_transient(32ull << 20, 16);  /* the active one is full: a done worker chunk is reused */
    if (nchunks != before + 2 || d.buf == c.buf) return 8;
    return 0;
}
'''


@unittest.skipUnless(DEFAULT_COMPILER.is_file() and (UPSTREAM/'runtime/nvn/vulkan/exec.c').is_file() and has_headers(),
                     'Native compiler, upstream sources and Vulkan/VMA headers required')
class TransientThreadsTests(unittest.TestCase):
    def test_threads_get_disjoint_spans(self):
        from host import prepare_host_sources
        with tempfile.TemporaryDirectory() as folder:
            runtime = prepare_host_sources(UPSTREAM, Path(folder)/'out')
            text = (runtime/'nvn/vulkan/exec.c').read_text(encoding='utf-8')
            start = text.index('// ================================================================== transient memory ring')
            end = text.index('// GPU -> CPU copies')
            ring = text[start:end].replace('VkSpan vk_transient(', 'static VkSpan vk_transient(')
            ring = ring.replace('void mk8_transient_set_threaded(', 'static void mk8_transient_set_threaded(')
            ring = ring.replace('bool mk8_transient_threaded;', 'static bool mk8_transient_threaded;')
            c = Path(folder)/'ring.c'
            exe = Path(folder)/'ring'
            c.write_text(HARNESS % {'ring': ring}, encoding='utf-8')
            flags = [f'-I{d}' for d in include_dirs()]
            build = subprocess.run([str(DEFAULT_COMPILER), '-std=gnu11', '-O2', '-pthread', *flags, str(c), '-o', str(exe)],
                                   capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr[-3000:])
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=120)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


if __name__ == '__main__':
    unittest.main()

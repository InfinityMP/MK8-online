// Record the sites of the mk8dx-8p port (runtime/mk8/eight_players): run the mod's install routine (exl_main) against
// the decompressed MK8 4.0.1 main mapped at its guest address, and print every hook site and instruction word it
// installs. tools/eight_players_sites.py builds this with the vendored source and turns its output into the site list
// the generator and the runtime share.
//
// Usage: eight_players_record <decompressed main>
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>

#define MAIN_BASE 0x7000000000ull
#define WINDOW 0x4000000ull

void exl_main(void *, void *);

int mk8_8p_register(uint64_t addr, int kind, void *fn) {
    (void)fn;
    printf("site %#llx %d\n", (unsigned long long)addr, kind);
    return 1;
}

int mk8_8p_write_word(uint64_t addr, uint32_t value) {
    if (addr < MAIN_BASE || addr + 4 > MAIN_BASE + WINDOW) { fprintf(stderr, "word outside main %#llx\n", (unsigned long long)addr); exit(3); }
    printf("word %#llx %#010x %#010x\n", (unsigned long long)addr, *(uint32_t *)(uintptr_t)addr, value);
    *(uint32_t *)(uintptr_t)addr = value;
    return 1;
}

uint64_t mk8_8p_call(uint64_t addr, const uint64_t x[8], int nx, const uint64_t v[8], int nv, uint64_t *v0, int original) {
    (void)x; (void)nx; (void)v; (void)nv; (void)v0; (void)original;
    fprintf(stderr, "guest call to main+%#llx during install\n", (unsigned long long)(addr - MAIN_BASE));
    exit(4);
}

uint64_t mk8_8p_host_function(const char *name, void (*fn)(void *)) { (void)name; (void)fn; return 0; }
uint64_t mk8_8p_ticks(void) { return 0; }
void mk8_8p_log(const char *line) { fprintf(stderr, "%s\n", line); }
int mk8_8p_trace(void) { return 1; }

int main(int argc, char **argv) {
    if (argc != 2) { fprintf(stderr, "usage: %s <decompressed main>\n", argv[0]); return 2; }
    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror(argv[1]); return 2; }
    void *m = mmap((void *)(uintptr_t)MAIN_BASE, WINDOW, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0);
    if (m != (void *)(uintptr_t)MAIN_BASE) { perror("mmap"); return 2; }
    size_t n = fread(m, 1, WINDOW, f);
    fclose(f);
    if (n < 0x1000000) { fprintf(stderr, "short main image\n"); return 2; }
    exl_main(NULL, NULL);
    printf("done\n");
    return 0;
}

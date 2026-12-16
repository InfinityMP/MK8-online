// 5-8 player local split screen (issue #261): the runtime side of the mk8dx-8p port (runtime/mk8/eight_players).
//
// The mod (an exlaunch subsdk9 for the Switch) installs inline hooks, function hooks and instruction-word patches at
// run time. Here the generated game code carries, at every site the mod uses (toolchain/eight_players.py), a call to
// mk8_8p_inline / mk8_8p_entry or a switch on the instruction word in guest memory. This file keeps the table of
// installed callbacks, calls guest functions for the mod's C++ (shim.hpp) and starts it at boot.
//
// MK8_EIGHT_PLAYERS=1 turns it on. Off, no callback is installed and no word is changed: every site runs the original
// instruction.
#include "rt.h"
#include "kernel.h"
#include <stdlib.h>
#include <string.h>

enum { MK8_8P_INLINE = 1, MK8_8P_ENTRY = 2 };
typedef void (*Mk8InlineFn)(Cpu *c);
typedef int (*Mk8EntryFn)(Cpu *c);

typedef struct {
    uint64_t addr;
    int kind;
    void *fn;
} Mk8Site;

// Open addressing; sites are installed once at boot, on the guest main thread, before any other guest thread exists.
#define MK8_8P_SITES 2048
static Mk8Site mk8_8p_sites[MK8_8P_SITES];
static int mk8_8p_count;
static int mk8_8p_active;
static __thread uint64_t mk8_8p_bypass;  // Orig(): the next entry of this function runs the original

static Mk8Site *mk8_8p_slot(uint64_t addr, int create) {
    unsigned h = (unsigned)((addr >> 2) * 2654435761u) & (MK8_8P_SITES - 1);
    for (unsigned n = 0; n < MK8_8P_SITES; n++, h = (h + 1) & (MK8_8P_SITES - 1)) {
        Mk8Site *s = &mk8_8p_sites[h];
        if (s->addr == addr) return s;
        if (!s->addr) {
            if (!create) return NULL;
            if (mk8_8p_count >= MK8_8P_SITES / 2) FATAL("[mk8:8p] too many hook sites\n");
            mk8_8p_count++;
            s->addr = addr;
            return s;
        }
    }
    return NULL;
}

#include "eight_players_sites.inc"  // MK8_8P_SITE(addr, kind): every site compiled into the game code

static int mk8_8p_compiled(uint64_t addr, int kind) {
#define MK8_8P_SITE(a, k) if (addr == (a)) return (k) == kind;
    MK8_8P_SITE_LIST
#undef MK8_8P_SITE
    return 0;
}

// Called by the shim's InstallAtOffset/InstallAtPtr. A site the game code doesn't carry is refused (logged): the
// generated code would never call it.
int mk8_8p_register(uint64_t addr, int kind, void *fn) {
    if (!mk8_8p_compiled(addr, kind)) {
        LOG("[mk8:8p] hook %s at main+%#llx is not compiled into the game code: not installed\n",
            kind == MK8_8P_ENTRY ? "entry" : "inline", (unsigned long long)(addr - MAIN_BASE));
        return 0;
    }
    Mk8Site *s = mk8_8p_slot(addr, 1);
    s->kind = kind;
    s->fn = fn;
    return 1;
}

// A word the mod writes into main's code: the game code reads it back at the site and picks the matching variant.
int mk8_8p_write_word(uint64_t addr, uint32_t value) {
    if (addr < MAIN_BASE || addr + 4 > MAIN_BASE + RECOMP_MODULE_WINDOW || (addr & 3)) {
        LOG("[mk8:8p] word write outside main at %#llx refused\n", (unsigned long long)addr);
        return 0;
    }
    ST32(addr, value);
    return 1;
}

void mk8_8p_inline(Cpu *c, uint64_t addr) {
    if (!mk8_8p_active) return;
    Mk8Site *s = mk8_8p_slot(addr, 0);
    if (s && s->kind == MK8_8P_INLINE && s->fn) ((Mk8InlineFn)s->fn)(c);
}

int mk8_8p_entry(Cpu *c, uint64_t addr) {
    if (!mk8_8p_active) return 0;
    if (mk8_8p_bypass == addr) {
        mk8_8p_bypass = 0;
        return 0;
    }
    Mk8Site *s = mk8_8p_slot(addr, 0);
    return s && s->kind == MK8_8P_ENTRY && s->fn ? ((Mk8EntryFn)s->fn)(c) : 0;
}

// A guest function called from the mod's C++ (lib.hpp). Only the nx integer and nv vector argument registers are
// set: the others keep the thread's values, which at a function hook are those the function was called with. This is
// what exlaunch's Orig() does, and the mod relies on it (it declares 0xcdd18 with one argument; the function also
// reads x1). The thread's registers are restored afterwards.
uint64_t mk8_8p_call(uint64_t addr, const uint64_t x[8], int nx, const uint64_t v[8], int nv, uint64_t *v0, int original) {
    Cpu *c = kernel_current_cpu();
    if (!c) FATAL("[mk8:8p] guest call to main+%#llx outside a guest thread\n", (unsigned long long)(addr - MAIN_BASE));
    Cpu saved = *c;
    c->sp = (c->sp - 0x80) & ~15ull;
    for (int i = 0; i < nx && i < 8; i++) c->x[i] = x[i];
    for (int i = 0; i < nv && i < 8; i++) c->v[i] = v[i];
    uint64_t previous = mk8_8p_bypass;
    if (original) mk8_8p_bypass = addr;
    guest_call(c, addr);
    mk8_8p_bypass = previous;
    uint64_t r = c->x[0];
    if (v0) *v0 = (uint64_t)c->v[0];
    *c = saved;
    return r;
}

// A host function the game calls through a function pointer the mod stored (HLE address).
uint64_t mk8_8p_host_function(const char *name, void (*fn)(Cpu *c)) { return hle_register(name, fn); }

uint64_t mk8_8p_ticks(void) { return rt_ticks(); }

void mk8_8p_log(const char *line) { LOG("%s\n", line); }

int mk8_8p_trace(void) {
    static int on = -1;
    if (on < 0) on = getenv("MK8_TRACE_8P") != NULL;
    return on;
}

int mk8_eight_players(void) {
    static int on = -1;
    if (on < 0) {
        const char *v = getenv("MK8_EIGHT_PLAYERS");
        on = v && *v && strcmp(v, "0") != 0;
    }
    return on;
}

// rtld init of main (runtime/main.c, toolchain/eight_players.py): before the game's own constructors, as the mod's
// subsdk9 on the Switch.
void mk8_8p_boot(Cpu *c) {
    extern void exl_main(void *, void *);
    (void)c;
    if (!mk8_eight_players()) return;
    LOG("[mk8:8p] 5-8 player split screen: installing (mk8dx-8p port, %d sites in the game code)\n", MK8_8P_SITE_COUNT);
    mk8_8p_active = 1;
    exl_main(NULL, NULL);
    LOG("[mk8:8p] %d hooks installed\n", mk8_8p_count);
}

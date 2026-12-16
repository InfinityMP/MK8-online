// MK8-online: stands in for exlaunch's lib.hpp for the vendored mk8dx-8p source (mk8dx8p.cpp).
//
// The mod runs inside the recompiled game instead of next to it on a Switch:
// - guest memory is identity-mapped, so its pointer code is unchanged;
// - a hook "installed" at a guest address registers a callback that the generated game code calls at that address
//   (glue.c, toolchain/eight_players.py); inline hooks see the registers of the guest thread (InlineCtx), function
//   hooks get their arguments from them and Orig() calls the original guest function;
// - calls into game code (mk8dx::Fn, Orig, vtables) are guest calls (mk8_8p::GuestFn);
// - instruction words written with RandomAccessPatcher go to guest memory, where the generated code reads them back.
#pragma once

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <atomic>
#include <tuple>
#include <type_traits>
#include <utility>

// The release options of mk8dx-8p's scripts/build.sh (commit 87856f9).
#define MK8DX_VIEWS 8
#define MK8DX_LYT8 0
#define MK8DX_P3TEST 0
#define MK8DX_P7_MENU3D8 1
#define MK8DX_P7_EXP8INIT 0
#define MK8DX_P7_REC16 1
#define MK8DX_P7_FLOW8 1
#define MK8DX_SEL8B 1
#define MK8DX_TEXDESC 16640
#define MK8DX_SPECTOFF 0
#define MK8DX_NO7CFIX 0
#define MK8DX_GIFT8 1
#define MK8DX_MODELDIAG 0
#define MK8DX_LOG 1      // (lines are written only with MK8_TRACE_8P=1)
#define MK8DX_EXCDIAG 0  // AArch64 svc crash reports: not on this host
#define NORETURN [[noreturn]]
#define ALWAYS_INLINE inline __attribute__((always_inline))
#define PAGE_SIZE 0x1000
#define ALIGN_UP(x, a) (((x) + ((a) - 1)) & ~((a) - 1))

extern "C" {
uint64_t mk8_8p_call(uint64_t addr, const uint64_t x[8], int nx, const uint64_t v[8], int nv, uint64_t *v0, int original);
int mk8_8p_register(uint64_t addr, int kind, void *fn);
int mk8_8p_write_word(uint64_t addr, uint32_t value);
uint64_t mk8_8p_host_function(const char *name, void (*fn)(void *cpu));
uint64_t mk8_8p_ticks(void);
void mk8_8p_log(const char *line);
int mk8_8p_trace(void);
}

namespace mk8_8p {

constexpr uint64_t kMainBase = 0x7000000000ull;  // runtime/rt.h MAIN_BASE (GUEST_ORIGIN)
constexpr uint64_t kSdkBase = 0x7004000000ull;   // runtime/rt.h SDK_BASE
constexpr uint64_t kModuleWindow = 0x4000000ull; // games/mk8d profiles: module_window_bytes
enum { kInline = 1, kEntry = 2 };

// runtime/cpu.h Cpu, as the generated code sees it.
struct Cpu {
    uint64_t x[32];
    uint64_t sp, pc, nzcv, tpidr, tpidrro, excl_addr, excl_val;
    void *thread;
    uint64_t fpcr, fpsr;
    uint8_t pad[512 - 336];
    alignas(16) unsigned __int128 v[32];
};
static_assert(offsetof(Cpu, sp) == 256 && offsetof(Cpu, nzcv) == 272 && offsetof(Cpu, v) == 512, "runtime/cpu.h Cpu");

// The guest caller of the hook running on this thread (the mod reads __builtin_return_address / frame_address).
struct Frame {
    static inline thread_local uint64_t lr, fp;
    uint64_t saved_lr, saved_fp;
    explicit Frame(const Cpu *c) : saved_lr(lr), saved_fp(fp) { lr = c->x[30]; fp = c->x[29]; }
    ~Frame() { lr = saved_lr; fp = saved_fp; }
};

template<class T> inline uint64_t to_x(T a) {
    if constexpr (std::is_pointer_v<T> || std::is_null_pointer_v<T>) return (uint64_t)(uintptr_t)a;
    else if constexpr (std::is_enum_v<T>) return to_x((std::underlying_type_t<T>)a);
    else if constexpr (std::is_same_v<T, bool>) return a ? 1 : 0;
    else if constexpr (std::is_signed_v<T>) return (uint64_t)(int64_t)a;
    else { static_assert(std::is_integral_v<T>, "guest call: unsupported argument"); return (uint64_t)a; }
}
template<class T> inline uint64_t to_v(T a) {
    uint64_t bits = 0;
    memcpy(&bits, &a, sizeof a);  // (low bits of the vector register; the rest is zero)
    return bits;
}
template<class T> inline T from_x(uint64_t x) {
    if constexpr (std::is_pointer_v<T>) return reinterpret_cast<T>((uintptr_t)x);
    else if constexpr (std::is_same_v<T, bool>) return (x & 0xff) != 0;
    else if constexpr (std::is_enum_v<T>) return (T)from_x<std::underlying_type_t<T>>(x);
    else { static_assert(std::is_integral_v<T>, "guest call: unsupported value"); return (T)x; }
}
template<class T> inline T from_v(uint64_t bits) {
    T a;
    memcpy(&a, &bits, sizeof a);
    return a;
}

struct Args {
    uint64_t x[8] = {}, v[8] = {};
    int nx = 0, nv = 0;
    template<class T> void put(T a) {
        if constexpr (std::is_floating_point_v<T>) {
            if (nv >= 8) __builtin_trap();
            v[nv++] = to_v(a);
        } else {
            if (nx >= 8) __builtin_trap();
            x[nx++] = to_x(a);
        }
    }
};

// A guest function: the mod calls game code through these.
template<class R, class... P> inline R call(uint64_t addr, int original, P... p) {
    static_assert(sizeof...(P) <= 8, "guest call: stack arguments");
    Args a;
    (a.put(p), ...);
    uint64_t v0 = 0, x0 = mk8_8p_call(addr, a.x, a.nx, a.v, a.nv, &v0, original);
    if constexpr (std::is_void_v<R>) { (void)x0; return; }
    else if constexpr (std::is_floating_point_v<R>) return from_v<R>(v0);
    else return from_x<R>(x0);
}

template<class Sig> struct GuestFn;
template<class R, class... P> struct GuestFn<R (*)(P...)> {
    uint64_t addr = 0;
    GuestFn() = default;
    explicit GuestFn(uint64_t a) : addr(a) {}
    template<class T, class = std::enable_if_t<std::is_pointer_v<T>>> explicit GuestFn(T p) : addr((uint64_t)(uintptr_t)p) {}
    R operator()(P... p) const { return call<R, P...>(addr, 0, p...); }
    explicit operator bool() const { return addr != 0; }
    bool operator==(const GuestFn &o) const { return addr == o.addr; }
    bool operator!=(const GuestFn &o) const { return addr != o.addr; }
};
// A guest function pointer read from memory (vtable slot, callback field).
template<class Sig> inline GuestFn<Sig> guest(uint64_t addr) { return GuestFn<Sig>(addr); }

// Arguments of a hooked guest function, from the guest registers (AAPCS64: integers x0-x7, floats v0-v7).
struct Unpack {
    const Cpu *c;
    int nx = 0, nv = 0;
    template<class T> T get() {
        if constexpr (std::is_floating_point_v<T>) return from_v<T>((uint64_t)c->v[nv++]);
        else return from_x<T>(c->x[nx++]);
    }
};
template<class R, class... P> inline void invoke(R (*f)(P...), Cpu *c) {
    static_assert(sizeof...(P) <= 8, "hook: stack arguments");
    Unpack u{c};
    std::tuple<P...> args{u.template get<P>()...};  // (left to right)
    if constexpr (std::is_void_v<R>) std::apply(f, args);
    else {
        R r = std::apply(f, args);
        if constexpr (std::is_floating_point_v<R>) c->v[0] = to_v(r);
        else if constexpr (sizeof(R) < 8 && !std::is_pointer_v<R>) c->x[0] = (uint32_t)to_x(r);
        else c->x[0] = to_x(r);
    }
}

void log_line(const char *line);
bool logging();

} // namespace mk8_8p

#define MK8_GUEST_LR() ((void *)(uintptr_t)::mk8_8p::Frame::lr)
#define MK8_GUEST_FP() ((void *)(uintptr_t)::mk8_8p::Frame::fp)

namespace exl {
namespace util {
    struct Range {
        uintptr_t m_Start = 0;
        size_t m_Size = 0;
        uintptr_t GetEnd() const { return m_Start + m_Size; }
    };
    struct ModuleInfo { Range m_Total, m_Text, m_Rodata, m_Data; };
    enum class ModuleIndex : int { Start = 0, Rtld = 0, Main, Sdk, End };
    inline const ModuleInfo &GetModuleInfo(ModuleIndex i) {
        static const ModuleInfo none{}, main{{mk8_8p::kMainBase, mk8_8p::kModuleWindow}},
            sdk{{mk8_8p::kSdkBase, mk8_8p::kModuleWindow}};
        return i == ModuleIndex::Main ? main : i == ModuleIndex::Sdk ? sdk : none;
    }
    inline const ModuleInfo &GetMainModuleInfo() { return GetModuleInfo(ModuleIndex::Main); }
    inline bool HasModule(ModuleIndex i) { return i == ModuleIndex::Main || i == ModuleIndex::Sdk; }
}

namespace patch {
    // Offsets are from the start of main, as in exlaunch.
    struct RandomAccessPatcher {
        template<class T> T Read(uintptr_t off) const {
            T v;
            memcpy(&v, (const void *)(uintptr_t)(mk8_8p::kMainBase + off), sizeof v);
            return v;
        }
        template<class T> void Write(uintptr_t off, T value) {
            static_assert(sizeof(T) == 4, "only instruction words are written");
            mk8_8p_write_word(mk8_8p::kMainBase + off, (uint32_t)value);
        }
        void Flush() {}
    };
}

namespace hook {
    inline void Initialize() {}

    // ctx->W[n]: the low half of x[n] (a write clears the high half, as on AArch64).
    struct WReg {
        uint64_t *p;
        operator uint32_t() const { return (uint32_t)*p; }
        WReg &operator=(uint32_t v) { *p = v; return *this; }
        WReg &operator=(const WReg &o) { *p = (uint32_t)*o.p; return *this; }
        WReg &operator|=(uint32_t v) { *p = (uint32_t)*p | v; return *this; }
        WReg &operator&=(uint32_t v) { *p = (uint32_t)*p & v; return *this; }
        WReg &operator+=(uint32_t v) { *p = (uint32_t)((uint32_t)*p + v); return *this; }
        WReg &operator-=(uint32_t v) { *p = (uint32_t)((uint32_t)*p - v); return *this; }
    };
    struct WRegs {
        uint64_t *x;
        WReg operator[](int i) const { return WReg{x + i}; }
    };
    struct InlineCtx {
        uint64_t *X;
        WRegs W;
        explicit InlineCtx(mk8_8p::Cpu *c) : X(c->x), W{c->x} {}
    };

    namespace impl {
        template<class D> struct InlineHook {
            static void Thunk(void *cpu) {
                auto *c = (mk8_8p::Cpu *)cpu;
                mk8_8p::Frame frame(c);
                InlineCtx ctx(c);
                D::Callback(&ctx);
            }
            static void InstallAtPtr(uintptr_t p) { mk8_8p_register(p, mk8_8p::kInline, (void *)&Thunk); }
            static void InstallAtOffset(uintptr_t off) { InstallAtPtr(mk8_8p::kMainBase + off); }
        };
        template<class D> struct ReplaceHook {
            static inline uintptr_t s_addr = 0;
            static int Thunk(void *cpu) {
                auto *c = (mk8_8p::Cpu *)cpu;
                mk8_8p::Frame frame(c);
                mk8_8p::invoke(&D::Callback, c);
                return 1;
            }
            static void InstallAtPtr(uintptr_t p) { s_addr = p; mk8_8p_register(p, mk8_8p::kEntry, (void *)&Thunk); }
            static void InstallAtOffset(uintptr_t off) { InstallAtPtr(mk8_8p::kMainBase + off); }
        };
        template<class D> struct TrampolineHook : ReplaceHook<D> {
            template<class R, class... P, class... A> static R OrigCall(R (*)(P...), A... a) {
                return mk8_8p::call<R, P...>(ReplaceHook<D>::s_addr, 1, (P)a...);
            }
            template<class... A> static decltype(auto) Orig(A... a) { return OrigCall(&D::Callback, a...); }
        };
    }
}
}

#define HOOK_DEFINE_INLINE(name) struct name : public ::exl::hook::impl::InlineHook<name>
#define HOOK_DEFINE_TRAMPOLINE(name) struct name : public ::exl::hook::impl::TrampolineHook<name>
#define HOOK_DEFINE_REPLACE(name) struct name : public ::exl::hook::impl::ReplaceHook<name>
#define EXL_ABORT(...) __builtin_trap()

// exlaunch's logger (loggers.hpp): one line per call, only with MK8_TRACE_8P=1.
namespace mk8_8p {
    // Every integer goes as 64 bits (each variadic slot is 8 bytes on x64): the mod's "%lx" of a pointer-sized value
    // then reads the right slot on Windows too, where long is 32 bits (fmt() widens %l to %ll there).
    template<class T> inline auto fmt_arg(T a) {
        if constexpr (std::is_same_v<T, exl::hook::WReg>) return (unsigned long long)(uint32_t)a;
        else if constexpr (std::is_enum_v<T>) return (long long)a;
        else if constexpr (std::is_integral_v<T> && std::is_signed_v<T>) return (long long)a;
        else if constexpr (std::is_integral_v<T>) return (unsigned long long)a;
        else return a;
    }
    inline const char *fmt(const char *f, char *out, size_t size) {
#ifdef _WIN32
        size_t n = 0;
        for (const char *p = f; *p && n + 2 < size; p++) {
            out[n++] = *p;
            if (p[0] == '%' && p[1] != '%') {  // (flags, width, precision, then a single 'l')
                while (p[1] && strchr("-+ #0123456789.*", p[1]) && n + 2 < size) out[n++] = *++p;
                if (p[1] == 'l' && p[2] != 'l' && n + 2 < size) out[n++] = 'l';
            } else if (p[0] == '%') out[n++] = *++p;
        }
        out[n] = 0;
        return out;
#else
        (void)out; (void)size;
        return f;
#endif
    }
}
struct Mk8LockedLogging {
    template<class... Args> void Log(const char *fmt, Args... args) {
        if (!mk8_8p::logging()) return;
        char line[512], format[512];
        fmt = mk8_8p::fmt(fmt, format, sizeof format);
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wformat-security"
#pragma clang diagnostic ignored "-Wformat"
        snprintf(line, sizeof line, fmt, mk8_8p::fmt_arg(args)...);
#pragma clang diagnostic pop
        mk8_8p::log_line(line);
    }
    bool IsEnabled() const { return mk8_8p::logging(); }
};
inline Mk8LockedLogging Logging;

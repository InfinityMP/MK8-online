// MK8-online: the Horizon system calls the vendored mk8dx-8p source uses (mk8dx8p.cpp), on this host.
#pragma once
#include <cstdint>

extern "C" uint64_t mk8_8p_ticks(void);

enum { InfoType_TotalMemorySize = 6, InfoType_UsedMemorySize = 7 };
#define CUR_PROCESS_HANDLE 0xFFFF8001u

inline uint64_t svcGetSystemTick() { return mk8_8p_ticks(); }
// (memory statistics, only for the mod's log lines)
inline uint32_t svcGetInfo(uint64_t *out, uint32_t, uint32_t, uint64_t) { *out = 0; return 0; }
inline void svcSleepThread(int64_t) {}

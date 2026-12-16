// MK8-online: the out-of-line parts of the exlaunch stand-in (lib.hpp) for the vendored mk8dx-8p source.
#include "lib.hpp"
#include <cerrno>
#include <cstdlib>
#ifdef _WIN32
#include <direct.h>
#else
#include <sys/stat.h>
#endif

namespace mk8_8p {
bool logging() { return mk8_8p_trace() != 0; }
void log_line(const char *line) { mk8_8p_log(line); }
}

// The mod keeps the selections of players 5-8 on the SD card ("mk8p8sd:/mk8dx-8p/p58.bin"). Here they live in the
// runtime's data folder (its working directory): mk8dx-8p/p58.bin.
namespace nn::fs {
struct FileHandle { void *handle; };
struct WriteOption { int flags; };
struct FsContext;

static const char *host_path(const char *path) {
    const char *colon = strstr(path, ":/");
    return colon ? colon + 2 : path;
}
static FILE *file(FileHandle h) { return (FILE *)h.handle; }

uint32_t MountSdCardForDebug(const char *) { return 0; }
uint32_t CreateDirectory(const char *path) {
#ifdef _WIN32
    int r = _mkdir(host_path(path));
#else
    int r = mkdir(host_path(path), 0755);
#endif
    return r == 0 || errno == EEXIST ? 0 : 1;
}
uint32_t CreateFile(const char *path, long) {
    FILE *f = fopen(host_path(path), "wb");
    if (!f) return 1;
    fclose(f);
    return 0;
}
uint32_t OpenFile(FileHandle *out, const char *path, int mode) {
    FILE *f = fopen(host_path(path), mode & 2 ? "r+b" : "rb");
    out->handle = f;
    return f ? 0 : 1;
}
uint32_t ReadFile(unsigned long *read, FileHandle h, long off, void *buf, unsigned long size) {
    if (fseek(file(h), off, SEEK_SET)) return 1;
    *read = (unsigned long)fread(buf, 1, size, file(h));
    return 0;
}
uint32_t WriteFile(FileHandle h, long off, const void *buf, unsigned long size, const WriteOption &opt) {
    if (fseek(file(h), off, SEEK_SET) || fwrite(buf, 1, size, file(h)) != size) return 1;
    if (opt.flags & 1) fflush(file(h));
    return 0;
}
uint32_t GetFileSize(long *out, FileHandle h) {
    long at = ftell(file(h));
    fseek(file(h), 0, SEEK_END);
    *out = ftell(file(h));
    fseek(file(h), at, SEEK_SET);
    return 0;
}
uint32_t SetFileSize(FileHandle, long) { return 0; }  // (the mod always writes the whole fixed-size file)
void CloseFile(FileHandle h) { if (file(h)) fclose(file(h)); }
void SetCurrentThreadFsContext(const FsContext *) {}
}

// exlaunch's trampoline pool counters (only in the mod's last log line): there is no pool here.
namespace exl::hook::nx64 {
int TrampolinesUsed() { return 0; }
int TrampolinesMax() { return 0; }
}

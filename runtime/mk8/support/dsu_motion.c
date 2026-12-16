// Optional Cemuhook motion input. Called only by SDL's event thread.
#ifdef _WIN32
#include <winsock2.h>
#else
#include <arpa/inet.h>
#include <fcntl.h>
#include <unistd.h>
typedef int SOCKET;
#define INVALID_SOCKET (-1)
#define closesocket close
#endif
#include <SDL3/SDL.h>
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

extern uint64_t mk8_dsu_generation(unsigned player);
extern void mk8_dsu_sample(unsigned player, uint64_t stamp, const float accel[3], const float gyro[3]);
extern void mk8_dsu_lost(unsigned player);

static SOCKET fd = INVALID_SOCKET;
static unsigned player, port = 26760;
static uint8_t slot;
static uint64_t generation, renew, received, last_stamp;
static uint32_t sequence, server;
static uint8_t mac[6];

static void disconnect_dsu(void) {
    if (fd != INVALID_SOCKET) closesocket(fd);
    fd = INVALID_SOCKET;
    received = last_stamp = 0;
    mk8_dsu_lost(player);
}

static void shutdown_dsu(void) {
    if (fd != INVALID_SOCKET) closesocket(fd);
#ifdef _WIN32
    WSACleanup();
#endif
}

static bool configure(void) {
    const char *s = getenv("MK8_DSU");
    if (!s || !*s) return false;
    if (s[0] < '1' || s[0] > '4' || s[1] != ':' || s[2] < '0' || s[2] > '3') return false;
    player = s[0] - '1';
    slot = s[2] - '0';
    if (s[3]) {
        if (s[3] != ':' || !s[4]) return false;
        port = 0;
        for (s += 4; *s; ++s) {
            if (*s < '0' || *s > '9') return false;
            port = port * 10 + (*s - '0');
            if (port > 65535) return false;
        }
        if (!port) return false;
    }
#ifdef _WIN32
    WSADATA data;
    if (WSAStartup(MAKEWORD(2,2), &data)) return false;
#endif
    atexit(shutdown_dsu);
    SDL_Log("[input] DSU motion fallback for P%u, slot %u on localhost:%u", player + 1, slot, port);
    return true;
}

static bool subscribe(void) {
    if (fd == INVALID_SOCKET) {
        fd = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
        if (fd == INVALID_SOCKET) return false;
#ifdef _WIN32
        u_long nonblocking = 1;
        if (ioctlsocket(fd, FIONBIO, &nonblocking)) return false;
#else
        if (fcntl(fd, F_SETFL, O_NONBLOCK)) return false;
#endif
        // A connected UDP socket accepts replies only from this local endpoint.
        struct sockaddr_in addr = {.sin_family = AF_INET, .sin_port = htons(port)};
        addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        if (connect(fd, (struct sockaddr *)&addr, sizeof addr)) return false;
    }
    // x64 host and DSU are little-endian. Request only one slot (message 0x100002).
    static uint32_t client;
    if (!client) client = (uint32_t)SDL_GetPerformanceCounter() | 1;
    uint8_t request[28] = {'D','S','U','C', 0xe9,3, 12,0, [16]=2,0,16,0, 1,slot};
    memcpy(request + 12, &client, 4);
    uint32_t crc = SDL_crc32(0, request, sizeof request);
    memcpy(request + 8, &crc, 4);
    return send(fd, (const char *)request, sizeof request, 0) == sizeof request;
}

static void decode(uint8_t *p, uint64_t now) {
    if (memcmp(p, "DSUS\xe9\x03\x54\x00", 8) || memcmp(p + 16, "\x02\x00\x10\x00", 4) || p[20] != slot) return;
    uint32_t crc, number, id;
    memcpy(&crc, p + 8, 4);
    memset(p + 8, 0, 4);
    if (SDL_crc32(0, p, 100) != crc) return;
    memcpy(&number, p + 32, 4);
    memcpy(&id, p + 12, 4);
    if (received && id == server && (int32_t)(number - sequence) <= 0) return;
    if (p[21] != 2 || p[31] != 1) {
        disconnect_dsu();
        return;
    }
    uint64_t us;
    memcpy(&us, p + 68, 8);
    if (!us || us > UINT64_MAX / 1000) return;
    float values[6];
    memcpy(values, p + 76, sizeof values);
    for (int i = 0; i < 6; ++i)
        if (!isfinite(values[i]) || fabsf(values[i]) > (i < 3 ? 128.f : 16000.f)) return;
    if (received && (id != server || memcmp(mac, p + 24, 6))) {
        mk8_dsu_lost(player);
        generation = mk8_dsu_generation(player);
        last_stamp = 0;
    }
    if (us <= last_stamp) return;
    server = id;
    sequence = number;
    last_stamp = us;
    received = now;
    memcpy(mac, p + 24, 6);
    // DSU gravity (g) and pitch/yaw/roll (degrees/s) to SDL's right/up/back axes.
    const float g = 9.80665f, rad = 0.01745329252f;
    float accel[] = {-values[0]*g, -values[1]*g, -values[2]*g};
    float gyro[] = {values[3]*rad, -values[4]*rad, -values[5]*rad};
    mk8_dsu_sample(player, us * 1000, accel, gyro);
}

void mk8_poll_dsu(void) {
    static bool initialized, enabled;
    if (!initialized) {
        initialized = true;
        enabled = configure();
    }
    if (!enabled) return;
    uint64_t now = SDL_GetTicksNS(), target = mk8_dsu_generation(player);
    // Drop queued packets across focus, assignment and stream changes.
    if (generation != target || (received && now - received > SDL_MS_TO_NS(250))) {
        disconnect_dsu();
        generation = mk8_dsu_generation(player);
        renew = 0;
    }
    if (!generation) return;
    if (now >= renew) {
        renew = now + SDL_MS_TO_NS(1000);
        if (!subscribe()) { disconnect_dsu(); return; }
    }
    // Bound work even if a server sends more than one frame's worth of packets.
    for (int i = 0; i < 32 && fd != INVALID_SOCKET; ++i) {
        uint8_t packet[101];
        int n = recv(fd, (char *)packet, sizeof packet, 0);
        if (n < 0) break;
        if (n == 100) decode(packet, now);
    }
}

// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 anarqz (InfinityMP) and contributors. Part of MK8-online, GPL-3.0-or-later (see LICENSE).
// Backend "infinity": the game's own NEX client against an Infinity server. Included by net/netcfg.c; the launcher
// sets everything here for one run (crates/installer), nothing is saved.
//   RECOMP_INFINITY_SERVER  ip:port of the game server (TCP). UDP port..port+3 of the same address is its NAT check.
//   RECOMP_INFINITY_NAME    the name or address players know it by: a DNS name must be in its certificate. Empty (the
//                           certificate is not checked) only with a local address.
//   RECOMP_NET_TLS_CA       the certificates to trust, which its seat server gave; unset: the public roots
//   RECOMP_NET_ID_TOKEN_FILE  the player's seat ticket, read again at every sign-in: the game passes it on whole
// The game asks two NAT check servers on fixed ports (10025 and 10125). An Infinity server has one address, and those
// ports may belong to another game there, so the second server gets an address that exists only inside the game.
#define MK8_NAT_SECOND 0xC6336402u  // 198.51.100.2 (TEST-NET-2: never a real host)
#define MK8_NAT_PORT 10025
#define MK8_NAT_OTHER_PORT 10125

static uint32_t inf_ip;
static uint16_t inf_port;
static char inf_name[256];

static NetTrust mk8_infinity_trust(void) {
    const char *ca = getenv("RECOMP_NET_TLS_CA");
    return !inf_name[0] ? NET_TRUST_ANY : ca && *ca ? NET_TRUST_LOCAL_CA : NET_TRUST_ROOTS;
}

static bool mk8_infinity_load(void) {
    char v[64];
    const char *server = getenv("RECOMP_INFINITY_SERVER"), *name = getenv("RECOMP_INFINITY_NAME");
    inf_ip = 0, inf_port = 0;
    snprintf(inf_name, sizeof inf_name, "%s", name ? name : "");
    snprintf(v, sizeof v, "%s", server ? server : "");
    char *colon = strchr(v, ':');
    int port = 0;
    if (colon) *colon = 0, port = atoi(colon + 1);
    uint32_t ip;
    if (!parse_ip(v, &ip) || !ip || port < 1 || port > 65532) {
        LOG("[net] backend infinity: no server address\n");
        return false;
    }
    if (!inf_name[0] && !net_ip_is_local(ip)) {
        LOG("[net] backend infinity: a server on the internet needs a name to check its certificate\n");
        return false;
    }
    inf_ip = ip, inf_port = (uint16_t)port;
    return true;
}

const char *mk8_infinity_name(void) {
    return net_backend() == NET_BACKEND_INFINITY && inf_name[0] ? inf_name : NULL;
}

void mk8_infinity_out(bool udp, uint32_t *ip, uint16_t *port) {
    if (net_backend() != NET_BACKEND_INFINITY) return;
    if (!udp) {
        if (*ip == inf_ip && *port == 443) *port = inf_port;
        return;
    }
    bool second = *ip == MK8_NAT_SECOND;
    if (!second && *ip != inf_ip) return;
    if (*port == MK8_NAT_PORT) *port = (uint16_t)(inf_port + (second ? 2 : 0));
    else if (*port == MK8_NAT_OTHER_PORT) *port = (uint16_t)(inf_port + (second ? 3 : 1));
    *ip = inf_ip;
}

void mk8_infinity_in(uint32_t *ip, uint16_t *port, uint8_t *data, size_t size) {
    if (net_backend() != NET_BACKEND_INFINITY || *ip != inf_ip || *port < inf_port || *port > inf_port + 3) return;
    int n = *port - inf_port;
    *port = n & 1 ? MK8_NAT_OTHER_PORT : MK8_NAT_PORT;
    if (!(n & 2)) return;
    *ip = MK8_NAT_SECOND;
    if (data && size >= 16)  // (the answer's last word: the address the question was sent to)
        data[12] = 198, data[13] = 51, data[14] = 100, data[15] = 2;
}

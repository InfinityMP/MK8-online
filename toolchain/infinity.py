# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 anarqz (InfinityMP) and contributors. Part of MK8-online, GPL-3.0-or-later (see LICENSE).
"""The Infinity online backend, applied to a verified runtime build copy after toolchain/nextendo.py."""
from pathlib import Path
import shutil

from guest_source import verified_bytes

SOURCE = Path(__file__).resolve().parents[1]/'runtime/mk8/net'
FRIEND_LIST_UNIT = 'main_178.c'
FRIEND_LIST_SHA256 = 'd0515d7ffa8ed9f97308741a24352ad51e093725e8fe6173552c4ad011f7c5a6'
FRIEND_MII_CHECK = '''    c->x[1] = (uint64_t)(c->x[9] + 0x34ull);
    c->x[0] = (uint64_t)(c->sp + 0x8ull);
    c->x[30] = 0x7000839338ull; f_7000b53100(c);
    c->x[0] = (uint64_t)(c->sp + 0x8ull);
    c->x[30] = 0x7000839340ull; f_7000b53110(c);
'''


def patch_guest(src, output, original):
    """The friend list keeps friends whose Mii the game does not have yet (mk8_infinity_friend_mii)."""
    if original.name != FRIEND_LIST_UNIT or original.parent.name != 'main':
        return src
    verified_bytes(original, FRIEND_LIST_SHA256, 'The friend list requires the verified MK8 4.0.1 generated unit')
    text = src.read_text(encoding='utf-8')
    if text.count(FRIEND_MII_CHECK) != 1:
        raise ValueError('The friend list Mii check changed')
    text = text.replace(FRIEND_MII_CHECK, '    const uint64_t friend_mii = c->x[9] + 0x34ull;\n' + FRIEND_MII_CHECK +
                        '    if (!(c->x[0] & 1) && mk8_infinity_friend_mii(friend_mii)) c->x[0] = 1;\n')
    target = output/'infinity'/src.name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text('_Bool mk8_infinity_friend_mii(unsigned long long);\n' + text, encoding='utf-8', newline='\r\n')
    return target


def prepare(runtime):
    def edit(relative, old, new):
        path = runtime/relative
        text = path.read_text(encoding='utf-8')
        if text.count(old) != 1:
            raise ValueError(f'Infinity boundary changed: {relative}: {old[:80]}')
        path.write_text(text.replace(old, new), encoding='utf-8')

    shutil.copyfile(SOURCE/'infinity.h', runtime/'net/mk8_infinity.h')
    shutil.copyfile(SOURCE/'infinity_friends.h', runtime/'services/mk8_infinity_friends.h')
    config = 'net/netcfg.c'
    edit('net/netcfg.h', '    NET_BACKEND_COUNT\n', '    NET_BACKEND_INFINITY,\n    NET_BACKEND_COUNT\n')
    edit('net/netcfg.h', 'uint16_t net_dest_port(uint32_t ip, uint16_t port);',
         'uint16_t net_dest_port(uint32_t ip, uint16_t port);\n'
         '// Backend infinity (net/mk8_infinity.h): where a packet to ip:port really goes, and who one from ip:port is to\n'
         '// the game; the name the server\'s certificate must have (NULL: not checked by name)\n'
         'void mk8_infinity_out(bool udp, uint32_t *ip, uint16_t *port);\n'
         'void mk8_infinity_in(uint32_t *ip, uint16_t *port, uint8_t *data, size_t size);\n'
         'const char *mk8_infinity_name(void);')
    edit(config, '{"ours", "local-nex", "nextendo", "ocw"}', '{"ours", "local-nex", "nextendo", "ocw", "infinity"}')
    edit(config, 'static void load(void) {\n', '#include "mk8_infinity.h"\n\nstatic void load(void) {\n')
    edit(config, '    if (backend_eff == NET_BACKEND_OURS) return;  // (no name resolves',
         '''    if (backend_eff == NET_BACKEND_INFINITY) {
        if (!mk8_infinity_load()) { backend_eff = NET_BACKEND_OURS; return; }
        trust = mk8_infinity_trust();
        add_rule(NEXTENDO_NAT_HOST, MK8_NAT_SECOND, "second NAT check", true);
        add_rule("*.nintendo.net", inf_ip, "Infinity server", true);
        LOG("[net] backend infinity: %s\\n", inf_name[0] ? inf_name : "a server on the local network");
        return;
    }
    if (backend_eff == NET_BACKEND_OURS) return;  // (no name resolves''')
    edit(config, 'return b == NET_BACKEND_LOCAL_NEX || b == NET_BACKEND_NEXTENDO || b == NET_BACKEND_OCW;',
         'return b == NET_BACKEND_LOCAL_NEX || b == NET_BACKEND_NEXTENDO || b == NET_BACKEND_OCW ||\n'
         '           b == NET_BACKEND_INFINITY;')
    # The sign-in carries the player's ticket.
    edit(config, 'return backend_set != NET_BACKEND_NEXTENDO && log_data_on;',
         'return backend_set != NET_BACKEND_NEXTENDO && backend_set != NET_BACKEND_INFINITY && log_data_on;')
    edit(config, '    if (backend_eff == NET_BACKEND_NEXTENDO) return ip == nx_server || ip == nx_nat;',
         '    if (backend_eff == NET_BACKEND_NEXTENDO) return ip == nx_server || ip == nx_nat;\n'
         '    if (backend_eff == NET_BACKEND_INFINITY) return ip == inf_ip;')
    edit(config, '    if (backend_eff == NET_BACKEND_NEXTENDO) return true;  // (PIA',
         '    if (backend_eff == NET_BACKEND_NEXTENDO || backend_eff == NET_BACKEND_INFINITY) return true;  // (PIA')

    sockets = 'services/bsd_host.c'
    edit(sockets, '    if (has_to) host_addr(&to, ip, net_dest_port(ip, port));', '''    if (has_to) {
        uint32_t real = ip;
        uint16_t real_port = port;
        mk8_infinity_out(s->type == 2, &real, &real_port);
        host_addr(&to, real, net_dest_port(real, real_port));
    }''')
    edit(sockets, '''            uint32_t sip = ntohl(from.sin_addr.s_addr);
''', '''            uint32_t sip = ntohl(from.sin_addr.s_addr);
            uint16_t sport = ntohs(from.sin_port);
            if (s->type == 2) mk8_infinity_in(&sip, &sport, data ? (uint8_t *)data + got : NULL, (size_t)n);
''')
    edit(sockets, 's->type == 2 ? ntohs(from.sin_port) : s->peer_port);', 's->type == 2 ? sport : s->peer_port);')
    edit(sockets, '''    uint16_t hport = net_dest_port(ip, port);  // (the test server's own port for 443)
    host_addr(&a, ip, hport);''', '''    uint32_t real = ip;
    uint16_t hport = port;
    mk8_infinity_out(s->type == 2, &real, &hport);
    hport = net_dest_port(real, hport);  // (the test server's own port for 443)
    host_addr(&a, real, hport);''')

    edit('services/friend.c', '#include "mk8_friend_service.h"\n',
         '#include "mk8_infinity_friends.h"\n#include "mk8_friend_service.h"\n')
    edit('services/mk8_friend_service.h', 'bool ok=mk8_read_native_friends(state);',
         'bool ok=net_backend()==NET_BACKEND_INFINITY ? mk8_infinity_friends(state) : mk8_read_native_friends(state);')
    edit('services/friend.c', '    if (net_backend() == NET_BACKEND_NEXTENDO && mk8_friend_request(req, resp)) return;\n',
         '    if (net_backend() == NET_BACKEND_NEXTENDO && mk8_friend_request(req, resp)) return;\n'
         '    if (net_backend() == NET_BACKEND_INFINITY && (mk8_friend_request(req, resp) || mk8_infinity_show(req, resp)))\n'
         '        return;\n')
    edit('services/ssl.c', '    NetTrust trust = net_tls_trust();\n    if (trust == NET_TRUST_ANY &&',
         '    if (mk8_infinity_name()) snprintf(c->sni, sizeof c->sni, "%s", mk8_infinity_name());\n'
         '    NetTrust trust = net_tls_trust();\n    if (trust == NET_TRUST_ANY &&')
    edit('services/am.c', '    else if (net_backend_setting() == NET_BACKEND_NEXTENDO)\n',
         '    else if (net_backend_setting() == NET_BACKEND_INFINITY)\n'
         '        snprintf(full, sizeof full, "%s If it\'s an online error: check your connection, and that the Online tab of "\n'
         '                 "the MK8-online launcher says your Infinity account can play.", t);\n'
         '    else if (net_backend_setting() == NET_BACKEND_NEXTENDO)\n')

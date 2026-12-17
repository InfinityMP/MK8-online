// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 anarqz (InfinityMP) and contributors. Part of MK8-online, GPL-3.0-or-later (see LICENSE).
// The player's Infinity friends, in the console's friends service. Included by services/friend.c after Mk8Social and
// mk8_friend_request; the launcher (apps/launcher/src/infinity/friends.rs) keeps both files for one run:
//   RECOMP_INFINITY_FRIENDS  it writes, the game reads. A line for each friend:
//                            <id> <0 offline|1 online|2 playing online> <0|1: in this game> <hex|-> <gamertag>
//   RECOMP_INFINITY_SHOWN    the game writes, it reads: hex of the key\0value\0 list this player's friends may see
// MK8 4.0.1 shows friends where its player is with GameMode, GID, CompeID and EnableJoin, and reads the same of them.
#pragma once
#include <stdio.h>

#define MK8_SHOWN_SIZE 0xc0

static bool mk8_unhex(const char *hex, uint8_t *out, size_t size) {
    if (strlen(hex) != size * 2) return false;
    for (size_t i = 0; i < size; i++) {
        int v = 0;
        for (int k = 0; k < 2; k++) {
            char c = hex[i * 2 + k];
            int d = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
            if (d < 0) return false;
            v = v * 16 + d;
        }
        out[i] = (uint8_t)v;
    }
    return true;
}

// No list yet is an empty one: the game asks again. The in-game menu shows it too (runtime/mk8/ui/menu_infinity.h).
bool mk8_infinity_friends(Mk8Social *out) {
    const char *path = getenv("RECOMP_INFINITY_FRIENDS");
    FILE *f = path && *path ? fopen(path, "r") : NULL;
    if (!f) return true;
    char line[1024], data[512], name[64];
    const int max = sizeof out->friends / sizeof *out->friends;
    while (out->count < max && fgets(line, sizeof line, f)) {
        unsigned long long id;
        int state, here;
        if (sscanf(line, "%llu %d %d %511s %63s", &id, &state, &here, data, name) != 5 || !id || state < 0 || state > 2)
            continue;
        Mk8Friend *friend = &out->friends[out->count++];
        friend->pid = id, friend->presence = state, friend->same_game = here != 0;
        snprintf(friend->name, sizeof friend->name, "%s", name);
        if (!mk8_unhex(data, friend->app_values, MK8_SHOWN_SIZE) || friend->app_values[MK8_SHOWN_SIZE - 1])
            memset(friend->app_values, 0, MK8_SHOWN_SIZE);
    }
    fclose(f);
    return true;
}

// UpdateUserPresence: Uid, time, status, flags (0x20 bytes), then the list.
static bool mk8_infinity_show(IpcReq *req, IpcResp *resp) {
    if (req->cmd != 10610) return false;
    const IpcBuf *in = in_buf(req, 0);
    const char *path = getenv("RECOMP_INFINITY_SHOWN");
    if (!in || !in->addr || in->size < 0x20 + MK8_SHOWN_SIZE) {
        resp->result = FRIEND_RESULT(2);  // InvalidArgument
        return true;
    }
    if (!path || !*path) return true;
    const uint8_t *list = (const uint8_t *)(uintptr_t)in->addr + 0x20;
    char text[MK8_SHOWN_SIZE * 2 + 1];
    for (int i = 0; i < MK8_SHOWN_SIZE; i++) snprintf(text + i * 2, 3, "%02x", list[i]);
    static char last[sizeof text];
    if (!strcmp(text, last)) return true;
    FILE *f = fopen(path, "w");
    if (!f) return true;
    bool ok = fwrite(text, 1, sizeof text - 1, f) == sizeof text - 1;
    if (fclose(f) || !ok) return true;
    memcpy(last, text, sizeof last);
    if (ENV("RECOMP_NET_LOG")) {
        for (int i = 0; i < MK8_SHOWN_SIZE; i++) text[i] = list[i] ? (char)list[i] : ' ';
        text[MK8_SHOWN_SIZE] = 0;
        LOG("[friend] shown to friends: %s\n", text);
    }
    return true;
}

// MK8 4.0.1 drops every friend without a valid Mii when it makes its list, also while it is still asking the server for
// them, and does not make the list again. Called there for each such friend (toolchain/infinity.py), with where its Mii
// goes (CharInfo, then u32 source): true keeps the friend, with this one until the game has its own.
bool mk8_infinity_friend_mii(uint64_t mii) {
    static const uint8_t stand_in[0x5c] = {
        0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x40, 0x00, 0x80, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01,
        0x47, 0x00, 0x75, 0x00, 0x65, 0x00, 0x73, 0x00, 0x74, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
        0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x40, 0x40, 0x00, 0x00, 0x00, 0x00, 0x00,
        0x00, 0x21, 0x01, 0x00, 0x02, 0x00, 0x04, 0x03, 0x04, 0x02, 0x0c, 0x06, 0x01, 0x04, 0x03, 0x06,
        0x02, 0x0a, 0x01, 0x04, 0x09, 0x17, 0x00, 0x04, 0x03, 0x0d, 0x00, 0x00, 0x00, 0x04, 0x0a, 0x00,
        0x00, 0x04, 0x0a, 0x00, 0x04, 0x02, 0x14, 0x00, 0x00, 0x00, 0x00, 0x00,
    };
    if (net_backend() != NET_BACKEND_INFINITY || !mii) return false;
    memcpy((void *)(uintptr_t)mii, stand_in, sizeof stand_in);
    return true;
}

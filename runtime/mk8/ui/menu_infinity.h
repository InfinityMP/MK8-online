// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 anarqz (InfinityMP) and contributors. Part of MK8-online, GPL-3.0-or-later (see LICENSE).
// What the in-game menu shows of an Infinity server. Included by hub.h.
//   RECOMP_INFINITY_STATUS  the launcher (apps/launcher/src/infinity/rooms.rs) writes, the game reads: lines of words
//                           with a tab between them, and "-" for none
//       player <gamertag>
//       online <players> <0|1: the rooms are known>
//       room <kind> <state> <players> <capacity> <0|1: this player's> <Room ID> <course>
//       unlisted                                  (the server is too old to say)
// The friends are the ones the game itself has (runtime/mk8/net/infinity_friends.h).
#pragma once
#include <mutex>

extern "C" bool mk8_infinity_friends(Mk8Social *out);

static const char *mk8_infinity_kind(Mk8MenuLanguage lang, const char *kind) {
    if (!strcmp(kind, "race")) return mk8_menu_text(lang, "Worldwide", "Mundial", "Mundial");
    if (!strcmp(kind, "friend")) return mk8_menu_text(lang, "Friends", "Amigos", "Amigos");
    return mk8_menu_text(lang, "Online match", "Partida online", "Partida en línea");
}

static void mk8_infinity_state(Mk8MenuLanguage lang, const char *state, const char *course, char *out, size_t cap) {
    bool racing = !strcmp(state, "racing");
    const char *text = racing ? mk8_menu_text(lang, "Racing", "Correndo", "En carrera") :
        !strcmp(state, "choosing") ? mk8_menu_text(lang, "Choosing a course", "Escolhendo a pista", "Eligiendo pista") :
        mk8_menu_text(lang, "Waiting", "Esperando", "Esperando");
    bool named = racing && strcmp(course, "-");
    snprintf(out, cap, "%s%s%s", text, named ? ": " : "", named ? course : "");
}

static void mk8_infinity_read(Mk8Social *out, char *name, size_t cap) {
    const Mk8MenuLanguage lang = mk8_menu_language();
    memset(out, 0, sizeof *out);
    *name = 0;
    out->busy = out->lobby_ok = true;
    const char *path = getenv("RECOMP_INFINITY_STATUS");
    FILE *f = path && *path ? fopen(path, "r") : nullptr;
    if (!f) return;
    char line[256];
    while (fgets(line, sizeof line, f)) {
        const char *word[8] = {};
        int n = 0;
        line[strcspn(line, "\r\n")] = 0;
        for (char *at = line; at && n < 8; n++) {
            word[n] = at;
            if ((at = strchr(at, '\t'))) *at++ = 0;
        }
        if (n == 2 && !strcmp(word[0], "player")) snprintf(name, cap, "%s", word[1]);
        else if (n == 1 && !strcmp(word[0], "unlisted")) {
            out->busy = false;
            snprintf(out->listings_error, sizeof out->listings_error, "%s",
                     mk8_menu_text(lang, "This server does not list rooms.", "Este servidor não lista as salas.",
                                   "Este servidor no lista las salas."));
        } else if (n == 3 && !strcmp(word[0], "online")) {
            out->online_players = atoi(word[1]);
            out->listings_ok = atoi(word[2]) != 0;
            out->busy = !out->listings_ok;
        } else if (n == 8 && !strcmp(word[0], "room") &&
                   out->lobby_count < (int)(sizeof out->lobbies / sizeof *out->lobbies)) {
            Mk8Lobby *room = &out->lobbies[out->lobby_count++];
            const bool coded = strcmp(word[6], "-") != 0;
            snprintf(room->mode, sizeof room->mode, "%s", mk8_infinity_kind(lang, word[1]));
            snprintf(room->kind, sizeof room->kind, "%s", word[1]);
            mk8_infinity_state(lang, word[2], word[7], room->state, sizeof room->state);
            room->count = atoi(word[3]), room->capacity = atoi(word[4]);
            if (coded) snprintf(room->id, sizeof room->id, "%s", word[6]);
            if (atoi(word[5])) {
                out->in_lobby = true, out->players = room->count, out->capacity = room->capacity;
                snprintf(out->lobby_id, sizeof out->lobby_id, "%s", word[6]);
                snprintf(out->lobby_mode, sizeof out->lobby_mode, "%s", room->mode);
            }
        }
    }
    fclose(f);
    out->friends_ok = mk8_infinity_friends(out);
}

// The overlay asks on every frame it draws, and the native menu from the game's thread.
static void mk8_infinity_status(Mk8Social *out, char *name, size_t cap) {
    static std::mutex lock;
    static Mk8Social status;
    static char player[64];
    static uint64_t next;
    std::lock_guard<std::mutex> guard(lock);
    const uint64_t now = plat_now_ns();
    if (now >= next) {
        mk8_infinity_read(&status, player, sizeof player);
        next = now + 1000000000ull;
    }
    if (out) *out = status;
    if (name) snprintf(name, cap, "%s", player);
}

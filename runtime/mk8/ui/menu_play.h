#pragma once
#include <stdbool.h>
#include "menu_language.h"

typedef struct {
    bool connected, signed_in, modded;
    char username[64];
} Mk8PlaySession;

#ifdef __cplusplus
extern "C" {
#endif
void mk8_menu_play_session(Mk8PlaySession *out);
#ifdef __cplusplus
}
#endif

static const Mk8MenuLabel mk8_play_back = {"Back to game", "Voltar ao jogo", "Volver al juego"};
static const Mk8OnlineLabel mk8_play_open_online = {{"Open Nextendo", "Abrir Nextendo", "Abrir Nextendo"},
    {"Open Infinity", "Abrir Infinity", "Abrir Infinity"}};
static const Mk8OnlineLabel mk8_play_active = {{"Nextendo active","Nextendo ativo","Nextendo activo"},
    {"Infinity active","Infinity ativo","Infinity activo"}};
static const Mk8OnlineLabel mk8_play_signed_out = {{"signed out of Nextendo","sem login Nextendo","sin sesión en Nextendo"},
    {"not on Infinity","fora do Infinity","fuera de Infinity"}};
static const Mk8OnlineLabel mk8_play_unavailable = {
    {"Nextendo is unavailable.","Nextendo indisponível.","Nextendo no está disponible."},
    {"Use Play on Infinity in the launcher.","Use Jogar no Infinity no launcher.","Usa Jugar en Infinity del launcher."}};
static const Mk8MenuLabel mk8_play_account_label = {"Account", "Conta", "Cuenta"};
static const Mk8MenuLabel mk8_play_content_label = {"Content", "Conteúdo", "Contenido"};

enum Mk8PlayField { PLAY_SESSION, PLAY_ACCOUNT, PLAY_CONTENT, PLAY_INSTRUCTION, PLAY_VERSION };
static inline const char *mk8_menu_play_text(Mk8MenuLanguage lang, const Mk8PlaySession *session, enum Mk8PlayField field) {
    switch (field) {
    case PLAY_SESSION:
        return session->connected ? mk8_online_text(lang,mk8_play_active)
                                  : mk8_menu_text(lang,"Local session","Sessão local","Sesión local");
    case PLAY_ACCOUNT:
        return session->signed_in ? session->username : mk8_online_text(lang,mk8_play_signed_out);
    case PLAY_CONTENT:
        return session->modded ? mk8_menu_text(lang,"CTGP / local mod","CTGP / mod local","CTGP / mod local")
                               : mk8_menu_text(lang,"base game","jogo original","juego base");
    case PLAY_INSTRUCTION:
        return session->connected
            ? mk8_menu_text(lang,"Back in the game, select Online Play.","Volte ao jogo e selecione Online Play.","Vuelve al juego y elige Juego en línea.")
            : mk8_online_text(lang,mk8_play_unavailable);
    case PLAY_VERSION:
        return "MK8 Deluxe 4.0.1";
    }
    return "";
}

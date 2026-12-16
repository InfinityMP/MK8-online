#pragma once
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

typedef enum { MK8_MENU_EN, MK8_MENU_PT, MK8_MENU_ES } Mk8MenuLanguage;

static inline Mk8MenuLanguage mk8_menu_language(void) {
    const char *code = getenv("MK8_SETTINGS_LANGUAGE");
    if (code && !strcmp(code, "pt-BR")) return MK8_MENU_PT;
    if (code && !strcmp(code, "es")) return MK8_MENU_ES;
    return MK8_MENU_EN;
}

static inline const char *mk8_menu_text(Mk8MenuLanguage language, const char *en, const char *pt, const char *es) {
    return language == MK8_MENU_PT ? pt : language == MK8_MENU_ES ? es : en;
}

typedef struct { const char *en, *pt, *es; } Mk8MenuLabel;
static inline const char *mk8_menu_label(Mk8MenuLanguage language, Mk8MenuLabel label) {
    return mk8_menu_text(language, label.en, label.pt, label.es);
}

static inline const char *const *mk8_theme_labels(Mk8MenuLanguage language) {
    static const char *const labels[][4]={
        {"Native","Neon","Glacier","Ember"}, {"Nativo","Neon","Glacial","Brasa"}, {"Nativo","Neón","Glaciar","Ascua"}
    };
    return labels[language];
}
static const Mk8MenuLabel mk8_theme_title={"Menu theme","Tema do menu","Tema del menú"};
static const Mk8MenuLabel mk8_theme_help={"Changes the menu and notifications.","Altera o menu e as notificações.","Cambia el menú y las notificaciones."};

enum Mk8MenuPage { MENU_PLAY, MENU_NEXTENDO, MENU_SOCIAL, MENU_SETTINGS, MENU_EXIT, MENU_PAGE_COUNT };
static const Mk8MenuLabel mk8_menu_pages[MENU_PAGE_COUNT] = {
    {"Play","Jogar","Jugar"}, {"Infinity","Infinity","Infinity"}, {"Social","Social","Social"},
    {"Settings","Ajustes","Ajustes"}, {"Quit","Sair","Salir"}
};

// The online service the menu is about: Nextendo in a game the launcher starts for it, else Infinity.
static inline bool mk8_menu_nextendo(void) {
    const char *enabled = getenv("MK8_NEXTENDO_TEST");
    return enabled && !strcmp(enabled, "1");
}
typedef struct { Mk8MenuLabel nextendo, infinity; } Mk8OnlineLabel;
static inline Mk8MenuLabel mk8_online_label(Mk8OnlineLabel label) {
    return mk8_menu_nextendo() ? label.nextendo : label.infinity;
}
static inline const char *mk8_online_text(Mk8MenuLanguage language, Mk8OnlineLabel label) {
    return mk8_menu_label(language, mk8_online_label(label));
}
static inline Mk8MenuLabel mk8_menu_page(int page) {
    static const Mk8MenuLabel nextendo = {"Nextendo","Nextendo","Nextendo"};
    return page==MENU_NEXTENDO && mk8_menu_nextendo() ? nextendo : mk8_menu_pages[page];
}

enum { HOME_PLAY, HOME_NEXTENDO, HOME_SETTINGS, HOME_EXIT, HOME_COUNT };
static const enum Mk8MenuPage mk8_home_pages[HOME_COUNT]={MENU_PLAY,MENU_NEXTENDO,MENU_SETTINGS,MENU_EXIT};
static inline unsigned mk8_home_row(int page) {
    if (page==MENU_EXIT) return HOME_EXIT;
    return page==MENU_SETTINGS ? HOME_SETTINGS : page==MENU_PLAY ? HOME_PLAY : HOME_NEXTENDO;
}
static const Mk8MenuLabel mk8_nx_views[]={{"Rooms","Salas","Salas"},{"Friends","Amigos","Amigos"}};

enum Mk8MenuGroup { MENU_QUICK, MENU_VIDEO, MENU_AUDIO, MENU_CONTROLS, MENU_ACCOUNT, MENU_MODS,
    MENU_SETTINGS_GROUP_COUNT, MENU_QUIT=MENU_SETTINGS_GROUP_COUNT };
static const Mk8MenuLabel mk8_menu_groups[MENU_SETTINGS_GROUP_COUNT] = {
    {"Quick settings","Rápidos","Ajustes rápidos"}, {"Video","Vídeo","Vídeo"}, {"Audio","Áudio","Audio"},
    {"Controls","Controle","Controles"}, {"Account","Conta","Cuenta"}, {"Mods","Mods","Mods"}
};

#ifdef _WIN32
// Both Controls views keep the saved request selectable during setup.
// The value must still make sense when the footer is hidden.
static inline const char *mk8_dualsense_value(bool requested, bool verified) {
    Mk8MenuLanguage lang = mk8_menu_language();
    if (!requested) return mk8_menu_text(lang, "Off", "Desligado", "Desactivado");
    if (verified) return mk8_menu_text(lang, "On", "Ligado", "Activado");
    if (getenv("MK8_RENHDRUM_FAILED"))
        return mk8_menu_text(lang, "Setup failed", "Falha na instalação", "Error de instalación");
    return mk8_menu_text(lang, "Pending", "Pendente", "Pendiente");
}
static inline const char *mk8_dualsense_help(bool requested, bool verified) {
    Mk8MenuLanguage lang = mk8_menu_language();
    if (verified)
        return mk8_menu_text(lang, "RenHDrum installed. USB or SDL fallback.",
            "RenHDrum instalado. USB ou SDL.", "RenHDrum instalado. USB o SDL.");
    if (requested)
        return mk8_menu_text(lang, "Quit to Desktop, then use the launcher.",
            "Saia do jogo e abra pelo launcher.", "Sal del juego y ábrelo en el launcher.");
    return mk8_menu_text(lang, "Downloads RenHDrum on launch (~1 MB).",
        "Baixa RenHDrum ao abrir o jogo (~1 MB).", "Descarga RenHDrum al iniciar (~1 MB).");
}
#endif

static inline const char *mk8_menu_save_error(void) {
    return mk8_menu_text(mk8_menu_language(),
        "Settings could not be saved. Check the settings folder, then reopen the Menu and close it to retry.",
        "Não foi possível salvar os ajustes. Verifique a pasta de configurações e abra e feche o Menu para tentar novamente.",
        "No se pudieron guardar los ajustes. Comprueba la carpeta de configuración y vuelve a abrir y cerrar el Menú para reintentar.");
}

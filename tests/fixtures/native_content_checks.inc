#include "imgui_internal.h"
#include <cassert>
#include <string>

static std::string native_frame() {
    ImGui::NewFrame();
    ImGui::LogToBuffer();
    mk8_hub_draw(.65f);
    std::string text=ImGui::GetCurrentContext()->LogBuffer.c_str();
    ImGui::LogFinish();
    ImGui::Render();
    return text;
}
static void visible(const char *label) {
    std::string output=native_frame();
    if (output.find(label)==std::string::npos) {
        fprintf(stderr,"Missing %s in %s\n",label,output.c_str()); abort();
    }
}
static void click(const char *label) {
    target=label; position=ImVec2(-1,-1); native_frame(); assert(position.x>=0);
    ImGuiIO &io=ImGui::GetIO();
    io.AddMousePosEvent(position.x,position.y); native_frame();
    io.AddMouseButtonEvent(0,true); native_frame(); io.AddMouseButtonEvent(0,false); native_frame();
    target=nullptr;
}
static void press(ImGuiKey key) {
    ImGui::GetIO().AddKeyEvent(key,true); native_frame();
    ImGui::GetIO().AddKeyEvent(key,false); native_frame();
}
static void check_native_pages() {
    ImGuiIO &io=ImGui::GetIO();
    for (Mk8MenuLanguage lang : {MK8_MENU_EN,MK8_MENU_PT,MK8_MENU_ES}) {
        for (int status : {401,403,429,200,503}) {
            const char *error=mk8_nx_service_error(lang,status);
            assert(*error && ImTextCountCharsFromUtf8(error,nullptr)<=40);
        }
        for (auto label : {mk8_nx_refresh_interval,mk8_nx_invites,mk8_play_unavailable})
            for (auto text : {label.nextendo,label.infinity})
                assert(ImTextCountCharsFromUtf8(mk8_menu_label(lang,text),nullptr)<=40);
    }
    io.ConfigFlags|=ImGuiConfigFlags_NavEnableKeyboard|ImGuiConfigFlags_NavEnableGamepad;
    io.BackendFlags|=ImGuiBackendFlags_HasGamepad;
    click("Open Nextendo");
    visible("Nextendo is unavailable.");
    online=true; visible("Check your account connection.");
    state.state=NX_SIGNED_IN; strcpy(state.username,"Test racer");
    social.busy=true; visible("Updating Nextendo data");
    social.busy=false; social.listings_ok=social.lobby_ok=true;
    visible("No rooms are listed"); visible("joined a room yet");
    social.listings_ok=false; strcpy(social.listings_error,"Room list unavailable"); visible(social.listings_error);
    social.listings_ok=true; social.lobby_count=1;
    strcpy(social.lobbies[0].mode,"VS lobby"); social.lobbies[0].count=2; social.lobbies[0].capacity=12;
    click("VS lobby"); visible("To join a race");
    press(ImGuiKey_Escape); assert(!closed);
    static Mk8Social snapshot;
    bool connected,account_available;
    strcpy(social.lobbies[0].id,"room-2");
    social.lobby_count=2; strcpy(social.lobbies[1].id,"room-1");
    int before=refreshes;
    mk8_menu_nextendo_snapshot(&snapshot,&connected,&account_available);
    assert(connected && account_available && refreshes==before+1);
    assert(snapshot.lobby_count==2 && mk8_lobby_index(&snapshot,"room-1")==1);
    std::swap(social.lobbies[0],social.lobbies[1]);
    mk8_menu_nextendo_snapshot(&snapshot,&connected,&account_available);
    assert(mk8_lobby_index(&snapshot,"room-1")==0);
    strcpy(snapshot.lobbies[1].id,"room-1");
    assert(mk8_lobby_index(&snapshot,"room-1")==-1 && mk8_lobby_index(&snapshot,"")==-1);
    snapshot.lobby_count=129; assert(mk8_lobby_index(&snapshot,"room-1")==-1);
    snapshot.lobby_count=128; strcpy(snapshot.lobbies[127].id,"last"); assert(mk8_lobby_index(&snapshot,"last")==127);
    snapshot.listings_ok=false; assert(mk8_lobby_index(&snapshot,"last")==-1);
    state.state=NX_SIGNED_OUT; before=refreshes;
    mk8_menu_nextendo_snapshot(&snapshot,&connected,&account_available);
    assert(!connected && account_available && refreshes==before && snapshot.lobby_count==0 && !snapshot.lobbies[0].id[0]);
    online=false;
    mk8_menu_nextendo_snapshot(&snapshot,&connected,&account_available);
    assert(!connected && !account_available && refreshes==before);
    online=true; state.state=NX_SIGNED_IN;
    click("Friends");
    social.friends_ok=true; visible("Your friends list is empty");
    social.count=1; social.requests=2; strcpy(social.friends[0].name,"Local fixture"); social.friends[0].presence=2;
    visible("Local fixture"); visible("Playing");
    social.friends_ok=false; strcpy(social.friends_error,"Service unavailable"); visible(social.friends_error);
    click("Nextendo Account"); native_frame(); assert(account_frames);
    press(ImGuiKey_Escape); visible(social.friends_error); // Account → Friends, then Back to Play.
    press(ImGuiKey_Escape); visible("Back in the game, select Online Play.");
    visible("Back in the game, select Online Play."); visible("Account: Test racer"); visible("Nextendo active");
    click("Back to game"); assert(closed);
    online=false;
    visible("Local session"); visible("Account: Test racer"); visible("Nextendo is unavailable.");
    memset(state.username,'W',sizeof state.username-1);
    state.username[sizeof state.username-1]=0;
    Mk8PlaySession session;
    mk8_menu_play_session(&session);
    assert(!session.connected && session.signed_in && session.modded);
    assert(!strcmp(session.username,state.username));
    visible("Content: CTGP / local mod");
    for (bool connected : {false,true}) {
        session.connected=connected;
        for (Mk8MenuLanguage lang : {MK8_MENU_EN,MK8_MENU_PT,MK8_MENU_ES}) {
            for (auto field : {PLAY_SESSION,PLAY_ACCOUNT,PLAY_CONTENT,PLAY_INSTRUCTION,PLAY_VERSION}) {
                const char *value=mk8_menu_play_text(lang,&session,field);
                assert(*value && strlen(value)<80); // Guest text pane input capacity.
                if (field==PLAY_INSTRUCTION) assert(strlen(value)<=40); // Stock icon tip holds 40 UTF-16 units.
            }
        }
    }
    state.state=NX_SIGNED_OUT;
    visible("Account: signed out of Nextendo"); visible("MK8 Deluxe 4.0.1");
    click("Open Nextendo"); visible("Nextendo is unavailable.");
    press(ImGuiKey_Q); // Return to Play for the next fixture.
}

static void set_variable(const char *name,const char *value) {
#ifdef _WIN32
    _putenv_s(name,value);
#else
    setenv(name,value,1);
#endif
}
static void server_says(const char *text) {
    FILE *f=fopen(getenv("RECOMP_INFINITY_STATUS"),"w");
    assert(f && fputs(text,f)>=0 && !fclose(f));
    ++seconds;
}
// Infinity is the service of every game that is not started for Nextendo.
static void check_infinity_pages() {
    static Mk8Social read;
    bool connected,account_available;
    set_variable("MK8_NEXTENDO_TEST","0");
    online=false; seconds=1;
    visible("Use Play on Infinity in the launcher."); visible("Account: not on Infinity");
    assert(native_frame().find("Open Infinity")==std::string::npos);
    press(ImGuiKey_E); visible("Use Play on Infinity in the launcher.");
    assert(native_frame().find("Nextendo")==std::string::npos);

    infinity=true; ++seconds;
    visible("Updating Infinity data"); // The launcher has not written it yet.
    server_says("player\tKart_1\nunlisted\n"); visible("This server does not list rooms.");
    server_says("player\tKart_1\nonline\t3\t0\n"); visible("Updating Infinity data");
    server_says("player\tKart_1\nonline\t3\t1\n"); visible("3 players online   |   0 rooms"); visible("No rooms are listed");
    server_says("player\tKart_1\nonline\t7\t1\nbroken\nroom\tshort\n"
                "room\trace\tracing\t4\t12\t0\t-\tMario Kart Stadium\nroom\tfriend\tchoosing\t2\t8\t1\t54321\t-\n");
    visible("7 players online   |   2 rooms"); visible("Racing: Mario Kart Stadium"); visible("Choosing a course");
    visible("Room 54321"); visible("Players: 2 / 8");
    assert(native_frame().find("Nextendo")==std::string::npos);
    click("Worldwide"); visible("To join a race"); press(ImGuiKey_Escape);
    mk8_menu_nextendo_snapshot(&read,&connected,&account_available);
    assert(connected && !account_available && read.lobby_count==2 && read.in_lobby && read.friends_ok);
    assert(!*read.lobbies[0].id && mk8_lobby_index(&read,"54321")==1);
    server_says("player\tKart_1\nonline\t1\t1\nroom\tmatch\twaiting\t1\t12\t1\t-\t-\n");
    mk8_menu_nextendo_snapshot(&read,&connected,&account_available);
    assert(!strcmp(read.lobby_id,"-") && !strcmp(read.lobby_mode,"Online match") && !strcmp(read.lobbies[0].state,"Waiting"));
    click("Friends"); visible("1 friends"); visible("Ana"); visible("Playing"); visible("To join a friend");
    press(ImGuiKey_Q); visible("Infinity active"); visible("Account: Kart_1");
    visible("Back in the game, select Online Play.");
    click("Open Infinity"); visible("1 players online"); press(ImGuiKey_Escape);
    infinity=false;
    set_variable("MK8_NEXTENDO_TEST","1");
}

static void check_quit_back() {
    closed=false;
    native_frame();
    press(ImGuiKey_Q);  // Play wraps to the top-level Quit page.
    visible("Quit to Desktop");
    for (bool use_nes : {false,true}) {
        nes=use_nes;
        closed=false;
        click("Quit to Desktop");
        visible("Yes, quit to Desktop");
        press(ImGuiKey_Q);
        assert(mk8_quit_choice==0 && native_frame().find("Quit to Desktop")==std::string::npos);
        press(ImGuiKey_GamepadR1);
        click("Quit to Desktop");
        visible("Yes, quit to Desktop");
        ImGuiKey key=use_nes ? ImGuiKey_GamepadFaceRight : ImGuiKey_Escape;
        press(key);
        assert(!closed && mk8_quit_choice==0);
        visible("Quit to Start Screen");
        press(key);
        assert(closed);
    }
}

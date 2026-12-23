use mk8_build_manager::Manager;
use mk8_manifest::{load, save, Config, Installation, Result};
use mk8_session::{
    discover,
    p2p::{self, RoomTicket},
    steam::{self, SteamEvent, SteamRoom},
    Gateway, Host, Invite, DISCOVERY_PORT,
};
use serde_json::{json, Value};
use std::{
    fs,
    io::{Read, Seek, SeekFrom},
    net::SocketAddr,
    path::{Path, PathBuf},
    process::Child,
    sync::{Arc, OnceLock},
    time::{Duration, Instant, SystemTime},
};
use tiny_http::{Header, Method, Request, Response, Server};

use crate::{
    console, mod_diagnosis,
    relay::{self, InternetRoom},
    report, setup, update,
};

/// Window used as parent of native file dialogs; empty in headless mode.
pub type DialogParent = Arc<OnceLock<tauri::WebviewWindow>>;

/// `Launcher --prepare` (#207): the player's files, each optional once the game was imported.
#[derive(Default)]
pub struct HeadlessPrepare {
    pub base: Option<PathBuf>,
    pub update: Option<PathBuf>,
    pub keys: Option<PathBuf>,
    pub dlc: Option<PathBuf>,
}

/// One progress line for RecompLauncher: the launcher's own English text when it has one.
pub(crate) fn headless_text(text: &str) -> String {
    mk8_build_manager::messages::translate("en", text)
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
}

#[derive(Clone, Copy)]
struct PendingPlay {
    role: &'static str,
    automatic: bool,
    two_player_guest: bool,
}

impl PendingPlay {
    fn auto_lan(self) -> Option<&'static str> {
        self.automatic.then_some(self.role)
    }
}

pub struct App {
    root: PathBuf,
    local: PathBuf,
    pub(crate) portable_home: Option<PathBuf>,
    config: Config,
    build: Manager,
    setup: setup::Setup,
    title_art: crate::title_art::TitleArt,
    dlc_import: setup::Setup,
    ctgp_import: setup::Setup,
    tools: Vec<Value>,
    host: Option<Host>,
    internet_room: Option<InternetRoom>,
    steam_room: Option<SteamRoom>,
    gateway: Option<Gateway>,
    game: Option<Child>,
    game_runtime_pid: Option<u32>,
    game_started: Option<SystemTime>,
    offline_play: bool,
    nextendo_session: crate::nextendo_session::Session,
    game_exit: Option<String>,
    nextendo_log: Option<fs::File>,
    nextendo_refusal: Option<String>,
    nextendo_auto_mods: Option<bool>,
    nextendo_fell_back: bool,
    username: String,
    browser_language: String,
    // The pending preparation's preference for a runtime update.
    prepare_after_setup: Option<bool>,
    prepare_language: String,
    prepare_dlc: Option<PathBuf>,
    prepare_dlc_running: bool,
    room_menu: u64,
    mii_menu: u64,
    window: Option<DialogParent>,
    /// Set by a started update: the server exits after answering, so the installer can replace the launcher.
    exit_requested: bool,
    last_report: Option<String>,
    native_job: Option<(Child, mk8_installer::mii_native::Pending)>,
    native_state: &'static str,
    native_detail: String,
    resources_job: Option<(Child, mk8_installer::mii_resources::Generation)>,
    resources_state: &'static str,
    resources_detail: String,
    mii_download: crate::mii_download::Download,
    nextendo_ping: crate::nextendo_ping::Ping,
    infinity: crate::infinity::Infinity,
    /// The Infinity server the last game started on.
    infinity_server: Option<String>,
    mod_import: setup::Setup,
    mod_diagnosis: Option<mod_diagnosis::Job>,
    mod_crash_notice: Option<mod_diagnosis::Notice>,
    graphics: crate::graphics::Components,
    /// The child running the terms-gated FSR SDK download/build.
    fsr_job: Option<crate::fsr::install::Job>,
    /// Steam lobby invites received from friends (lobby, friend), until accepted or the room is gone.
    steam_invites: Vec<(u64, u64)>,
    /// After creating or entering a Steam room: open the game in it as soon as the transport connects.
    pending_play: Option<PendingPlay>,
    steam_auto_join: bool,
    /// Invite opened in Steam before a first Mii exists; claimed once by the editor.
    steam_join_after_mii: Option<String>,
    /// The last Steam failure that happened outside a request (an accepted invite that could not be joined).
    steam_error: Option<String>,
    /// Steam was used before on this PC: connect again at start, so invites reach the launcher.
    steam_retry: Option<Instant>,
    /// (#326) Whether this PC's GPU offers Vulkan 1.3, probed once in the background at start.
    gpu_check: Arc<OnceLock<Option<Value>>>,
}
/// The console keys beside the base package (or in its `keys` folder) or in `%USERPROFILE%\.switch`.
fn detect_keys(config: &Config) -> Option<PathBuf> {
    let base = Path::new(&config.base_package);
    [
        base.parent().map(|p| p.join("prod.keys")),
        base.parent().map(|p| p.join("keys/prod.keys")),
        std::env::var_os("USERPROFILE")
            .map(PathBuf::from)
            .map(|p| p.join(".switch/prod.keys")),
    ]
    .into_iter()
    .flatten()
    .find(|p| p.is_file())
}

fn dlc_keys(config: &Config, package: &str, keys: &str) -> Option<PathBuf> {
    if !keys.is_empty() {
        return Some(keys.into());
    }
    if !config.prod_keys.is_empty() {
        return Some((&config.prod_keys).into());
    }
    let mut config = config.clone();
    config.base_package = package.into();
    detect_keys(&config)
}

fn is_dlc_package(path: &Path) -> bool {
    path.is_file()
        && path
            .extension()
            .is_some_and(|ext| ext.eq_ignore_ascii_case("nsp") || ext.eq_ignore_ascii_case("nsz"))
}

fn dlc_files(config: &Config, package: &str, keys: &str) -> Value {
    let selected = dlc_keys(config, package, keys);
    let package_path = Path::new(package);
    json!({
        "package_ok": is_dlc_package(package_path),
        "keys_ok": selected.as_ref().is_some_and(|path| path.is_file()),
        "keys_detected": keys.is_empty(),
        "keys": selected.map(|path| path.to_string_lossy().into_owned()),
    })
}

/// The three files of step 2 of the install screen, as the page shows them.
fn game_files(config: &Config, imported: bool) -> Value {
    let file = |path: &str| !path.is_empty() && Path::new(path).is_file();
    let keys = if config.prod_keys.is_empty() {
        detect_keys(config).map(|p| p.to_string_lossy().into_owned())
    } else {
        Some(config.prod_keys.clone())
    };
    let keys_ok = keys.as_deref().is_some_and(file);
    let packages = file(&config.base_package)
        && file(&config.update_package)
        && config.base_package != config.update_package;
    json!({
        "base_ok": file(&config.base_package),
        "update_ok": file(&config.update_package),
        "keys": keys,
        "keys_ok": keys_ok,
        "keys_detected": config.prod_keys.is_empty() && keys_ok,
        "folder": config.base_package.is_empty() && config.update_package.is_empty() && !config.exefs.is_empty(),
        "imported": imported,
        "ready": imported || (packages && keys_ok),
    })
}

fn valid_username(name: &str) -> bool {
    !name.is_empty()
        && name.len() <= 32
        && name.chars().count() <= 24
        && !name.chars().any(char::is_control)
}

impl App {
    pub fn new(
        root: PathBuf,
        local: PathBuf,
        config: Config,
        window: Option<DialogParent>,
    ) -> Self {
        let tools = setup::tool_checks(&root);
        let gpu_check = Arc::new(OnceLock::new());
        // (not in unit tests: the probe's fork would briefly hold copies of the tests' lock files on Linux, and
        // every App of the suite would start one)
        if !cfg!(test) {
            let (gpu_check, local) = (gpu_check.clone(), local.clone());
            std::thread::spawn(move || {
                let _ = gpu_check.set(crate::graphics::requirement(&local));
            });
        }
        let steam_auto_join = load(&local.join("steam-navigation.json")).unwrap_or(true);
        let username = load(&local.join("username.json"))
            .ok()
            .filter(|name: &String| valid_username(name))
            .unwrap_or_else(|| "Jogador".into());
        Self {
            infinity: crate::infinity::Infinity::new(&local),
            root,
            local,
            portable_home: None,
            config,
            build: Manager::default(),
            setup: setup::Setup::default(),
            title_art: crate::title_art::TitleArt::default(),
            dlc_import: setup::Setup::default(),
            ctgp_import: setup::Setup::default(),
            tools,
            host: None,
            internet_room: None,
            steam_room: None,
            gateway: None,
            game: None,
            game_runtime_pid: None,
            game_started: None,
            offline_play: false,
            nextendo_session: Default::default(),
            game_exit: None,
            nextendo_log: None,
            nextendo_refusal: None,
            nextendo_auto_mods: None,
            nextendo_fell_back: false,
            username,
            browser_language: String::new(),
            prepare_after_setup: None,
            prepare_language: "en".into(),
            prepare_dlc: None,
            prepare_dlc_running: false,
            room_menu: 0,
            mii_menu: 0,
            window,
            exit_requested: false,
            last_report: None,
            native_job: None,
            native_state: "idle",
            native_detail: String::new(),
            resources_job: None,
            resources_state: "idle",
            resources_detail: String::new(),
            mii_download: Default::default(),
            nextendo_ping: Default::default(),
            infinity_server: None,
            mod_import: Default::default(),
            mod_diagnosis: None,
            mod_crash_notice: None,
            graphics: Default::default(),
            fsr_job: None,
            steam_invites: Vec::new(),
            pending_play: None,
            steam_auto_join,
            steam_join_after_mii: None,
            steam_error: None,
            steam_retry: None,
            gpu_check,
        }
    }

    /// Rooms are entered as the player's Mii: its name is the name other players see.
    fn mii_name(&mut self) -> Result<String> {
        let profile = mk8_installer::mii::read(&self.local)?
            .ok_or("Crie um Mii em Perfil Mii para continuar.")?;
        let name = profile.appearance.name;
        if valid_username(&name) && name != self.username {
            save(&self.local.join("username.json"), &name)?;
            self.username = name.clone();
        }
        Ok(name)
    }

    fn session_busy(&self) -> bool {
        self.gateway.is_some()
            || self.host.is_some()
            || self.internet_room.is_some()
            || self.steam_room.is_some()
            || self.game.is_some()
    }

    fn imports_running(&self) -> bool {
        self.dlc_import.running() || self.ctgp_import.running()
    }

    /// The course pack the game receives at launch: its identity, empty with the pack off.
    fn pack_active(&self) -> Result<String> {
        match self.installation().or_else(|| self.candidate()) {
            Some(install) => Ok(
                mk8_installer::ctgp::launch_identity(&self.local, &install)?.unwrap_or_default()
            ),
            None => Ok(String::new()),
        }
    }

    /// Same Booster Course Pass state the game receives at launch (installed and enabled).
    fn dlc_active(&self) -> Result<bool> {
        match self.installation().or_else(|| self.candidate()) {
            Some(install) => Ok(mk8_installer::dlc::launch_root(&self.local, &install)?.is_some()),
            None => Ok(false),
        }
    }

    fn steam_host(&mut self, automatic: bool) -> Result<Value> {
        self.poll_game();
        self.check_room_preparation()?;
        if self.session_busy() {
            return Err("Encerre o jogo e a sessão atual antes de criar uma sala.".into());
        }
        self.mii_name()?;
        let (room, host, invite) = SteamRoom::host_live(
            &self.local,
            &self.identity(),
            &self.username,
            self.dlc_active()?,
            &self.pack_active()?,
        )?;
        let gateway = Gateway::start(invite)?;
        let code = room.code.clone();
        let lobby_id = room.lobby_id.to_string();
        self.gateway = Some(gateway);
        self.host = Some(host);
        self.steam_room = Some(room);
        self.pending_play = Some(PendingPlay {
            role: "host",
            automatic,
            two_player_guest: false,
        });
        self.steam_error = None;
        let _ = fs::write(self.local.join("steam-enabled"), b"1");
        Ok(
            json!({"code":code,"lobby_id":lobby_id,"message": if automatic {
                "Sala criada! Convide seus amigos da Steam. O jogo abre sozinho na sala."
            } else {
                "Sala Steam criada. No jogo, escolha seu Mii e abra LAN Play → Create Room. Depois convide seus amigos."
            }}),
        )
    }

    fn steam_join(&mut self, lobby: &str, two_player_guest: bool) -> Result<()> {
        self.check_room_preparation()?;
        self.mii_name()?;
        let install = self.installation();
        let qualified = install.is_some();
        let direct = install
            .or_else(|| self.candidate())
            .is_some_and(|game| game.direct_lan_guest_supported);
        let automatic = self.steam_auto_join && direct;
        if two_player_guest && !automatic {
            return Err(if direct {
                "Ative a entrada automática para entrar diretamente com 2 jogadores neste PC."
            } else if qualified {
                "Para entrar diretamente com 2 jogadores, atualize a instalação qualificada e ative a entrada automática. A instalação qualificada tem prioridade sobre a candidata."
            } else {
                "Para abrir a lista LAN de 2 jogadores, atualize o jogo preparado e ative a entrada automática."
            }.into());
        }
        self.prepare_steam_join()?;
        let identity = self.identity();
        let (room, gateway) = SteamRoom::join_live(
            &self.local,
            lobby,
            &identity,
            self.dlc_active()?,
            &self.pack_active()?,
        )?;
        self.steam_invites
            .retain(|(l, _)| l.to_string() != lobby.trim());
        self.steam_room = Some(room);
        self.gateway = Some(gateway);
        self.pending_play = Some(PendingPlay {
            role: "guest",
            automatic,
            two_player_guest,
        });
        self.steam_error = None;
        let _ = fs::write(self.local.join("steam-enabled"), b"1");
        Ok(())
    }

    fn clear_steam_session(&mut self) {
        self.pending_play = None;
        self.gateway = None;
        self.steam_room = None;
        self.host = None;
    }

    fn prepare_steam_join(&mut self) -> Result<()> {
        self.poll_game();
        // A closed game can leave an idle guest transport behind when the host
        // recreates its lobby. Stop its packet reader before joining the new one.
        if self.game.is_none()
            && self.pending_play.is_none()
            && self.host.is_none()
            && self.steam_room.is_some()
        {
            self.clear_steam_session();
        }
        if self.session_busy() {
            return Err("Feche o jogo e encerre a sala atual antes de entrar em outra.".into());
        }
        Ok(())
    }

    fn check_room_preparation(&mut self) -> Result<()> {
        if mk8_installer::ctgp::enabled(&self.local)? {
            return Err(
                "O CTGP Deluxe funciona offline. Desative-o antes de entrar em uma sala.".into(),
            );
        }
        if self.setup.running()
            || self.build.poll().state == "running"
            || self.imports_running()
            || self.native_job.is_some()
            || self.resources_job.is_some()
            || self.prepare_dlc.is_some()
        {
            return Err(
                "Aguarde a preparação terminar antes de abrir ou entrar em uma sala.".into(),
            );
        }
        Ok(())
    }

    /// Accepted invites, friends' join requests and received invites, from the Steam client.
    fn poll_steam(&mut self) {
        if self.offline_play {
            steam::take_events();
            return;
        }
        if self.local.join("steam-enabled").is_file()
            && !steam::probe_status(&self.local).ready
            && self
                .steam_retry
                .is_none_or(|at| at.elapsed() > Duration::from_secs(30))
        {
            self.steam_retry = Some(Instant::now());
            steam::connect_existing(&self.local);
        }
        for event in steam::take_events() {
            match event {
                SteamEvent::Join { lobby } => {
                    self.auto_join_steam_lobby(&lobby.to_string());
                    if let Some(window) = self.window.as_ref().and_then(|parent| parent.get()) {
                        let _ = window.show();
                        let _ = window.unminimize();
                        let _ = window.set_focus();
                    }
                }
                SteamEvent::Invited { lobby, friend } => {
                    if !self.steam_invites.contains(&(lobby, friend)) {
                        self.steam_invites.push((lobby, friend));
                        self.steam_invites.truncate(8);
                    }
                }
            }
        }
        if let Some(play) = self.pending_play {
            if self.game.is_some() {
                self.pending_play = None;
            } else if self.gateway.as_ref().is_some_and(|g| g.connected()) {
                self.pending_play = None;
                if let Err(error) = self.start_game(true, Some(play), false, false, false, None) {
                    self.steam_error = Some(error);
                }
            }
        }
    }

    /// Starts the game (in the connected room when `online`); `auto_lan` makes it enter the LAN room by itself.
    pub fn play_direct(&mut self) -> Result<()> {
        self.start_game(false, None, false, false, false, None)?;
        let mut child = self.game.take().ok_or("O jogo não iniciou")?;
        let status = child.wait().map_err(|e| e.to_string())?;
        let shown = self.finish_game(status);
        if !status.success() {
            return Err(format!(
                "O jogo encerrou com erro: {shown}. Consulte game.log na pasta de dados."
            ));
        }
        Ok(())
    }

    /// (#207) RecompLauncher's windowless setup step: the same Tools → import → build (→ optional DLC) flow as
    /// Install → Prepare, reported as `progress <0..1> <text>` lines. Packages are optional once imported
    /// (`keeps_copy`), and an up-to-date build ends at once.
    pub fn prepare_headless(
        &mut self,
        request: HeadlessPrepare,
        out: &mut dyn std::io::Write,
    ) -> Result<()> {
        let mut report = |fraction: f64, text: &str| {
            let _ = writeln!(
                out,
                "progress {:.2} {}",
                fraction.clamp(0.0, 1.0),
                headless_text(text)
            );
            let _ = out.flush();
        };
        let status = self.status();
        let dlc_wanted = request.dlc.is_some() && status["dlc"]["installed"] != true;
        if status["candidate"] == true && status["candidate_stale"] != true && !dlc_wanted {
            report(1.0, "Jogo já preparado.");
            return Ok(());
        }
        let mut config = self.config.clone();
        for (value, field) in [
            (&request.base, &mut config.base_package),
            (&request.update, &mut config.update_package),
            (&request.keys, &mut config.prod_keys),
        ] {
            if let Some(path) = value {
                *field = path.to_string_lossy().into_owned();
            }
        }
        if !self.local.join("imports/mk8-4.0.1").is_dir()
            && (config.base_package.is_empty() || config.update_package.is_empty())
        {
            return Err(
                "Escolha o jogo base, a atualização 4.0.1 e o prod.keys do seu console.".into(),
            );
        }
        self.store_config(config)?;
        report(0.0, "Preparando o jogo.");
        let dlc = if dlc_wanted {
            request.dlc.clone()
        } else {
            None
        };
        let body = json!({"dlc_package": dlc.as_ref().map(|p| p.to_string_lossy().into_owned()).unwrap_or_default()});
        self.handle(&Method::Post, "/api/prepare", &body.to_string())?;
        let mut last = (-1.0f64, String::new());
        loop {
            let status = self.status();
            let (setup, build, import) =
                (&status["setup"], &status["build"], &status["dlc_import"]);
            for (part, label) in [
                (setup, "Falha na etapa de ferramentas."),
                (build, "Falha na preparação do jogo."),
            ] {
                if matches!(part["state"].as_str(), Some("failed" | "cancelled")) {
                    let detail = part["detail"].as_str().unwrap_or_default();
                    return Err(format!(
                        "{} {}",
                        headless_text(label),
                        headless_text(detail)
                    ));
                }
            }
            let working = self.prepare_after_setup.is_some()
                || self.prepare_dlc.is_some()
                || self.prepare_dlc_running;
            if build["state"] == "candidate" && !working && !self.setup.running() {
                if dlc.is_some() && status["dlc"]["installed"] != true {
                    return Err(
                        "A importação da DLC não terminou. Consulte dlc.log na pasta de dados."
                            .into(),
                    );
                }
                report(1.0, "Jogo preparado.");
                return Ok(());
            }
            let (fraction, text) = if setup["state"] == "running" {
                let total = setup["total"].as_f64().unwrap_or(1.0).max(1.0);
                let done = setup["completed"].as_f64().unwrap_or(0.0);
                let step = setup["steps"][done as usize]["name"]
                    .as_str()
                    .unwrap_or("Ferramentas");
                (0.25 * done / total, step.to_string())
            } else if import["state"] == "running" || self.prepare_dlc_running {
                (0.97, "Importando a DLC.".to_string())
            } else if build["state"] == "running" {
                let percent = build["percent"].as_f64().unwrap_or(0.0);
                let phase = build["phase"]
                    .as_str()
                    .filter(|p| !p.is_empty())
                    .unwrap_or("Preparando o jogo.");
                (0.25 + 0.7 * percent / 100.0, phase.to_string())
            } else {
                (last.0.max(0.0), last.1.clone())
            };
            if (fraction - last.0).abs() >= 0.01 || text != last.1 {
                report(fraction, &text);
                last = (fraction, text);
            }
            std::thread::sleep(std::time::Duration::from_millis(500));
        }
    }

    fn start_game(
        &mut self,
        online: bool,
        play: Option<PendingPlay>,
        nextendo: bool,
        nextendo_romfs_mods: bool,
        skip_romfs_mods: bool,
        infinity: Option<crate::infinity::Seat>,
    ) -> Result<u32> {
        if self.mod_diagnosis.is_some() {
            return Err("Aguarde o diagnóstico de mods RomFS.".into());
        }
        if (online || nextendo || infinity.is_some()) && mk8_installer::ctgp::enabled(&self.local)?
        {
            return Err(
                "O CTGP Deluxe funciona offline. Desative-o antes de entrar em uma sala.".into(),
            );
        }
        let pilot = self.mii_name()?;
        // On Infinity others see the gamertag the server signed, never a name the player typed.
        let pilot = match &infinity {
            Some(seat) => seat
                .gamertag()
                .ok_or("O servidor deu um ingresso sem gamertag.")?,
            None => pilot,
        };
        if nextendo && (!mk8_installer::nextendo_trusted(&self.local) || online || play.is_some()) {
            return Err("Nextendo indisponível nesta sessão.".into());
        }
        if nextendo && self.nextendo_session.busy() {
            return Err("Aguarde a consulta ao Nextendo.".into());
        }
        self.dlc_import.poll();
        self.ctgp_import.poll();
        self.mod_import.poll();
        if self.mod_import.running() {
            return Err("Aguarde a instalação do mod RomFS.".into());
        }
        if self.imports_running() {
            return Err("Aguarde a importação do DLC ou do CTGP.".into());
        }
        self.poll_native();
        self.poll_resources();
        self.poll_fsr();
        if self.native_job.is_some() || self.resources_job.is_some() {
            return Err("Aguarde a conversão Mii terminar.".into());
        }
        if self.fsr_job.is_some() {
            return Err("Aguarde a instalação do FSR terminar.".into());
        }
        if self.game.is_some() {
            return Err("O jogo já está aberto.".into());
        }
        if self.setup.running() || self.imports_running() || self.build.poll().state == "running" {
            return Err("Aguarde a preparação.".into());
        }
        let install = self.installation();
        let net = if online {
            let gateway = self.gateway.as_ref().ok_or("Crie ou entre em uma sala")?;
            if !gateway.connected() {
                return Err("Anfitrião ainda não confirmou a conexão".into());
            }
            gateway.reset_game();
            Some((gateway.local_addr.to_string(), gateway.slot))
        } else {
            None
        };
        console::ensure_hidden();
        let candidate = install.is_none();
        let install = match install {
            Some(install) => install,
            None => load(&self.local.join("candidate.json"))?,
        };
        let infinity_server = infinity.as_ref().map(|seat| seat.server.clone());
        let started = SystemTime::now();
        let (child, runtime_pid) = crate::game_session::spawn(&crate::game_session::Request {
            root: self.root.clone(),
            local: self.local.clone(),
            install,
            network: net,
            #[cfg(target_os = "linux")]
            steam_shortcut: crate::game_session::steam_shortcut(),
            username: pilot,
            candidate,
            browser_language: self.browser_language.clone(),
            auto_lan: play.and_then(PendingPlay::auto_lan).map(str::to_owned),
            two_player_guest: play.is_some_and(|p| p.two_player_guest),
            nextendo,
            nextendo_romfs_mods,
            skip_romfs_mods,
            infinity,
            nextendo_session: if nextendo {
                self.nextendo_session.name(&self.local)?
            } else {
                None
            },
        })?;
        let pid = child.id();
        self.game_exit = None;
        self.nextendo_refusal = None;
        self.nextendo_fell_back = false;
        // Keep this session's log even if another launcher later rotates game.log.
        self.nextendo_log = if nextendo {
            fs::File::open(self.local.join("game.log")).ok()
        } else {
            None
        };
        self.game = Some(child);
        self.infinity_server = infinity_server;
        self.game_runtime_pid = Some(runtime_pid);
        self.game_started = Some(started);
        self.mod_crash_notice = None;
        Ok(pid)
    }

    /// Why the game can't go online with Infinity now.
    fn check_infinity(&mut self) -> Result<()> {
        self.poll_game();
        if self.session_busy() {
            return Err("Encerre o jogo e a sessão atual antes de entrar em um servidor.".into());
        }
        let install = self.installation().or_else(|| self.candidate());
        if !install.is_some_and(|game| game.infinity_supported) {
            return Err("Atualize a build do jogo para usar o Infinity.".into());
        }
        if mk8_installer::ctgp::enabled(&self.local)? {
            return Err(
                "O CTGP Deluxe funciona offline. Desative-o antes de entrar em um servidor.".into(),
            );
        }
        mk8_installer::mii_native::launch_directory(&self.local, true)?;
        self.mii_name().map(|_| ())
    }

    /// Starts the game once the server gave a seat.
    fn poll_infinity(&mut self) {
        let Some(seat) = self.infinity.seated() else {
            return;
        };
        let started = self.check_infinity().and_then(|()| {
            self.start_game(false, None, false, false, false, Some(seat.clone()))
                .map(|_| ())
        });
        if let Err(error) = started {
            self.infinity.give_back(seat, error);
        }
    }

    pub fn auto_join_steam_lobby(&mut self, lobby_id: &str) {
        if self.offline_play {
            return;
        }
        if matches!(mk8_installer::mii::read(&self.local), Ok(None)) {
            self.steam_join_after_mii = Some(lobby_id.to_owned());
            return;
        }
        match self.steam_join(lobby_id, false) {
            Ok(()) => self.room_menu += 1,
            Err(error) => self.steam_error = Some(error),
        }
    }

    fn poll_resources(&mut self) {
        let exit = match self.resources_job.as_mut() {
            Some((child, _)) => child.try_wait(),
            None => return,
        };
        let exit = match exit {
            Ok(Some(exit)) => exit,
            Ok(None) => return,
            Err(error) => {
                self.resources_detail = error.to_string();
                return;
            }
        };
        let (_, generation) = self.resources_job.take().unwrap();
        let result = if exit.success() {
            mk8_installer::mii_resources::finish(&self.local, &generation).map(|_| ())
        } else {
            let log = fs::read_to_string(&generation.log).unwrap_or_default();
            let tail = log.lines().rev().take(3).collect::<Vec<_>>();
            Err(format!(
                "Falha ao gerar recursos Mii ({exit}). {}",
                tail.into_iter().rev().collect::<Vec<_>>().join("\n")
            ))
        };
        match result {
            Ok(()) => {
                self.resources_state = "done";
                self.resources_detail =
                    "Recursos Mii gerados e ativados para a próxima abertura do jogo.".into();
            }
            Err(error) => {
                self.resources_state = "failed";
                self.resources_detail = error;
            }
        }
    }

    fn resources_status(&mut self) -> Result<Value> {
        self.poll_resources();
        Ok(
            json!({"state":self.resources_state, "detail":self.resources_detail,
            "resources":mk8_installer::mii_resources::read(&self.local)?}),
        )
    }

    fn poll_native(&mut self) {
        let exit = match self.native_job.as_mut() {
            Some((child, _)) => child.try_wait(),
            None => return,
        };
        let exit = match exit {
            Ok(Some(exit)) => exit,
            Ok(None) => return,
            Err(error) => {
                self.native_detail = error.to_string();
                return;
            }
        };
        let (_, pending) = self.native_job.take().unwrap();
        let result = if exit.success() {
            mk8_installer::mii_native::publish(&self.local, pending)
        } else {
            let log = fs::read_to_string(&pending.log).unwrap_or_default();
            let tail = log
                .lines()
                .rev()
                .take(5)
                .collect::<Vec<_>>()
                .into_iter()
                .rev()
                .collect::<Vec<_>>()
                .join("\n");
            Err(format!("Falha na conversão Mii ({exit}). {tail}"))
        };
        match result {
            Ok(()) => {
                self.native_state = "done";
                self.native_detail = "Modelo preparado para a próxima abertura do jogo.".into();
            }
            Err(error) => {
                self.native_state = "failed";
                self.native_detail = error;
            }
        }
    }

    fn native_status(&mut self) -> Result<Value> {
        self.poll_native();
        let mut value = mk8_installer::mii_native::status(&self.root, &self.local)?;
        value["state"] = json!(self.native_state);
        value["detail"] = json!(self.native_detail);
        Ok(value)
    }

    fn poll_fsr(&mut self) {
        let Some(job) = self.fsr_job.as_mut() else {
            return;
        };
        match job.poll() {
            Ok(None) => (),
            Ok(Some(exit)) => {
                if !exit.success() {
                    job.record_interruption(&format!(
                        "A instalação do FSR terminou com erro ({exit}). Consulte o log."
                    ));
                }
                self.fsr_job = None;
            }
            Err(error) => {
                let _ = job.cancel();
                job.record_interruption(&format!(
                    "Não foi possível consultar a instalação do FSR: {error}"
                ));
                self.fsr_job = None;
            }
        }
    }

    fn fsr_page(&mut self) -> Result<Value> {
        self.poll_fsr();
        crate::fsr::page(&self.root, &self.local, self.fsr_job.is_some())
    }

    fn store_config(&mut self, config: Config) -> Result<()> {
        if self.prepare_after_setup.is_some()
            || self.build.poll().state == "running"
            || self.imports_running()
        {
            return Err("Aguarde a preparação para alterar os caminhos.".into());
        }
        let _guards = mk8_build_manager::acquire_operation(&self.root, &self.local)?;
        save(&self.local.join("config.json"), &config)?;
        self.config = config;
        Ok(())
    }

    /// The upstream DLC importer verifies and updates a completed candidate.
    /// Keep optional import in this preparation flow, after a successful build.
    fn finish_optional_dlc(&mut self, state: &str) {
        if self.prepare_after_setup.is_some() || self.setup.running() {
            return;
        }
        if self.prepare_dlc_running && !self.dlc_import.running() {
            self.prepare_dlc_running = false;
            if self.dlc_import.status()["state"] != "done" {
                self.build.record_start(Err(
                    "Falha na importação opcional de DLC. Confira o log de DLC em Instalar.".into(),
                ));
            }
        }
        if matches!(state, "failed" | "cancelled") {
            self.prepare_dlc = None;
        }
        if state != "candidate" {
            return;
        }
        let Some(package) = self.prepare_dlc.take() else {
            return;
        };
        let result = (|| {
            let keys = dlc_keys(
                &self.config,
                package.to_str().ok_or("Caminho do DLC inválido.")?,
                "",
            )
            .filter(|p| p.is_file())
            .ok_or("Selecione as chaves do seu console para importar o DLC.")?;
            self.dlc_import.language = self.prepare_language.clone();
            self.dlc_import
                .start_dlc(&self.root, &self.local, &package, &keys, false)
        })();
        match result {
            Ok(()) => self.prepare_dlc_running = true,
            Err(error) => self.build.record_start(Err(error)),
        }
    }

    fn tool_language(&self) -> String {
        crate::language::selected(&self.local, &self.browser_language)
    }

    fn start_build(&mut self, prefer_runtime_update: bool) -> Result<()> {
        self.tools = setup::tool_checks(&self.root);
        if !self.tools.iter().all(|check| check["ok"] == true) {
            return Err("Instale as ferramentas antes de iniciar a build.".into());
        }
        if self.imports_running() {
            return Err("Aguarde a importação do DLC ou do CTGP.".into());
        }
        {
            let _guards = mk8_build_manager::acquire_operation(&self.root, &self.local)?;
            save(&self.local.join("config.json"), &self.config)?;
        }
        self.build.start(
            &self.root,
            &self.local.join("config.json"),
            &self.local,
            prefer_runtime_update,
            &self.prepare_language,
        )
    }

    fn log_tail(&self, name: &str) -> Result<String> {
        match fs::File::open(self.local.join(name)) {
            Ok(file) => Self::read_log_tail(file),
            Err(_) => Ok(String::new()),
        }
    }

    fn read_log_tail(mut file: fs::File) -> Result<String> {
        let size = file.metadata().map_err(|e| e.to_string())?.len();
        file.seek(SeekFrom::Start(size.saturating_sub(32000)))
            .map_err(|e| e.to_string())?;
        let mut bytes = Vec::new();
        file.take(32000)
            .read_to_end(&mut bytes)
            .map_err(|e| e.to_string())?;
        Ok(String::from_utf8_lossy(&bytes).into_owned())
    }

    fn installation(&self) -> Option<Installation> {
        load::<Installation>(&self.local.join("active.json"))
            .ok()
            .filter(|install| {
                install.schema == 2
                    && install.profile == "mk8d-smm2-qualified"
                    && install.gameplay_verified
            })
    }
    fn menu_build(&self) -> crate::game_settings::MenuBuild {
        self.installation()
            .or_else(|| self.candidate())
            .as_ref()
            .map_or(crate::game_settings::MenuBuild::NativePalettes, |build| {
                build.into()
            })
    }

    fn split_screen_60fps_supported(&self) -> bool {
        self.installation()
            .or_else(|| self.candidate())
            .is_none_or(|game| game.split_screen_60fps_supported)
    }

    fn bloom_supported(&self) -> bool {
        self.installation()
            .or_else(|| self.candidate())
            .is_none_or(|game| game.bloom_supported)
    }

    fn rumble_intensity_supported(&self) -> bool {
        self.installation()
            .or_else(|| self.candidate())
            .is_none_or(|game| game.rumble_intensity_supported)
    }

    fn dualsense_hd_supported(&self) -> bool {
        cfg!(windows)
            && self
                .installation()
                .or_else(|| self.candidate())
                .is_some_and(|game| game.dualsense_hd_supported)
    }

    fn stick_deadzone_supported(&self) -> bool {
        self.installation()
            .or_else(|| self.candidate())
            .is_none_or(|game| game.stick_deadzone_supported)
    }

    fn course_music_supported(&self) -> bool {
        self.installation()
            .or_else(|| self.candidate())
            .is_none_or(|game| game.course_music_supported)
    }

    fn identity(&self) -> String {
        self.installation()
            .or_else(|| self.candidate())
            .and_then(|install| {
                // The build identity contains local paths and differs between PCs.
                let hashes = ["npdm", "main", "sdk", "subsdk0"]
                    .iter()
                    .map(|key| install.files.get(*key).map(|file| file.sha256.as_str()))
                    .collect::<Option<Vec<_>>>()?;
                Some(format!("mk8-lan-v1:{}", hashes.join(":")))
            })
            .unwrap_or_else(|| "transport-fixture-v1".into())
    }
    fn candidate(&self) -> Option<Installation> {
        load::<Installation>(&self.local.join("candidate.json"))
            .ok()
            .filter(|install| {
                install.schema == 2
                    && install.profile == "mk8d-smm2-experimental"
                    && !install.gameplay_verified
            })
    }
    fn poll_game(&mut self) {
        if let Some(result) = self
            .mod_diagnosis
            .as_mut()
            .and_then(mod_diagnosis::Job::poll)
        {
            self.mod_diagnosis = None;
            self.mod_crash_notice = Some(result);
        }
        if let Some(exit) = self.game.as_mut().and_then(|c| c.try_wait().ok().flatten()) {
            self.game = None;
            self.game_runtime_pid = None;
            let started = self.game_started.take();
            let nextendo = self.nextendo_log.is_some();
            self.finish_game(exit);
            if let Some(started) = started.filter(|_| !exit.success() && self.game.is_none()) {
                let mods = mod_diagnosis::crashed_since(&self.local, started);
                if !mods.is_empty() {
                    self.start_mod_diagnosis(mods, nextendo);
                }
            }
        }
    }

    fn start_mod_diagnosis(&mut self, mods: Vec<String>, nextendo: bool) {
        let install = self.installation();
        let candidate = install.is_none();
        let Some(install) = install.or_else(|| self.candidate()) else {
            self.mod_crash_notice = Some(mod_diagnosis::Notice::pending(mods));
            return;
        };
        let request = mod_diagnosis::Request {
            browser_language: self.browser_language.clone(),
            local: self.local.clone(),
            install,
            candidate,
            username: self.username.clone(),
            nextendo,
            mods,
        };
        match mod_diagnosis::Job::start(&self.root, &request) {
            Ok(job) => {
                self.mod_diagnosis = Some(job);
                if let Some(window) = self.window.as_ref().and_then(|parent| parent.get()) {
                    let _ = window.show();
                    let _ = window.unminimize();
                }
            }
            Err(error) => {
                eprintln!("{error}");
                self.mod_crash_notice = Some(mod_diagnosis::Notice::pending(request.mods));
            }
        }
    }

    fn finish_game(&mut self, exit: std::process::ExitStatus) -> String {
        let automatic_mods = self.nextendo_auto_mods.take();
        self.nextendo_fell_back = false;
        if std::mem::take(&mut self.offline_play) {
            steam::take_events();
        }
        if self.steam_room.is_some() {
            self.clear_steam_session();
        }
        let session_log = self.nextendo_log.take();
        self.nextendo_refusal = None;
        let mut shown = exit.to_string();
        let mut retry_offline = None;
        if !exit.success() {
            let nextendo = session_log.is_some();
            let log = match session_log {
                Some(file) => Self::read_log_tail(file),
                None => self.log_tail("game.log"),
            }
            .unwrap_or_default();
            if nextendo
                && exit.code() == Some(2)
                && crate::game_session::nextendo_startup_timeout(&log)
            {
                retry_offline = automatic_mods;
            }
            let language = crate::language::selected(&self.local, &self.browser_language);
            let detail =
                crate::game_session::exit_reason(&log, exit.code(), &language).or_else(|| {
                    if !nextendo {
                        return None;
                    }
                    let code = crate::game_session::nextendo_refusal_code(&log)?;
                    if exit.code() == Some(2) {
                        self.nextendo_refusal = Some(code.to_owned());
                    }
                    Some(crate::game_session::nextendo_message(code, &language))
                });
            if let Some(reason) = &detail {
                shown = format!("{shown}. {reason}");
            }
            let summary = json!({"game_exit": exit.to_string(), "game_exit_detail": detail, "build": self.build.poll().state});
            let install = self.installation().or_else(|| self.candidate());
            let runtime = install.as_ref().and_then(|i| i.executable.path.parent());
            self.last_report = report::create(&self.local, runtime, "game-exit", summary)
                .ok()
                .map(|p| p.display().to_string());
        }
        self.game_exit = Some(shown.clone());
        if let Some(allow_mods) = retry_offline {
            // This launch has no online mode, so there is no second refresh request.
            let skip_mods = !allow_mods && crate::romfs_mods::any_enabled(&self.local);
            match self.start_game(false, None, false, false, skip_mods, None) {
                Ok(_) => {
                    self.offline_play = true;
                    self.nextendo_fell_back = true;
                }
                Err(error) => {
                    shown = format!("{shown} {error}");
                    self.game_exit = Some(shown.clone());
                }
            }
        }
        shown
    }

    fn status(&mut self) -> Value {
        self.dlc_import.poll();
        self.ctgp_import.poll();
        self.mod_import.poll();
        self.poll_native();
        self.poll_resources();
        let mii_preparation = json!({
            "native": {"state": self.native_state, "detail": self.native_detail},
            "resources": {"state": self.resources_state, "detail": self.resources_detail}
        });
        self.poll_game();
        self.poll_steam();
        let signal = self.local.join("open-rooms");
        if self.game.is_some() && fs::remove_file(self.local.join("open-miis")).is_ok() {
            self.mii_menu += 1;
            if let Some(window) = self.window.as_ref().and_then(|parent| parent.get()) {
                let _ = window.show();
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        }
        if self.game.is_some() && fs::remove_file(signal).is_ok() {
            self.room_menu += 1;
            if let Some(window) = self.window.as_ref().and_then(|parent| parent.get()) {
                let _ = window.show();
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        }
        if self.setup.poll() {
            self.tools = setup::tool_checks(&self.root);
            if let Some(prefer_runtime_update) = self
                .prepare_after_setup
                .take()
                .filter(|_| self.setup.status()["state"] == "done")
            {
                let started = self.start_build(prefer_runtime_update);
                self.build.record_start(started);
            }
            if self.setup.status()["state"] != "done" {
                self.prepare_dlc = None;
            }
        }
        // A build records the launcher version that made it: the runtime fixes come with each version, so a game built
        // by an earlier one (an update kept the data folder) is offered for a rebuild, which reuses the finished stages.
        let build = self.build.poll();
        self.finish_optional_dlc(&build.state);
        let build = self.build.poll();
        let built_with = self.local.join("built-with.json");
        if build.state == "candidate"
            && load::<Value>(&built_with)
                .ok()
                .and_then(|v| v["version"].as_str().map(str::to_owned))
                != Some(update::CURRENT.to_owned())
        {
            let _ = save(&built_with, &json!({ "version": update::CURRENT }));
        }
        let candidate_exists = self.local.join("candidate.json").is_file();
        let candidate_version = load::<Value>(&built_with)
            .ok()
            .and_then(|v| v["version"].as_str().map(str::to_owned));
        let install = self.installation();
        let candidate = self.candidate();
        let nextendo_supported = install
            .as_ref()
            .or(candidate.as_ref())
            .is_some_and(|game| game.nextendo_supported);
        let runtime_upgrade = candidate.as_ref().is_some_and(|game| {
            if !game.native_menu_palettes {
                return true;
            }
            // An existing host can predate the capability fields within the same test version.
            // A matching host alone does not establish that the guest calls the cadence hook.
            !game.split_screen_60fps_supported
                || !game.bloom_supported
                || !game.rumble_intensity_supported
                || (cfg!(windows) && !game.dualsense_hd_supported)
                || !game.stick_deadzone_supported
                || !game.course_music_supported
                || (!game.temporal_upscaling_supported
                    || !game.romfs_long_paths_supported
                    || !game.nextendo_session_supported
                    || !game.live_settings_supported)
                    && !load::<Value>(&self.root.join("prebuilt/host/manifest.json")).is_ok_and(
                        |host| {
                            host["files"]["mk8drecomp.exe"].as_str()
                                == Some(game.executable.sha256.as_str())
                        },
                    )
        });
        let candidate_stale = candidate_exists
            && (candidate_version.as_deref() != Some(update::CURRENT)
                || !nextendo_supported
                || candidate.as_ref().is_some_and(|game| {
                    !game.direct_lan_guest_supported || !game.infinity_supported
                })
                || runtime_upgrade);
        let dlc =
            mk8_installer::dlc::status(&self.local, install.as_ref().or(self.candidate().as_ref()));
        let ctgp = mk8_installer::ctgp::status(
            &self.local,
            install.as_ref().or(self.candidate().as_ref()),
        );
        let package_import =
            !self.config.base_package.is_empty() || !self.config.update_package.is_empty();
        let imported = self.local.join("imports/mk8-4.0.1");
        let mut paths = self.config.clone();
        if package_import && imported.is_dir() {
            let extracted = imported.join("extracted");
            let imported = if extracted.is_dir() {
                &extracted
            } else {
                &imported
            };
            paths.exefs = imported.join("exefs").to_string_lossy().into_owned();
            paths.romfs = imported.join("romfs").to_string_lossy().into_owned();
            paths.nacp = imported
                .join("control/control.nacp")
                .to_string_lossy()
                .into_owned();
        }
        let steam_status = steam::probe_status(&self.local);
        let p2p_code = self.host.as_ref().and_then(|host| {
            if self.internet_room.is_some() || self.steam_room.is_some() {
                None
            } else {
                host.room_ticket(None).ok().map(|t| t.encode())
            }
        });
        let room_code = self
            .internet_room
            .as_ref()
            .map(|room| room.code.clone())
            .or_else(|| self.steam_room.as_ref().map(|room| room.code.clone()))
            .or(p2p_code);
        let mut status = json!({"dlc":dlc,"dlc_import":self.dlc_import.status(),"ctgp":ctgp,"ctgp_import":self.ctgp_import.status(),"mii_preparation":mii_preparation,"package_import":package_import,"import_ready":package_import && imported.is_dir(),"room_menu":self.room_menu,"setup":self.setup.status(),"tools":self.tools,"tools_ready":self.tools.iter().all(|c|c["ok"]==true),"native_dialogs":self.window.is_some(),"build":build,"candidate":candidate_exists,"candidate_stale":candidate_stale,"candidate_version":candidate_version,"game_exit":self.game_exit,"installed":install.is_some(),"profile":install.as_ref().map(|i|&i.profile),"gameplay_verified":install.as_ref().is_some_and(|i|i.gameplay_verified),"game_pid":self.game.as_ref().map(|c|c.id()),"session":{"hosting":self.host.is_some(),"internet_available":relay::url().is_some(),"room_code":room_code,"stun_endpoint":self.host.as_ref().and_then(|h|h.stun_endpoint.map(|e|e.to_string())),"steam_available":steam_status.dll_found,"steam_active":self.steam_room.is_some(),"steam_lobby_id":self.steam_room.as_ref().map(|r|r.lobby_id.to_string()),"steam_persona":steam_status.persona,"steam_ready":steam_status.ready,"steam_invites":self.steam_invites.len(),"steam_error":self.steam_error,"pending_play":self.pending_play.map(|play| play.role),"steam_auto_join":self.steam_auto_join,"relay":self.host.as_ref().map(|h|h.address.to_string()),"participants":self.host.as_ref().map(|h|h.connected()).unwrap_or(0),"connected":self.gateway.as_ref().is_some_and(|g|g.connected()),"slot":self.gateway.as_ref().map(|g|g.slot),"bridge_port":self.gateway.as_ref().map(|g|g.local_addr.port()),"diagnostic_only":install.is_none() && self.candidate().is_none()},"checks":mk8_installer::inspect(&paths),"files":game_files(&self.config, package_import && imported.is_dir()),"upstream":"Runtime local","root":self.root,"version":update::CURRENT,"updates":{"configured":update::repository().is_some(),"installable":update::installable(self.portable_home.is_some())},"last_report":self.last_report,"data_dir":self.local,"windowed":self.window.is_some(),"platform":std::env::consts::OS});
        status["portable"] = json!(self.portable_home.as_ref().map(|home| json!({
            "folder": home.parent(),
            "external_data": !self.local.starts_with(home),
            "zip_updates": update::portable_zip(true) && !update::managed_externally(),
        })));
        status["session"]["direct_lan_guest_supported"] = json!(install
            .as_ref()
            .or(candidate.as_ref())
            .is_some_and(|game| game.direct_lan_guest_supported));
        status["offline_play"] = json!(self.offline_play);
        status["nextendo_fell_back"] = json!(self.nextendo_fell_back);
        status["gpu_check"] = json!(self.gpu_check.get().cloned().flatten());
        status["nextendo_trusted"] = json!(mk8_installer::nextendo_trusted(&self.local));
        status["nextendo_mod_choice_saved"] = json!(nextendo_mod_choice(&self.local).is_some());
        status["nextendo_refusal_message"] = json!(self.nextendo_refusal.as_deref().map(|code| {
            crate::game_session::nextendo_message(
                code,
                &crate::language::selected(&self.local, &self.browser_language),
            )
        }));
        status["steam_join_after_mii"] =
            json!(!self.offline_play && self.steam_join_after_mii.is_some());
        status["nextendo_available"] = json!(mk8_installer::nextendo_available());
        status["nextendo_supported"] =
            json!(nextendo_supported || mk8_installer::nextendo_test_configured());
        status["nextendo_game_key"] = json!(mk8_installer::NEXTENDO_GAME_KEY);
        status["mods_crash"] = json!(crate::romfs_mods::recovery_pending(&self.local));
        status["mod_diagnosing"] = json!(self.mod_diagnosis.is_some());
        status["mod_crash_notice"] = json!(self.mod_crash_notice);
        status["mod_import"] = self.mod_import.status();
        status
    }
    fn handle(&mut self, method: &Method, path: &str, body: &str) -> Result<Value> {
        self.dlc_import.poll();
        self.ctgp_import.poll();
        self.mod_import.poll();
        self.poll_fsr();
        if method == &Method::Post
            && self.imports_running()
            && !matches!(
                path,
                "/api/language" | "/api/browse" | "/api/dlc/files" | "/api/community/link"
            )
        {
            return Err("Aguarde a importação do DLC ou do CTGP.".into());
        }
        // Local sign-out must still be able to clear the saved credential.
        if path.starts_with("/api/nextendo/")
            && !(method == &Method::Post && path == "/api/nextendo/logout")
            && !mk8_installer::nextendo_available()
        {
            return Err("Nextendo indisponível.".into());
        }
        match (method.as_str(), path) {
            ("POST", "/api/dlc/files") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                Ok(dlc_files(
                    &self.config,
                    value["package"].as_str().unwrap_or(""),
                    value["keys"].as_str().unwrap_or(""),
                ))
            }
            ("GET", "/api/graphics") => self.graphics.status(&self.local),
            ("POST", "/api/graphics/license") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                crate::graphics::license(&self.local, value["vendor"].as_str().unwrap_or(""))
            }
            ("POST", "/api/graphics/install") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                self.graphics.start(&self.local, &value)
            }
            ("GET", "/api/settings") => {
                let mut settings = crate::game_settings::read(&self.local, self.menu_build())?;
                settings["split_screen_60fps_supported"] =
                    json!(self.split_screen_60fps_supported());
                settings["bloom_supported"] = json!(self.bloom_supported());
                settings["dualsense_hd_supported"] = json!(self.dualsense_hd_supported());
                settings["rumble_intensity_supported"] = json!(self.rumble_intensity_supported());
                settings["stick_deadzone_supported"] = json!(self.stick_deadzone_supported());
                settings["course_music_supported"] = json!(self.course_music_supported());
                Ok(settings)
            }
            ("GET", "/api/debug-options") => Ok(json!(crate::debug_options::read(&self.local)?)),
            ("GET", "/api/fonts") => crate::fonts::status(&self.local),
            ("POST", "/api/settings")
            | ("POST", "/api/debug-options")
            | ("POST", "/api/fonts")
            | ("POST", "/api/fsr/settings")
            | ("POST", "/api/save/import")
            | ("POST", "/api/dlc/toggle")
            | ("POST", "/api/dlc/import")
            | ("POST", "/api/ctgp/toggle")
            | ("POST", "/api/ctgp/import") => {
                self.status();
                if self.session_busy()
                    || self.setup.running()
                    || self.imports_running()
                    || self.build.poll().state == "running"
                {
                    return Err("Feche o jogo ou aguarde a operação atual.".into());
                }
                let guards = mk8_build_manager::acquire_operation(&self.root, &self.local)?;
                let pipeline = fs::OpenOptions::new()
                    .create(true)
                    .truncate(false)
                    .read(true)
                    .write(true)
                    .open(self.local.join(".build.lock"))
                    .map_err(|e| e.to_string())?;
                pipeline
                    .try_lock()
                    .map_err(|_| "Já existe uma preparação usando esta pasta de dados.")?;
                if path == "/api/save/import" {
                    #[derive(serde::Deserialize)]
                    struct SaveImport {
                        source: PathBuf,
                        target: mk8_installer::save_import::Target,
                    }
                    let request: SaveImport = serde_json::from_str(body)
                        .map_err(|_| "Selecione uma pasta de save e um destino válidos.")?;
                    let backup = mk8_installer::save_import::import(
                        &self.local,
                        &request.source,
                        request.target,
                    )?;
                    return Ok(json!({"backup":backup,"message":"Save importado."}));
                }
                if path == "/api/debug-options" {
                    let mut options: crate::debug_options::Options =
                        serde_json::from_str(body).map_err(|e| e.to_string())?;
                    let previous = crate::debug_options::read(&self.local)?.legacy_native;
                    if options
                        .legacy_native
                        .is_some_and(|value| value != previous.unwrap_or(false))
                    {
                        return Err("Selecione o tema do menu em Configurações → Vídeo.".into());
                    }
                    options.legacy_native = previous;
                    crate::debug_options::write(&self.local, &options)?;
                    return Ok(
                        json!({"message":"Preferência salva. A alteração vale ao iniciar o jogo."}),
                    );
                }
                if path == "/api/fonts" {
                    let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                    let result = if let Some(directory) = value["directory"].as_str() {
                        crate::fonts::import(&self.local, Path::new(directory))?
                    } else {
                        crate::fonts::select(
                            &self.local,
                            value["enabled"]
                                .as_bool()
                                .ok_or("Preferência de fontes inválida.")?,
                        )?
                    };
                    return Ok(
                        json!({"fonts":result,"message":"Fontes salvas. As alterações valem ao iniciar o jogo."}),
                    );
                }
                if path == "/api/settings" {
                    let mut value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                    if let Some(mode) = value["upscaler"].as_str() {
                        crate::graphics::validate(&self.local, mode)?;
                    }
                    let build_options = [
                        ("bloom", Self::bloom_supported as fn(&Self) -> bool, "Atualize o runtime do jogo para ajustar o bloom."),
                        ("split_screen_60fps", Self::split_screen_60fps_supported, "Atualize a build usada para jogar para ajustar os 60 FPS em tela dividida."),
                        ("dualsense_hd", Self::dualsense_hd_supported, "Atualize a build do jogo no Windows para usar a vibração HD do DualSense."),
                        ("rumble_intensity", Self::rumble_intensity_supported, "Atualize a build do jogo para ajustar a intensidade da vibração."),
                        ("course_music", Self::course_music_supported, "Atualize a build do jogo para desligar a música das pistas."),
                        ("stick_deadzone", Self::stick_deadzone_supported, "Atualize a build do jogo para ajustar a zona morta dos analógicos."),
                    ];
                    for (key, supported, update_message) in build_options {
                        if value.get(key).is_some() && !supported(self) {
                            // Full-form clients can echo a disabled field while updating unrelated settings.
                            let current =
                                crate::game_settings::read(&self.local, self.menu_build())?;
                            if value[key] != current["values"][key] {
                                return Err(update_message.into());
                            }
                            if let Some(patch) = value.as_object_mut() {
                                patch.remove(key);
                            }
                        }
                    }
                    crate::game_settings::write(&self.local, &value, self.menu_build())?;
                    return Ok(
                        json!({"message":"Configurações salvas. As alterações valem ao iniciar o jogo."}),
                    );
                }
                if path == "/api/fsr/settings" {
                    let settings: crate::fsr::Settings =
                        serde_json::from_str(body).map_err(|_| "Preferências FSR inválidas.")?;
                    crate::fsr::write_settings(&self.local, &settings)?;
                    return Ok(json!({
                        "settings": settings,
                        "message": "Preferências FSR salvas. Valem ao iniciar o jogo.",
                    }));
                }
                let install = self.installation().or_else(|| self.candidate()).ok_or(
                    if path.starts_with("/api/ctgp/") {
                        "Prepare o jogo antes de importar o CTGP."
                    } else {
                        "Prepare o jogo antes de importar DLC."
                    },
                )?;
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                if path == "/api/ctgp/toggle" {
                    let enabled = value["enabled"]
                        .as_bool()
                        .ok_or("Preferência do CTGP inválida.")?;
                    mk8_installer::ctgp::set_enabled(&self.local, &install, enabled)?;
                    return Ok(json!({"message": "Preferência do CTGP salva."}));
                }
                if path == "/api/ctgp/import" {
                    if !install.pack_supported {
                        return Err("Atualize a build para usar o CTGP.".into());
                    }
                    let source = value["source"]
                        .as_str()
                        .filter(|s| !s.is_empty())
                        .map(PathBuf::from)
                        .filter(|p| p.is_dir())
                        .ok_or("Selecione a pasta extraída do CTGP Deluxe.")?;
                    let romfs = install.data_root.join("extracted/romfs");
                    if !romfs.join("Course").is_dir() {
                        return Err("Prepare o jogo antes de importar o CTGP.".into());
                    }
                    let reinstall = value
                        .get("reinstall")
                        .map(|value| value.as_bool().ok_or("Opção de reinstalação inválida."))
                        .transpose()?
                        .unwrap_or(false);
                    let layout = match value.get("layout") {
                        Some(value) => value.as_str().unwrap_or_default().to_owned(),
                        None => {
                            let ctgp = mk8_installer::ctgp::status(&self.local, Some(&install));
                            if ctgp.installed {
                                ctgp.layout
                            } else {
                                "added".to_owned()
                            }
                        }
                    };
                    if !matches!(layout.as_str(), "added" | "base" | "dlc" | "dlc-late") {
                        return Err("Disposição das copas do CTGP inválida.".into());
                    }
                    drop(guards);
                    drop(pipeline);
                    self.ctgp_import.language = self.tool_language();
                    self.ctgp_import.start_ctgp(
                        &self.root,
                        &self.local,
                        &source,
                        &romfs,
                        reinstall,
                        &layout,
                    )?;
                    return Ok(json!({"message": "Importação do CTGP iniciada."}));
                }
                if path == "/api/dlc/toggle" {
                    let enabled = value["enabled"]
                        .as_bool()
                        .ok_or("Preferência de DLC inválida.")?;
                    mk8_installer::dlc::set_enabled(&self.local, &install, enabled)?;
                    return Ok(json!({"message": "Preferência de DLC salva."}));
                }
                let package = value["package"]
                    .as_str()
                    .filter(|s| !s.is_empty())
                    .ok_or("Selecione o NSP/NSZ do DLC.")?;
                if !install.dlc_supported {
                    return Err("Atualize a build para usar DLC.".into());
                }
                let package = Path::new(package);
                if !is_dlc_package(package) {
                    return Err("Selecione o NSP/NSZ do DLC.".into());
                }
                let keys = dlc_keys(
                    &self.config,
                    package.to_str().ok_or("Caminho do DLC inválido.")?,
                    value["keys"].as_str().unwrap_or(""),
                )
                .filter(|p| p.is_file())
                .ok_or("Selecione as chaves do seu console para importar o DLC.")?;
                let reinstall = value
                    .get("reinstall")
                    .map(|value| value.as_bool().ok_or("Opção de reinstalação inválida."))
                    .transpose()?
                    .unwrap_or(false);
                drop(guards);
                drop(pipeline);
                self.dlc_import.language = self.tool_language();
                self.dlc_import
                    .start_dlc(&self.root, &self.local, package, &keys, reinstall)?;
                Ok(json!({"message": "Importação do DLC iniciada."}))
            }
            ("GET", "/api/dlc/log") => Ok(json!({"text":self.log_tail("dlc.log")?})),
            ("GET", "/api/ctgp/log") => Ok(json!({"text":self.log_tail("ctgp.log")?})),
            ("GET", "/api/fsr") => self.fsr_page(),
            ("POST", "/api/fsr/license") => {
                let dir = crate::fsr::data_dir();
                let text = crate::fsr::install::fetch_license(&dir)?;
                Ok(json!({
                    "text": text,
                    "license": crate::fsr::license_status(&dir),
                    "message": "Licença da AMD carregada da fonte oficial (SDK v2.4.0).",
                }))
            }
            ("POST", "/api/fsr/accept") => {
                let dir = crate::fsr::data_dir();
                crate::fsr::install::accept_terms(&dir)?;
                Ok(json!({
                    "license": crate::fsr::license_status(&dir),
                    "message": "Termos da AMD aceitos. O download só começa quando você pedir.",
                }))
            }
            ("POST", "/api/fsr/install") => {
                self.poll_fsr();
                if self.fsr_job.is_some() {
                    return Err("A instalação do FSR já está em andamento.".into());
                }
                self.status();
                if self.session_busy()
                    || self.setup.running()
                    || self.imports_running()
                    || self.build.poll().state == "running"
                {
                    return Err(
                        "Feche o jogo e aguarde a operação atual antes de instalar o FSR.".into(),
                    );
                }
                let settings = crate::fsr::read_settings(&self.local)?;
                if cfg!(windows) {
                    let gate = crate::fsr::fsr4_gate(&settings);
                    if crate::fsr::fsr4_selection_blocked(&settings, &gate) {
                        return Err(gate.reason);
                    }
                }
                if cfg!(target_os = "linux")
                    && settings.upscaling != "3.1.6"
                    && settings.upscaling != "4.1.2"
                    && settings.frame_generation != "fsr3"
                {
                    return Err(
                        "Nada para instalar: selecione FSR 3.1.6, FSR 4.1.2 ou FSR 3 nos componentes locais."
                            .into(),
                    );
                }
                if !crate::fsr::terms_accepted(&crate::fsr::data_dir()) {
                    return Err("Leia e aceite a licença da AMD antes de baixar o SDK.".into());
                }
                self.fsr_job = Some(crate::fsr::install::Job::start(
                    &self.root,
                    &self.local,
                    &settings,
                    &self.tool_language(),
                )?);
                self.fsr_page()
            }
            ("POST", "/api/fsr/cancel") => {
                if let Some(mut job) = self.fsr_job.take() {
                    job.cancel()?;
                }
                Ok(json!({"message":"Instalação do FSR cancelada."}))
            }
            ("GET", "/api/fsr/log") => Ok(json!({
                "text": crate::fsr::install::log_tail(&crate::fsr::data_dir(), 200),
            })),
            ("GET", "/api/status") => Ok(self.status()),
            // `brief` is the Play page: it does not ask for servers without an account.
            ("GET", "/api/infinity/state" | "/api/infinity/brief") => {
                self.poll_game();
                self.poll_infinity();
                let mut status = self.infinity.status(path.ends_with("state"));
                status["game"] = json!(self.game.is_some());
                let connected = self
                    .infinity_server
                    .as_ref()
                    .filter(|_| self.game.is_some());
                status["connected"] = json!(connected);
                Ok(status)
            }
            ("POST", "/api/infinity/server") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                self.infinity
                    .choose_server(value["endpoint"].as_str().unwrap_or(""))?;
                Ok(json!({}))
            }
            ("POST", "/api/infinity/play") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                self.check_infinity()?;
                self.infinity
                    .play(value["endpoint"].as_str().unwrap_or(""))?;
                Ok(json!({}))
            }
            ("POST", "/api/infinity/leave") => {
                self.infinity.leave();
                Ok(json!({}))
            }
            ("POST", "/api/infinity/login") => {
                self.infinity.login(self.window.is_some())?;
                Ok(json!({}))
            }
            ("POST", "/api/infinity/reopen") => {
                if self.window.is_none() {
                    return Err("Na prévia web, use o link diretamente.".into());
                }
                self.infinity.reopen()?;
                Ok(json!({}))
            }
            ("POST", "/api/infinity/cancel") => {
                self.infinity.cancel();
                Ok(json!({}))
            }
            ("POST", "/api/infinity/name") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                self.infinity.choose(value["name"].as_str().unwrap_or(""))?;
                Ok(json!({}))
            }
            ("POST", "/api/infinity/logout") => {
                self.infinity.logout()?;
                Ok(json!({}))
            }
            ("GET", "/api/nextendo/ping") => Ok(self.nextendo_ping.status()),
            ("GET", "/api/nextendo/state") => {
                self.poll_game();
                let install = self.installation().or_else(|| self.candidate());
                let idle = self.game.is_none()
                    && !self.setup.running()
                    && !self.imports_running()
                    && self.build.poll().state != "running";
                Ok(self
                    .nextendo_session
                    .snapshot(install.as_ref(), &self.root, &self.local, idle))
            }
            ("POST", "/api/nextendo/login" | "/api/nextendo/logout") => {
                self.poll_game();
                if self.game.is_some() {
                    return Err("Feche o jogo para trocar a conta Nextendo.".into());
                }
                if path == "/api/nextendo/logout" {
                    let install = self.installation().or_else(|| self.candidate());
                    self.nextendo_session
                        .sign_out(install.as_ref(), &self.root, &self.local)?;
                    return Ok(json!({}));
                }
                if self.setup.running() || self.build.poll().state == "running" {
                    return Err("Aguarde a preparação.".into());
                }
                let install = self
                    .installation()
                    .or_else(|| self.candidate())
                    .ok_or("Prepare o jogo para entrar no Nextendo.")?;
                self.nextendo_session
                    .start(&install, &self.root, &self.local, true)?;
                Ok(json!({}))
            }
            ("GET", "/api/config") => Ok(serde_json::to_value(&self.config).unwrap()),
            ("GET", "/api/username") => Ok(json!(self.username)),
            ("GET", "/api/mii/active") => Ok(json!(
                mk8_installer::mii::read(&self.local)?.map(|profile| profile.appearance.name)
            )),
            ("GET", "/api/mii") => Ok(json!({"active":mk8_installer::mii::read(&self.local)?,
                "profiles":mk8_installer::mii::list(&self.local)?, "menu":self.mii_menu})),
            ("GET", "/api/mii/menu") => Ok(json!({"menu":self.mii_menu})),
            ("GET", "/api/mii/fields") => Ok(json!(mk8_installer::mii_data::fields())),
            ("GET", "/api/mii/native") => self.native_status(),
            ("POST", "/api/mii/native/prepare") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let expected: Vec<u8> = serde_json::from_value(value["expected"].clone())
                    .map_err(|_| "Reabra o editor Mii antes de preparar.")?;
                mk8_installer::mii_native::check_profile(&self.local, &expected)?;
                self.status();
                self.poll_native();
                if self.native_job.is_some()
                    || self.game.is_some()
                    || self.setup.running()
                    || self.build.poll().state == "running"
                {
                    return Err(
                        "Feche o jogo e aguarde a operação atual antes de preparar o Mii.".into(),
                    );
                }
                let (mut command, pending) =
                    mk8_installer::mii_native::prepare(&self.root, &self.local)?;
                command.env("MK8_TOOL_LANGUAGE", self.tool_language());
                let child = mk8_build_manager::supervisor::spawn(
                    &command,
                    &self.root,
                    &self.local,
                    &pending.log,
                )?;
                self.native_job = Some((child, pending));
                self.native_state = "running";
                self.native_detail = "Convertendo a cabeça para o jogo…".into();
                self.native_status()
            }
            ("POST", "/api/mii/native/enabled") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let expected: Vec<u8> = serde_json::from_value(value["expected"].clone())
                    .map_err(|_| "Reabra o editor Mii antes de ativar.")?;
                mk8_installer::mii_native::check_profile(&self.local, &expected)?;
                if self.native_job.is_some() {
                    return Err("Aguarde a conversão Mii terminar.".into());
                }
                mk8_installer::mii_native::set_enabled(
                    &self.local,
                    value["enabled"].as_bool().ok_or("Opção inválida")?,
                )?;
                self.native_state = "idle";
                self.native_detail.clear();
                self.native_status()
            }
            ("GET", "/api/mii/composer/download") => Ok(self.mii_download.status(&self.local)),
            ("POST", "/api/mii/composer/download") => self.mii_download.start(&self.local),
            ("GET", "/api/mii/composer") => Ok(
                json!({"resource":mk8_installer::mii_composer::resource_config(&self.local)?, "head":mk8_installer::mii_composer::saved(&self.local)?}),
            ),
            ("POST", "/api/mii/composer/resource") => {
                let value: mk8_installer::mii_composer::Resource =
                    serde_json::from_str(body).map_err(|e| e.to_string())?;
                Ok(json!(mk8_installer::mii_composer::configure(
                    &self.local,
                    &value.path
                )?))
            }
            ("POST", "/api/mii/composer/save") => {
                let value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                Ok(json!(mk8_installer::mii_composer::store(
                    &self.local,
                    value
                )?))
            }
            ("POST", "/api/mii/data") => {
                let data: Vec<u8> = serde_json::from_str(body).map_err(|e| e.to_string())?;
                Ok(json!(mk8_installer::mii::update_data(&self.local, &data)?))
            }
            ("GET", "/api/mii/export") => {
                let profile = mk8_installer::mii::read(&self.local)?
                    .ok_or("Crie ou importe um Mii primeiro.")?;
                Ok(json!({"data":profile.data()?}))
            }
            ("GET", "/api/mii/resources") => {
                Ok(json!(mk8_installer::mii_resources::read(&self.local)?))
            }
            ("GET", "/api/mii/resources/job") => self.resources_status(),
            ("POST", "/api/mii/resources/generate") => {
                self.status();
                self.poll_resources();
                self.poll_native();
                if self.resources_job.is_some()
                    || self.native_job.is_some()
                    || self.game.is_some()
                    || self.setup.running()
                    || self.build.poll().state == "running"
                {
                    return Err(
                        "Feche o jogo e aguarde a operação atual antes de gerar os recursos Mii."
                            .into(),
                    );
                }
                let (mut command, generation) =
                    mk8_installer::mii_resources::generate(&self.root, &self.local)?;
                command.env("MK8_TOOL_LANGUAGE", self.tool_language());
                let child = mk8_build_manager::supervisor::spawn(
                    &command,
                    &self.root,
                    &self.local,
                    &generation.log,
                )?;
                self.resources_job = Some((child, generation));
                self.resources_state = "running";
                self.resources_detail = "Gerando recursos Mii a partir da biblioteca local…".into();
                self.resources_status()
            }
            ("POST", "/api/mii/resources") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                Ok(json!(mk8_installer::mii_resources::configure(
                    &self.local,
                    Path::new(value["directory"].as_str().unwrap_or("")),
                    value["enabled"].as_bool().unwrap_or(false)
                )?))
            }
            ("POST", "/api/mii/preview") => {
                let face = serde_json::from_str(body).map_err(|e| e.to_string())?;
                Ok(json!(mk8_installer::avatar::head(&face)?))
            }
            ("POST", "/api/mii/save" | "/api/mii/create") => {
                let appearance = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let profile = if path.ends_with("create") {
                    mk8_installer::mii::create(&self.local, appearance)?
                } else {
                    mk8_installer::mii::store(&self.local, appearance)?
                };
                Ok(
                    json!({"profile":profile,"message":"Perfil salvo. Alterações serão usadas na próxima abertura do jogo."}),
                )
            }
            ("POST", "/api/mii/select") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                Ok(json!(mk8_installer::mii::select(
                    &self.local,
                    value["id"].as_str().unwrap_or("")
                )?))
            }
            ("POST", "/api/mii/delete") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let id = value["id"]
                    .as_str()
                    .ok_or("Identidade de perfil inválida.")?;
                self.poll_game();
                self.poll_native();
                if self.session_busy() || self.native_job.is_some() {
                    return Err("Feche o jogo ou aguarde a operação atual.".into());
                }
                let _guard = mk8_build_manager::acquire_operation(&self.root, &self.local)?;
                let removed =
                    crate::managed::delete_mii(&self.local, id).map_err(|e| e.to_string())?;
                Ok(json!({"files_removed":removed}))
            }
            ("POST", "/api/mii/import") => {
                let data: Vec<u8> = serde_json::from_str(body).map_err(|e| e.to_string())?;
                Ok(json!(mk8_installer::mii::import(&self.local, &data)?))
            }
            ("POST", "/api/language") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                Ok(json!(crate::language::write(&self.local, &value)?))
            }
            ("POST", "/api/username") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let name = value["name"].as_str().unwrap_or("").trim();
                if !valid_username(name) {
                    return Err("Informe um nome de até 24 caracteres e 32 bytes.".into());
                }
                if self.host.is_some() {
                    return Err("Encerre sua sala antes de alterar o nome.".into());
                }
                save(&self.local.join("username.json"), &name)?;
                self.username = name.into();
                Ok(json!({"message":"Nome salvo neste computador."}))
            }
            ("POST", "/api/game-folder") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let path = value["path"]
                    .as_str()
                    .filter(|p| !p.is_empty())
                    .ok_or("Escolha uma pasta")?;
                let root = crate::canonical(Path::new(path)).map_err(|e| e.to_string())?;
                if !root.is_dir() {
                    return Err("Escolha uma pasta".into());
                }
                let nacp = root.join("control.nacp");
                let nested_nacp = root.join("control/control.nacp");
                let nacp = if !nacp.is_file() && nested_nacp.is_file() {
                    nested_nacp
                } else {
                    nacp
                };
                let mut config = self.config.clone();
                config.exefs = root.join("exefs").to_string_lossy().into_owned();
                config.romfs = root.join("romfs").to_string_lossy().into_owned();
                config.nacp = nacp.to_string_lossy().into_owned();
                config.base_package.clear();
                config.update_package.clear();
                if let Some(keys) = value["prod_keys"].as_str() {
                    config.prod_keys = keys.into();
                }
                self.store_config(config)?;
                Ok(json!({"config":self.config}))
            }
            ("POST", "/api/config") => {
                self.store_config(serde_json::from_str(body).map_err(|e| e.to_string())?)?;
                Ok(json!({"message":"Caminhos salvos."}))
            }
            ("POST", "/api/prepare") => {
                let prefer_runtime_update = self.status()["candidate_stale"] == true;
                if self.session_busy()
                    || self.setup.running()
                    || self.imports_running()
                    || self.build.poll().state == "running"
                    || self.native_job.is_some()
                    || self.resources_job.is_some()
                {
                    return Err("Feche o jogo ou aguarde a operação atual.".into());
                }
                if self.config.base_package.is_empty() && self.config.update_package.is_empty() {
                    if self.config.exefs.is_empty() {
                        return Err("Selecione os pacotes do jogo ou uma pasta já extraída.".into());
                    }
                    if let Some(check) = mk8_installer::extracted_game_checks(&self.config)
                        .into_iter()
                        .find(|check| !check.ok)
                    {
                        return Err(check.detail);
                    }
                } else if !self.local.join("imports/mk8-4.0.1").is_dir() {
                    let base = Path::new(&self.config.base_package);
                    let patch = Path::new(&self.config.update_package);
                    if !base.is_file() || !patch.is_file() || base == patch {
                        return Err(
                            "Selecione dois arquivos: jogo base e atualização 4.0.1.".into()
                        );
                    }
                    if self.config.prod_keys.is_empty() {
                        if let Some(keys) = detect_keys(&self.config) {
                            self.config.prod_keys = keys.to_string_lossy().into_owned();
                        }
                    }
                    if !Path::new(&self.config.prod_keys).is_file() {
                        return Err("prod.keys não encontrado. Selecione as chaves do seu console no campo da importação.".into());
                    }
                }
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let package = value["dlc_package"].as_str().unwrap_or("").trim();
                let dlc = if package.is_empty() {
                    None
                } else {
                    if !is_dlc_package(Path::new(package)) {
                        return Err(
                            "Selecione um NSP/NSZ válido para a DLC opcional ou deixe o campo vazio."
                                .into(),
                        );
                    }
                    dlc_keys(&self.config, package, "")
                        .filter(|p| p.is_file())
                        .ok_or("Selecione as chaves do seu console para importar o DLC.")?;
                    Some(PathBuf::from(package))
                };
                self.prepare_language = self.tool_language();
                self.tools = setup::tool_checks(&self.root);
                if self.tools.iter().all(|tool| tool["ok"] == true) {
                    self.start_build(prefer_runtime_update)?;
                    self.prepare_dlc = dlc;
                    Ok(json!({"message":"Preparando o jogo."}))
                } else {
                    self.setup.language = self.prepare_language.clone();
                    self.setup.start_guarded(&self.root, &self.local)?;
                    self.prepare_dlc = dlc;
                    self.prepare_after_setup = Some(prefer_runtime_update);
                    Ok(json!({"message":"Instalando ferramentas. A preparação começa em seguida."}))
                }
            }
            ("POST", "/api/setup") => {
                self.status();
                if self.game.is_some() {
                    return Err("Feche o jogo antes de instalar ferramentas.".into());
                }
                if self.build.poll().state == "running" || self.imports_running() {
                    return Err(
                        "Aguarde ou cancele a preparação antes de instalar ferramentas.".into(),
                    );
                }
                if self.setup.running() {
                    return Err("A instalação de ferramentas já está em andamento.".into());
                }
                self.setup.language = self.tool_language();
                self.setup.start_guarded(&self.root, &self.local)?;
                Ok(json!({"message":"Instalação de ferramentas iniciada. Acompanhe o progresso."}))
            }
            ("POST", "/api/setup/cancel") => {
                self.setup.cancel()?;
                self.prepare_after_setup = None;
                self.prepare_dlc = None;
                self.tools = setup::tool_checks(&self.root);
                Ok(json!({"message":"Instalação de ferramentas cancelada."}))
            }
            ("POST", "/api/setup/check") => {
                if self.setup.running() || self.imports_running() {
                    return Err("Aguarde a operação atual terminar.".into());
                }
                self.tools = setup::tool_checks(&self.root);
                let missing = self.tools.iter().filter(|c| c["ok"] != true).count();
                Ok(json!({"message": if missing == 0 {
                    "Ferramentas encontradas.".to_string()
                } else {
                    format!("{missing} item(ns) de ferramentas ausente(s) ou incompleto(s).")
                }}))
            }
            ("GET", "/api/setup/log") => Ok(json!({"text":self.log_tail("setup.log")?})),
            ("POST", "/api/build") => {
                if self.game.is_some() {
                    return Err("Feche o jogo antes de preparar uma instalação.".into());
                }
                if self.setup.running()
                    || self.imports_running()
                    || self.build.poll().state == "running"
                {
                    return Err("Aguarde a operação atual terminar.".into());
                }
                self.prepare_language = self.tool_language();
                self.start_build(false)?;
                Ok(json!({"message":"Preparação iniciada. Acompanhe o diagnóstico."}))
            }
            ("POST", "/api/build/cancel") => {
                console::ensure_hidden();
                self.build.cancel()?;
                Ok(json!({"message":"Preparação cancelada."}))
            }
            ("GET", "/api/log") | ("GET", "/api/game/log") => {
                let text = self.log_tail(if path == "/api/game/log" {
                    "game.log"
                } else {
                    "build.log"
                })?;
                Ok(json!({"text":text}))
            }
            ("POST", "/api/session/discover") => Ok(json!(discover(&self.identity())?)),
            ("POST", "/api/session/host") => {
                if self.gateway.is_some() || self.host.is_some() || self.game.is_some() {
                    return Err("Encerre a sessão atual antes de criar outra.".into());
                }
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let explicit = value["bind"].as_str();
                let default = format!("0.0.0.0:{DISCOVERY_PORT}");
                let bind = explicit
                    .unwrap_or(&default)
                    .parse::<SocketAddr>()
                    .map_err(|e| e.to_string())?;
                let host =
                    Host::start_named(bind, &self.identity(), &self.username, explicit.is_none())?;
                let local = SocketAddr::new(
                    if !host.address.ip().is_unspecified() {
                        host.address.ip()
                    } else if host.address.is_ipv4() {
                        "127.0.0.1".parse().unwrap()
                    } else {
                        "::1".parse().unwrap()
                    },
                    host.address.port(),
                );
                let gateway = Gateway::start(host.invite(local)?)?;
                self.gateway = Some(gateway);
                self.host = Some(host);
                Ok(
                    json!({"message":"Sala de transporte criada. Isso ainda não confirma uma corrida."}),
                )
            }
            ("POST", "/api/session/host-internet") => {
                if self.gateway.is_some()
                    || self.host.is_some()
                    || self.internet_room.is_some()
                    || self.steam_room.is_some()
                    || self.game.is_some()
                {
                    return Err("Encerre o jogo e a sessão atual antes de criar uma sala.".into());
                }
                if relay::url().is_some() {
                    let (room, invite) = InternetRoom::create(&self.identity())?;
                    let gateway = match Gateway::start(invite) {
                        Ok(gateway) => gateway,
                        Err(error) => {
                            let _ = room.close();
                            return Err(error);
                        }
                    };
                    let code = room.code.clone();
                    self.gateway = Some(gateway);
                    self.internet_room = Some(room);
                    return Ok(
                        json!({"code":code,"message":"Sala criada no relay. Aguarde a confirmação da conexão."}),
                    );
                }
                let default = format!("0.0.0.0:{DISCOVERY_PORT}");
                let bind = default.parse::<SocketAddr>().map_err(|e| e.to_string())?;
                let host = Host::start_named(bind, &self.identity(), &self.username, true)
                    .or_else(|_| {
                        Host::start_named(
                            "0.0.0.0:0".parse().unwrap(),
                            &self.identity(),
                            &self.username,
                            true,
                        )
                    })?;
                let local = SocketAddr::new("127.0.0.1".parse().unwrap(), host.address.port());
                let gateway = Gateway::start(host.invite(local)?)?;
                let code = host.room_ticket(None)?.encode();
                self.gateway = Some(gateway);
                self.host = Some(host);
                Ok(
                    json!({"code":code,"message":"Sala P2P criada! Código único copiado — envie aos seus amigos."}),
                )
            }
            ("POST", "/api/session/host-steam" | "/api/steam/host") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                self.steam_host(value["automatic"].as_bool().unwrap_or(true))
            }
            ("GET", "/api/steam/navigation") => Ok(json!({"automatic":self.steam_auto_join})),
            ("POST", "/api/steam/navigation") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let automatic = value["automatic"].as_bool().ok_or("Opção inválida.")?;
                save(&self.local.join("steam-navigation.json"), &automatic)?;
                self.steam_auto_join = automatic;
                Ok(
                    json!({"automatic":automatic,"message":"Preferência de convites salva neste computador."}),
                )
            }
            ("GET", "/api/steam/friends") => {
                if self.offline_play {
                    return Err("A Steam está desativada durante esta partida offline.".into());
                }
                let friends = steam::friends(&self.local)?;
                let _ = fs::write(self.local.join("steam-enabled"), b"1");
                let name = |id: u64| {
                    friends
                        .iter()
                        .find(|f| f.id == id.to_string())
                        .map(|f| f.name.clone())
                        .unwrap_or_else(|| id.to_string())
                };
                let invites: Vec<Value> = self
                    .steam_invites
                    .iter()
                    .map(
                        |(lobby, friend)| json!({"lobby":lobby.to_string(),"friend":name(*friend)}),
                    )
                    .collect();
                Ok(
                    json!({"persona":steam::probe_status(&self.local).persona,"friends":friends,"invites":invites,"room":self.steam_room.as_ref().map(|r|r.lobby_id.to_string()),"callbacks":steam::callbacks_delivered()}),
                )
            }
            ("POST", "/api/steam/invite") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let room = self
                    .steam_room
                    .as_ref()
                    .filter(|_| self.host.is_some())
                    .ok_or("Crie sua sala antes de convidar.")?;
                let friend = value["friend"]
                    .as_str()
                    .and_then(|v| v.parse::<u64>().ok())
                    .ok_or("Amigo inválido.")?;
                steam::invite(&self.local, room.lobby_id, friend)?;
                Ok(json!({"message":"Convite enviado pela Steam."}))
            }
            ("POST", "/api/steam/claim-join") => {
                if self.offline_play {
                    return Ok(Value::Null);
                }
                Ok(json!(self.steam_join_after_mii.take()))
            }
            ("POST", "/api/steam/join") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let lobby = value["lobby"].as_str().ok_or("Sala inválida.")?.to_owned();
                if lobby.is_empty() || !lobby.chars().all(|c| c.is_ascii_digit()) {
                    return Err("Sala inválida.".into());
                }
                let two_player_guest = match value.get("players").map(Value::as_u64) {
                    None | Some(Some(1)) => false,
                    Some(Some(2)) => true,
                    _ => return Err("Escolha 1 ou 2 jogadores neste PC.".into()),
                };
                self.steam_join(&lobby, two_player_guest)?;
                Ok(
                    json!({"message": if self.pending_play.is_some_and(|play| play.automatic) {
                        "Conectado pela Steam. Escolha a sala do anfitrião na lista LAN."
                    } else {
                        "Conectado pela Steam. No jogo, escolha seu Mii e abra LAN Play → Lobby para entrar na sala do amigo."
                    }}),
                )
            }
            ("POST", "/api/steam/dismiss") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let lobby = value["lobby"].as_str().unwrap_or("");
                self.steam_invites.retain(|(l, _)| l.to_string() != lobby);
                Ok(json!({}))
            }
            ("POST", "/api/session/steam-overlay-invite") => {
                let room = self
                    .steam_room
                    .as_ref()
                    .ok_or("Crie ou entre em uma sala Steam primeiro.")?;
                room.open_invite_overlay()?;
                Ok(json!({"message":"Lista de convites da Steam solicitada (Shift+Tab)."}))
            }
            ("POST", "/api/session/invite") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let host = self.host.as_ref().ok_or("Crie uma sala primeiro")?;
                let endpoint = match value["endpoint"].as_str().filter(|s| !s.is_empty()) {
                    Some(value) => value.parse::<SocketAddr>().map_err(|e| e.to_string())?,
                    None => host.invite_endpoint().ok_or(
                        "Sem endereço automático. Confira a rede ou use Endereço alternativo.",
                    )?,
                };
                let invite = host.invite(endpoint)?;
                let code = host.room_ticket(Some(endpoint)).ok().map(|t| t.encode());
                Ok(
                    json!({"invite":invite.encode(),"code":code,"message":"Convite individual criado. Válido por quatro horas; não publique."}),
                )
            }
            ("POST", "/api/session/join") => {
                if self.gateway.is_some()
                    || self.host.is_some()
                    || self.steam_room.is_some()
                    || self.game.is_some()
                {
                    return Err("Encerre a sessão atual antes de entrar em outra.".into());
                }
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let text = value["invite"]
                    .as_str()
                    .ok_or("Convite ou código ausente")?
                    .trim();
                let identity = self.identity();
                if text.starts_with("MK8S-") || text.starts_with("steam://") {
                    let (room, gateway) = SteamRoom::join_live(
                        &self.local,
                        text,
                        &identity,
                        self.dlc_active()?,
                        &self.pack_active()?,
                    )?;
                    self.steam_room = Some(room);
                    self.gateway = Some(gateway);
                    return Ok(
                        json!({"message":"Conectado via Steam Relay! Use Jogar na sala para entrar no lobby."}),
                    );
                }
                if text.starts_with("MK8P-") {
                    let ticket = RoomTicket::decode(text)?;
                    let gateway = p2p::join_with_ticket(&ticket, &identity)?;
                    self.gateway = Some(gateway);
                    return Ok(
                        json!({"message":"Conectando pelo código único da sala. Aguarde confirmação do transporte."}),
                    );
                }
                let invite = if text.starts_with("MK8-") {
                    InternetRoom::join(text, &identity)?
                } else {
                    Invite::decode(text, &identity)?
                };
                self.gateway = Some(Gateway::start(invite)?);
                Ok(json!({"message":"Conectando ao anfitrião. Aguarde confirmação do transporte."}))
            }
            ("POST", "/api/session/stop") => {
                if self.game.is_some() {
                    return Err("Feche o jogo antes de encerrar seu transporte.".into());
                }
                self.gateway = None;
                self.host = None;
                self.steam_room = None;
                self.pending_play = None;
                if let Some(room) = self.internet_room.take() {
                    room.close().map_err(|_| {
                        "Sessão local encerrada. O relay não confirmou o fechamento da sala."
                    })?;
                }
                Ok(json!({"message":"Sessão encerrada."}))
            }
            ("POST", "/api/nextendo/trust") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                mk8_installer::trust_nextendo(&self.local, value["key"].as_str().unwrap_or(""))?;
                Ok(json!({}))
            }
            ("GET", "/api/mods") => Ok(json!(
                crate::romfs_mods::list(&self.local).map_err(|error| error.to_string())?
            )),
            ("POST", "/api/mods/crash/ack") => {
                self.mod_crash_notice = None;
                Ok(json!(null))
            }
            ("POST", "/api/mods") | ("POST", "/api/mods/import") => {
                use crate::romfs_mods::{self, Edit};
                self.poll_game();
                if self.session_busy()
                    || self.setup.running()
                    || self.mod_import.running()
                    || self.build.poll().state == "running"
                {
                    return Err("Feche o jogo ou aguarde a operação atual.".into());
                }
                let guards = mk8_build_manager::acquire_operation(&self.root, &self.local)?;
                let value: Value = serde_json::from_str(body).map_err(|error| error.to_string())?;
                let name = || value["name"].as_str().ok_or("Nome de mod inválido.");
                if path == "/api/mods/import" {
                    let archive = value["path"]
                        .as_str()
                        .filter(|path| !path.is_empty())
                        .map(PathBuf::from)
                        .ok_or("Selecione um arquivo ZIP do mod.")?;
                    let target = romfs_mods::prepare_import(&self.local, name()?)?;
                    drop(guards);
                    self.mod_import.language = self.tool_language();
                    self.mod_import
                        .start_mod_import(&self.root, &self.local, &archive, &target)?;
                    return Ok(self.mod_import.status());
                }
                let id = || value["id"].as_str().ok_or("Mod RomFS não encontrado.");
                let edit = match value["action"].as_str() {
                    None | Some("toggle") => Edit::Toggle(
                        id()?,
                        value["enabled"]
                            .as_bool()
                            .ok_or("Estado do mod inválido.")?,
                    ),
                    Some("up") => Edit::Move(id()?, true),
                    Some("down") => Edit::Move(id()?, false),
                    Some("rename") => Edit::Rename(id()?, name()?),
                    Some("delete") => Edit::Delete(id()?),
                    Some("recover") => Edit::Recover,
                    _ => return Err("Ação de mod inválida.".into()),
                };
                romfs_mods::edit(&self.local, edit)?;
                Ok(json!(
                    romfs_mods::list(&self.local).map_err(|error| error.to_string())?
                ))
            }
            ("POST", "/api/nextendo/mods/reset") => {
                save(&self.local.join("nextendo-romfs-mods.json"), &None::<bool>)?;
                Ok(json!({}))
            }
            ("POST", "/api/launcher-color") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let color = value["color"]
                    .as_str()
                    .filter(|color| valid_launcher_color(color))
                    .ok_or("Esquema de cores inválido.")?;
                mk8_manifest::save(&self.local.join("launcher-color.json"), &color)?;
                Ok(json!({}))
            }
            ("GET", "/api/discord-presence") => Ok(json!({
                "enabled": crate::discord::enabled(&self.local),
                "available": crate::discord::configured_id().is_some(),
            })),
            ("POST", "/api/discord-presence") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let enabled = value["enabled"]
                    .as_bool()
                    .ok_or("Discord Rich Presence: valor inválido.")?;
                crate::discord::save(&self.local, enabled)?;
                Ok(json!({}))
            }
            ("POST", "/api/launcher-corners") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let rounded = value["rounded"]
                    .as_bool()
                    .ok_or("Preferência de cantos inválida.")?;
                mk8_manifest::save(&self.local.join("launcher-corners.json"), &rounded)?;
                Ok(json!({}))
            }
            ("POST", "/api/game/stop") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                self.poll_game();
                if let Some(game) = &self.game {
                    if Some(u64::from(game.id())) != value["pid"].as_u64() {
                        return Err("O jogo ativo mudou. Tente novamente.".into());
                    }
                    let runtime_pid = self
                        .game_runtime_pid
                        .ok_or("O jogo ainda está iniciando.")?;
                    crate::game_session::request_close(runtime_pid)?;
                }
                Ok(json!({}))
            }
            ("POST", "/api/play") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                self.poll_game();
                let startup = value["startup"].as_str();
                let available = mk8_installer::nextendo_available();
                if !available && value["nextendo"] == true {
                    return Err("Nextendo indisponível.".into());
                }
                let ctgp = mk8_installer::ctgp::enabled(&self.local)?;
                let offline = startup == Some("offline") || (ctgp && startup == Some("auto"));
                if offline && self.session_busy() {
                    return Err("Feche o jogo e encerre a sala antes de jogar offline.".into());
                }
                let (online, nextendo) = match startup {
                    Some("auto" | "offline") if offline || !available => (false, false),
                    Some("auto") => {
                        let supports_nextendo = self
                            .installation()
                            .or_else(|| self.candidate())
                            .is_some_and(|game| game.nextendo_supported);
                        (
                            false,
                            (supports_nextendo || mk8_installer::nextendo_test_configured())
                                && mk8_installer::nextendo_trusted(&self.local),
                        )
                    }
                    None => (
                        value["online"].as_bool().unwrap_or(false),
                        value["nextendo"].as_bool().unwrap_or(false),
                    ),
                    Some(_) => return Err("Modo de início inválido.".into()),
                };
                let mut nextendo_romfs_mods = false;
                if nextendo && startup == Some("auto") {
                    let supported = self
                        .installation()
                        .or_else(|| self.candidate())
                        .is_some_and(|game| game.nextendo_romfs_mods_supported);
                    let requested = value["load_romfs_mods"].as_bool();
                    let saved = nextendo_mod_choice(&self.local).filter(|load| !load || supported);
                    if let Some(load) = requested.or(saved) {
                        if load && !supported {
                            return Err(
                                "Atualize a build do jogo para usar mods no Nextendo.".into()
                            );
                        }
                        if requested.is_some() && value["remember_mods"] == true {
                            save(&self.local.join("nextendo-romfs-mods.json"), &requested)?;
                        }
                        nextendo_romfs_mods = load;
                    } else if crate::romfs_mods::any_enabled(&self.local) {
                        return Ok(
                            json!({"nextendo_mod_prompt": true, "can_load_mods": supported}),
                        );
                    }
                }
                let dlc = self.dlc_active()?;
                self.start_game(online, None, nextendo, nextendo_romfs_mods, false, None)?;
                self.offline_play = offline || ctgp;
                self.nextendo_auto_mods =
                    (nextendo && startup == Some("auto")).then_some(nextendo_romfs_mods);
                if startup == Some("auto") && !offline {
                    self.steam_retry = Some(Instant::now());
                    if steam::connect_existing(&self.local) {
                        let _ = fs::write(self.local.join("steam-enabled"), b"1");
                    }
                }
                let message = match (ctgp, dlc) {
                    (true, true) => "Iniciando o jogo com CTGP Deluxe e DLC ativado. Aguarde…",
                    (true, false) => "Iniciando o jogo com CTGP Deluxe e DLC desativado. Aguarde…",
                    (false, true) => "Iniciando o jogo com DLC ativado. Aguarde…",
                    (false, false) => "Iniciando o jogo com DLC desativado. Aguarde…",
                };
                Ok(json!({"message":message}))
            }
            ("POST", "/api/report") => {
                let mut summary = self.status();
                if self.game.is_some() {
                    summary["hang_snapshot"] = json!(report::capture_hang(&self.local));
                }
                let install = self.installation().or_else(|| self.candidate());
                let runtime = install.as_ref().and_then(|i| i.executable.path.parent());
                let path = report::create(&self.local, runtime, "manual", summary)?;
                self.last_report = Some(path.display().to_string());
                Ok(
                    json!({"path":path,"message":"Relatório de logs criado. Envie o arquivo .zip junto com a descrição do problema."}),
                )
            }
            ("POST", "/api/open") => {
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let folder = match value["what"].as_str() {
                    Some("reports") => report::folder(&self.local),
                    Some("logs") => self.local.join("logs"),
                    Some("data") => self.local.clone(),
                    Some("saves") => self.local.join("user-no-mii"),
                    Some("save-backups") => self.local.join("save-backups"),
                    Some("mods") => crate::romfs_mods::folder(&self.local),
                    Some("portable") => self
                        .portable_home
                        .as_deref()
                        .and_then(Path::parent)
                        .ok_or("Esta instalação não está em modo portátil.")?
                        .to_path_buf(),
                    Some("updates") if update::portable_zip(self.portable_home.is_some()) => {
                        self.local.join("updates")
                    }
                    _ => return Err("Pasta desconhecida.".into()),
                };
                if self.window.is_none() {
                    return Err("Disponível apenas na janela do Launcher.".into());
                }
                fs::create_dir_all(&folder).map_err(|e| e.to_string())?;
                // Explorer can open Documents instead when the argument contains slash-separated joins.
                #[cfg(windows)]
                let folder = crate::canonical(&folder).map_err(|e| e.to_string())?;
                std::process::Command::new(if cfg!(windows) {
                    "explorer.exe"
                } else {
                    "xdg-open"
                })
                .arg(&folder)
                .spawn()
                .map_err(|e| e.to_string())?;
                Ok(json!({"message":"Pasta aberta."}))
            }
            ("POST", "/api/support/github" | "/api/nextendo/account" | "/api/community/link") => {
                if self.window.is_none() {
                    return Err("Na prévia web, use o link diretamente.".into());
                }
                let value: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
                let url = if path == "/api/community/link" {
                    let link = value["url"].as_str().unwrap_or("");
                    if !matches!(
                        link,
                        "https://github.com/Vnnc1/MK8-online"
                            | "https://discord.gg/Ge6uuhhd7s"
                            | crate::infinity::DISCORD
                            | crate::infinity::PRIVACY
                    ) && !CREDIT_PROFILES.contains(&link)
                    {
                        return Err("Link da comunidade inválido.".into());
                    }
                    tauri::Url::parse(link).map_err(|e| e.to_string())?
                } else if path == "/api/nextendo/account" {
                    tauri::Url::parse(if value["register"] == true {
                        "https://nextendo.network/register"
                    } else {
                        "https://nextendo.network/account"
                    })
                    .map_err(|e| e.to_string())?
                } else if value["list"] == true {
                    tauri::Url::parse("https://github.com/Vnnc1/MK8-online/issues")
                        .map_err(|e| e.to_string())?
                } else {
                    report::github_issue_url(
                        value["title"].as_str().unwrap_or(""),
                        value["body"].as_str().unwrap_or(""),
                    )?
                };
                open_url(url.as_str())?;
                if path != "/api/support/github" {
                    return Ok(json!({}));
                }
                Ok(json!({"message":"Abrindo o GitHub no navegador. Revise antes de publicar."}))
            }
            ("POST", "/api/update/install" | "/api/update/portable") => {
                self.status();
                if self.session_busy()
                    || self.setup.running()
                    || self.imports_running()
                    || self.build.poll().state == "running"
                {
                    return Err("Feche o jogo e aguarde a preparação antes de atualizar.".into());
                }
                if self.host.is_some() || self.gateway.is_some() {
                    return Err("Encerre a sessão multijogador antes de atualizar.".into());
                }
                let _guards = mk8_build_manager::acquire_operation(&self.root, &self.local)?;
                let portable = self.portable_home.is_some();
                if path == "/api/update/portable" {
                    let archive = update::download_portable(&self.local, portable)?;
                    return Ok(
                        json!({"path":archive,"message":"ZIP portátil baixado e verificado."}),
                    );
                }
                let setup = update::download_and_start(&self.local, portable)?;
                self.exit_requested = true;
                Ok(
                    json!({"path":setup,"message":"Instalando a atualização. O Launcher vai reabrir sozinho."}),
                )
            }
            _ => Err("Rota não encontrada".into()),
        }
    }
}

fn api_response(req: Request, result: Result<Value>) {
    let (code, data) = match result {
        Ok(value) => (200, json!({"ok":true,"data":value})),
        Err(error) => (400, json!({"ok":false,"error":error})),
    };
    response(
        req,
        code,
        data.to_string(),
        "application/json; charset=utf-8",
    );
}

/// Opens a web page in the player's browser. The callers know the address.
pub(crate) fn open_url(url: &str) -> Result<()> {
    let url = tauri::Url::parse(url).map_err(|e| e.to_string())?;
    #[cfg(target_os = "linux")]
    let mut command = {
        let mut command = std::process::Command::new("xdg-open");
        command.arg(url.as_str());
        command
    };
    #[cfg(windows)]
    let mut command = {
        use std::os::windows::process::CommandExt;
        let executable = std::env::var_os("SystemRoot")
            .map(|root| PathBuf::from(root).join("System32/rundll32.exe"))
            .filter(|path| path.is_file())
            .ok_or("Não foi possível localizar o abridor de links do Windows.")?;
        let mut command = std::process::Command::new(executable);
        command.args(["url.dll,FileProtocolHandler", url.as_str()]);
        command.creation_flags(0x08000000);
        command
    };
    command.spawn().map_err(|e| e.to_string())?;
    Ok(())
}

pub(crate) fn response(req: Request, code: u16, text: String, mime: &str) {
    binary_response(req, code, text.into_bytes(), mime);
}
fn binary_response(req: Request, code: u16, bytes: Vec<u8>, mime: &str) {
    let mut res = Response::from_data(bytes).with_status_code(code);
    for (key,value) in [("Content-Type",mime),("Cache-Control","no-store"),("X-Content-Type-Options","nosniff"),("Referrer-Policy","no-referrer"),("Content-Security-Policy","default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; connect-src 'self' blob:; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")] {res.add_header(Header::from_bytes(key,value).unwrap());}
    // The loop serves one request at a time. A body larger than the socket buffers waits for the page to read
    // it; the Mii creator reads the AFL only after FFL's wasm arrives from this same loop, so writing it here
    // froze every launcher request (issues #15/#16). Large bodies are written on their own thread.
    if res.data_length().unwrap_or(0) > 32 * 1024 {
        std::thread::spawn(move || {
            let _ = req.respond(res);
        });
    } else {
        let _ = req.respond(res);
    }
}
/// Opens a native folder/file picker on its own thread so the API keeps
/// answering status requests while the dialog is open.
fn browse(req: Request, body: &str, parent: &DialogParent) {
    let value: Value = serde_json::from_str(body).unwrap_or_default();
    let language = value["language"].as_str().unwrap_or("en").to_string();
    let current = value["current"].as_str().unwrap_or("").to_string();
    let filter = match value["kind"].as_str() {
        Some("mod-zip") => Some((
            crate::language::pick(&language, "Mods ZIP", "ZIP mods", "Mods ZIP"),
            &["zip"][..],
        )),
        Some("dlc") => Some((
            crate::language::pick(
                &language,
                "NSP/NSZ do DLC",
                "DLC NSP/NSZ",
                "NSP/NSZ del DLC",
            ),
            &["nsp", "nsz"][..],
        )),
        Some("nacp") => Some((
            crate::language::pick(
                &language,
                "Metadados NACP",
                "NACP metadata",
                "Metadatos NACP",
            ),
            &["nacp"][..],
        )),
        Some("package") => Some((
            crate::language::pick(&language, "Pacotes MK8", "MK8 packages", "Paquetes de MK8"),
            &["nsz", "nsp"][..],
        )),
        Some("keys") => Some((
            crate::language::pick(
                &language,
                "Chaves do console",
                "Console keys",
                "Claves de la consola",
            ),
            &["keys"][..],
        )),
        Some("afl") => Some((
            crate::language::pick(
                &language,
                "Biblioteca de peças Mii",
                "Mii parts library",
                "Biblioteca de partes Mii",
            ),
            &["dat"][..],
        )),
        Some("fsr-library") => Some((
            crate::language::pick(&language, "Provedor FFX", "FFX provider", "Proveedor FFX"),
            if cfg!(windows) {
                &["dll"][..]
            } else {
                &["so"][..]
            },
        )),
        Some("dxc") => Some((
            crate::language::pick(
                &language,
                "Compilador DXC",
                "DXC compiler",
                "Compilador DXC",
            ),
            &["*"][..],
        )),
        _ => None,
    };
    let title = value["title"]
        .as_str()
        .unwrap_or(crate::language::pick(
            &language,
            "Selecionar",
            "Select",
            "Seleccionar",
        ))
        .chars()
        .take(120)
        .collect::<String>();
    let parent = parent.clone();
    std::thread::spawn(move || {
        let mut dialog = rfd::FileDialog::new().set_title(title);
        if let Some(window) = parent.get() {
            dialog = dialog.set_parent(window);
        }
        let start = Path::new(&current);
        let start = if start.is_dir() {
            Some(start)
        } else {
            start.parent().filter(|p| p.is_dir())
        };
        if let Some(dir) = start {
            dialog = dialog.set_directory(dir);
        }
        let picked = if let Some((name, extensions)) = filter {
            dialog
                .add_filter(name, extensions)
                .add_filter(
                    crate::language::pick(
                        &language,
                        "Todos os arquivos",
                        "All files",
                        "Todos los archivos",
                    ),
                    &["*"],
                )
                .pick_file()
        } else {
            dialog.pick_folder()
        };
        let data = json!({"ok":true,"data":{"path":picked.map(|p| p.display().to_string())}});
        response(
            req,
            200,
            data.to_string(),
            "application/json; charset=utf-8",
        );
    });
}

/// GitHub profiles linked from the Play screen credits (the only other pages the launcher opens).
const CREDIT_PROFILES: [&str; 8] = [
    "https://github.com/Vnnc1",
    "https://github.com/PlugNChug",
    "https://github.com/tbarnavon",
    "https://github.com/yurimg31",
    "https://github.com/SoyArtemis",
    "https://github.com/lorenzo-zurini",
    "https://github.com/mitch030504",
    "https://github.com/Gohanlevi7",
];

/// "classic" is the orange/black theme; the former blue one is "blue".
fn valid_launcher_color(color: &str) -> bool {
    matches!(color, "classic" | "blue" | "light" | "dark")
}

fn nextendo_mod_choice(local: &Path) -> Option<bool> {
    load(&local.join("nextendo-romfs-mods.json")).unwrap_or(None)
}

fn launcher_color(local: &Path) -> String {
    mk8_manifest::load::<String>(&local.join("launcher-color.json"))
        .ok()
        // (0.7.0 saved the orange theme as "orange".)
        .map(|color| {
            if color == "orange" {
                "classic".into()
            } else {
                color
            }
        })
        .filter(|color| valid_launcher_color(color))
        .unwrap_or_else(|| "classic".into())
}

fn launcher_appearance(html: &str, local: &Path) -> String {
    let rounded = mk8_manifest::load::<bool>(&local.join("launcher-corners.json")).unwrap_or(true);
    html.replace("__LAUNCHER_COLOR__", &launcher_color(local))
        .replace(
            "__LAUNCHER_CORNERS__",
            if rounded { "rounded" } else { "square" },
        )
}

pub fn serve(mut app: App, server: Server, authority: String, url: String, token: String) {
    #[cfg(debug_assertions)]
    let web_root = std::env::var_os("MK8_WEB_ROOT").map(PathBuf::from);
    let mut update_check: Option<std::thread::JoinHandle<()>> = None;
    for mut req in server.incoming_requests() {
        let host = req
            .headers()
            .iter()
            .find(|h| h.field.equiv("Host"))
            .map(|h| h.value.as_str());
        if host != Some(authority.as_str()) {
            response(req, 403, "Host inválido".into(), "text/plain");
            continue;
        }
        let path = req.url().to_string();
        let method = req.method().clone();
        #[cfg(debug_assertions)]
        if let (Method::Get, Some(root)) = (&method, &web_root) {
            if let Some(result) =
                crate::debug_web::asset(root, &path, &token, &crate::language::read(&app.local))
            {
                match result {
                    Ok((source, mime)) => {
                        let source = if path.split('?').next() == Some("/") {
                            launcher_appearance(&source, &app.local)
                        } else {
                            source
                        };
                        response(req, 200, source, mime);
                    }
                    Err(error) => response(req, 500, format!("Debug asset: {error}"), "text/plain"),
                }
                continue;
            }
        }
        if method == Method::Get && path == "/" {
            response(
                req,
                200,
                launcher_appearance(include_str!("../web/index.html"), &app.local)
                    .replace("__TOKEN__", &token)
                    .replace("__LANGUAGE__", &crate::language::read(&app.local)),
                "text/html; charset=utf-8",
            );
            continue;
        }
        if method == Method::Get && path == "/i18n.js" {
            response(
                req,
                200,
                include_str!("../web/i18n.js").into(),
                "text/javascript; charset=utf-8",
            );
            continue;
        }
        if method == Method::Get && path == "/en.json" {
            response(
                req,
                200,
                include_str!("../web/en.json").into(),
                "application/json; charset=utf-8",
            );
            continue;
        }
        if method == Method::Get && path == "/es.json" {
            response(
                req,
                200,
                include_str!("../web/es.json").into(),
                "application/json; charset=utf-8",
            );
            continue;
        }
        if method == Method::Get && path == "/workspace.js" {
            response(
                req,
                200,
                include_str!("../web/workspace.js").into(),
                "text/javascript; charset=utf-8",
            );
            continue;
        }
        if method == Method::Get && path == "/installation.js" {
            response(
                req,
                200,
                include_str!("../web/installation.js").into(),
                "text/javascript; charset=utf-8",
            );
            continue;
        }
        if method == Method::Get && path == "/workspace.css" {
            response(
                req,
                200,
                include_str!("../web/workspace.css").into(),
                "text/css; charset=utf-8",
            );
            continue;
        }
        if method == Method::Get && path == "/installation.css" {
            response(
                req,
                200,
                include_str!("../web/installation.css").into(),
                "text/css; charset=utf-8",
            );
            continue;
        }
        if method == Method::Get && path == "/fsr.css" {
            response(
                req,
                200,
                include_str!("../web/fsr.css").into(),
                "text/css; charset=utf-8",
            );
            continue;
        }
        if method == Method::Get && path == "/fsr.js" {
            response(
                req,
                200,
                include_str!("../web/fsr.js").into(),
                "text/javascript; charset=utf-8",
            );
            continue;
        }
        if method == Method::Get && path == "/app.js" {
            response(
                req,
                200,
                include_str!("../web/app.js").into(),
                "text/javascript; charset=utf-8",
            );
            continue;
        }
        if method == Method::Get {
            let asset: Option<(&[u8], &str)> = match path.as_str() {
                "/service-icons/nextendo.png" => Some((
                    include_bytes!("../web/service-icons/nextendo.png"),
                    "image/png",
                )),
                "/service-icons/infinity.png" => Some((
                    include_bytes!("../web/service-icons/infinity.png"),
                    "image/png",
                )),
                "/service-icons/steam.svg" => Some((
                    include_bytes!("../web/service-icons/steam.svg"),
                    "image/svg+xml",
                )),
                "/logo.svg" => Some((include_bytes!("../web/logo.svg"), "image/svg+xml")),
                "/play-track.svg" => {
                    Some((include_bytes!("../web/play-track.svg"), "image/svg+xml"))
                }
                "/fonts/orbitron.ttf" => {
                    Some((include_bytes!("../web/fonts/orbitron.ttf"), "font/ttf"))
                }
                "/settings-previews/aspect-original.webp" => Some((
                    include_bytes!("../web/settings-previews/aspect-original.webp"),
                    "image/webp",
                )),
                "/settings-previews/aspect-stretch.webp" => Some((
                    include_bytes!("../web/settings-previews/aspect-stretch.webp"),
                    "image/webp",
                )),
                "/settings-previews/aspect-ultrawide.webp" => Some((
                    include_bytes!("../web/settings-previews/aspect-ultrawide.webp"),
                    "image/webp",
                )),
                "/settings-previews/bloom-off.webp" => Some((
                    include_bytes!("../web/settings-previews/bloom-off.webp"),
                    "image/webp",
                )),
                "/settings-previews/bloom-on.webp" => Some((
                    include_bytes!("../web/settings-previews/bloom-on.webp"),
                    "image/webp",
                )),
                "/menu-themes/neon.webp" => {
                    Some((include_bytes!("../web/menu-themes/neon.webp"), "image/webp"))
                }
                "/menu-themes/glacier.webp" => Some((
                    include_bytes!("../web/menu-themes/glacier.webp"),
                    "image/webp",
                )),
                "/menu-themes/ember.webp" => Some((
                    include_bytes!("../web/menu-themes/ember.webp"),
                    "image/webp",
                )),
                "/menu-themes/native.webp" => Some((
                    include_bytes!("../web/menu-themes/native.webp"),
                    "image/webp",
                )),
                "/vendor/ffl/ffl-emscripten.wasm" => Some((
                    include_bytes!("../web/vendor/ffl/ffl-emscripten.wasm"),
                    "application/wasm",
                )),
                _ => None,
            };
            if let Some((bytes, mime)) = asset {
                binary_response(req, 200, bytes.to_vec(), mime);
                continue;
            }
            let model_asset = match path.as_str() {
                "/mii-composer.js" => Some((
                    include_str!("../web/mii-composer.js"),
                    "text/javascript; charset=utf-8",
                )),
                "/vendor/three/GLTFExporter.js" => Some((
                    include_str!("../web/vendor/three/GLTFExporter.js"),
                    "text/javascript; charset=utf-8",
                )),
                "/vendor/ffl/ffl.js" => Some((
                    include_str!("../web/vendor/ffl/ffl.js"),
                    "text/javascript; charset=utf-8",
                )),
                "/vendor/ffl/ffl-emscripten.cjs" => Some((
                    include_str!("../web/vendor/ffl/ffl-emscripten.cjs"),
                    "text/javascript; charset=utf-8",
                )),
                "/vendor/ffl/helpers/GeometryConverter.js" => Some((
                    include_str!("../web/vendor/ffl/helpers/GeometryConverter.js"),
                    "text/javascript; charset=utf-8",
                )),
                "/vendor/ffl/materials/FFLShaderMaterial.js" => Some((
                    include_str!("../web/vendor/ffl/materials/FFLShaderMaterial.js"),
                    "text/javascript; charset=utf-8",
                )),
                "/vendor/ffl/LICENSE" => Some((
                    include_str!("../web/vendor/ffl/LICENSE"),
                    "text/plain; charset=utf-8",
                )),
                "/vendor/ffl/README.md" => Some((
                    include_str!("../web/vendor/ffl/README.md"),
                    "text/plain; charset=utf-8",
                )),
                "/vendor/ffl/manifest.json" => Some((
                    include_str!("../web/vendor/ffl/manifest.json"),
                    "text/plain; charset=utf-8",
                )),
                "/mii-model.html" => Some((
                    include_str!("../web/mii-model.html"),
                    "text/html; charset=utf-8",
                )),
                "/mii-model.css" => Some((
                    include_str!("../web/mii-model.css"),
                    "text/css; charset=utf-8",
                )),
                "/mii-model.js" => Some((
                    include_str!("../web/mii-model.js"),
                    "text/javascript; charset=utf-8",
                )),
                "/mii-glb.js" => Some((
                    include_str!("../web/mii-glb.js"),
                    "text/javascript; charset=utf-8",
                )),
                "/vendor/three/three.module.js" => Some((
                    include_str!("../web/vendor/three/three.module.js"),
                    "text/javascript; charset=utf-8",
                )),
                "/vendor/three/three.core.js" => Some((
                    include_str!("../web/vendor/three/three.core.js"),
                    "text/javascript; charset=utf-8",
                )),
                "/vendor/three/GLTFLoader.js" => Some((
                    include_str!("../web/vendor/three/GLTFLoader.js"),
                    "text/javascript; charset=utf-8",
                )),
                "/vendor/three/BufferGeometryUtils.js" => Some((
                    include_str!("../web/vendor/three/BufferGeometryUtils.js"),
                    "text/javascript; charset=utf-8",
                )),
                "/vendor/three/OrbitControls.js" => Some((
                    include_str!("../web/vendor/three/OrbitControls.js"),
                    "text/javascript; charset=utf-8",
                )),
                "/vendor/three/SkeletonUtils.js" => Some((
                    include_str!("../web/vendor/three/SkeletonUtils.js"),
                    "text/javascript; charset=utf-8",
                )),
                "/vendor/three/LICENSE.txt" => Some((
                    include_str!("../web/vendor/three/LICENSE.txt"),
                    "text/plain; charset=utf-8",
                )),
                _ => None,
            };
            if let Some((source, mime)) = model_asset {
                response(
                    req,
                    200,
                    source
                        .replace("__LANGUAGE__", &crate::language::read(&app.local))
                        .replace("__LAUNCHER_COLOR__", &launcher_color(&app.local))
                        .replace("from 'three'", "from '/vendor/three/three.module.js'"),
                    mime,
                );
                continue;
            }
        }
        if method == Method::Get && path == "/style.css" {
            response(
                req,
                200,
                include_str!("../web/style.css").into(),
                "text/css; charset=utf-8",
            );
            continue;
        }
        let authenticated = req
            .headers()
            .iter()
            .any(|h| h.field.equiv("X-MK8-Token") && h.value.as_str() == token);
        let origin = req
            .headers()
            .iter()
            .find(|h| h.field.equiv("Origin"))
            .map(|h| h.value.as_str());
        if !authenticated || origin.is_some_and(|value| value != url) {
            response(
                req,
                403,
                "{\"ok\":false,\"error\":\"Sessão local inválida\"}".into(),
                "application/json",
            );
            continue;
        }
        if let Some(language) = req
            .headers()
            .iter()
            .find(|h| h.field.equiv("X-MK8-Language"))
        {
            let language = language.value.as_str();
            mk8_build_manager::messages::language(language).clone_into(&mut app.browser_language);
        }
        if method == Method::Get && path == "/api/report/download" {
            match report::download(&app.local, app.last_report.as_deref()) {
                Ok(bytes) => binary_response(req, 200, bytes, "application/zip"),
                Err(error) => response(
                    req,
                    400,
                    json!({"ok":false,"error":error}).to_string(),
                    "application/json",
                ),
            }
            continue;
        }
        if method == Method::Get && path == "/api/play/art" {
            use crate::title_art::Image;
            let game = app.installation().or_else(|| app.candidate());
            let tools_ready = app.tools.iter().all(|check| check["ok"] == true);
            let image = game.filter(|game| game.executable.path.is_file()).map_or(
                Image::Unavailable,
                |game| {
                    app.title_art.image(
                        &app.root,
                        &app.local,
                        &game.data_root.join("extracted/romfs"),
                        tools_ready,
                    )
                },
            );
            let (code, bytes) = match image {
                Image::Pending => (202, Vec::new()),
                Image::Ready(bytes) => (200, bytes),
                Image::Unavailable => (404, Vec::new()),
            };
            binary_response(req, code, bytes, "image/png");
            continue;
        }
        if method == Method::Get
            && matches!(
                path.as_str(),
                "/api/mii/composer/resource" | "/api/mii/composer/model" | "/api/mii/body"
            )
        {
            let result = if path == "/api/mii/body" {
                // The game's own body, read from the prepared game (never copied out of it).
                app.installation()
                    .or_else(|| app.candidate())
                    .ok_or_else(|| "Prepare o jogo para ver o corpo do Mii.".to_string())
                    .and_then(|install| {
                        mk8_installer::mii_body::glb(&install.data_root.join("extracted"))
                    })
            } else if path.ends_with("resource") {
                mk8_installer::mii_composer::resource(&app.local)
            } else {
                mk8_installer::mii_composer::saved_bytes(&app.local)
            };
            match result {
                Ok(bytes) => binary_response(req, 200, bytes, "application/octet-stream"),
                Err(error) => response(
                    req,
                    400,
                    json!({"ok":false,"error":error}).to_string(),
                    "application/json",
                ),
            }
            continue;
        }
        let limit = if path == "/api/mii/composer/save" {
            9 * 1024 * 1024
        } else {
            32768
        };
        if req.body_length().is_some_and(|n| n > limit) {
            response(req, 413, "{}".into(), "application/json");
            continue;
        }
        let mut body = String::new();
        if req
            .as_reader()
            .take((limit + 1) as u64)
            .read_to_string(&mut body)
            .is_err()
            || body.len() > limit
        {
            response(req, 400, "{}".into(), "application/json");
            continue;
        }
        if method == Method::Post && path == "/api/browse" {
            match app.window.as_ref() {
                Some(parent) => browse(req, &body, parent),
                None => response(
                    req,
                    400,
                    json!({"ok":false,"error":"Seletor de pastas disponível apenas na janela do Launcher."}).to_string(),
                    "application/json; charset=utf-8",
                ),
            }
            continue;
        }
        if method == Method::Post && path == "/api/update/check" {
            // GitHub can take up to 20 seconds. Keep serving status and cancellation requests.
            if app.imports_running() {
                api_response(req, Err("Aguarde a importação do DLC ou do CTGP.".into()));
            } else if update_check.as_ref().is_some_and(|job| !job.is_finished()) {
                api_response(req, Err("Verificação de atualizações em andamento.".into()));
            } else {
                let portable = app.portable_home.is_some();
                update_check = Some(std::thread::spawn(move || {
                    api_response(req, update::check(portable))
                }));
            }
            continue;
        }
        api_response(req, app.handle(&method, &path, &body));
        if app.exit_requested {
            // (the installer waits for this process; give the answer time to reach the page)
            std::thread::sleep(std::time::Duration::from_millis(500));
            std::process::exit(0);
        }
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn romfs_mods_update_the_runtime_ini_and_respect_the_game_lock() {
        let root = std::env::temp_dir().join(format!("mk8-romfs-list-{}", std::process::id()));
        let mods = crate::romfs_mods::folder(&root);
        for dir in ["Água/romfs", "Paint/romfs", "New/romfs", "Code/exefs"] {
            fs::create_dir_all(mods.join(dir)).unwrap();
        }
        let before = b"# order\r\nPaint=1\r\nMissing=1\r\n\xff=0\r\n";
        fs::write(mods.join("mods.ini"), before).unwrap();
        let mut app = App::new(root.clone(), root.clone(), Config::default(), None);
        let expected = json!([
            {"id":"Paint", "enabled":true},
            {"id":"New", "enabled":false},
            {"id":"Água", "enabled":false},
        ]);
        assert_eq!(
            app.handle(&Method::Get, "/api/mods", "").unwrap()["mods"],
            expected
        );
        assert!(crate::romfs_mods::any_enabled(&root));

        let toggle = r#"{"id":"Água","enabled":true}"#;
        let guards = mk8_build_manager::acquire_game(&root, &root).unwrap();
        assert!(app.handle(&Method::Post, "/api/mods", toggle).is_err());
        drop(guards);
        let changed = app.handle(&Method::Post, "/api/mods", toggle).unwrap();
        assert_eq!(changed["mods"][2], json!({"id":"Água", "enabled":true}));
        assert_eq!(
            fs::read(mods.join("mods.ini")).unwrap(),
            [before.as_slice(), "New=0\nÁgua=1\n".as_bytes()].concat(),
        );
        assert!(app
            .handle(
                &Method::Post,
                "/api/mods",
                r#"{"id":"../Code","enabled":true}"#
            )
            .is_err());
        app.handle(&Method::Post, "/api/mods", r#"{"action":"up","id":"Água"}"#)
            .unwrap();
        fs::write(mods.join(".crashed"), "Água\nPaint\n").unwrap();
        let renamed = app
            .handle(
                &Method::Post,
                "/api/mods",
                r#"{"action":"rename","id":"Água","name":"Water"}"#,
            )
            .unwrap();
        assert_eq!(renamed["mods"][1], json!({"id":"Water","enabled":true}));
        assert_eq!(renamed["crashed"], json!(["Paint", "Water"]));
        assert!(mods.join("Water/romfs").is_dir());
        assert!(!mods.join("Água").exists());
        assert!(app
            .handle(
                &Method::Post,
                "/api/mods",
                r#"{"action":"rename","id":"Water","name":"../elsewhere"}"#
            )
            .is_err());
        app.handle(&Method::Post, "/api/mods", r#"{"action":"recover"}"#)
            .unwrap();
        assert!(!mods.join(".crashed").exists());
        assert!(!crate::romfs_mods::any_enabled(&root));
        app.handle(
            &Method::Post,
            "/api/mods",
            r#"{"action":"delete","id":"Water"}"#,
        )
        .unwrap();
        assert!(!mods.join("Water").exists());
        let ini = fs::read(mods.join("mods.ini")).unwrap();
        assert!(String::from_utf8_lossy(&ini).contains("Missing=1"));
        assert!(!String::from_utf8_lossy(&ini).contains("Water="));
        fs::remove_dir_all(root).unwrap();
    }

    use super::*;

    #[test]
    fn launcher_defaults_to_classic_orange_with_rounded_corners() {
        let local = std::env::temp_dir().join(format!("mk8-appearance-{}", std::process::id()));
        fs::create_dir_all(&local).unwrap();
        let page = "__LAUNCHER_COLOR__ __LAUNCHER_CORNERS__";
        assert_eq!(launcher_appearance(page, &local), "classic rounded");
        // 0.7.0 stored the orange theme as "orange"; it is now the classic one.
        save(&local.join("launcher-color.json"), &"orange").unwrap();
        assert_eq!(launcher_color(&local), "classic");
        save(&local.join("launcher-color.json"), &"blue").unwrap();
        save(&local.join("launcher-corners.json"), &false).unwrap();
        assert_eq!(launcher_appearance(page, &local), "blue square");
        assert!(!valid_launcher_color("orange"));
        fs::remove_dir_all(local).unwrap();
    }

    #[test]
    fn every_credit_link_can_be_opened() {
        let html = include_str!("../web/index.html");
        let credits = &html[html.find("support-credits").unwrap()..];
        let credits = &credits[..credits.find("</aside>").unwrap()];
        let links: Vec<&str> = credits
            .split("href=\"")
            .skip(1)
            .map(|rest| &rest[..rest.find('"').unwrap()])
            .collect();
        assert!(!links.is_empty());
        for link in links {
            assert!(CREDIT_PROFILES.contains(&link), "{link}");
        }
    }

    #[cfg(windows)]
    #[test]
    fn failed_game_keeps_the_reason_in_status_and_a_report() {
        let root = std::env::temp_dir().join(format!("mk8-failed-game-{}", std::process::id()));
        fs::create_dir_all(&root).unwrap();
        let mut app = App::new(root.clone(), root.clone(), Config::default(), None);
        let fatal = "SDL_Vulkan_CreateSurface: VK_KHR_win32_surface extension is not enabled";
        fs::write(
            root.join("game.log"),
            format!("{}\nFATAL: {fatal}\n", "x".repeat(40_000)),
        )
        .unwrap();
        let exit = std::process::Command::new("cmd.exe")
            .args(["/d", "/c", "exit 1"])
            .status()
            .unwrap();
        assert!(app.finish_game(exit).contains(fatal));
        assert!(app.game_exit.as_deref().unwrap().contains(fatal));
        let extracted = std::process::Command::new("tar.exe")
            .arg("-xOf")
            .arg(app.last_report.as_ref().unwrap())
            .arg("report.json")
            .output()
            .unwrap();
        assert!(extracted.status.success());
        let report: Value = serde_json::from_slice(&extracted.stdout).unwrap();
        assert_eq!(report["launcher"]["game_exit_detail"], fatal);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn dlc_file_readiness_uses_real_files_and_the_importers_key_selection() {
        let root = std::env::temp_dir().join(format!("mk8-dlc-fields-{}", std::process::id()));
        fs::create_dir_all(&root).unwrap();
        let package = root.join("dlc.nsp");
        let keys = root.join("prod.keys");
        fs::write(&package, b"pacote autoral").unwrap();
        fs::write(&keys, b"chaves autorais").unwrap();
        let config = Config {
            prod_keys: keys.to_string_lossy().into_owned(),
            ..Config::default()
        };
        let state = dlc_files(&config, package.to_str().unwrap(), "");
        assert_eq!(state["package_ok"], true);
        assert_eq!(state["keys_ok"], true);
        assert_eq!(state["keys_detected"], true);
        assert_eq!(state["keys"], config.prod_keys);
        let detected = dlc_files(&Config::default(), package.to_str().unwrap(), "");
        assert_eq!(detected["keys_ok"], true);
        assert_eq!(detected["keys"], config.prod_keys);
        let missing = root.join("missing.keys");
        assert_eq!(
            dlc_files(
                &config,
                package.to_str().unwrap(),
                missing.to_str().unwrap()
            )["keys_ok"],
            false
        );
        fs::remove_file(&package).unwrap();
        fs::remove_file(&keys).unwrap();
        let state = dlc_files(&config, package.to_str().unwrap(), "");
        assert_eq!(state["package_ok"], false);
        assert_eq!(state["keys_ok"], false);
        fs::remove_dir_all(root).unwrap();
    }
    #[cfg(windows)]
    #[test]
    fn nextendo_exit_reports_only_the_current_login_refusal() {
        let root = std::env::temp_dir().join(format!("mk8-nextendo-exit-{}", std::process::id()));
        fs::create_dir_all(&root).unwrap();
        let mut app = App::new(root.clone(), root.clone(), Config::default(), None);
        let path = root.join("game.log");
        let denied = "[nextendo] online status: refused: discord_unlinked\r\n";
        for (nextendo, exit, log, expected) in [
            (true, "2", denied, Some("discord_unlinked")),
            (true, "2", "[nextendo] online status: refused: maintenance\n", Some("maintenance")),
            (true, "2", "[nextendo] online status: refused: discord_unlinked\n[nextendo] online status: ok\n", None),
            (true, "2", "BAAS adapter unavailable or online access refused.\n", None),
            (true, "2", "[nextendo] online status: refused: discord_unlinked\nFATAL: runtime failed\n", None),
            (true, "2", "[nextendo] online status: refused: invalid text", None),
            (true, "1", denied, None),
            (false, "2", denied, None),
        ] {
            fs::write(&path, log).unwrap();
            app.nextendo_log = nextendo.then(|| fs::File::open(&path).unwrap());
            if nextendo {
                // Another launcher can rotate the file after this game releases its lock.
                mk8_installer::rotate_game_log(&root).unwrap();
                fs::write(&path, "[nextendo] online status: refused: unrelated\n").unwrap();
            }
            let mut child = std::process::Command::new("cmd")
                .args(["/d", "/c", "exit", exit]).spawn().unwrap();
            child.wait().unwrap();
            app.game = Some(child);
            app.poll_game();
            assert_eq!(app.nextendo_refusal.as_deref(), expected);
            assert!(app.nextendo_log.is_none());
        }
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn discord_presence_requires_opt_in_and_survives_restart() {
        let root = std::env::temp_dir().join(format!("mk8-discord-{}", std::process::id()));
        fs::create_dir_all(&root).unwrap();
        let app = || App::new(root.clone(), root.clone(), Config::default(), None);
        let endpoint = "/api/discord-presence";
        let read = || app().handle(&Method::Get, endpoint, "").unwrap()["enabled"].clone();
        assert_eq!(read(), false);
        assert!(app()
            .handle(&Method::Post, endpoint, r#"{"enabled":"yes"}"#)
            .is_err());
        for flag in [true, false] {
            let body = format!(r#"{{"enabled":{flag}}}"#);
            app().handle(&Method::Post, endpoint, &body).unwrap();
            assert_eq!(read(), flag);
            assert_eq!(crate::discord::enabled(&root), flag);
        }
        fs::write(root.join("discord-presence.json"), "broken").unwrap();
        assert!(!crate::discord::enabled(&root));
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn dlc_changes_refuse_resources_owned_by_another_session() {
        let root = std::env::temp_dir().join(format!("mk8-dlc-lock-{}", std::process::id()));
        fs::create_dir_all(&root).unwrap();
        let mut app = App::new(root.clone(), root.clone(), Config::default(), None);
        let guards = mk8_build_manager::acquire_game(&root, &root).unwrap();
        let error = app
            .handle(&Method::Post, "/api/dlc/toggle", r#"{"enabled":true}"#)
            .unwrap_err();
        assert_eq!(error, mk8_build_manager::BUSY); // (#321: no "would block" text)
        let error = app
            .handle(&Method::Post, "/api/fonts", r#"{"enabled":false}"#)
            .unwrap_err();
        assert_eq!(error, mk8_build_manager::BUSY); // (#321: no "would block" text)
        assert!(!root.join("font-library.json").exists());
        let error = app
            .handle(&Method::Post, "/api/settings", r#"{"volume":"0.5"}"#)
            .unwrap_err();
        assert_eq!(error, mk8_build_manager::BUSY); // (#321: no "would block" text)
        assert!(!root.join("user-no-mii/mk8d.ini").exists());
        let error = app
            .handle(
                &Method::Post,
                "/api/dlc/import",
                r#"{"package":"fixture.nsp"}"#,
            )
            .unwrap_err();
        assert_eq!(error, mk8_build_manager::BUSY); // (#321: no "would block" text)
        assert!(!root.join("dlc.json").exists());
        drop(guards);
        let pipeline = fs::OpenOptions::new()
            .read(true)
            .write(true)
            .open(root.join(".build.lock"))
            .unwrap();
        pipeline.try_lock().unwrap();
        let error = app
            .handle(&Method::Post, "/api/dlc/toggle", r#"{"enabled":true}"#)
            .unwrap_err();
        assert!(error.contains("Já existe uma preparação"), "{error}");
        drop(pipeline);
        drop(app);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn fsr_settings_route_persists_and_rejects_the_unavailable_mlfi_mode() {
        let root = std::env::temp_dir().join(format!("mk8-fsr-route-{}", std::process::id()));
        fs::create_dir_all(&root).unwrap();
        let mut app = App::new(root.clone(), root.clone(), Config::default(), None);
        let provider = if cfg!(windows) {
            r"C:\\fsr\\provider.dll"
        } else {
            "/opt/fsr.so"
        };
        let body = format!(
            r#"{{"upscaling":"3.1.6","provider_lib":"{provider}","frame_generation":"fsr3","dxc":"/opt/dxc","legacy_abi":true}}"#
        );
        let value = app
            .handle(&Method::Post, "/api/fsr/settings", &body)
            .unwrap();
        assert_eq!(value["settings"]["upscaling"], "3.1.6");
        assert_eq!(value["settings"]["frame_generation"], "fsr3");
        let settings = crate::fsr::read_settings(&root).unwrap();
        assert_eq!(settings.upscaling, "3.1.6");
        assert!(settings.legacy_abi);

        let error = app
            .handle(
                &Method::Post,
                "/api/fsr/settings",
                r#"{"upscaling":"off","provider_lib":"","frame_generation":"fsr4","dxc":"","legacy_abi":false}"#,
            )
            .unwrap_err();
        assert!(error.contains("FSR 4 MLFI"), "{error}");
        assert_eq!(crate::fsr::read_settings(&root).unwrap(), settings);
        drop(app);
        fs::remove_dir_all(root).unwrap();
    }

    struct LocalSteamFixture;
    impl steam::P2PBackend for LocalSteamFixture {
        fn local_user(&self) -> u64 {
            42
        }
        fn tick(&self) {}
        fn send(&self, _: u64, _: i32, _: &[u8], _: bool) -> bool {
            false
        }
        fn recv(&self, _: i32, _: &mut [u8]) -> Option<(usize, u64)> {
            None
        }
    }

    fn test_shell(windows: &str, unix: &str) -> std::process::Command {
        let mut command = if cfg!(windows) {
            std::process::Command::new("cmd.exe")
        } else {
            std::process::Command::new("sh")
        };
        command.args(if cfg!(windows) {
            ["/C", windows]
        } else {
            ["-c", unix]
        });
        command
    }

    #[test]
    fn closed_game_and_idle_guest_release_steam_workers_before_next_join() {
        let root = std::env::temp_dir().join(format!("mk8-rejoin-{}", std::process::id()));
        fs::create_dir_all(&root).unwrap();
        let mut app = App::new(root.clone(), root.clone(), Config::default(), None);
        for host_role in [false, true] {
            let (room, host, invite) = SteamRoom::host_with_backend(
                Arc::new(LocalSteamFixture),
                17,
                42,
                "fixture",
                "Test",
            )
            .unwrap();
            let gateway = Gateway::start(invite).unwrap();
            let address = gateway.local_addr;
            app.gateway = Some(gateway);
            app.steam_room = Some(room);
            if host_role {
                app.host = Some(host);
            } else {
                drop(host);
            }
            let mut child = test_shell("exit 0", "exit 0").spawn().unwrap();
            child.wait().unwrap();
            app.game = Some(child);
            app.prepare_steam_join().unwrap();
            assert!(!app.session_busy());
            assert!(app.pending_play.is_none());
            // Joining Drop waits for both socket workers. On Windows, release of
            // the port can complete just after the worker handles are closed.
            let deadline = Instant::now() + Duration::from_secs(2);
            loop {
                match std::net::UdpSocket::bind(address) {
                    Ok(_) => break,
                    Err(error) if Instant::now() >= deadline => {
                        panic!("gateway port stayed open: {error}")
                    }
                    Err(_) => std::thread::sleep(Duration::from_millis(10)),
                }
            }
        }
        // Idle guest without a tracked game (e.g. failed startup) is also replaceable.
        let (room, host, invite) =
            SteamRoom::host_with_backend(Arc::new(LocalSteamFixture), 18, 42, "fixture", "Test")
                .unwrap();
        app.gateway = Some(Gateway::start(invite).unwrap());
        app.steam_room = Some(room);
        app.prepare_steam_join().unwrap();
        assert!(!app.session_busy());
        drop(host);
        // A running game must never be stopped or detached by a new invitation.
        app.game = Some(
            test_shell("set /p value=", "read value")
                .stdin(std::process::Stdio::piped())
                .stdout(std::process::Stdio::null())
                .spawn()
                .unwrap(),
        );
        let rejected = app.prepare_steam_join().is_err();
        let still_running = app.game.as_mut().unwrap().try_wait().unwrap().is_none();
        app.game.as_mut().unwrap().kill().unwrap();
        app.game.as_mut().unwrap().wait().unwrap();
        app.game = None;
        assert!(rejected && still_running);
        drop(app);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn manual_launch_keeps_a_pending_role_without_auto_lan() {
        for role in ["host", "guest"] {
            assert_eq!(
                PendingPlay {
                    role,
                    automatic: true,
                    two_player_guest: false,
                }
                .auto_lan(),
                Some(role)
            );
            let manual = PendingPlay {
                role,
                automatic: false,
                two_player_guest: false,
            };
            assert_eq!(manual.role, role);
            assert_eq!(manual.auto_lan(), None);
        }
    }

    #[test]
    fn invite_navigation_is_persisted_and_invalid_choice_is_rejected() {
        let root = std::env::temp_dir().join(format!("mk8-navigation-{}", std::process::id()));
        fs::create_dir_all(&root).unwrap();
        let mut app = App::new(root.clone(), root.clone(), Config::default(), None);
        assert!(app.steam_auto_join);
        for players in ["0", "3", "null", "true", "\"2\""] {
            let body = format!(r#"{{"lobby":"123","players":{players}}}"#);
            assert_eq!(
                app.handle(&Method::Post, "/api/steam/join", &body)
                    .unwrap_err(),
                "Escolha 1 ou 2 jogadores neste PC."
            );
        }
        app.handle(
            &Method::Post,
            "/api/steam/navigation",
            r#"{"automatic":false}"#,
        )
        .unwrap();
        assert!(!app.steam_auto_join);
        assert!(app
            .handle(
                &Method::Post,
                "/api/steam/navigation",
                r#"{"automatic":"false"}"#
            )
            .is_err());
        drop(app);
        let app = App::new(root.clone(), root.clone(), Config::default(), None);
        assert!(!app.steam_auto_join);
        drop(app);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn failed_or_cancelled_build_clears_optional_dlc_without_changing_preference() {
        let root = std::env::temp_dir().join(format!("mk8-prepare-dlc-{}", std::process::id()));
        fs::create_dir_all(&root).unwrap();
        fs::write(root.join("dlc.json"), b"previous preference").unwrap();
        let config = Config {
            prod_keys: root
                .join("missing-keys/prod.keys")
                .to_string_lossy()
                .into_owned(),
            ..Config::default()
        };
        assert!(!Path::new(&config.prod_keys).exists());
        let mut app = App::new(root.clone(), root.clone(), config, None);
        // A previous candidate must not start the new import while tools install.
        app.prepare_after_setup = Some(true);
        app.prepare_dlc = Some(root.join("optional.nsp"));
        app.finish_optional_dlc("candidate");
        assert!(app.prepare_dlc.is_some());
        app.prepare_after_setup = None;
        // Missing keys fail visibly after build completion and consume the request once.
        app.finish_optional_dlc("candidate");
        assert!(app.prepare_dlc.is_none());
        assert_eq!(app.build.poll().state, "failed");
        assert!(!app.imports_running());
        for state in ["failed", "cancelled"] {
            app.prepare_dlc = Some(root.join("optional.nsp"));
            app.finish_optional_dlc("running");
            assert!(app.prepare_dlc.is_some());
            app.finish_optional_dlc(state);
            assert!(app.prepare_dlc.is_none());
            assert!(!app.imports_running());
        }
        assert_eq!(
            fs::read(root.join("dlc.json")).unwrap(),
            b"previous preference"
        );
        drop(app);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn matching_prebuilt_host_does_not_vouch_for_an_old_guest() {
        let root = std::env::temp_dir().join(format!("mk8-guest-upgrade-{}", std::process::id()));
        fs::create_dir_all(root.join("prebuilt/host")).unwrap();
        let hash = "a".repeat(64);
        save(
            &root.join("prebuilt/host/manifest.json"),
            &json!({"files":{"mk8drecomp.exe":hash}}),
        )
        .unwrap();
        save(
            &root.join("built-with.json"),
            &json!({"version":update::CURRENT}),
        )
        .unwrap();
        let mut candidate = json!({"schema":2, "identity":"fixture", "profile":"mk8d-smm2-experimental",
            "executable":{"path":"fixture.exe","sha256":hash,"bytes":1}, "files":{},
            "data_root":".","shader_root":".","gameplay_verified":false,"nextendo_supported":true,
            "menu_themes_supported":true,"menu_light_themes_supported":true,"native_menu_palettes":true,"bloom_supported":true,
            "controller_vibration_supported":true,"rumble_intensity_supported":true,"stick_deadzone_supported":true,
            "dualsense_hd_supported":true,"course_music_supported":true,"direct_lan_guest_supported":true,"infinity_supported":true});
        let mut app = App::new(root.clone(), root.clone(), Config::default(), None);
        save(&root.join("candidate.json"), &candidate).unwrap();
        // Every other capability is current: only the missing guest cadence hook makes it stale.
        assert_eq!(app.status()["candidate_stale"], true);
        candidate["split_screen_60fps_supported"] = json!(true);
        save(&root.join("candidate.json"), &candidate).unwrap();
        assert_eq!(app.status()["candidate_stale"], false);
        candidate
            .as_object_mut()
            .unwrap()
            .remove("dualsense_hd_supported");
        save(&root.join("candidate.json"), &candidate).unwrap();
        assert_eq!(app.status()["candidate_stale"], cfg!(windows));
        assert!(!app.dualsense_hd_supported());
        candidate["dualsense_hd_supported"] = json!(true);
        candidate
            .as_object_mut()
            .unwrap()
            .remove("rumble_intensity_supported");
        save(&root.join("candidate.json"), &candidate).unwrap();
        assert!(app.status()["candidate_stale"].as_bool().unwrap());
        assert!(!app.rumble_intensity_supported());
        // (#238) A build without the dead zone also asks for an update, and the setting is refused.
        candidate["rumble_intensity_supported"] = json!(true);
        candidate
            .as_object_mut()
            .unwrap()
            .remove("stick_deadzone_supported");
        save(&root.join("candidate.json"), &candidate).unwrap();
        assert!(app.status()["candidate_stale"].as_bool().unwrap());
        assert!(!app.stick_deadzone_supported());
        drop(app);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    #[cfg(target_os = "linux")]
    fn duplicate_setup_keeps_the_running_operations_language() {
        let root = std::env::temp_dir().join(format!("mk8-language-job-{}", std::process::id()));
        fs::create_dir_all(&root).unwrap();
        let mut app = App::new(root.clone(), root.clone(), Config::default(), None);
        crate::language::write(&root, &json!({"language":"en"})).unwrap();
        app.setup.language = "es".into();
        app.setup
            .start(
                vec![setup::Step {
                    name: "Ferramentas".into(),
                    program: "sleep".into(),
                    args: vec!["30".into()],
                }],
                &root.join("setup.log"),
            )
            .unwrap();
        let result = app.handle(&Method::Post, "/api/setup", "{}");
        let language = app.setup.language.clone();
        app.setup.cancel().unwrap();
        drop(app);
        fs::remove_dir_all(root).unwrap();
        assert!(result.is_err());
        assert_eq!(language, "es");
    }

    #[test]
    fn headless_prepare_reports_progress_lines_and_stops_when_current() {
        let root =
            std::env::temp_dir().join(format!("mk8-headless-prepare-{}", std::process::id()));
        fs::create_dir_all(root.join("prebuilt/host")).unwrap();
        let mut app = App::new(root.clone(), root.clone(), Config::default(), None);
        // Nothing imported and no packages: the same refusal as Install → Prepare, without output.
        let mut out = Vec::new();
        let error = app
            .prepare_headless(HeadlessPrepare::default(), &mut out)
            .unwrap_err();
        assert!(error.contains("jogo base, a atualização 4.0.1"), "{error}");
        assert!(String::from_utf8(out)
            .unwrap()
            .lines()
            .all(|l| l.starts_with("progress ")));
        // An up-to-date build: one final line in English, and the configured paths stay as they were.
        let hash = "a".repeat(64);
        save(
            &root.join("prebuilt/host/manifest.json"),
            &json!({"files":{"mk8drecomp.exe":hash}}),
        )
        .unwrap();
        save(
            &root.join("built-with.json"),
            &json!({"version":update::CURRENT}),
        )
        .unwrap();
        save(&root.join("candidate.json"), &json!({"schema":2, "identity":"fixture", "profile":"mk8d-smm2-experimental",
            "executable":{"path":"fixture.exe","sha256":hash,"bytes":1}, "files":{},
            "data_root":".","shader_root":".","gameplay_verified":false,"nextendo_supported":true,
            "menu_themes_supported":true,"menu_light_themes_supported":true,"native_menu_palettes":true,"bloom_supported":true,
            "controller_vibration_supported":true,"rumble_intensity_supported":true,"stick_deadzone_supported":true,"course_music_supported":true,
            "dualsense_hd_supported":true,"split_screen_60fps_supported":true,"direct_lan_guest_supported":true,"infinity_supported":true})).unwrap();
        let mut out = Vec::new();
        app.prepare_headless(
            HeadlessPrepare {
                base: Some(root.join("other.nsp")),
                ..Default::default()
            },
            &mut out,
        )
        .unwrap();
        assert_eq!(
            String::from_utf8(out).unwrap(),
            "progress 1.00 The game is already prepared.\n"
        );
        assert_eq!(app.config.base_package, "");
        assert_eq!(
            headless_text("Linha um\n  linha dois"),
            "Linha um linha dois"
        );
        drop(app);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn candidate_network_identity_uses_content_and_launch_still_checks_hashes() {
        let root =
            std::env::temp_dir().join(format!("mk8-network-manifest-{}", std::process::id()));
        fs::create_dir_all(root.join("extracted/romfs")).unwrap();
        let path = root.join("fixture");
        fs::write(&path, b"authored fixture").unwrap();
        let file = mk8_manifest::hash_file(&path).unwrap();
        let mut install = Installation {
            schema: 2,
            identity: "machine-specific-build".into(),
            profile: "mk8d-smm2-experimental".into(),
            executable: file.clone(),
            files: ["npdm", "main", "sdk", "subsdk0", "gamelib"]
                .into_iter()
                .map(|key| (key.into(), file.clone()))
                .collect(),
            data_root: root.clone(),
            shader_root: root.clone(),
            gameplay_verified: false,
            dlc_supported: false,
            pack_supported: false,
            cups_supported: false,
            nextendo_supported: false,
            temporal_upscaling_supported: false,
            romfs_long_paths_supported: false,
            nextendo_session_supported: false,
            infinity_supported: false,
            nextendo_launcher_supported: false,
            nextendo_romfs_mods_supported: false,
            live_settings_supported: false,
            menu_themes_supported: false,
            menu_light_themes_supported: false,
            native_menu_palettes: false,
            split_screen_60fps_supported: false,
            bloom_supported: false,
            controller_vibration_supported: false,
            rumble_intensity_supported: false,
            dualsense_hd_supported: false,
            stick_deadzone_supported: false,
            course_music_supported: false,
            direct_lan_guest_supported: false,
        };
        save(&root.join("candidate.json"), &install).unwrap();
        let mut app = App::new(root.clone(), root.clone(), Config::default(), None);
        let identity = app.identity();
        assert!(identity.starts_with("mk8-lan-v1:"));
        assert!(app.installation().is_none());
        assert_eq!(app.status()["session"]["diagnostic_only"], false);
        install.identity = "other-machine".into();
        install.files.get_mut("main").unwrap().path = root.join("different-path");
        save(&root.join("candidate.json"), &install).unwrap();
        assert_eq!(app.identity(), identity);
        install.files.get_mut("main").unwrap().sha256 = "changed".into();
        save(&root.join("candidate.json"), &install).unwrap();
        assert_ne!(app.identity(), identity);
        assert!(mk8_installer::launch_candidate(
            &install,
            &root,
            Some(("127.0.0.1:47820".into(), 0)),
            "Test"
        )
        .is_err());
        drop(app);
        fs::remove_dir_all(root).unwrap();
    }
}

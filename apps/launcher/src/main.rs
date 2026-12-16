#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
//! MK8-online Launcher: a native Tauri window over the local API server.
//! `--headless` (or the older `--no-browser`) keeps only the server, for tests.
mod console;
mod debug_options;
#[cfg(debug_assertions)]
mod debug_web;
mod discord;
mod fonts;
mod fsr;
mod game_session;
mod game_settings;
mod graphics;
mod infinity;
#[cfg(windows)]
mod installer;
#[cfg(target_os = "linux")]
#[path = "installer_linux.rs"]
mod installer;
#[cfg(any(windows, mk8_portable))]
mod installer_ui;
mod language;
mod managed;
mod manual;
mod mii_download;
mod mod_diagnosis;
mod nextendo_ping;
mod nextendo_session;
mod portable;
#[cfg(windows)]
mod python_setup;
#[cfg(target_os = "linux")]
mod python_standalone;
mod relay;
#[cfg(windows)]
mod renhdrum;
mod report;
mod romfs_mods;
mod server;
mod setup;
mod startup;
mod title_art;
mod update;
mod vulkan;

use mk8_manifest::{save, Config};
use serde_json::json;
use std::{
    fs,
    path::{Path, PathBuf},
    sync::{Arc, OnceLock},
};
use tauri::{webview::NewWindowResponse, WebviewUrl, WebviewWindowBuilder};
use tiny_http::Server;

pub(crate) type Error = Box<dyn std::error::Error + Send + Sync>;

fn argument(args: &[String], name: &str) -> Option<String> {
    args.iter()
        .position(|v| v == name)
        .and_then(|n| args.get(n + 1))
        .cloned()
}

/// `--name value` or `--name=value` (RecompLauncher passes optional files as one argument).
fn file_argument(args: &[String], name: &str) -> Option<PathBuf> {
    let joined = format!("{name}=");
    args.iter()
        .find_map(|arg| arg.strip_prefix(&joined).map(str::to_owned))
        .or_else(|| argument(args, name))
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
}

/// `canonicalize` on Windows returns `\\?\C:\…`. In that verbatim form `/` is not a separator, so
/// `local.join("imports/mk8-4.0.1")`, the build's `data_root` and the game's paths stop resolving.
/// Keep the ordinary drive/UNC spelling; other prefixes (or non-UTF-8 paths) stay as they are.
pub(crate) fn canonical(path: &Path) -> std::io::Result<PathBuf> {
    let path = path.canonicalize()?;
    #[cfg(windows)]
    {
        use std::path::{Component, Prefix};
        let kind = match path.components().next() {
            Some(Component::Prefix(prefix)) => prefix.kind(),
            _ => return Ok(path),
        };
        if let Some(text) = path.to_str() {
            match kind {
                Prefix::VerbatimDisk(_) => return Ok(PathBuf::from(&text[4..])),
                Prefix::VerbatimUNC(..) => return Ok(PathBuf::from(format!(r"\\{}", &text[8..]))),
                _ => {}
            }
        }
    }
    Ok(path)
}

pub(crate) fn archive_command() -> mk8_manifest::Result<std::process::Command> {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        let path = std::env::var_os("SystemRoot")
            .map(|root| Path::new(&root).join("System32/tar.exe"))
            .filter(|path| path.is_file())
            .ok_or("tar.exe do Windows não encontrado.")?;
        let mut command = std::process::Command::new(path);
        command.creation_flags(0x08000000);
        Ok(command)
    }
    #[cfg(not(windows))]
    {
        Ok(std::process::Command::new("bsdtar"))
    }
}

pub(crate) fn fatal(message: &str) {
    eprintln!("MK8-online: {message}");
    rfd::MessageDialog::new()
        .set_title("MK8-online")
        .set_level(rfd::MessageLevel::Error)
        .set_description(message)
        .show();
}

// WebGL can crash WebKit's entire page process before the editor can catch a JS error.
// Only retry once per window. The fresh page uses the existing numbered Mii controls.
#[cfg(target_os = "linux")]
fn recover_webkit(window: &tauri::WebviewWindow) -> tauri::Result<()> {
    use webkit2gtk::{SettingsExt, WebProcessTerminationReason, WebViewExt};
    window.with_webview(|webview| {
        webview
            .inner()
            .connect_web_process_terminated(|view, reason| {
                if reason != WebProcessTerminationReason::Crashed {
                    return;
                }
                let Some(settings) = view.settings() else {
                    return;
                };
                if settings.enables_webgl() {
                    settings.set_enable_webgl(false);
                    eprintln!("MK8-online: WebKit page crashed, reloading with WebGL disabled");
                    view.reload();
                }
            });
    })
}

#[cfg(target_os = "linux")]
fn webview_shared_memory(var: impl Fn(&str) -> Option<std::ffi::OsString>) -> bool {
    [
        "WEBKIT_DMABUF_RENDERER_FORCE_SHM",
        "WEBKIT_DISABLE_DMABUF_RENDERER",
    ]
    .iter()
    .all(|key| var(key).is_none())
}

#[cfg(all(test, target_os = "linux"))]
mod webview_tests {
    #[test]
    fn shared_memory_is_default_and_player_choice_wins() {
        assert!(super::webview_shared_memory(|_| None));
        for key in [
            "WEBKIT_DMABUF_RENDERER_FORCE_SHM",
            "WEBKIT_DISABLE_DMABUF_RENDERER",
        ] {
            assert!(!super::webview_shared_memory(
                |k| (k == key).then(|| "0".into())
            ));
        }
    }
}

fn main() {
    #[cfg(target_os = "linux")]
    unsafe {
        game_session::record_steam_launch();
        // Steam reads its application ID from the process environment.
        mk8_session::steam::configure_process();
        // (#258) WebKitGTK's DMA-BUF renderer leaves the window gray on some drivers (GBM "permission
        // denied", seen on Intel Xe/X11). Shared-memory buffers draw everywhere and the launcher UI is
        // light; setting either variable keeps the player's own choice.
        if webview_shared_memory(|key| std::env::var_os(key)) {
            std::env::set_var("WEBKIT_DMABUF_RENDERER_FORCE_SHM", "1");
        }
    }
    let args: Vec<String> = std::env::args().collect();
    let headless = args
        .iter()
        .any(|v| v == "--headless" || v == "--no-browser" || v == "--play" || v == "--prepare");
    #[cfg(target_os = "linux")]
    if update::is_handoff(&args) {
        if let Err(error) = update::run_handoff(&args) {
            if headless {
                eprintln!("MK8-online: {error}");
            } else {
                fatal(&error);
            }
            std::process::exit(1);
        }
        return;
    }
    #[cfg(all(target_os = "linux", mk8_portable))]
    if let Err(error) = installer::initialize() {
        eprintln!("MK8-online: {error}");
        std::process::exit(1);
    }
    if args.get(1).is_some_and(|arg| arg == "--how-to-play") {
        if let Err(error) = manual::run() {
            fatal(&error.to_string());
            std::process::exit(1);
        }
        return;
    }
    if args.get(1).is_some_and(|arg| arg == "--graphics-gpu") {
        let Some(local) = args.get(2) else {
            std::process::exit(1)
        };
        println!("{}", serde_json::json!(graphics::probe(Path::new(local))));
        return;
    }
    #[cfg(windows)]
    if args.get(1).is_some_and(|arg| arg == "--setup-python") {
        let result = args
            .get(2)
            .ok_or_else(|| "Raiz das ferramentas ausente".to_string())
            .and_then(|root| python_setup::install(Path::new(root)));
        if let Err(error) = result {
            eprintln!("{}", mk8_build_manager::messages::tool(&error));
            std::process::exit(1);
        }
        return;
    }
    // (#298) Linux without a system Python 3.12: install the pinned standalone interpreter.
    #[cfg(target_os = "linux")]
    if args.get(1).is_some_and(|arg| arg == "--setup-python") {
        let result = args
            .get(2)
            .ok_or_else(|| "Raiz das ferramentas ausente".to_string())
            .and_then(|root| python_standalone::install(Path::new(root)));
        match result {
            Ok(python) => println!(
                "{}",
                mk8_build_manager::messages::tool(&format!(
                    "Python 3.12 local: {}",
                    python.display()
                ))
            ),
            Err(error) => {
                eprintln!("{}", mk8_build_manager::messages::tool(&error));
                std::process::exit(1);
            }
        }
        return;
    }
    if args.get(1).is_some_and(|arg| arg == "--check-vulkan") {
        // Driver worker threads may still notify after SDL_Quit; retain until process exit.
        let _thread_names = match vulkan::ThreadNameHandler::register() {
            Ok(handler) => handler,
            Err(error) => {
                eprintln!("{error}");
                std::process::exit(1);
            }
        };
        let result = args
            .get(2)
            .ok_or_else(|| "Pasta do runtime ausente".to_string())
            .and_then(|folder| vulkan::probe(Path::new(folder)));
        match result {
            Ok(()) => {
                println!("Vulkan e SDL carregados. Gameplay não qualificado.");
                std::process::exit(0);
            }
            Err(error) => {
                eprintln!("{error}");
                std::process::exit(1);
            }
        }
    }
    if args.get(1).is_some_and(|arg| arg == "--fsr-install") {
        let code = match fsr::install::run_from_stdin() {
            Ok(code) => code,
            Err(error) => {
                eprintln!("{}", mk8_build_manager::messages::tool(&error));
                1
            }
        };
        std::process::exit(code);
    }
    if args
        .get(1)
        .is_some_and(|mode| mode == "--diagnose-mod-crash")
    {
        let result = args
            .get(2)
            .ok_or_else(|| "Dados do diagnóstico ausentes.".to_owned())
            .and_then(|input| mod_diagnosis::run(Path::new(input)));
        if let Err(error) = result {
            eprintln!("{error}");
            std::process::exit(1);
        }
        return;
    }
    if let Some(mode) = args
        .get(1)
        .filter(|m| *m == "--task-supervisor" || *m == "--game-supervisor")
    {
        let result = if mode == "--task-supervisor" {
            mk8_build_manager::supervisor::run_task()
        } else {
            game_session::run()
        };
        let code = match result {
            Ok(code) => code,
            Err(error) => {
                println!("{error}");
                1
            }
        };
        std::process::exit(code);
    }
    #[cfg(windows)]
    if let Some(mode) = installer::mode(&args) {
        if let Err(error) = installer::run(mode, &args) {
            fatal(&format!("O instalador não pôde continuar: {error}"));
            std::process::exit(1);
        }
        return;
    }
    #[cfg(all(target_os = "linux", mk8_portable))]
    if !headless && installer::should_setup(&args) {
        if let Err(error) = installer_ui::window(None) {
            fatal(&format!("A instalação não pôde continuar: {error}"));
            std::process::exit(1);
        }
        return;
    }
    if headless {
        console::attach_parent();
    }
    if let Err(error) = run(&args, headless) {
        if args.iter().any(|arg| arg == "--prepare") {
            // (#207) RecompLauncher shows this line to the player.
            eprintln!("MK8-online: {}", server::headless_text(&error.to_string()));
        } else if headless {
            eprintln!("MK8-online: {error}");
        } else {
            fatal(&format!("O Launcher não pôde iniciar: {error}"));
        }
        std::process::exit(1);
    }
}

fn run(args: &[String], headless: bool) -> Result<(), Error> {
    #[cfg(target_os = "linux")]
    if update::recover_interrupted()? {
        return Ok(());
    }
    startup::validate_args(args)?;
    let root = project_root()?;
    run_at(root, args, headless)
}

#[cfg(not(mk8_portable))]
fn project_root() -> Result<PathBuf, Error> {
    Ok(Path::new(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .and_then(Path::parent)
        .ok_or("raiz do projeto")?
        .to_path_buf())
}

#[cfg(all(windows, mk8_portable))]
fn project_root() -> Result<PathBuf, Error> {
    let home = if let Some(home) = startup::portable_home(&std::env::current_exe()?)? {
        Some(home)
    } else {
        home_from_setup()?
    };
    let base = match home {
        Some(home) => home,
        None => PathBuf::from(std::env::var_os("LOCALAPPDATA").ok_or("LOCALAPPDATA ausente")?)
            .join("MK8-online"),
    };
    unpack_payload(&base)
}

#[cfg(all(target_os = "linux", mk8_portable))]
fn project_root() -> Result<PathBuf, Error> {
    installer::project_root()
}

/// This version's sources under `<base>/<payload id>` (unpacked once; the installer does it ahead of the first
/// start), with the shared tool folder set up.
#[cfg(all(windows, mk8_portable))]
pub(crate) fn unpack_payload(base: &Path) -> Result<PathBuf, Error> {
    const PAYLOAD: &[u8] = include_bytes!(env!("MK8_LAUNCHER_PAYLOAD"));
    let root = base.join(&env!("MK8_LAUNCHER_PAYLOAD_ID")[..16]);
    if root.is_dir() {
        std::env::set_var("MK8_NATIVE_TOOLS", share_tools(base, &root)?);
        return Ok(root);
    }
    fs::create_dir_all(base)?;
    let attempt = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)?
        .as_nanos();
    let stage = base.join(format!("preparando-{}-{attempt}", std::process::id()));
    fs::create_dir(&stage)?;
    let archive = stage.join("payload.zip");
    fs::write(&archive, PAYLOAD)?;
    let extracted = extract_payload(&archive, &stage);
    fs::remove_file(archive)?;
    extracted?;
    publish_payload(&stage, &root, std::time::Duration::from_secs(15))?;
    std::env::set_var("MK8_NATIVE_TOOLS", share_tools(base, &root)?);
    Ok(root)
}

/// Extracts the payload ZIP into `stage` with Windows' tar. `-m` leaves the extraction time on
/// the files: the payload's entries carry the ZIP default date (1980-01-01 local time), the
/// FAT/exFAT minimum, and east of UTC tar's "Can't restore time: Invalid argument" failed the
/// setup on exFAT drives.
#[cfg(windows)]
#[cfg_attr(not(any(mk8_portable, test)), allow(dead_code))]
fn extract_payload(archive: &Path, stage: &Path) -> Result<(), Error> {
    use std::{os::windows::process::CommandExt, process::Command};
    let tar = Path::new(&std::env::var_os("SystemRoot").ok_or("SystemRoot ausente")?)
        .join("System32/tar.exe");
    let output = Command::new(tar)
        .arg("-xmf")
        .arg(archive)
        .current_dir(stage)
        .creation_flags(0x08000000)
        .output()?;
    if !output.status.success() {
        return Err(format!(
            "Falha ao preparar o launcher: {}",
            String::from_utf8_lossy(&output.stderr)
        )
        .into());
    }
    Ok(())
}

#[cfg(any(windows, target_os = "linux", mk8_portable, test))]
fn publish_payload(stage: &Path, root: &Path, timeout: std::time::Duration) -> Result<(), Error> {
    let deadline = std::time::Instant::now() + timeout;
    loop {
        match fs::rename(stage, root) {
            Ok(()) => return Ok(()),
            Err(_) if root.is_dir() => {
                let _ = fs::remove_dir_all(stage);
                return Ok(());
            }
            Err(error)
                if cfg!(windows) && matches!(error.raw_os_error(), Some(5 | 32 | 33))
                    && std::time::Instant::now() < deadline =>
            {
                // Scanners may still hold the freshly extracted directory. Never delete to retry.
                std::thread::sleep(std::time::Duration::from_millis(200));
            }
            Err(error) => return Err(format!(
                "Não foi possível concluir a preparação de {} para {}: {error}. Os arquivos preparados foram preservados. Confira permissões e arquivos em uso e tente novamente.",
                stage.display(), root.display()
            ).into()),
        }
    }
}

/// Each launcher version unpacks into its own `<base>/<id>`, and the pinned Zig, graphics
/// libraries and FFmpeg (~0.9 GiB) used to be downloaded again inside every one of them. All
/// versions now share `<base>/native-tools`, given to the setup and build scripts as
/// `MK8_NATIVE_TOOLS`; a junction in `<id>/local` was refused by Python (WinError 448, untrusted
/// mount point). While the shared folder does not exist, the download of this version, or else of
/// an older one, is moved into it, so an update does not download again; the scripts still verify
/// every archive by SHA-256. Only a junction to the shared folder (made by an earlier build of this
/// launcher) is removed: the link itself, never its target.
#[cfg(all(windows, any(mk8_portable, test)))]
fn share_tools(base: &Path, root: &Path) -> Result<PathBuf, Error> {
    let shared = base.join("native-tools");
    managed::direct(&shared)?;
    managed::direct(&root.join("local"))?;
    let tools = |dir: &Path| dir.join("local").join("native-tools");
    let own = tools(root);
    if let Ok(target) = fs::read_link(&own) {
        let target = target.to_string_lossy().replace(r"\\?\", "");
        if Path::new(&target) == shared {
            fs::remove_dir(&own)?;
        }
    }
    if !shared.exists() {
        let previous = std::iter::once(root.to_path_buf())
            .chain(fs::read_dir(base)?.filter_map(|entry| entry.ok().map(|e| e.path())))
            .filter(|dir| managed::payload(dir))
            .map(|dir| tools(&dir))
            .find(|dir| managed::direct(dir).is_ok() && dir.is_dir());
        if let Some(previous) = previous {
            // Two launchers may start together (multiplayer tests): one of them moves it.
            if let Err(error) = fs::rename(&previous, &shared) {
                if !shared.is_dir() {
                    return Err(error.into());
                }
            }
        }
    }
    match fs::create_dir(&shared) {
        Ok(()) => fs::write(shared.join(".mk8-managed-tools"), b"MK8-online tools v1")?,
        Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists && shared.is_dir() => (),
        Err(e) => return Err(e.into()),
    }
    Ok(shared)
}

/// The folder chosen in setup.exe for the unpacked versions and the data (`mk8-online.json` next to the
/// executable, `{"home": "D:\\MK8-online"}`); `None` keeps the default under `%LOCALAPPDATA%`.
#[cfg(all(windows, mk8_portable))]
fn home_from_setup() -> Result<Option<PathBuf>, Error> {
    let exe = std::env::current_exe()?;
    let file = exe.with_file_name("mk8-online.json");
    if !file.is_file() {
        return Ok(None);
    }
    let value: serde_json::Value = serde_json::from_str(&fs::read_to_string(&file)?)
        .map_err(|e| format!("{}: {e}", file.display()))?;
    let home = value["home"]
        .as_str()
        .map(PathBuf::from)
        .filter(|p| p.is_absolute())
        .ok_or_else(|| format!("{}: \"home\" deve ser um caminho absoluto", file.display()))?;
    Ok(Some(home))
}

fn run_at(root: PathBuf, args: &[String], headless: bool) -> Result<(), Error> {
    startup::validate_args(args)?;
    // The packaged launcher unpacks each version beside the others; its data stays in one folder for all
    // versions, so an update keeps the import, tools, builds and saves.
    let mut portable_home = startup::portable_home(&std::env::current_exe()?)?;
    #[cfg(target_os = "linux")]
    let default_data = if let Some(home) = &portable_home {
        home.join("data")
    } else {
        // (the AppImage/tarball install records the data folder chosen in setup)
        #[cfg(mk8_portable)]
        {
            installer::data_root()?
        }
        #[cfg(not(mk8_portable))]
        {
            root.join("local")
        }
    };
    #[cfg(not(target_os = "linux"))]
    let default_data = if let Some(home) = &portable_home {
        home.join("data")
    } else if cfg!(mk8_portable) {
        root.parent().ok_or("pasta do launcher")?.join("data")
    } else {
        root.join("local")
    };
    let local = argument(args, "--data-dir")
        .map(PathBuf::from)
        .unwrap_or(default_data);
    fs::create_dir_all(&local)?;
    let local = canonical(&local)?;
    if let Some(home) = &mut portable_home {
        portable::relocate(home, &root, &local)?;
        *home = canonical(home)?;
    }
    if args.iter().any(|arg| arg == "--prepare") {
        // (#207) RecompLauncher's setup step: no window, progress lines on stdout.
        let mut app = launcher_app(root, &local, None)?;
        let request = server::HeadlessPrepare {
            base: file_argument(args, "--base"),
            update: file_argument(args, "--update"),
            keys: file_argument(args, "--keys"),
            dlc: file_argument(args, "--dlc"),
        };
        let stdout = std::io::stdout();
        return app
            .prepare_headless(request, &mut stdout.lock())
            .map_err(|error| server::headless_text(&error).into());
    }
    let direct = args.iter().any(|arg| arg == "--play");
    let needs_editor = direct
        && (local.join("active.json").is_file() || local.join("candidate.json").is_file())
        && mk8_installer::mii::read(&local)?.is_none();
    let parent = (!headless || needs_editor).then(|| Arc::new(OnceLock::new()));
    let mut app = launcher_app(root, &local, parent.clone())?;
    app.portable_home = portable_home;
    if direct && !needs_editor {
        return app.play_direct().map_err(Into::into);
    }
    let (server, app, authority, page, token) = launcher_server(app, &local, args)?;
    println!("MK8-online: {page}");
    let Some(parent) = parent else {
        #[cfg(target_os = "linux")]
        update::mark_ready();
        server::serve(app, server, authority, page, token);
        return Ok(());
    };
    let mut target: tauri::Url = page.parse()?;
    if needs_editor {
        target.set_fragment(Some("create-mii-to-play"));
    }
    std::thread::spawn(move || server::serve(app, server, authority, page, token));
    let origin = target.origin();
    #[cfg(target_os = "linux")]
    let ready_url = target.clone();
    tauri::Builder::default()
        .setup(move |tauri_app| {
            let builder =
                WebviewWindowBuilder::new(tauri_app, "main", WebviewUrl::External(target));
            #[cfg(target_os = "linux")]
            let builder = builder.on_page_load(move |_, payload| {
                if payload.event() == tauri::webview::PageLoadEvent::Finished
                    && payload.url() == &ready_url
                {
                    update::mark_ready();
                }
            });
            let window = builder
                .title("MK8-online")
                .inner_size(1280.0, 880.0)
                .min_inner_size(400.0, 560.0)
                .center()
                .disable_drag_drop_handler()
                // Only the local launcher page; no external sites, no popups.
                .on_navigation(move |url| url.origin() == origin)
                .on_new_window(|_, _| NewWindowResponse::Deny)
                .build()?;
            #[cfg(target_os = "linux")]
            recover_webkit(&window)?;
            let _ = parent.set(window);
            Ok(())
        })
        .run(tauri::generate_context!())?;
    Ok(())
}

type LauncherServer = (Server, server::App, String, String, String);

fn launcher_app(
    root: PathBuf,
    local: &Path,
    parent: Option<Arc<OnceLock<tauri::WebviewWindow>>>,
) -> Result<server::App, Error> {
    let defaults = Config {
        upstream: root.join("upstream/smm2recomp").display().to_string(),
        ..Config::default()
    };
    let path = local.join("config.json");
    let mut config = if path.exists() {
        read_config(&path, defaults)?
    } else {
        defaults
    };
    if cfg!(mk8_portable) {
        // (a data folder written by an earlier version names that version's sources)
        config.upstream = root.join("upstream/smm2recomp").display().to_string();
    }
    Ok(server::App::new(root, local.to_path_buf(), config, parent))
}

/// The launcher's `config.json`. It must not keep the player out of the launcher: fields written by a newer
/// version (after going back to an older one) are dropped, and a damaged file (a manual edit, a write cut by a
/// power loss) is kept aside as `config.json.damaged-<time>` while the launcher starts with the defaults; the
/// game files are then chosen again. Only a file that cannot be read at all stops the start.
fn read_config(path: &Path, defaults: Config) -> Result<Config, Error> {
    let bytes = fs::read(path).map_err(|e| format!("{}: {e}", path.display()))?;
    if let Ok(config) = serde_json::from_slice(&bytes) {
        return Ok(config);
    }
    if let Ok(serde_json::Value::Object(mut fields)) = serde_json::from_slice(&bytes) {
        if let serde_json::Value::Object(known) = serde_json::to_value(Config::default())? {
            fields.retain(|key, _| known.contains_key(key));
            if let Ok(config) = serde_json::from_value(serde_json::Value::Object(fields)) {
                eprintln!("config.json: campos de outra versão ignorados.");
                return Ok(config);
            }
        }
    }
    let stamp = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_or(0, |d| d.as_secs());
    let kept = path.with_file_name(format!("config.json.damaged-{stamp}"));
    fs::rename(path, &kept)?;
    eprintln!(
        "config.json ilegível; guardado em {} e substituído pelos padrões.",
        kept.display()
    );
    Ok(defaults)
}

fn launcher_server(
    mut app: server::App,
    local: &Path,
    args: &[String],
) -> Result<LauncherServer, Error> {
    let port = argument(args, "--port")
        .unwrap_or_else(|| "0".into())
        .parse::<u16>()?;
    let server = Server::http(("127.0.0.1", port))?;
    let authority = server.server_addr().to_string();
    let url = format!("http://{authority}");
    let token = mk8_transport::random::<32>()
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect::<String>();
    if let Some(lobby) = argument(args, "+connect_lobby") {
        app.auto_join_steam_lobby(&lobby);
    }
    save(
        &local.join("launcher.json"),
        &json!({"url":url,"pid":std::process::id()}),
    )?;
    Ok((server, app, authority, url, token))
}

#[cfg(any(windows, mk8_portable))]
fn launcher_after_setup(
    base: &Path,
    parent: Arc<OnceLock<tauri::WebviewWindow>>,
) -> Result<tauri::Url, Error> {
    #[cfg(all(windows, mk8_portable))]
    let root = unpack_payload(base)?;
    #[cfg(not(all(windows, mk8_portable)))]
    let root = project_root()?;
    let local = canonical(&installer::launcher_data(base))?;
    let app = launcher_app(root, &local, Some(parent))?;
    let (server, app, authority, page, token) = launcher_server(app, &local, &[])?;
    let target = page.parse()?;
    std::thread::spawn(move || server::serve(app, server, authority, page, token));
    Ok(target)
}

#[cfg(test)]
mod tests {
    #[cfg(windows)]
    use super::share_tools;
    use super::{canonical, publish_payload, read_config, Config};
    use std::fs;
    #[cfg(windows)]
    use std::process::Command;

    #[test]
    fn config_never_keeps_the_launcher_from_starting() {
        let folder = std::env::temp_dir().join(format!("mk8-config-{}", std::process::id()));
        fs::create_dir_all(&folder).unwrap();
        let path = folder.join("config.json");
        let defaults = || Config {
            upstream: "default-upstream".into(),
            ..Config::default()
        };
        // A field from a newer launcher (after going back a version) is dropped; the rest is kept.
        fs::write(
            &path,
            r#"{"base_package":"base.nsp","prod_keys":"prod.keys","newer_option":true}"#,
        )
        .unwrap();
        let config = read_config(&path, defaults()).unwrap();
        assert_eq!(
            (config.base_package.as_str(), config.prod_keys.as_str()),
            ("base.nsp", "prod.keys")
        );
        assert!(path.exists());
        // A damaged file is kept aside and the launcher starts with the defaults.
        fs::write(&path, r#"{"base_package": "x", oops"#).unwrap();
        let config = read_config(&path, defaults()).unwrap();
        assert_eq!(config.upstream, "default-upstream");
        assert!(!path.exists());
        let kept: Vec<_> = fs::read_dir(&folder)
            .unwrap()
            .map(|e| e.unwrap().file_name().into_string().unwrap())
            .collect();
        assert!(
            kept.iter().any(|n| n.starts_with("config.json.damaged-")),
            "{kept:?}"
        );
        fs::remove_dir_all(&folder).unwrap();
    }

    #[cfg(windows)]
    #[test]
    fn versions_share_one_tool_folder() {
        let base = std::env::temp_dir().join(format!("mk8-share-tools-{}", std::process::id()));
        let _ = fs::remove_dir_all(&base);
        let old = base.join("aaaaaaaaaaaaaaaa");
        fs::create_dir_all(old.join("upstream/manifests")).unwrap();
        fs::create_dir_all(old.join("scripts")).unwrap();
        fs::write(old.join("upstream/manifests/smm2recomp.json"), "{}").unwrap();
        fs::write(old.join("scripts/setup-native.py"), "").unwrap();
        fs::create_dir_all(old.join("local/native-tools/deps")).unwrap();
        fs::write(old.join("local/native-tools/deps/x.done"), "hash").unwrap();
        // An update unpacks a new version first: it adopts the older version's download.
        let new = base.join("bbbb");
        fs::create_dir_all(new.join("local")).unwrap();
        let shared = share_tools(&base, &new).unwrap();
        assert_eq!(shared, base.join("native-tools"));
        assert_eq!(
            fs::read_to_string(shared.join("deps/x.done")).unwrap(),
            "hash"
        );
        assert!(!old.join("local/native-tools").exists());
        // Reopening is a no-op and keeps the shared download.
        assert_eq!(share_tools(&base, &new).unwrap(), shared);
        assert!(shared.join("deps/x.done").is_file());
        // A junction left by the earlier build is removed (only the link); its target stays.
        // `cmd` reads a `/` as an option: build the path with `\`.
        let link = new.join("local").join("native-tools");
        let made = Command::new("cmd")
            .arg("/d")
            .arg("/c")
            .arg("mklink")
            .arg("/J")
            .arg(&link)
            .arg(&shared)
            .output()
            .unwrap();
        assert!(made.status.success(), "{:?}", made);
        assert!(fs::read_link(&link).is_ok());
        share_tools(&base, &new).unwrap();
        assert!(fs::symlink_metadata(&link).is_err());
        assert!(shared.join("deps/x.done").is_file());
        fs::remove_dir_all(&base).unwrap();
    }

    #[test]
    fn canonical_data_folder_accepts_slash_joins() {
        let base = std::env::temp_dir().join(format!("mk8-canonical-{}", std::process::id()));
        fs::create_dir_all(base.join("extracted").join("romfs")).unwrap();
        let path = canonical(&base).unwrap();
        let verbatim = path.to_string_lossy().starts_with(r"\\?\");
        let found = path.join("extracted/romfs").is_dir();
        fs::remove_dir_all(&base).unwrap();
        assert!(!verbatim, "{}", path.display());
        assert!(found, "{}", path.display());
    }

    #[test]
    fn concurrent_payload_publication_keeps_the_first_complete_copy() {
        let base = std::env::temp_dir().join(format!("mk8-payload-race-{}", std::process::id()));
        let destination = base.join("ready");
        let first = base.join("first");
        let second = base.join("second");
        for stage in [&first, &second] {
            fs::create_dir_all(stage).unwrap();
            fs::write(
                stage.join("payload.txt"),
                stage.file_name().unwrap().as_encoded_bytes(),
            )
            .unwrap();
        }
        publish_payload(&first, &destination, std::time::Duration::ZERO).unwrap();
        publish_payload(&second, &destination, std::time::Duration::ZERO).unwrap();
        assert_eq!(fs::read(destination.join("payload.txt")).unwrap(), b"first");
        assert!(!second.exists());
        fs::remove_dir_all(base).unwrap();
    }

    #[cfg(windows)]
    #[test]
    fn payload_publication_waits_for_a_real_directory_lock_and_preserves_on_failure() {
        use std::{os::windows::fs::OpenOptionsExt, time::Duration};
        let base = std::env::temp_dir().join(format!("mk8-payload-lock-{}", std::process::id()));
        let stage = base.join("stage");
        let root = base.join("ready");
        fs::create_dir_all(&stage).unwrap();
        fs::write(stage.join("keep.txt"), b"prepared").unwrap();
        let handle = fs::OpenOptions::new()
            .read(true)
            .share_mode(1)
            .custom_flags(0x02000000)
            .open(&stage)
            .unwrap();
        let error = crate::publish_payload(&stage, &root, Duration::ZERO).unwrap_err();
        assert!(error.to_string().contains("preservados"));
        assert_eq!(fs::read(stage.join("keep.txt")).unwrap(), b"prepared");
        assert!(!root.exists());
        let unlock = std::thread::spawn(move || {
            std::thread::sleep(Duration::from_millis(250));
            drop(handle);
        });
        crate::publish_payload(&stage, &root, Duration::from_secs(5)).unwrap();
        unlock.join().unwrap();
        assert_eq!(fs::read(root.join("keep.txt")).unwrap(), b"prepared");
        assert!(!stage.exists());
        fs::remove_dir_all(base).unwrap();
    }

    /// A stored ZIP entry with the DOS date 1980-01-01 00:00, as `ZipInfo(name)` writes the payload.
    #[cfg(windows)]
    fn zip_1980(name: &str, data: &[u8]) -> Vec<u8> {
        let crc = data.iter().fold(!0u32, |mut crc, &byte| {
            crc ^= byte as u32;
            for _ in 0..8 {
                crc = if crc & 1 != 0 {
                    (crc >> 1) ^ 0xEDB8_8320
                } else {
                    crc >> 1
                };
            }
            crc
        }) ^ !0;
        let (time, date) = (0u16, (1 << 5) | 1); // 00:00:00, 1980-01-01
        let fields = |out: &mut Vec<u8>| {
            for value in [20u16, 0, 0, time, date] {
                out.extend(value.to_le_bytes());
            }
            out.extend(crc.to_le_bytes());
            out.extend((data.len() as u32).to_le_bytes());
            out.extend((data.len() as u32).to_le_bytes());
            out.extend((name.len() as u16).to_le_bytes());
            out.extend(0u16.to_le_bytes());
        };
        let mut zip = 0x0403_4b50u32.to_le_bytes().to_vec();
        fields(&mut zip);
        zip.extend(name.as_bytes());
        zip.extend(data);
        let central = zip.len() as u32;
        zip.extend(0x0201_4b50u32.to_le_bytes());
        zip.extend(20u16.to_le_bytes());
        fields(&mut zip);
        zip.extend([0u8; 10]); // comment length, disk, internal and external attributes
        zip.extend(0u32.to_le_bytes()); // local header offset
        zip.extend(name.as_bytes());
        let size = zip.len() as u32 - central;
        zip.extend(0x0605_4b50u32.to_le_bytes());
        zip.extend([0u8; 4]);
        zip.extend(1u16.to_le_bytes());
        zip.extend(1u16.to_le_bytes());
        zip.extend(size.to_le_bytes());
        zip.extend(central.to_le_bytes());
        zip.extend(0u16.to_le_bytes());
        zip
    }

    #[cfg(windows)]
    #[test]
    fn payload_extraction_does_not_restore_the_1980_zip_date() {
        let stage = std::env::temp_dir().join(format!("mk8-payload-time-{}", std::process::id()));
        std::fs::create_dir_all(&stage).unwrap();
        let archive = stage.join("payload.zip");
        std::fs::write(&archive, zip_1980("LICENSE", b"payload")).unwrap();
        super::extract_payload(&archive, &stage).unwrap();
        let file = stage.join("LICENSE");
        assert_eq!(std::fs::read(&file).unwrap(), b"payload");
        // Restoring the 1980 date is what FAT/exFAT refused east of UTC.
        let modified = std::fs::metadata(&file).unwrap().modified().unwrap();
        let age = std::time::SystemTime::now()
            .duration_since(modified)
            .unwrap_or_default();
        assert!(age < std::time::Duration::from_secs(3600), "{modified:?}");
        std::fs::remove_dir_all(stage).unwrap();
    }
}

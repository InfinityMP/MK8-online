use mk8_manifest::{verify, Config, Installation, Result};
pub mod ctgp;
pub mod dlc;
use serde::Serialize;
pub mod avatar;
pub mod mii;
pub mod mii_body;
pub mod mii_composer;
pub mod mii_data;
pub mod mii_native;
pub mod mii_resources;
pub mod save_import;
use std::{
    fs::{self, File},
    io::{Read, Seek, SeekFrom},
    path::Path,
    process::{Child, Command, Stdio},
};

#[derive(Serialize)]
pub struct Check {
    pub name: String,
    pub ok: bool,
    pub detail: String,
}

pub fn executable_architecture(exefs: &Path) -> Result<&'static str> {
    let raw = fs::read(exefs.join("main.npdm")).map_err(|e| format!("NPDM indisponível: {e}"))?;
    npdm_architecture(&raw)
}

fn npdm_architecture(raw: &[u8]) -> Result<&'static str> {
    if raw.len() < 0x80 || &raw[..4] != b"META" {
        return Err("main.npdm inválido ou truncado.".into());
    }
    let offset = u32::from_le_bytes(raw[0x70..0x74].try_into().unwrap()) as usize;
    let size = u32::from_le_bytes(raw[0x74..0x78].try_into().unwrap()) as usize;
    if offset < 0x80
        || size < 0x38
        || offset.checked_add(size).is_none_or(|end| end > raw.len())
        || raw.get(offset..offset + 4) != Some(b"ACI0".as_slice())
    {
        return Err("Seção ACI0 inválida no NPDM.".into());
    }
    let title = u64::from_le_bytes(raw[offset + 0x10..offset + 0x18].try_into().unwrap());
    if title != 0x0100152000022000 {
        return Err(format!(
            "Title ID {title:016X} não corresponde ao MK8 Deluxe."
        ));
    }
    Ok(if raw[0xc] & 1 == 1 {
        "aarch64"
    } else {
        "aarch32"
    })
}

pub fn architecture_check(config: &Config) -> Check {
    let exefs = Path::new(&config.exefs);
    let architecture = if exefs.join("main.npdm").is_file() {
        executable_architecture(exefs)
    } else {
        Err("exefs/main.npdm não encontrado.".into())
    };
    let (ok, detail) = match architecture {
        Ok("aarch64") => (true, "Executável AArch64 reconhecido.".into()),
        Ok(_) => (false, "Este ExeFS é AArch32 (32 bits). O tradutor exige AArch64. Importe o ExeFS de uma atualização de 64 bits do MK8.".into()),
        Err(e) => (false, e),
    };
    Check {
        name: "Arquitetura do executável".into(),
        ok,
        detail,
    }
}

pub fn extracted_version_check(nacp: &Path) -> Check {
    // The NACP display version occupies 16 bytes at 0x3060.
    let mut version = [0; 16];
    let readable = File::open(nacp)
        .and_then(|mut file| {
            file.seek(SeekFrom::Start(0x3060))?;
            file.read_exact(&mut version)
        })
        .is_ok();
    let version = readable
        .then(|| version.split(|byte| *byte == 0).next().unwrap_or_default())
        .and_then(|bytes| std::str::from_utf8(bytes).ok())
        .filter(|version| {
            !version.is_empty() && version.chars().all(|c| c.is_ascii_digit() || c == '.')
        });
    Check {
        name: "Versão do jogo extraído".into(),
        ok: version == Some("4.0.1"),
        detail: match version {
            Some("4.0.1") => "Metadados do MK8 Deluxe 4.0.1 encontrados.".into(),
            Some(version) => format!("Versão {version} detectada. Aplique a atualização 4.0.1 e extraia o jogo novamente."),
            None if !nacp.is_file() => "control.nacp não encontrado na pasta escolhida nem em control/.".into(),
            None => "Não foi possível ler a versão em control.nacp. Extraia o jogo com a atualização 4.0.1 aplicada.".into(),
        },
    }
}

pub fn extracted_game_checks(config: &Config) -> Vec<Check> {
    let romfs_ok = !config.romfs.is_empty() && Path::new(&config.romfs).join("Course").is_dir();
    let mut checks = vec![
        architecture_check(config),
        Check {
            name: "RomFS extraído".into(),
            ok: romfs_ok,
            detail: if romfs_ok {
                "romfs/Course encontrada.".into()
            } else {
                "romfs/Course não encontrada.".into()
            },
        },
        extracted_version_check(Path::new(&config.nacp)),
    ];
    for module in ["main", "sdk", "subsdk0", "main.npdm"] {
        let p = Path::new(&config.exefs).join(module);
        let ok = !config.exefs.is_empty() && p.is_file();
        checks.push(Check {
            name: format!("ExeFS / {module}"),
            ok,
            detail: if ok {
                p.display().to_string()
            } else {
                format!("exefs/{module} não encontrado.")
            },
        });
    }
    checks
}

pub fn inspect(config: &Config) -> Vec<Check> {
    let mut checks = extracted_game_checks(config);
    for (name, raw, directory) in [
        ("Fontes do runtime", &config.upstream, true),
        ("ExeFS", &config.exefs, true),
        ("Metadados NACP", &config.nacp, false),
    ] {
        let p = Path::new(raw);
        let ok = !raw.is_empty() && if directory { p.is_dir() } else { p.is_file() };
        checks.push(Check {
            name: name.into(),
            ok,
            detail: if ok {
                "Encontrado; identidade será validada na preparação.".into()
            } else {
                "Informe um caminho existente.".into()
            },
        });
    }
    let fonts = Path::new(&config.fonts);
    let system_fonts = config.fonts.is_empty();
    let game_fonts = fonts.is_dir();
    checks.push(Check {
        name: "Fontes do jogo".into(),
        ok: system_fonts || game_fonts,
        detail: if system_fonts {
            "Usando as fontes do sistema.".into()
        } else if game_fonts {
            "Encontrado; identidade será validada na preparação.".into()
        } else {
            "Informe um caminho existente.".into()
        },
    });
    checks
}

pub fn validate_installation(install: &Installation, local: &Path) -> Result<()> {
    if install.schema != 2 || install.profile != "mk8d-smm2-qualified" || !install.gameplay_verified
    {
        return Err("Instalação ainda não qualificada para o runtime MK8.".into());
    }
    validate_files(install, local)
}

pub fn validate_candidate(install: &Installation, local: &Path) -> Result<()> {
    if install.schema != 2
        || install.profile != "mk8d-smm2-experimental"
        || install.gameplay_verified
    {
        return Err("Manifesto experimental inválido.".into());
    }
    validate_files(install, local)
}

fn validate_files(install: &Installation, local: &Path) -> Result<()> {
    verify(&install.executable)?;
    for key in ["npdm", "main", "sdk", "subsdk0", "gamelib"] {
        if !install.files.contains_key(key) {
            return Err(format!("Instalação sem {key}"));
        }
    }
    let dlc_disabled = install.dlc_supported && !dlc::enabled(local)?;
    for (name, file) in &install.files {
        // Disabled DLC is not mounted. Its hashes are still required when it is enabled.
        if dlc_disabled
            && matches!(
                name.as_str(),
                "dlc-manifest" | "dlc-contents" | "dlc-version"
            )
        {
            continue;
        }
        verify(file)?;
    }
    let romfs = install.data_root.join("extracted").join("romfs");
    if !romfs.is_dir() {
        // Builds before the hard-link mirror left a junction here, which the launcher's
        // RedirectionTrust mitigation refuses to follow (see toolchain/build.py `mirror`).
        if fs::symlink_metadata(&romfs).is_ok_and(|m| m.file_type().is_symlink()) {
            return Err("RomFS ligado por um atalho que o Windows bloqueia para o launcher. Clique em Preparar novamente.".into());
        }
        return Err("Instalação incompleta: RomFS ausente".into());
    }
    Ok(())
}

pub fn launch(
    install: &Installation,
    local: &Path,
    network: Option<(String, u8)>,
    username: &str,
) -> Result<Child> {
    validate_installation(install, local)?;
    spawn_game(install, local, network, username, false, None)
}

pub fn launch_candidate(
    install: &Installation,
    local: &Path,
    network: Option<(String, u8)>,
    username: &str,
) -> Result<Child> {
    validate_candidate(install, local)?;
    spawn_game(install, local, network, username, false, None)
}

/// Test startup with the installed assets and a separate writable profile.
pub fn launch_mod_probe(
    install: &Installation,
    local: &Path,
    scratch: &Path,
    username: &str,
    nextendo_crash: bool,
) -> Result<Child> {
    spawn_game(
        install,
        local,
        None,
        username,
        nextendo_crash,
        Some(scratch),
    )
}

pub const NEXTENDO_GAME_KEY: &str =
    "770551f13152f3d55370de6c039d3859cff0d39882f27c6c9fc6cfdb327d74b8";

/// The public service is suspended. Keep the existing pinned test path available.
pub fn nextendo_available() -> bool {
    nextendo_test_configured()
}

pub fn nextendo_test_configured() -> bool {
    std::env::var("MK8_NEXTENDO_TEST").as_deref() == Ok("1")
        && ["RECOMP_NEXTENDO_TLS_PIN", "RECOMP_NEXTENDO_ZNC_TLS_PIN"]
            .iter()
            .all(|key| {
                std::env::var(key)
                    .is_ok_and(|v| v.len() == 64 && v.bytes().all(|c| c.is_ascii_hexdigit()))
            })
}

pub fn nextendo_trusted(local: &Path) -> bool {
    nextendo_test_configured()
        || mk8_manifest::load::<String>(&local.join("nextendo-trust.json")).as_deref()
            == Ok(NEXTENDO_GAME_KEY)
}

pub fn trust_nextendo(local: &Path, key: &str) -> Result<()> {
    if key != NEXTENDO_GAME_KEY {
        return Err("Chave de servidor Nextendo desconhecida.".into());
    }
    mk8_manifest::save(&local.join("nextendo-trust.json"), &key)
}

pub fn launch_nextendo(
    install: &Installation,
    local: &Path,
    username: &str,
    candidate: bool,
) -> Result<Child> {
    if !nextendo_available() {
        return Err("Nextendo indisponível.".into());
    }
    if !nextendo_trusted(local) {
        return Err("Confirme a chave do servidor Nextendo no launcher.".into());
    }
    if !install.nextendo_supported && !nextendo_test_configured() {
        return Err("Atualize a build do jogo para usar o Nextendo.".into());
    }
    if candidate {
        validate_candidate(install, local)?;
    } else {
        validate_installation(install, local)?;
    }
    spawn_game(install, local, None, username, true, None)
}

/// Number of previous game logs kept in `logs/` (the current one stays at `game.log`).
pub const GAME_LOG_HISTORY: usize = 10;

/// Vulkan layers the game starts without (Vulkan loader `VK_LOADER_LAYERS_DISABLE`, a comma list with globs).
/// GOG Galaxy's overlay layer was the one layer present only on a machine whose runtime died inside
/// vkCreateDevice before any frame (issue #140); the overlay does not draw over this game anyway. A value the
/// player set themselves is kept as is.
pub const VK_LAYERS_DISABLED: &str = "GalaxyOverlayVkLayer*";

pub fn vk_layers_disabled(current: Option<std::ffi::OsString>) -> Option<&'static str> {
    match current {
        Some(value) if !value.is_empty() => None,
        _ => Some(VK_LAYERS_DISABLED),
    }
}

/// Moves the previous session's `game.log` to `logs/game-<unix time>.log` and keeps the newest
/// [`GAME_LOG_HISTORY`] of them, so a crash report can still be collected after the next launch.
pub fn rotate_game_log(local: &Path) -> Result<()> {
    let current = local.join("game.log");
    let Ok(meta) = fs::metadata(&current) else {
        return Ok(());
    };
    if meta.len() == 0 {
        return Ok(());
    }
    let logs = local.join("logs");
    fs::create_dir_all(&logs).map_err(|e| e.to_string())?;
    let stamp = meta
        .modified()
        .ok()
        .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
        .map_or(0, |d| d.as_secs());
    let mut target = logs.join(format!("game-{stamp}.log"));
    let mut n = 1;
    while target.exists() {
        target = logs.join(format!("game-{stamp}-{n}.log"));
        n += 1;
    }
    fs::rename(&current, &target).map_err(|e| e.to_string())?;
    let mut old: Vec<_> = fs::read_dir(&logs)
        .map_err(|e| e.to_string())?
        .filter_map(|entry| entry.ok().map(|e| e.path()))
        .filter(|p| {
            p.file_name()
                .and_then(|n| n.to_str())
                .is_some_and(|n| n.starts_with("game-") && n.ends_with(".log"))
        })
        .collect();
    // Logs rotated within one clock tick share a modification time; the name's stamp and counter
    // (game-<stamp>.log, then game-<stamp>-<n>.log) still order them, so the oldest goes first.
    old.sort_by_key(|p| {
        let modified = fs::metadata(p).and_then(|m| m.modified()).ok();
        let name = p.file_name().and_then(|n| n.to_str()).unwrap_or("");
        let mut parts = name
            .trim_start_matches("game-")
            .trim_end_matches(".log")
            .splitn(2, '-');
        let stamp = parts
            .next()
            .and_then(|s| s.parse::<u64>().ok())
            .unwrap_or(0);
        let counter = parts
            .next()
            .and_then(|s| s.parse::<u64>().ok())
            .unwrap_or(0);
        (modified, stamp, counter)
    });
    let excess = old.len().saturating_sub(GAME_LOG_HISTORY);
    for path in old.into_iter().take(excess) {
        fs::remove_file(path).map_err(|e| e.to_string())?;
    }
    Ok(())
}

fn spawn_game(
    install: &Installation,
    local: &Path,
    network: Option<(String, u8)>,
    username: &str,
    nextendo: bool,
    probe: Option<&Path>,
) -> Result<Child> {
    let mii_directory = mii_resources::launch_directory(local)?;
    let native_head = mii_native::launch_directory(local, network.is_some() || nextendo)?;
    if native_head.is_some() && mii_directory.is_some() {
        return Err("Desative os recursos MiiModel antes de usar a cabeça convertida.".into());
    }
    mii::read(local)?;
    let dlc_root = dlc::launch_root(local, install)?;
    let pack = if nextendo {
        None
    } else {
        ctgp::launch_overlay(local, install)?
    };
    // Online, the added cups stay off: each machine would decide alone which races are a CTGP cup's (the game sends
    // course IDs, which the added cups borrow), so all play the game's cups and courses with the pack's files.
    let cups = if nextendo {
        String::new()
    } else {
        match network {
            Some(_) => String::new(),
            None => ctgp::launch_cups(local, install)?,
        }
    };
    let writable = probe.unwrap_or(local);
    let saves = writable.join("user-no-mii");
    save_import::recover(writable, save_import::Target::Regular)?;
    if pack.is_some() {
        save_import::recover(writable, save_import::Target::Ctgp)?;
    }
    fs::create_dir_all(&saves).map_err(|e| e.to_string())?;
    // The CTGP pack keeps its own saves (records and ghosts of its courses), seeded once from the regular ones.
    let save_dir = match &pack {
        Some(_) => ctgp::save_folder(&saves)?,
        None => save_import::Target::Regular.folder(&saves),
    };
    if probe.is_none() {
        rotate_game_log(writable)?;
    }
    let log = fs::File::create(writable.join("game.log")).map_err(|e| e.to_string())?;
    let mut cmd = Command::new(&install.executable.path);
    let nextendo = nextendo && probe.is_none();
    cmd.env_remove("MK8_NEXTENDO_COMMUNITY");
    cmd.env("MK8_NEXTENDO_TEST", if nextendo { "1" } else { "0" });
    if nextendo {
        cmd.arg("--nextendo-login-play").env_remove("MK8_AUTO_LAN");
        if !nextendo_test_configured() {
            use std::net::ToSocketAddrs;
            for (key, host) in [
                ("RECOMP_NEXTENDO_SERVER", "nex.nextendo.network"),
                ("RECOMP_NEXTENDO_NAT", "nat.nextendo.network"),
            ] {
                let ip = (host, 443)
                    .to_socket_addrs()
                    .map_err(|e| format!("Nextendo DNS ({host}): {e}"))?
                    .find(|addr| addr.is_ipv4())
                    .ok_or_else(|| format!("Nextendo DNS ({host}): IPv4 indisponível."))?;
                cmd.env(key, ip.ip().to_string());
            }
            for key in [
                "RECOMP_NEXTENDO_API",
                "RECOMP_NEXTENDO_ZNC_TLS_PIN",
                "RECOMP_NET_HOSTS",
                "RECOMP_NET_BACKEND",
                "RECOMP_NET_NO_PROBE",
                "RECOMP_NET_ID_TOKEN_FILE",
                "RECOMP_NET_NEX_TOKEN_FILE",
                "RECOMP_NET_TEST_SERVER",
            ] {
                cmd.env_remove(key);
            }
            cmd.env("MK8_NEXTENDO_COMMUNITY", "1")
                .env("RECOMP_NEXTENDO_TLS_PIN", NEXTENDO_GAME_KEY);
        }
    }
    // The runtime uses LARECOMP_DATA_ROOT as cwd; keep saves out of versioned builds.
    cmd.current_dir(&saves)
        // Steam's launcher-side SDK installs SDL device exclusion lists for Steam Input.
        // The separate MK8 runtime reads native SDL controllers and does not initialize
        // Steam Input, so those lists can hide its physical XInput controller entirely.
        .env("SDL_GAMECONTROLLER_IGNORE_DEVICES", "")
        .env("SDL_GAMECONTROLLER_IGNORE_DEVICES_EXCEPT", "")
        .env("MK8_EXPERIMENTAL_NO_MII", "1")
        .env("RECOMP_USER_NAME", username)
        .env("MK8_ROOM_MENU_SIGNAL", writable.join("open-rooms"))
        .env("MK8_HANG_REPORT_SIGNAL", writable.join("hang-request"))
        .env("LARECOMP_DATA_ROOT", &saves)
        .env("LARECOMP_SAVE_DIR", &save_dir)
        .env("LARECOMP_GAME_LIB", &install.files["gamelib"].path)
        .env(
            "MK8_DLC_ROOT",
            dlc_root.as_deref().unwrap_or_else(|| Path::new("")),
        )
        .env(
            "MK8_ROMFS_OVERLAY",
            pack.as_deref().unwrap_or_else(|| Path::new("")),
        )
        .env("MK8_CUPS_EXTRA", &cups)
        .arg(install.data_root.join("extracted"))
        .stdin(Stdio::null())
        .stdout(Stdio::from(log.try_clone().map_err(|e| e.to_string())?))
        .stderr(Stdio::from(log));
    if let Some(layers) = vk_layers_disabled(std::env::var_os("VK_LOADER_LAYERS_DISABLE")) {
        cmd.env("VK_LOADER_LAYERS_DISABLE", layers);
    }
    #[cfg(windows)]
    cmd.env(
        "SDL_VULKAN_LIBRARY",
        install
            .executable
            .path
            .parent()
            .ok_or("Pasta do runtime ausente")?
            .join("vulkan-1.dll"),
    );
    for env in [
        "MK8_MII_PROFILE_PATH",
        "MK8_MII_ID",
        "MK8_MII_NAME",
        "MK8_MII_COLOR",
        "MK8_MII_GENDER",
        "MK8_MII_FACE",
        "NX_LAN_RELAY",
        "NX_LAN_ROOM",
        "NX_LAN_SLOT",
        "LARECOMP_LAN_RELAY",
        "LARECOMP_LAN_ROOM",
        "LARECOMP_LAN_SLOT",
    ] {
        cmd.env_remove(env);
    }
    if let Some((addr, slot)) = network {
        cmd.env("LARECOMP_LAN_RELAY", addr)
            .env("LARECOMP_LAN_ROOM", "MK8ONLINE")
            .env("LARECOMP_LAN_SLOT", slot.to_string());
    }
    mii::configure(&mut cmd, local)?;
    mii_native::configure_command(&mut cmd, native_head.as_deref())?;
    cmd.env_remove("MK8_MII_RESOURCE_DIR");
    if let Some(directory) = mii_directory {
        cmd.env("MK8_MII_RESOURCE_DIR", directory)
            .env("MK8_EXPERIMENTAL_NO_MII", "0");
    }
    cmd.env("MK8_MII_MENU_SIGNAL", writable.join("open-miis"));
    if let Some(scratch) = probe {
        for (name, _) in std::env::vars_os() {
            if name.to_str().is_some_and(|name| {
                ["LARECOMP_", "RECOMP_", "MK8_AUTO_", "MK8_NEXTENDO_"]
                    .iter()
                    .any(|prefix| name.starts_with(prefix))
            }) && !matches!(
                name.to_str(),
                Some(
                    "LARECOMP_GAME_LIB"
                        | "LARECOMP_DATA_ROOT"
                        | "LARECOMP_SAVE_DIR"
                        | "RECOMP_USER_NAME"
                        | "MK8_NEXTENDO_TEST"
                )
            ) {
                cmd.env_remove(name);
            }
        }
        cmd.env("LARECOMP_HIDDEN", "1")
            .env("LARECOMP_WINDOW", "1280x720")
            .env("LARECOMP_WINDOW_SHOT", "360")
            .env("LARECOMP_SHOT_PATH", scratch.join("title.png"))
            .env("LARECOMP_EXIT_AFTER_SHOT", "1");
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        // DETACHED_PROCESS: no console at all. CREATE_NO_WINDOW gave the runtime a hidden console of its own, and
        // the runtime (platform/windows.c log_to_file_without_console) then sent stdout/stderr to mk8drecomp.log
        // beside the exe instead of game.log: every session's game.log, and the logs in Support reports, were empty.
        cmd.creation_flags(0x0000_0008);
    }
    cmd.spawn().map_err(|e| {
        format!(
            "spawn runtime (executable={:?}, cwd={:?}): {e}",
            install.executable.path, saves
        )
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn an_unset_font_path_passes_the_install_check() {
        let check_fonts = |config: &Config| {
            inspect(config)
                .into_iter()
                .find(|check| check.name == "Fontes do jogo")
                .unwrap()
        };
        let mut config = Config::default();
        assert!(check_fonts(&config).ok);
        let root = std::env::temp_dir();
        config.fonts = root.to_string_lossy().into_owned();
        assert!(check_fonts(&config).ok);
        config.fonts = root
            .join(format!("mk8-fonts-missing-{}", std::process::id()))
            .to_string_lossy()
            .into_owned();
        assert!(!check_fonts(&config).ok);
    }

    #[test]
    fn overlay_layers_are_disabled_unless_the_player_chose() {
        assert_eq!(vk_layers_disabled(None), Some("GalaxyOverlayVkLayer*"));
        assert_eq!(
            vk_layers_disabled(Some("".into())),
            Some("GalaxyOverlayVkLayer*")
        );
        assert_eq!(vk_layers_disabled(Some("~implicit~".into())), None);
    }
    #[test]
    fn game_log_rotation_keeps_a_bounded_history() {
        let root = std::env::temp_dir().join(format!("mk8-logs-{}", std::process::id()));
        fs::create_dir_all(&root).unwrap();
        rotate_game_log(&root).unwrap(); // nothing to rotate yet
        fs::write(root.join("game.log"), b"").unwrap();
        rotate_game_log(&root).unwrap(); // an empty log is not history
        assert!(!root.join("logs").exists());
        for i in 0..GAME_LOG_HISTORY + 3 {
            fs::write(root.join("game.log"), format!("session {i}")).unwrap();
            rotate_game_log(&root).unwrap();
            assert!(!root.join("game.log").exists());
        }
        let kept: Vec<String> = fs::read_dir(root.join("logs"))
            .unwrap()
            .map(|e| fs::read_to_string(e.unwrap().path()).unwrap())
            .collect();
        assert_eq!(kept.len(), GAME_LOG_HISTORY);
        assert!(kept.contains(&format!("session {}", GAME_LOG_HISTORY + 2)));
        assert!(!kept.contains(&"session 0".to_string()));
        fs::remove_dir_all(root).unwrap();
    }
    #[test]
    fn experimental_build_never_passes_qualified_gate_and_checks_hashes() {
        let root = std::env::temp_dir().join(format!("mk8-candidate-{}", std::process::id()));
        fs::create_dir_all(root.join("extracted/romfs")).unwrap();
        let path = root.join("fixture");
        fs::write(&path, b"authored test fixture").unwrap();
        let file = mk8_manifest::hash_file(&path).unwrap();
        let mut install = Installation {
            schema: 2,
            identity: "fixture".into(),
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
        assert!(validate_candidate(&install, &root).is_ok());
        assert!(validate_installation(&install, &root).is_err());
        install.gameplay_verified = true;
        assert!(validate_candidate(&install, &root).is_err());
        install.gameplay_verified = false;
        fs::write(&path, b"corrupted").unwrap();
        assert!(validate_candidate(&install, &root).is_err());
        fs::remove_dir_all(root).unwrap();
    }
    #[test]
    fn npdm_rejects_wrong_title_and_distinguishes_architectures() {
        let mut raw = vec![0u8; 0xc0];
        raw[..4].copy_from_slice(b"META");
        raw[0x70..0x74].copy_from_slice(&0x80u32.to_le_bytes());
        raw[0x74..0x78].copy_from_slice(&0x40u32.to_le_bytes());
        raw[0x80..0x84].copy_from_slice(b"ACI0");
        raw[0x90..0x98].copy_from_slice(&0x0100152000022000u64.to_le_bytes());
        assert_eq!(npdm_architecture(&raw).unwrap(), "aarch32");
        raw[0xc] = 1;
        assert_eq!(npdm_architecture(&raw).unwrap(), "aarch64");
        raw[0x90] = 1;
        assert!(npdm_architecture(&raw).is_err());
        raw[0x70..0x74].copy_from_slice(&u32::MAX.to_le_bytes());
        assert!(npdm_architecture(&raw).is_err());
    }

    #[test]
    fn extracted_version_requires_complete_401_metadata() {
        let root =
            std::env::temp_dir().join(format!("mk8-extracted-version-{}", std::process::id()));
        fs::create_dir_all(&root).unwrap();
        let nacp = root.join("control.nacp");
        let mut raw = vec![0; 0x3070];
        raw[0x3060..0x3065].copy_from_slice(b"1.0.0");
        fs::write(&nacp, &raw).unwrap();
        assert!(!extracted_version_check(&nacp).ok);
        raw[0x3060..0x3065].copy_from_slice(b"4.0.1");
        fs::write(&nacp, &raw[..0x3065]).unwrap();
        assert!(!extracted_version_check(&nacp).ok);
        fs::write(&nacp, &raw).unwrap();
        assert!(extracted_version_check(&nacp).ok);
        fs::remove_file(&nacp).unwrap();
        assert!(!extracted_version_check(&nacp).ok);
        fs::remove_dir(root).unwrap();
    }
}

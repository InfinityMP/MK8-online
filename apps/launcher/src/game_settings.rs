use mk8_manifest::Result;
use serde_json::{json, Map, Value};
use std::{
    fs,
    io::Write,
    path::{Path, PathBuf},
};

fn schema() -> Value {
    serde_json::from_str(include_str!("../game-settings.json")).expect("esquema de configurações")
}

fn path(local: &Path) -> Result<PathBuf> {
    let path = local.join("user-no-mii/mk8d.ini");
    for parent in path.ancestors() {
        match fs::symlink_metadata(parent) {
            Ok(meta) => {
                #[cfg(windows)]
                let linked = {
                    use std::os::windows::fs::MetadataExt;
                    meta.file_attributes() & 0x400 != 0
                };
                #[cfg(not(windows))]
                let linked = meta.file_type().is_symlink();
                if linked {
                    return Err("Configurações: caminho com link recusado.".into());
                }
            }
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => (),
            Err(error) => return Err(error.to_string()),
        }
    }
    Ok(path)
}

fn contents(path: &Path) -> Result<String> {
    match fs::metadata(path) {
        Ok(meta) if meta.len() > 1024 * 1024 => {
            return Err("Arquivo de configurações excede o limite.".into())
        }
        Ok(_) => (),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(String::new()),
        Err(error) => return Err(error.to_string()),
    }
    fs::read_to_string(path).map_err(|e| e.to_string())
}

fn entry(line: &str) -> Option<(&str, &str)> {
    let line = line.trim();
    if line.starts_with(['#', ';']) {
        return None;
    }
    line.split_once('=')
        .map(|(key, value)| (key.trim(), value.trim()))
}

fn fields(schema: &Value) -> impl Iterator<Item = &Value> {
    schema["groups"]
        .as_array()
        .into_iter()
        .flatten()
        .flat_map(|group| group["fields"].as_array().into_iter().flatten())
}

fn valid_camera_distance(value: &str) -> bool {
    value.bytes().all(|c| c.is_ascii_digit())
        && value.parse::<u8>().is_ok_and(|n| (75..=150).contains(&n))
}

fn rumble_percent(value: &str) -> Option<u8> {
    if !value.bytes().all(|c| c.is_ascii_digit()) {
        return None;
    }
    value.parse::<u8>().ok().filter(|percent| *percent <= 100)
}

fn valid_stick_deadzone(value: &str) -> bool {
    value.bytes().all(|c| c.is_ascii_digit()) && value.parse::<u8>().is_ok_and(|n| n <= 50)
}

fn valid(schema: &Value, field: &Value, value: &str) -> bool {
    match field["kind"].as_str() {
        Some("bool") => matches!(value, "0" | "1"),
        Some("camera_distance") => valid_camera_distance(value),
        Some("percentage") => rumble_percent(value).is_some(),
        Some("stick_deadzone") => valid_stick_deadzone(value),
        Some("volume") => value
            .parse::<f64>()
            .is_ok_and(|n| n.is_finite() && (0.0..=2.0).contains(&n)),
        Some("select") => field
            .get("options")
            .unwrap_or(&schema["choices"][field["choices"].as_str().unwrap_or("")])
            .as_array()
            .is_some_and(|options| options.iter().any(|option| option[0] == value)),
        _ => false,
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum MenuBuild {
    Legacy { has_layout: bool },
    SharedThemeIni,
    NativePalettes,
}

impl From<&mk8_manifest::Installation> for MenuBuild {
    fn from(build: &mk8_manifest::Installation) -> Self {
        if build.native_menu_palettes {
            Self::NativePalettes
        } else if build.menu_themes_supported {
            Self::SharedThemeIni
        } else {
            Self::Legacy {
                has_layout: build.files.contains_key("settings-layout"),
            }
        }
    }
}

fn native_variant(theme: &str) -> bool {
    matches!(theme, "Neon" | "Glacier" | "Ember")
}

pub fn read(local: &Path, _build: MenuBuild) -> Result<Value> {
    let mut schema = schema();
    let mut values: Map<String, Value> = fields(&schema)
        .map(|field| {
            (
                field["key"].as_str().unwrap().into(),
                field["default"].clone(),
            )
        })
        .collect();
    if std::env::var("MK8_SPLITSCREEN_60FPS").as_deref() == Ok("1") {
        values.insert("split_screen_60fps".into(), json!("1"));
    }
    if std::env::var("MK8_EIGHT_PLAYERS").is_ok_and(|value| !value.is_empty() && value != "0") {
        values.insert("eight_players".into(), json!("1"));
    }
    let mut legacy_vibration = None;
    let mut rumble = None;
    let mut has_rumble = false;
    for line in contents(&path(local)?)?.lines() {
        if let Some((key, value)) = entry(line) {
            if key == "controller_vibration" {
                legacy_vibration = Some(if value == "0" { 0 } else { 100 });
            } else if key == "rumble_intensity" {
                has_rumble = true;
                rumble = rumble_percent(value);
            } else if let Some(slot) = values.get_mut(key) {
                let value = if matches!(
                    key,
                    "split_screen_60fps"
                        | "dualsense_hd"
                        | "eight_players"
                        | "frame_skipping"
                        | "parallel_record"
                        | "prefetch_thread"
                        | "chunk_submit"
                        | "occlusion_visible"
                        | "occlusion_known"
                ) && value != "1"
                {
                    "0"
                } else if (key == "bloom" || key == "course_music") && value != "0" {
                    "1"
                } else {
                    value
                };
                *slot = Value::String(value.into());
            }
        }
    }
    // A user-selected intensity (including mute) takes priority over both device defaults.
    let automatic = !has_rumble && legacy_vibration.is_none();
    schema["rumble_automatic"] = json!(automatic);
    schema["dualsense_default"] = json!("50");
    if let Some(percent) = rumble.or(legacy_vibration) {
        values.insert("rumble_intensity".into(), json!(percent.to_string()));
    } else if automatic && cfg!(windows) && values["dualsense_hd"] == "1" {
        values.insert(
            "rumble_intensity".into(),
            schema["dualsense_default"].clone(),
        );
    }
    if !values["theme"].as_str().is_some_and(native_variant) {
        values.insert("theme".into(), json!("Native"));
    }
    if values["resolution"] == "67%" {
        values["resolution"] = json!("75%");
    }
    // (#311) The runtime reads only these levels; anything else is the game's own anisotropy.
    if !matches!(
        values["anisotropy"].as_str(),
        Some("0" | "2" | "4" | "8" | "16")
    ) {
        values.insert("anisotropy".into(), json!("0"));
    }
    if !values["camera_distance"]
        .as_str()
        .is_some_and(valid_camera_distance)
    {
        values.insert("camera_distance".into(), json!("100"));
    }
    if !values["stick_deadzone"]
        .as_str()
        .is_some_and(valid_stick_deadzone)
    {
        values.insert("stick_deadzone".into(), json!("10"));
    }
    schema["values"] = Value::Object(values);
    Ok(schema)
}

pub fn configure_eight_players(local: &Path, build: MenuBuild) -> Result<()> {
    let settings = read(local, build)?;
    if settings["values"]["eight_players"].as_str() == Some("1") {
        std::env::set_var("MK8_EIGHT_PLAYERS", "1");
    } else {
        std::env::remove_var("MK8_EIGHT_PLAYERS");
    }
    // Eight-player performance work, forced on for any player count. Off leaves the runtime's own default
    // (on with 5-8 players).
    for (key, variable, on) in EXPERIMENTAL_ENV {
        if settings["values"][key].as_str() == Some("1") {
            std::env::set_var(variable, on);
        } else {
            std::env::remove_var(variable);
        }
    }
    Ok(())
}

/// Experimental settings and the game environment variable each one forces on.
pub const EXPERIMENTAL_ENV: [(&str, &str, &str); 5] = [
    ("parallel_record", "MK8_PARALLEL_RECORD", "1"),
    ("prefetch_thread", "MK8_PREFETCH_THREAD", "1"),
    ("chunk_submit", "MK8_SUBMIT_DRAWS", "300"),
    ("occlusion_visible", "MK8_OCCL_VISIBLE", "1"),
    ("occlusion_known", "MK8_OCCL_KNOWN", "1"),
];

pub fn write(local: &Path, patch: &Value, build: MenuBuild) -> Result<()> {
    let patch = patch.as_object().ok_or("Configurações inválidas.")?;
    let schema = schema();
    for (key, value) in patch {
        let field = fields(&schema)
            .find(|field| field["key"] == *key)
            .ok_or("Opção de configuração desconhecida.")?;
        if !value
            .as_str()
            .is_some_and(|value| valid(&schema, field, value))
        {
            return Err(format!("Valor inválido para {key}."));
        }
    }
    if patch.is_empty() {
        return Ok(());
    }
    if patch
        .get("theme")
        .and_then(Value::as_str)
        .is_some_and(native_variant)
        && build != MenuBuild::NativePalettes
    {
        return Err(UPDATE_FOR_PALETTES.into());
    }
    if let MenuBuild::Legacy { has_layout } = build {
        if patch.contains_key("theme") {
            if !has_layout {
                return Err(UPDATE_FOR_NATIVE.into());
            }
            configure_legacy_native(local)?;
            let mut other = patch.clone();
            other.remove("theme");
            if other.is_empty() {
                return Ok(());
            }
            return write_ini(local, &other);
        }
        return write_ini(local, patch);
    }
    migrate_theme(local)?;
    write_ini(local, patch)
}

fn configure_legacy_native(local: &Path) -> Result<()> {
    let mut prefs = crate::debug_options::read(local)?;
    if prefs.legacy_native != Some(true) {
        prefs.legacy_native = Some(true);
        crate::debug_options::write(local, &prefs)?;
    }
    Ok(())
}

fn migrate_theme(local: &Path) -> Result<()> {
    let mut options = crate::debug_options::read(local)?;
    let stored = ini_theme(local)?;
    if stored != "Native"
        && !native_variant(&stored)
        && (!stored.is_empty() || options.legacy_native.is_some())
    {
        write_ini(local, json!({"theme":"Native"}).as_object().unwrap())?;
    }
    if options.legacy_native.take().is_some() {
        crate::debug_options::write(local, &options)?;
    }
    Ok(())
}

const UPDATE_FOR_NATIVE: &str = "Atualize a build do jogo para usar o tema Nativo do menu.";
const UPDATE_FOR_PALETTES: &str = "Atualize a build do jogo para usar as novas cores do menu.";

fn ini_theme(local: &Path) -> Result<String> {
    Ok(contents(&path(local)?)?
        .lines()
        .rev()
        .filter_map(entry)
        .find(|(k, _)| *k == "theme")
        .map_or("", |(_, value)| value)
        .to_owned())
}

pub fn configure_menu(local: &Path, build: MenuBuild) -> Result<bool> {
    std::env::remove_var("MK8_SETTINGS_EXPERIMENT");
    if build != MenuBuild::NativePalettes && native_variant(&ini_theme(local)?) {
        return Err(UPDATE_FOR_PALETTES.into());
    }
    if let MenuBuild::Legacy { has_layout } = build {
        if has_layout {
            configure_legacy_native(local)?;
            std::env::set_var("MK8_SETTINGS_EXPERIMENT", "1");
        }
        return Ok(has_layout);
    }
    // Earlier shared-INI builds default to the old overlay when no theme is saved.
    if build == MenuBuild::SharedThemeIni && ini_theme(local)?.is_empty() {
        write_ini(local, json!({"theme":"Native"}).as_object().unwrap())?;
    }
    migrate_theme(local)?;
    Ok(true)
}

fn write_ini(local: &Path, patch: &Map<String, Value>) -> Result<()> {
    // A runtime with the old toggle can still honor a muted slider.
    let compatible = patch.get("rumble_intensity").map(|intensity| {
        let mut patch = patch.clone();
        let muted = intensity.as_str().and_then(rumble_percent) == Some(0);
        patch.insert(
            "controller_vibration".into(),
            json!(if muted { "0" } else { "1" }),
        );
        patch
    });
    let patch = compatible.as_ref().unwrap_or(patch);
    let path = path(local)?;
    let original = contents(&path)?;
    let newline = if original.contains("\r\n") {
        "\r\n"
    } else {
        "\n"
    };
    let mut pending = patch.clone();
    let mut output = String::new();
    for line in original.split_inclusive('\n') {
        if let Some((key, _)) = entry(line) {
            if let Some(value) = patch.get(key) {
                output.push_str(&format!("{key} = {}{newline}", value.as_str().unwrap()));
                pending.remove(key);
                continue;
            }
        }
        output.push_str(line);
    }
    if !pending.is_empty() && !output.is_empty() && !output.ends_with('\n') {
        output.push_str(newline);
    }
    for (key, value) in pending {
        output.push_str(&format!("{key} = {}{newline}", value.as_str().unwrap()));
    }
    fs::create_dir_all(path.parent().unwrap()).map_err(|e| e.to_string())?;
    let stamp = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_err(|e| e.to_string())?
        .as_nanos();
    let temp = path.with_extension(format!("ini.{}.{stamp}.tmp", std::process::id()));
    let mut file = fs::OpenOptions::new()
        .create_new(true)
        .write(true)
        .open(&temp)
        .map_err(|e| e.to_string())?;
    file.write_all(output.as_bytes())
        .and_then(|_| file.sync_all())
        .map_err(|e| e.to_string())?;
    drop(file);
    fs::rename(temp, path).map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    /// Tests that set or read the game's environment variables run one at a time: the test
    /// harness runs tests on parallel threads, and they share one process environment.
    static ENV_LOCK: std::sync::Mutex<()> = std::sync::Mutex::new(());

    fn env_lock() -> std::sync::MutexGuard<'static, ()> {
        ENV_LOCK
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    fn write(local: &Path, patch: &Value) -> Result<()> {
        super::write(local, patch, MenuBuild::NativePalettes)
    }

    fn read(local: &Path) -> Result<Value> {
        super::read(local, MenuBuild::NativePalettes)
    }

    #[test]
    fn native_is_the_default_and_retired_styles_migrate_without_touching_other_settings() {
        let local =
            std::env::temp_dir().join(format!("mk8-native-palettes-{}", std::process::id()));
        let user = local.join("user-no-mii");
        fs::create_dir_all(&user).unwrap();
        let ini = user.join("mk8d.ini");
        assert_eq!(read(&local).unwrap()["values"]["theme"], "Native");
        assert!(!ini.exists());
        for stored in ["Default", "NES", "SimpleLight", "NESLight", "unknown", ""] {
            let original = format!("# keep\r\ntheme = {stored}\r\nvolume = 1.50\r\n");
            fs::write(&ini, &original).unwrap();
            fs::write(
                local.join("debug-options.json"),
                r#"{"graphics_capture":true,"audio_recording":false,"native_settings":false}"#,
            )
            .unwrap();
            assert_eq!(read(&local).unwrap()["values"]["theme"], "Native");
            assert_eq!(fs::read_to_string(&ini).unwrap(), original);
            configure_menu(&local, MenuBuild::NativePalettes).unwrap();
            assert_eq!(
                fs::read_to_string(&ini).unwrap(),
                "# keep\r\ntheme = Native\r\nvolume = 1.50\r\n"
            );
            assert!(crate::debug_options::read(&local).unwrap().graphics_capture);
        }
        for theme in ["Neon", "Glacier", "Ember"] {
            write(&local, &json!({"theme":theme})).unwrap();
            assert_eq!(read(&local).unwrap()["values"]["theme"], theme);
            let saved = fs::read(&ini).unwrap();
            for old in [
                MenuBuild::SharedThemeIni,
                MenuBuild::Legacy { has_layout: true },
            ] {
                assert_eq!(
                    super::write(&local, &json!({"theme":theme}), old).unwrap_err(),
                    UPDATE_FOR_PALETTES
                );
                assert_eq!(
                    configure_menu(&local, old).unwrap_err(),
                    UPDATE_FOR_PALETTES
                );
                assert_eq!(fs::read(&ini).unwrap(), saved);
            }
        }
        fs::remove_dir_all(local).unwrap();
    }

    #[test]
    fn retired_theme_migration_retries_after_a_failed_preferences_write() {
        let local = std::env::temp_dir().join(format!("mk8-palette-retry-{}", std::process::id()));
        fs::create_dir_all(local.join("user-no-mii")).unwrap();
        let ini = local.join("user-no-mii/mk8d.ini");
        fs::write(&ini, "# keep\ntheme = NES\n").unwrap();
        fs::write(
            local.join("debug-options.json"),
            r#"{"graphics_capture":true,"audio_recording":false,"native_settings":true}"#,
        )
        .unwrap();
        let blocked = local.join("debug-options.json.new");
        fs::create_dir(&blocked).unwrap();
        assert!(write(&local, &json!({"theme":"Glacier"})).is_err());
        fs::remove_dir(blocked).unwrap();
        write(&local, &json!({"theme":"Glacier"})).unwrap();
        assert_eq!(
            fs::read_to_string(&ini).unwrap(),
            "# keep\ntheme = Glacier\n"
        );
        let prefs = crate::debug_options::read(&local).unwrap();
        assert!(prefs.graphics_capture && prefs.legacy_native.is_none());
        fs::remove_dir_all(local).unwrap();
    }

    #[test]
    fn camera_distance_accepts_custom_percentages_and_preserves_invalid_ini_on_read() {
        let local =
            std::env::temp_dir().join(format!("mk8-camera-distance-{}", std::process::id()));
        let ini = local.join("user-no-mii/mk8d.ini");
        let key = "camera_distance";
        assert_eq!(read(&local).unwrap()["values"][key], "100");
        for value in ["75", "117", "150"] {
            write(&local, &json!({"camera_distance": value})).unwrap();
            assert_eq!(read(&local).unwrap()["values"][key], value);
        }
        for value in ["74", "151", "117.5", "", "NaN", "100\nvolume = 1"] {
            assert!(write(&local, &json!({"camera_distance": value})).is_err());
            assert_eq!(fs::read_to_string(&ini).unwrap(), "camera_distance = 150\n");
        }
        let invalid = "camera_distance = 999\nvolume = 0.75\n";
        fs::write(&ini, invalid).unwrap();
        let values = read(&local).unwrap();
        assert_eq!(values["values"][key], "100");
        assert_eq!(values["values"]["volume"], "0.75");
        assert_eq!(fs::read_to_string(&ini).unwrap(), invalid);
        fs::remove_dir_all(local).unwrap();
    }

    #[test]
    fn stick_deadzone_accepts_whole_percentages_and_defaults_to_ten() {
        let local = std::env::temp_dir().join(format!("mk8-stick-deadzone-{}", std::process::id()));
        let ini = local.join("user-no-mii/mk8d.ini");
        let key = "stick_deadzone";
        assert_eq!(read(&local).unwrap()["values"][key], "10");
        for value in ["0", "17", "50"] {
            write(&local, &json!({"stick_deadzone": value})).unwrap();
            assert_eq!(read(&local).unwrap()["values"][key], value);
        }
        for value in ["-1", "51", "17.5", "+3", ""] {
            assert!(write(&local, &json!({"stick_deadzone": value})).is_err());
            assert_eq!(read(&local).unwrap()["values"][key], "50");
        }
        let invalid = "stick_deadzone = 999\n";
        fs::write(&ini, invalid).unwrap();
        assert_eq!(read(&local).unwrap()["values"][key], "10");
        assert_eq!(fs::read_to_string(&ini).unwrap(), invalid);
        fs::remove_dir_all(local).unwrap();
    }

    #[test]
    fn eight_players_round_trips_and_controls_the_game_environment() {
        let _env = env_lock();
        let local = std::env::temp_dir().join(format!("mk8-eight-players-{}", std::process::id()));
        let original_env = std::env::var_os("MK8_EIGHT_PLAYERS");
        std::env::remove_var("MK8_EIGHT_PLAYERS");
        assert_eq!(read(&local).unwrap()["values"]["eight_players"], "0");
        std::env::set_var("MK8_EIGHT_PLAYERS", "1");
        assert_eq!(read(&local).unwrap()["values"]["eight_players"], "1");
        write(&local, &json!({"eight_players":"0"})).unwrap();
        configure_eight_players(&local, MenuBuild::NativePalettes).unwrap();
        assert_eq!(std::env::var_os("MK8_EIGHT_PLAYERS"), None);
        write(&local, &json!({"eight_players":"1"})).unwrap();
        assert_eq!(read(&local).unwrap()["values"]["eight_players"], "1");
        configure_eight_players(&local, MenuBuild::NativePalettes).unwrap();
        assert_eq!(std::env::var("MK8_EIGHT_PLAYERS").as_deref(), Ok("1"));
        assert!(write(&local, &json!({"eight_players":"2"})).is_err());
        let ini = local.join("user-no-mii/mk8d.ini");
        fs::write(&ini, "eight_players = invalid\n").unwrap();
        assert_eq!(read(&local).unwrap()["values"]["eight_players"], "0");
        configure_eight_players(&local, MenuBuild::NativePalettes).unwrap();
        assert_eq!(std::env::var_os("MK8_EIGHT_PLAYERS"), None);
        match original_env {
            Some(value) => std::env::set_var("MK8_EIGHT_PLAYERS", value),
            None => std::env::remove_var("MK8_EIGHT_PLAYERS"),
        }
        fs::remove_dir_all(local).unwrap();
    }

    #[test]
    fn experimental_performance_settings_force_their_environment() {
        let _env = env_lock();
        let local = std::env::temp_dir().join(format!("mk8-experimental-{}", std::process::id()));
        let originals: Vec<_> = EXPERIMENTAL_ENV
            .iter()
            .map(|(_, var, _)| std::env::var_os(var))
            .collect();
        for (key, variable, on) in EXPERIMENTAL_ENV {
            assert_eq!(read(&local).unwrap()["values"][key], "0");
            write(&local, &json!({key: "1"})).unwrap();
            assert_eq!(read(&local).unwrap()["values"][key], "1");
            configure_eight_players(&local, MenuBuild::NativePalettes).unwrap();
            assert_eq!(std::env::var(variable).as_deref(), Ok(on));
            write(&local, &json!({key: "0"})).unwrap();
            configure_eight_players(&local, MenuBuild::NativePalettes).unwrap();
            assert_eq!(std::env::var_os(variable), None);
            assert!(write(&local, &json!({key: "2"})).is_err());
        }
        for ((_, variable, _), value) in EXPERIMENTAL_ENV.iter().zip(originals) {
            match value {
                Some(value) => std::env::set_var(variable, value),
                None => std::env::remove_var(variable),
            }
        }
        fs::remove_dir_all(local).unwrap();
    }

    #[test]
    fn split_screen_rate_uses_an_explicit_ini_value_before_the_environment_default() {
        let _env = env_lock();
        let local = std::env::temp_dir().join(format!("mk8-split-rate-{}", std::process::id()));
        let ini = local.join("user-no-mii/mk8d.ini");
        let env_default = if std::env::var("MK8_SPLITSCREEN_60FPS").as_deref() == Ok("1") {
            "1"
        } else {
            "0"
        };
        assert_eq!(
            read(&local).unwrap()["values"]["split_screen_60fps"],
            env_default
        );
        fs::create_dir_all(ini.parent().unwrap()).unwrap();
        let original = "other_setting = keep\nsplit_screen_60fps = invalid\n";
        fs::write(&ini, original).unwrap();
        assert_eq!(read(&local).unwrap()["values"]["split_screen_60fps"], "0");
        assert!(write(&local, &json!({"split_screen_60fps":"2"})).is_err());
        assert_eq!(fs::read_to_string(&ini).unwrap(), original);
        for value in ["1", "0"] {
            write(&local, &json!({"split_screen_60fps":value})).unwrap();
            assert_eq!(read(&local).unwrap()["values"]["split_screen_60fps"], value);
            assert!(fs::read_to_string(&ini)
                .unwrap()
                .contains("other_setting = keep"));
        }
        fs::remove_dir_all(local).unwrap();
    }

    #[cfg(windows)]
    #[test]
    fn usb_default_follows_mode_until_the_slider_is_set() {
        let local = std::env::temp_dir().join(format!("mk8-usb-default-{}", std::process::id()));
        let ini = path(&local).unwrap();
        fs::create_dir_all(ini.parent().unwrap()).unwrap();
        fs::write(&ini, "dualsense_hd = 1x\n").unwrap();
        assert_eq!(read(&local).unwrap()["values"]["dualsense_hd"], "0");
        for (mode, expected) in [("1", "50"), ("0", "25"), ("1", "50")] {
            write(&local, &json!({"dualsense_hd":mode})).unwrap();
            let schema = read(&local).unwrap();
            assert_eq!(schema["rumble_automatic"], true);
            assert_eq!(schema["values"]["rumble_intensity"], expected);
        }
        for saved in ["25", "0", "37", "100"] {
            write(
                &local,
                &json!({"dualsense_hd":"0","rumble_intensity":saved}),
            )
            .unwrap();
            write(&local, &json!({"dualsense_hd":"1"})).unwrap();
            let schema = read(&local).unwrap();
            assert_eq!(schema["rumble_automatic"], false);
            assert_eq!(schema["values"]["rumble_intensity"], saved);
        }
        fs::remove_dir_all(local).unwrap();
    }

    #[test]
    fn rumble_migrates_the_toggle_and_persists_a_valid_percentage() {
        let local = std::env::temp_dir().join(format!("mk8-rumble-{}", std::process::id()));
        let ini = local.join("user-no-mii/mk8d.ini");
        assert_eq!(read(&local).unwrap()["values"]["rumble_intensity"], "25");
        fs::create_dir_all(ini.parent().unwrap()).unwrap();
        fs::write(&ini, "controller_vibration = 1\n").unwrap();
        assert_eq!(read(&local).unwrap()["values"]["rumble_intensity"], "100");
        fs::write(
            &ini,
            "rumble_intensity = 101\ncontroller_vibration = 0\nother = keep\n",
        )
        .unwrap();
        assert_eq!(read(&local).unwrap()["values"]["rumble_intensity"], "0");
        for value in ["101", "-1", "+35", "35.5"] {
            assert!(write(&local, &json!({"rumble_intensity":value})).is_err());
        }
        for (value, legacy) in [("35", "1"), ("0", "0")] {
            write(&local, &json!({"rumble_intensity":value})).unwrap();
            assert_eq!(read(&local).unwrap()["values"]["rumble_intensity"], value);
            let text = fs::read_to_string(&ini).unwrap();
            assert!(text.contains(&format!("controller_vibration = {legacy}")));
            assert!(text.contains("other = keep"));
        }
        fs::remove_dir_all(local).unwrap();
    }

    #[test]
    fn bloom_defaults_on_and_preserves_unrelated_ini_entries() {
        let local = std::env::temp_dir().join(format!("mk8-bloom-{}", std::process::id()));
        let ini = local.join("user-no-mii/mk8d.ini");
        assert_eq!(read(&local).unwrap()["values"]["bloom"], "1");
        fs::create_dir_all(ini.parent().unwrap()).unwrap();
        let original = "other_setting = keep\nbloom = invalid\n";
        fs::write(&ini, original).unwrap();
        assert_eq!(read(&local).unwrap()["values"]["bloom"], "1");
        assert!(write(&local, &json!({"bloom":"2"})).is_err());
        assert_eq!(fs::read_to_string(&ini).unwrap(), original);
        for value in ["0", "1"] {
            write(&local, &json!({"bloom":value})).unwrap();
            assert_eq!(read(&local).unwrap()["values"]["bloom"], value);
            assert!(fs::read_to_string(&ini)
                .unwrap()
                .contains("other_setting = keep"));
        }
        fs::remove_dir_all(local).unwrap();
    }

    #[test]
    fn patches_shared_ini_preserving_unknown_fields_and_rejecting_invalid_values() {
        let local = std::env::temp_dir().join(format!("mk8-settings-{}", std::process::id()));
        std::fs::create_dir_all(local.join("user-no-mii")).unwrap();
        let path = local.join("user-no-mii/mk8d.ini");
        let original = "# meu arquivo\r\nfuture_option = keep\r\nvolume = 1.00\r\nvolume = 1.50\r\nmenu_tip_seen = 1\r\n";
        std::fs::write(&path, original).unwrap();
        write(
            &local,
            &json!({"volume":"0.65", "resolution":"75%", "bind_key_a":"Space",
                              "bind_pad_a":"south", "language":"fr"}),
        )
        .unwrap();
        let saved = std::fs::read_to_string(&path).unwrap();
        assert!(saved.contains("# meu arquivo\r\nfuture_option = keep\r\n"));
        assert!(saved.contains("menu_tip_seen = 1\r\n"));
        assert_eq!(saved.matches("volume = 0.65").count(), 2);
        let settings = read(&local).unwrap();
        assert_eq!(settings["values"]["volume"], "0.65");
        assert_eq!(settings["values"]["language"], "fr");
        for invalid in [
            json!({"volume":"NaN"}),
            json!({"volume":"2.1"}),
            json!({"fullscreen":"2"}),
            json!({"resolution":"99x"}),
            json!({"unknown":"1"}),
            json!({"bind_key_a":"invalid-key"}),
            json!({"language":"fr\nfullscreen=1"}),
            json!({"bind_pad_a":"invalid"}),
            json!({"volume": 0.8}),
        ] {
            assert!(write(&local, &invalid).is_err(), "{invalid}");
            assert_eq!(std::fs::read_to_string(&path).unwrap(), saved);
        }
        std::fs::remove_dir_all(local).unwrap();
    }

    #[test]
    fn defaults_do_not_create_an_ini_and_external_edits_are_read_back() {
        let local =
            std::env::temp_dir().join(format!("mk8-settings-default-{}", std::process::id()));
        std::fs::create_dir_all(&local).unwrap();
        assert_eq!(read(&local).unwrap()["values"]["volume"], "1");
        assert!(!local.join("user-no-mii/mk8d.ini").exists());
        write(&local, &json!({"show_fps":"1"})).unwrap();
        assert_eq!(read(&local).unwrap()["values"]["show_fps"], "1");
        std::fs::write(local.join("user-no-mii/mk8d.ini"), "volume = 0.25\n").unwrap();
        assert_eq!(read(&local).unwrap()["values"]["volume"], "0.25");
        std::fs::remove_dir_all(local).unwrap();
    }

    #[test]
    fn aspect_modes_round_trip_with_original_as_default() {
        let local =
            std::env::temp_dir().join(format!("mk8-settings-aspect-{}", std::process::id()));
        let user = local.join("user-no-mii");
        std::fs::create_dir_all(user.join("save")).unwrap();
        let path = user.join("mk8d.ini");
        assert_eq!(read(&local).unwrap()["values"]["aspect"], "original");
        assert!(!path.exists());
        std::fs::write(user.join("save/marker"), b"existing progress").unwrap();
        std::fs::write(
            &path,
            "# existing settings\r\nfuture_option = keep\r\naspect = original\r\naspect = original\r\nframe_gen = 120\r\nvolume = 0.65\r\n",
        )
        .unwrap();
        for value in ["original", "unlocked", "ultrawide", "original"] {
            write(&local, &json!({"aspect": value})).unwrap();
            let saved = std::fs::read_to_string(&path).unwrap();
            assert_eq!(saved.matches(&format!("aspect = {value}\r\n")).count(), 2);
            assert!(saved.starts_with("# existing settings\r\nfuture_option = keep\r\n"));
            assert!(saved.ends_with("frame_gen = 120\r\nvolume = 0.65\r\n"));
            let loaded = read(&local).unwrap();
            assert_eq!(loaded["values"]["aspect"], value);
            assert_eq!(loaded["values"]["frame_gen"], "120");
            assert_eq!(
                std::fs::read(user.join("save/marker")).unwrap(),
                b"existing progress"
            );
        }
        let before = std::fs::read(&path).unwrap();
        for invalid in ["wide", "ultrawide\nframe_gen=off", ""] {
            assert!(write(&local, &json!({"aspect": invalid})).is_err());
            assert_eq!(std::fs::read(&path).unwrap(), before);
        }
        std::fs::remove_dir_all(local).unwrap();
    }
}

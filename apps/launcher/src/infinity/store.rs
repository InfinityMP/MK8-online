// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 anarqz (InfinityMP) and contributors. Part of MK8-online, GPL-3.0-or-later (see LICENSE).
//! The account file every Infinity game of this user shares (the format is NPLN mod-core's `online/store.h`): one
//! sign-in holds in all of them. Lines `key=value`, the first `v=1`. Protected for the current user on Windows, a
//! private file elsewhere. A line this version does not know is written back as it was.
use mk8_manifest::Result;
use std::{
    fs,
    io::Write,
    path::{Path, PathBuf},
    time::{Duration, SystemTime},
};

const VERSION: u32 = 1;
const MAX: usize = 64 * 1024;
const LOCK_STALE: Duration = Duration::from_secs(10);
const UNREADABLE: &str = "Não foi possível ler a conta salva do Infinity.";
const NOT_SAVED: &str = "Não foi possível salvar a conta do Infinity.";

#[derive(Clone, Debug, Default, PartialEq)]
pub struct Account {
    pub name: String,
    /// Six digits, or the key a Discord sign-in gave this device.
    pub secret: String,
    pub consent: bool,
    pub privacy: String,
    pub discord: bool,
}

pub fn name_ok(name: &str) -> bool {
    (3..=16).contains(&name.len())
        && name
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || c == b'_' || c == b'-')
}

pub fn is_pin(secret: &str) -> bool {
    secret.len() == 6 && secret.bytes().all(|c| c.is_ascii_digit())
}

pub fn secret_ok(secret: &str) -> bool {
    let hex =
        |s: &str, n| s.len() == n && s.bytes().all(|c| matches!(c, b'0'..=b'9' | b'a'..=b'f'));
    let mut parts = secret.split('.');
    is_pin(secret)
        || (parts.next() == Some("d")
            && parts.next().is_some_and(|s| hex(s, 8))
            && parts.next().is_some_and(|s| hex(s, 32))
            && parts.next().is_none())
}

/// The user's own folder, the same for every game.
pub fn folder() -> Option<PathBuf> {
    #[cfg(windows)]
    return std::env::var_os("APPDATA").map(|dir| PathBuf::from(dir).join("Infinity"));
    #[cfg(not(windows))]
    return std::env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .filter(|dir| dir.is_absolute())
        .or_else(|| std::env::var_os("HOME").map(|home| PathBuf::from(home).join(".config")))
        .map(|dir| dir.join("infinity"));
}

/// FNV-1a of the address in lower case.
fn key(origin: &str) -> String {
    let hash = origin.bytes().fold(0xcbf2_9ce4_8422_2325_u64, |h, c| {
        (h ^ u64::from(c.to_ascii_lowercase())).wrapping_mul(0x0100_0000_01b3)
    });
    format!("{hash:016x}")
}

struct Doc {
    version: u32,
    lines: Vec<(String, String)>,
}

impl Doc {
    fn parse(text: &str) -> Option<Self> {
        let mut lines = text
            .trim_start_matches('\u{feff}')
            .lines()
            .filter(|line| !line.is_empty() && !line.starts_with('#'))
            .map(|line| line.split_once('='));
        let version = match lines.next()?? {
            ("v", version) => version.parse().ok().filter(|v| *v >= 1)?,
            _ => return None,
        };
        let lines = lines
            .map(|line| line.map(|(k, v)| (k.to_owned(), v.to_owned())))
            .collect::<Option<_>>()?;
        Some(Self { version, lines })
    }

    /// An absent file is an empty store.
    fn load(file: &Path) -> Result<Self> {
        let empty = Self {
            version: VERSION,
            lines: Vec::new(),
        };
        // Once more when another game replaces it at this very moment.
        for attempt in 0..2 {
            if attempt > 0 {
                std::thread::sleep(Duration::from_millis(50));
            }
            if !file.exists() {
                return Ok(empty);
            }
            if let Some(doc) = read_private(file).and_then(|text| Self::parse(&text)) {
                return Ok(doc);
            }
        }
        Err(UNREADABLE.into())
    }

    fn get(&self, key: &str) -> &str {
        self.lines
            .iter()
            .find(|(k, _)| k == key)
            .map_or("", |(_, v)| v)
    }

    fn set(&mut self, key: &str, value: &str) {
        match self.lines.iter().position(|(k, _)| k == key) {
            Some(at) if value.is_empty() => {
                self.lines.remove(at);
            }
            Some(at) => self.lines[at].1 = value.to_owned(),
            None if value.is_empty() => {}
            None => self.lines.push((key.to_owned(), value.to_owned())),
        }
    }

    fn account(&self, key: &str) -> Option<Account> {
        let get = |field: &str| self.get(&format!("acct.{key}.{field}")).to_owned();
        let account = Account {
            name: get("name"),
            secret: get("pin"),
            consent: get("consent") == "1",
            privacy: get("privacy"),
            discord: get("discord") == "1",
        };
        (name_ok(&account.name) && secret_ok(&account.secret)).then_some(account)
    }

    fn text(&self) -> String {
        let mut out = format!("v={}\n", self.version);
        for (k, v) in &self.lines {
            out += &format!("{k}={v}\n");
        }
        out
    }
}

pub struct Store {
    folder: PathBuf,
    origin: String,
}

struct Lock(PathBuf);
impl Drop for Lock {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}

impl Store {
    pub fn new(folder: PathBuf, origin: &str) -> Self {
        Self {
            folder,
            origin: origin.to_owned(),
        }
    }

    fn file(&self) -> PathBuf {
        self.folder.join("accounts.dat")
    }

    pub fn get(&self) -> Result<Option<Account>> {
        Ok(Doc::load(&self.file())?.account(&key(&self.origin)))
    }

    /// When the file last changed: another game may sign in or out.
    pub fn stamp(&self) -> Option<SystemTime> {
        fs::metadata(self.file()).ok()?.modified().ok()
    }

    pub fn put(&self, account: &Account) -> Result<()> {
        self.change(|doc, key| {
            if doc.account(key).as_ref() == Some(account) {
                return false;
            }
            let flag = |on| if on { "1" } else { "" };
            for (field, value) in [
                ("origin", self.origin.as_str()),
                ("identity", "1"),
                ("name", &account.name),
                ("pin", &account.secret),
                ("consent", if account.consent { "1" } else { "0" }),
                ("privacy", &account.privacy),
                ("discord", flag(account.discord)),
                ("updated", &now()),
                ("out", ""),
                ("out_name", ""),
            ] {
                doc.set(&format!("acct.{key}.{field}"), value);
            }
            true
        })
    }

    /// Signed out, in every game. Another account that took its place meanwhile stays.
    pub fn remove(&self, name: &str) -> Result<()> {
        self.change(|doc, key| {
            if !doc
                .account(key)
                .is_some_and(|a| a.name.eq_ignore_ascii_case(name))
            {
                return false;
            }
            let now = now();
            for (field, value) in [
                ("name", ""),
                ("pin", ""),
                ("consent", ""),
                ("privacy", ""),
                ("discord", ""),
                ("updated", now.as_str()),
                ("out", now.as_str()),
                ("out_name", name),
            ] {
                doc.set(&format!("acct.{key}.{field}"), value);
            }
            true
        })
    }

    fn lock(&self) -> Result<Lock> {
        let path = self.folder.join("accounts.lock");
        for _ in 0..40 {
            let mut options = fs::OpenOptions::new();
            options.write(true).create_new(true);
            #[cfg(unix)]
            std::os::unix::fs::OpenOptionsExt::mode(&mut options, 0o600);
            if let Ok(mut file) = options.open(&path) {
                let _ = writeln!(file, "{} {}", std::process::id(), now());
                return Ok(Lock(path));
            }
            // Left behind by a game that ended while it held it.
            let age = fs::metadata(&path)
                .and_then(|meta| meta.modified())
                .ok()
                .and_then(|at| at.elapsed().ok());
            if age.is_some_and(|age| age > LOCK_STALE) {
                let _ = fs::remove_file(&path);
                continue;
            }
            std::thread::sleep(Duration::from_millis(50));
        }
        Err(NOT_SAVED.into())
    }

    /// Reads the file again, changes it and replaces it in one step, under the lock.
    fn change(&self, edit: impl FnOnce(&mut Doc, &str) -> bool) -> Result<()> {
        make_folder(&self.folder).map_err(|_| NOT_SAVED)?;
        let _lock = self.lock()?;
        let mut doc = Doc::load(&self.file())?;
        if !edit(&mut doc, &key(&self.origin)) {
            return Ok(());
        }
        if doc.version > VERSION {
            return Err(
                "A conta do Infinity foi salva por uma versão mais nova. Atualize o launcher."
                    .into(),
            );
        }
        let revision = doc.get("rev").parse::<u64>().unwrap_or(0) + 1;
        doc.set("rev", &revision.to_string());
        let text = doc.text();
        if text.len() > MAX {
            return Err(NOT_SAVED.into());
        }
        for attempt in 0..5 {
            if attempt > 0 {
                std::thread::sleep(Duration::from_millis(50)); // a reader holds it for a moment
            }
            if write_private(&self.file(), &text).is_some() {
                return Ok(());
            }
        }
        Err(NOT_SAVED.into())
    }
}

fn now() -> String {
    SystemTime::now()
        .duration_since(SystemTime::UNIX_EPOCH)
        .map_or(0, |t| t.as_secs())
        .to_string()
}

fn make_folder(folder: &Path) -> std::io::Result<()> {
    let mut builder = fs::DirBuilder::new();
    builder.recursive(true);
    #[cfg(unix)]
    std::os::unix::fs::DirBuilderExt::mode(&mut builder, 0o700);
    builder.create(folder)
}

fn replace(file: &Path, data: &[u8]) -> Option<()> {
    let temporary = file.with_file_name("accounts.dat.tmp");
    let _ = fs::remove_file(&temporary);
    let mut options = fs::OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)]
    std::os::unix::fs::OpenOptionsExt::mode(&mut options, 0o600);
    let written = options
        .open(&temporary)
        .and_then(|mut out| {
            out.write_all(data)?;
            out.sync_all()
        })
        .and_then(|()| fs::rename(&temporary, file));
    if written.is_err() {
        let _ = fs::remove_file(&temporary);
    }
    written.ok()
}

#[cfg(not(windows))]
fn read_private(file: &Path) -> Option<String> {
    use std::os::unix::fs::MetadataExt;
    // Only this user's, and closed to everyone else: an opened-up file is no secret any more.
    let meta = fs::metadata(file).ok()?;
    let own = meta.uid() == unsafe { libc::geteuid() } && meta.mode() & 0o077 == 0;
    if !own || !meta.is_file() || meta.len() > MAX as u64 {
        return None;
    }
    fs::read_to_string(file).ok()
}

#[cfg(not(windows))]
fn write_private(file: &Path, text: &str) -> Option<()> {
    replace(file, text.as_bytes())
}

#[cfg(windows)]
fn read_private(file: &Path) -> Option<String> {
    let hidden = fs::read(file).ok().filter(|data| data.len() <= MAX)?;
    String::from_utf8(protection(&hidden, false)?).ok()
}

#[cfg(windows)]
fn write_private(file: &Path, text: &str) -> Option<()> {
    replace(file, &protection(text.as_bytes(), true)?)
}

/// The data protection API, for the current user, never with a prompt.
#[cfg(windows)]
fn protection(data: &[u8], protect: bool) -> Option<Vec<u8>> {
    use windows_sys::Win32::{
        Foundation::LocalFree,
        Security::Cryptography::{
            CryptProtectData, CryptUnprotectData, CRYPTPROTECT_UI_FORBIDDEN, CRYPT_INTEGER_BLOB,
        },
    };
    const PURPOSE: &[u8] = b"infinity/accounts/v1";
    let blob = |data: &[u8]| CRYPT_INTEGER_BLOB {
        cbData: data.len() as u32,
        pbData: data.as_ptr().cast_mut(),
    };
    let (input, purpose) = (blob(data), blob(PURPOSE));
    let mut out = CRYPT_INTEGER_BLOB {
        cbData: 0,
        pbData: std::ptr::null_mut(),
    };
    let none = std::ptr::null();
    // SAFETY: both calls only read the two input blobs, which outlive them, and allocate `out`, freed below.
    unsafe {
        let ok = if protect {
            CryptProtectData(
                &input,
                none,
                &purpose,
                none.cast(),
                none.cast(),
                CRYPTPROTECT_UI_FORBIDDEN,
                &mut out,
            )
        } else {
            CryptUnprotectData(
                &input,
                std::ptr::null_mut(),
                &purpose,
                none.cast(),
                none.cast(),
                CRYPTPROTECT_UI_FORBIDDEN,
                &mut out,
            )
        };
        if ok == 0 || out.pbData.is_null() {
            return None;
        }
        let bytes = std::slice::from_raw_parts(out.pbData, out.cbData as usize).to_vec();
        LocalFree(out.pbData.cast());
        Some(bytes)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn store(test: &str) -> Store {
        let folder =
            std::env::temp_dir().join(format!("mk8-infinity-{test}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&folder);
        Store::new(folder, "https://id.example.net")
    }

    fn account(name: &str) -> Account {
        Account {
            name: name.into(),
            secret: format!("d.{}.{}", "0a".repeat(4), "1b".repeat(16)),
            consent: true,
            privacy: "abc".into(),
            discord: true,
        }
    }

    #[test]
    fn an_account_is_kept_until_it_signs_out() {
        let store = store("kept");
        assert_eq!(store.get(), Ok(None));
        store.put(&account("Peppy")).unwrap();
        assert_eq!(store.get(), Ok(Some(account("Peppy"))));
        store.remove("Slippy").unwrap();
        assert!(
            store.get().unwrap().is_some(),
            "another game's newer account"
        );
        store.remove("PEPPY").unwrap();
        assert_eq!(store.get(), Ok(None));
        let doc = Doc::load(&store.file()).unwrap();
        let key = key(&store.origin);
        assert_eq!(doc.get(&format!("acct.{key}.out_name")), "PEPPY");
        assert_eq!(doc.get("rev"), "2");
        assert!(!store.folder.join("accounts.lock").exists());
        fs::remove_dir_all(&store.folder).unwrap();
    }

    #[test]
    fn what_other_games_keep_stays() {
        let store = store("others");
        make_folder(&store.folder).unwrap();
        let other = "acct.0123456789abcdef.name=Falco\nlater=x=y\n";
        write_private(&store.file(), &format!("v=1\r\n# note\r\n{other}")).unwrap();
        store.put(&account("Peppy")).unwrap();
        assert!(read_private(&store.file()).unwrap().contains(other));

        write_private(&store.file(), "v=2\n").unwrap();
        assert!(
            store.put(&account("Peppy")).is_err(),
            "a newer version's file"
        );
        write_private(&store.file(), "broken").unwrap();
        assert!(store.put(&account("Peppy")).is_err());
        assert_eq!(read_private(&store.file()).unwrap(), "broken");
        fs::remove_dir_all(&store.folder).unwrap();
    }

    #[test]
    fn names_and_secrets() {
        assert!(name_ok("a-B_9") && !name_ok("ab") && !name_ok("a b c") && !name_ok("ção"));
        assert!(secret_ok("012345") && secret_ok(&account("x").secret));
        assert!(!secret_ok("01234") && !secret_ok("d.00.11") && !secret_ok("d.0000000g.x"));
    }

    /// What NPLN's `store_key` gives.
    #[test]
    fn the_key_of_an_address_is_the_mods() {
        assert_eq!(key("https://id.anarqz.dev"), "5ef74f6346ff87f9");
        assert_eq!(key("HTTPS://id.anarqz.dev"), "5ef74f6346ff87f9");
    }
}

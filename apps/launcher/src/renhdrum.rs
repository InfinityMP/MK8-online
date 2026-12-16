//! Windows USB haptics are optional. Only the game supervisor, under the game
//! lock, may fetch the pinned release. Startup probes and settings never do.
use crate::{managed, Error};
use sha2::{Digest, Sha256};
use std::fs::{self, File};
use std::io::{Read, Write};
use std::os::windows::fs::OpenOptionsExt;
use std::path::{Path, PathBuf};

const URL: &str = "https://github.com/trzz1214/RenHDrum/releases/download/v0.8.0/renhdrum.dll";
const SIZE: usize = 1_053_696;
const SHA256: &str = "cbacf4eae2527bda6835b155c5d03da519723dfef4aa0b61d61ac796645c7338";
const NOTICES: &[u8] = include_bytes!("../../../docs/licenses/RenHDrum-0.8.0.txt");

fn fetch() -> Result<Vec<u8>, Error> {
    let output = crate::update::curl()
        .args([
            "--connect-timeout",
            "4",
            "--max-time",
            "12",
            "--max-filesize",
            &SIZE.to_string(),
            "--url",
            URL,
        ])
        .output()?;
    if !output.status.success() {
        return Err("RenHDrum download failed".into());
    }
    Ok(output.stdout)
}

// Never truncate an existing file or expose a partially written DLL.
fn publish(path: &Path, bytes: &[u8]) -> Result<(), Error> {
    managed::direct(path)?;
    let tmp = path.with_extension(format!(
        "{}.part",
        u64::from_le_bytes(mk8_transport::random())
    ));
    let mut dst = File::create_new(&tmp)?;
    let result = (|| {
        dst.write_all(bytes)?;
        dst.sync_all()?;
        drop(dst);
        fs::rename(&tmp, path)
    })();
    if result.is_err() {
        let _ = fs::remove_file(tmp);
    }
    Ok(result?)
}

fn verified(path: &Path, size: usize, digest: &str) -> Result<File, Error> {
    managed::direct(path)?;
    // FILE_SHARE_READ keeps the verified image stable until the game exits,
    // including across controller reconnects and runtime relaunches.
    let mut f = File::options().read(true).share_mode(1).open(path)?;
    if f.metadata()?.len() != size as u64 {
        return Err("RenHDrum size mismatch".into());
    }
    let mut bytes = Vec::with_capacity(size);
    f.read_to_end(&mut bytes)?;
    if format!("{:x}", Sha256::digest(bytes)) != digest {
        return Err("RenHDrum checksum mismatch".into());
    }
    Ok(f)
}

fn prepare(
    local: &Path,
    enabled: bool,
    size: usize,
    digest: &str,
    download: impl FnOnce() -> Result<Vec<u8>, Error>,
) -> Result<Option<(PathBuf, File)>, Error> {
    if !enabled {
        return Ok(None);
    }
    let dir = local.join("renhdrum").join("0.8.0");
    let dll = dir.join("renhdrum.dll");
    let notices = dir.join("NOTICES.txt");
    managed::direct(&dll)?;
    managed::direct(&notices)?;
    fs::create_dir_all(&dir)?;
    if !fs::metadata(&notices).is_ok_and(|m| m.len() == NOTICES.len() as u64)
        || fs::read(&notices)? != NOTICES
    {
        publish(&notices, NOTICES)?;
    }
    if let Ok(file) = verified(&dll, size, digest) {
        return Ok(Some((dll, file)));
    }
    let bytes = download()?;
    if bytes.len() != size || format!("{:x}", Sha256::digest(&bytes)) != digest {
        return Err("Unexpected RenHDrum download".into());
    }
    publish(&dll, &bytes)?;
    let file = verified(&dll, size, digest)?;
    Ok(Some((dll, file)))
}

// A failed optional download must never fail a game launch. Leave the user's
// choice intact and retry on the next launch, even if this session is offline.
pub fn configure(local: &Path, install: &mk8_manifest::Installation) -> Option<File> {
    std::env::remove_var("MK8_RENHDRUM_DLL");
    std::env::remove_var("MK8_RENHDRUM_FAILED");
    let enabled = install.dualsense_hd_supported
        && crate::game_settings::read(local, install.into())
            .is_ok_and(|s| s["values"]["dualsense_hd"] == "1");
    match prepare(local, enabled, SIZE, SHA256, fetch) {
        Ok(Some((path, file))) => {
            std::env::set_var("MK8_RENHDRUM_DLL", path);
            Some(file)
        }
        Ok(None) => None,
        Err(_) => {
            std::env::set_var("MK8_RENHDRUM_FAILED", "1");
            None
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    #[ignore = "requires network access to the pinned GitHub release"]
    fn official_release_and_offline_reuse() {
        let dir = std::env::temp_dir().join(format!("mk8-usb-live-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let (dll, guard) = prepare(&dir, true, SIZE, SHA256, fetch).unwrap().unwrap();
        // Exercise the real DLL while the supervisor's read lock is held.
        let lib = unsafe { libloading::Library::new(&dll) }.unwrap();
        let version =
            unsafe { lib.get::<unsafe extern "C" fn() -> u32>(b"renhdrum_version\0") }.unwrap();
        assert_eq!(unsafe { version() }, 0x000800);
        drop(lib);
        drop(guard);
        assert!(prepare(&dir, true, SIZE, SHA256, || panic!("cached"))
            .unwrap()
            .is_some());
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn only_opt_in_fetches_verified_bytes_and_repairs_the_cache() {
        let dir = std::env::temp_dir().join(format!("mk8-usb-cache-{}", std::process::id()));
        let bytes = b"fixture";
        let digest = format!("{:x}", Sha256::digest(bytes));
        let run = |enabled, fetch: fn() -> Result<Vec<u8>, Error>| {
            prepare(&dir, enabled, bytes.len(), &digest, fetch)
        };
        let never = || panic!("unexpected network access");
        let ok = || Ok(b"fixture".to_vec());
        assert!(run(false, never).unwrap().is_none());
        assert!(!dir.exists());
        let target = dir.join("renhdrum/0.8.0/renhdrum.dll");
        assert!(run(true, || Err("offline".into())).is_err());
        assert!(run(true, || Ok(b"short".to_vec())).is_err());
        assert!(run(true, || Ok(b"invalid".to_vec())).is_err());
        assert!(!target.exists());
        let (path, guard) = run(true, ok).unwrap().unwrap();
        assert_eq!(path, target);
        assert!(!path.to_string_lossy().contains('/'));
        assert!(fs::write(&path, b"invalid").is_err());
        drop(guard);
        let notices = path.with_file_name("NOTICES.txt");
        fs::remove_file(&notices).unwrap();
        assert!(run(true, never).unwrap().is_some());
        assert_eq!(fs::read(notices).unwrap(), NOTICES);
        fs::write(&path, b"invalid").unwrap();
        assert!(run(false, never).unwrap().is_none());
        assert!(run(true, || Err("offline".into())).is_err());
        assert_eq!(fs::read(&path).unwrap(), b"invalid");
        assert!(run(true, ok).unwrap().is_some());
        assert_eq!(fs::read(&path).unwrap(), bytes);
        assert_eq!(fs::read_dir(path.parent().unwrap()).unwrap().count(), 2);
        fs::remove_dir_all(dir).unwrap();
    }
}

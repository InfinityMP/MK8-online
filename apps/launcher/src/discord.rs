//! Optional Discord desktop RPC. Only the per-game supervisor owns this connection.
use serde_json::{json, Value};
use std::io::{self, Read, Write};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

fn application_id(value: Option<&str>) -> Option<u64> {
    let id = value?.parse::<u64>().ok()?;
    (id != 0).then_some(id)
}

/// The project's public Discord application ("MK8 Online"): its name, icon and art assets are what Discord shows.
/// An application ID is public (it is sent to Discord in the clear); it is not a token or secret.
const DEFAULT_APPLICATION_ID: u64 = 1582500193318863001;
/// The Rich Presence art asset uploaded to that application (Developer Portal → Rich Presence → Art Assets).
const LARGE_IMAGE: &str = "mk8_online_logo";

fn chosen_id(value: Option<&str>) -> Option<u64> {
    // MK8_DISCORD_APP_ID replaces the default (a fork's own application); an invalid value or 0 turns it off
    match value {
        Some(value) => application_id(Some(value)),
        None => Some(DEFAULT_APPLICATION_ID),
    }
}

pub fn configured_id() -> Option<u64> {
    chosen_id(std::env::var("MK8_DISCORD_APP_ID").ok().as_deref())
}

fn activity(pid: u32, start: u64) -> Value {
    json!({
        "cmd":"SET_ACTIVITY", "nonce":pid.to_string(),
        "args":{"pid":pid,"activity":{
            "details":"Mario Kart 8 Deluxe",
            "timestamps":{"start":start},
            "assets":{"large_image":LARGE_IMAGE,"large_text":"MK8 Online"}
        }}
    })
}

pub fn enabled(local: &std::path::Path) -> bool {
    let path = local.join("discord-presence.json");
    crate::debug_options::plain(&path).is_ok()
        && path
            .metadata()
            .is_ok_and(|meta| meta.is_file() && meta.len() <= 32)
        && mk8_manifest::load::<bool>(&path).unwrap_or(false)
}

pub fn save(local: &std::path::Path, enabled: bool) -> mk8_manifest::Result<()> {
    let path = local.join("discord-presence.json");
    crate::debug_options::plain(&path)?;
    crate::debug_options::plain(&path.with_extension("json.new"))?;
    mk8_manifest::save(&path, &enabled)
}

pub fn start(pid: u32, local: &std::path::Path) {
    let Some(id) = configured_id().filter(|_| enabled(local)) else {
        return;
    };
    let Ok(start) = SystemTime::now().duration_since(UNIX_EPOCH) else {
        return;
    };
    // The supervisor exits immediately after game.wait(), closing IPC even on a crash.
    // Never block the game on a stalled desktop client or a failed thread spawn.
    let _ = std::thread::Builder::new()
        .name("discord-rpc".into())
        .spawn(move || loop {
            if let Some(mut stream) = (0..10).find_map(connect) {
                let _ = session(&mut stream, id, pid, start.as_secs());
            }
            std::thread::sleep(Duration::from_secs(15));
        });
}

#[cfg(windows)]
fn connect(index: u8) -> Option<std::fs::File> {
    use std::os::windows::fs::OpenOptionsExt;
    std::fs::OpenOptions::new()
        .read(true)
        .write(true)
        .security_qos_flags(0) // SECURITY_ANONYMOUS
        .open(format!(r"\\.\pipe\discord-ipc-{index}"))
        .ok()
}

#[cfg(unix)]
fn connect(index: u8) -> Option<std::os::unix::net::UnixStream> {
    let dir = ["XDG_RUNTIME_DIR", "TMPDIR", "TMP", "TEMP"]
        .into_iter()
        .filter_map(std::env::var_os)
        .find(|path| !path.is_empty())
        .unwrap_or_else(|| "/tmp".into());
    std::os::unix::net::UnixStream::connect(
        std::path::PathBuf::from(dir).join(format!("discord-ipc-{index}")),
    )
    .ok()
}

fn send(out: &mut impl Write, opcode: u32, data: &[u8]) -> io::Result<()> {
    let mut packet = Vec::with_capacity(8 + data.len());
    packet.extend(opcode.to_le_bytes());
    packet.extend((data.len() as u32).to_le_bytes());
    packet.extend(data);
    out.write_all(&packet)
}

fn session(stream: &mut (impl Read + Write), id: u64, pid: u32, start: u64) -> io::Result<()> {
    let handshake = json!({"v":1, "client_id":id.to_string()});
    send(stream, 0, &serde_json::to_vec(&handshake)?)?;
    let mut published = false;
    loop {
        let mut header = [0; 8];
        stream.read_exact(&mut header)?;
        let opcode = u32::from_le_bytes(header[..4].try_into().unwrap());
        let size = u32::from_le_bytes(header[4..].try_into().unwrap()) as usize;
        if size > 64 * 1024 {
            return Err(io::ErrorKind::InvalidData.into());
        }
        let mut body = vec![0; size];
        stream.read_exact(&mut body)?;
        match opcode {
            1 => {
                let reply: Value = serde_json::from_slice(&body)?;
                if reply["evt"] == "ERROR" {
                    return Ok(());
                }
                if !published && reply["evt"] == "READY" {
                    send(stream, 1, &serde_json::to_vec(&activity(pid, start))?)?;
                    published = true;
                }
            }
            2 => return Ok(()),
            3 => send(stream, 4, &body)?,
            _ => {}
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[derive(Default)]
    struct Client {
        input: io::Cursor<Vec<u8>>,
        output: Vec<u8>,
    }
    impl Read for Client {
        fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
            self.input.read(buf)
        }
    }
    impl Write for Client {
        fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
            self.output.write(buf)
        }
        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }

    #[test]
    fn requires_explicit_nonzero_id() {
        for value in [None, Some(""), Some("token"), Some("0"), Some("-1")] {
            assert_eq!(application_id(value), None);
        }
        assert_eq!(application_id(Some("123")), Some(123));
    }

    #[test]
    fn project_application_is_the_default_and_the_variable_replaces_it() {
        assert_eq!(chosen_id(None), Some(DEFAULT_APPLICATION_ID));
        assert_eq!(chosen_id(Some("123")), Some(123));
        for off in ["", "0", "token"] {
            assert_eq!(chosen_id(Some(off)), None);
        }
    }

    #[test]
    fn ready_publishes_once_and_handles_ping() {
        let mut client = Client::default();
        for _ in 0..2 {
            send(client.input.get_mut(), 1, br#"{"evt":"READY"}"#).unwrap();
        }
        send(client.input.get_mut(), 3, b"ping").unwrap();
        send(client.input.get_mut(), 2, b"{}").unwrap();
        session(&mut client, 123, 42, 100).unwrap();
        let mut expected = vec![];
        send(
            &mut expected,
            0,
            &serde_json::to_vec(&json!({"v":1,"client_id":"123"})).unwrap(),
        )
        .unwrap();
        send(
            &mut expected,
            1,
            &serde_json::to_vec(&json!({
                "cmd":"SET_ACTIVITY","nonce":"42","args":{"pid":42,"activity":{
                    "details":"Mario Kart 8 Deluxe","timestamps":{"start":100},
                    "assets":{"large_image":"mk8_online_logo","large_text":"MK8 Online"}
                }}
            }))
            .unwrap(),
        )
        .unwrap();
        expected.extend_from_slice(b"\x04\0\0\0\x04\0\0\0ping");
        assert_eq!(client.output, expected);
    }

    #[test]
    fn rejects_oversized_frame_before_reading_payload() {
        let mut client = Client::default();
        client
            .input
            .get_mut()
            .extend_from_slice(b"\x01\0\0\0\xff\xff\xff\xff");
        assert_eq!(
            session(&mut client, 1, 2, 3).unwrap_err().kind(),
            io::ErrorKind::InvalidData
        );
    }
}

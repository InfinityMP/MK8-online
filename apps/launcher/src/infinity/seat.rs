// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 anarqz (InfinityMP) and contributors. Part of MK8-online, GPL-3.0-or-later (see LICENSE).
//! A player's place on a game server. The Identity Provider signs a token for that one server, the server gives a seat
//! or a place in line for it, and the seat's ticket signs the game in. The server frees a seat nobody asks about, so
//! the process that waits for the game keeps it ([`Keeper`]), also after the launcher's window is closed.
use super::{friends::Watch, request, store::Account};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::{
    ffi::OsString,
    fs,
    io::Write,
    net::{Ipv4Addr, SocketAddr, ToSocketAddrs},
    path::{Path, PathBuf},
    sync::{
        mpsc::{channel, RecvTimeoutError, Sender},
        Arc, Mutex, PoisonError,
    },
    thread::JoinHandle,
    time::Duration,
};

/// How long to wait before asking a server that did not answer again.
const RETRY: Duration = Duration::from_secs(10);

#[derive(Clone, Default, Serialize, Deserialize)]
pub struct Seat {
    /// The server's public address, as the directory lists it.
    pub server: String,
    id: String,
    pub key: String,
    /// Empty while in line.
    ticket: String,
    pub position: u64,
    wait_ms: u64,
    /// Where its game server is, the name it is known by and the certificates to trust there.
    address: String,
    name: String,
    certificates: String,
}

/// An address this launcher asks: encrypted, or on this computer.
pub fn server_ok(url: &str) -> bool {
    let host = |rest: &str| {
        !rest.is_empty()
            && rest
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"-.:".contains(&b))
    };
    url.len() <= 200
        && (url.strip_prefix("https://").is_some_and(host)
            || url
                .strip_prefix("http://127.0.0.1:")
                .is_some_and(|port| port.parse::<u16>().is_ok()))
}

/// Whether the game may be sent to `ip` by a server on the internet: not this computer, nor the player's own network.
/// A listed server says where its game server is, and community servers are anyone's.
fn public(ip: Ipv4Addr) -> bool {
    let [a, b, ..] = ip.octets();
    let shared = a == 100 && (64..128).contains(&b); // 100.64.0.0/10, carrier-grade NAT
    !(ip.is_private()
        || ip.is_loopback()
        || ip.is_link_local()
        || ip.is_unspecified()
        || ip.is_broadcast()
        || ip.is_multicast()
        || shared
        || a == 0)
}

/// The game server's IPv4 address and the name its certificate is for. `local`: the seat server is on this computer
/// (tests), and so may its game server be.
fn resolve(endpoint: &str, local: bool) -> Option<(String, String)> {
    let (name, port) = endpoint.rsplit_once(':')?;
    // Its NAT check is on the three ports after it.
    let port = port
        .parse::<u16>()
        .ok()
        .filter(|p| (1..=65532).contains(p))?;
    let address = match name.parse::<Ipv4Addr>() {
        Ok(ip) => SocketAddr::from((ip, port)),
        Err(_) => (name, port)
            .to_socket_addrs()
            .ok()?
            .find(SocketAddr::is_ipv4)?,
    };
    let SocketAddr::V4(v4) = address else {
        return None;
    };
    (local || public(*v4.ip())).then(|| (address.to_string(), name.to_owned()))
}

impl Seat {
    /// A seat or a place in line for `account`; else the code of the refusal. Signs in for the moment it takes.
    pub fn join(accounts: &str, account: &Account, server: &str) -> Result<Self, String> {
        let signed_in = identity_post(
            accounts,
            "presence",
            None,
            json!({"name": account.name, "pin": account.secret}),
        )?;
        let token = identity_post(accounts, "tokens", Some(&signed_in), json!({"aud": server}));
        let presence = format!("{accounts}/identity/v1/presence");
        request("DELETE", &presence, Some(&signed_in), None);
        Self::take(server, &token?)
    }

    /// The same with a sign-in that is held already, which stays: while the game runs its friends keep one, and the
    /// Identity Provider refuses a second (`NAME_TAKEN`).
    pub fn join_signed_in(accounts: &str, signed_in: &str, server: &str) -> Result<Self, String> {
        let token = identity_post(accounts, "tokens", Some(signed_in), json!({"aud": server}))?;
        Self::take(server, &token)
    }

    /// A seat or a place in line on `server` with its `token` from the Identity Provider.
    fn take(server: &str, token: &str) -> Result<Self, String> {
        let status = request("GET", &format!("{server}/seat/v1/status"), None, None);
        let local = server.starts_with("http://127.0.0.1:");
        let (address, name) =
            resolve(status.text("lobbyEndpoint"), local).ok_or("SERVER_OFFLINE")?;
        let answer = request(
            "POST",
            &format!("{server}/seat/v1/sessions"),
            None,
            Some(&json!({"identityToken": token})),
        );
        if !answer.ok() {
            return Err(server_code(&answer));
        }
        let mut seat = Self {
            server: server.to_owned(),
            id: answer.text("sessionId").to_owned(),
            key: answer.text("sessionKey").to_owned(),
            address,
            name,
            certificates: status.text("lobbyCa").to_owned(),
            ..Self::default()
        };
        // The id becomes part of an address.
        if seat.id.is_empty() || !seat.id.bytes().all(|b| b.is_ascii_alphanumeric()) {
            return Err("SERVER_OFFLINE".into());
        }
        seat.update(&answer.body);
        Ok(seat)
    }

    fn update(&mut self, view: &Value) {
        let ticket = view["ticket"]["token"].as_str().unwrap_or("");
        // The runtime takes a ticket of up to 399 characters.
        let usable = ticket.len() < 400
            && ticket
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"-_.".contains(&b));
        self.ticket = if usable { ticket } else { "" }.to_owned();
        self.position = view["position"].as_u64().unwrap_or(0);
        self.wait_ms = view["nextPollMs"].as_u64().unwrap_or(0);
    }

    pub fn seated(&self) -> bool {
        !self.ticket.is_empty()
    }

    pub fn wait(&self) -> Duration {
        Duration::from_millis(self.wait_ms.clamp(1_000, 30_000))
    }

    /// The player's Infinity gamertag, as the server signed it into the ticket: the only name others see on Infinity.
    pub fn gamertag(&self) -> Option<String> {
        gamertag(&self.ticket)
    }

    pub fn url(&self) -> String {
        format!("{}/seat/v1/sessions/{}", self.server, self.id)
    }

    /// Keeps the seat or the place in line, and says how it stands.
    pub fn poll(&mut self) -> Result<(), String> {
        let answer = request("GET", &self.url(), Some(&self.key), None);
        if !answer.ok() {
            return Err(server_code(&answer));
        }
        self.update(&answer.body);
        Ok(())
    }

    pub fn leave(&self) {
        request("DELETE", &self.url(), Some(&self.key), None);
    }
}

fn identity_post(
    accounts: &str,
    path: &str,
    bearer: Option<&str>,
    body: Value,
) -> Result<String, String> {
    let url = format!("{accounts}/identity/v1/{path}");
    let answer = request("POST", &url, bearer, Some(&body));
    if answer.ok() && !answer.text("token").is_empty() {
        Ok(answer.text("token").to_owned())
    } else {
        Err(answer.code().to_owned())
    }
}

fn server_code(answer: &super::Answer) -> String {
    match answer.code() {
        "OFFLINE" | "BAD_ANSWER" => "SERVER_OFFLINE",
        code => code,
    }
    .into()
}

/// The `name` a seat ticket (`<prefix>.<base64url JSON claims>.<signature>`) is for, when it is a gamertag. The game
/// server checks the signature; this only reads what it signed.
fn gamertag(ticket: &str) -> Option<String> {
    let (input, _signature) = ticket.rsplit_once('.')?;
    let (_prefix, payload) = input.rsplit_once('.')?;
    let claims: Value = serde_json::from_slice(&base64url(payload)?).ok()?;
    let name = claims["name"].as_str()?;
    super::store::name_ok(name).then(|| name.to_owned())
}

fn base64url(text: &str) -> Option<Vec<u8>> {
    let value = |c: u8| match c {
        b'A'..=b'Z' => Some(c - b'A'),
        b'a'..=b'z' => Some(c - b'a' + 26),
        b'0'..=b'9' => Some(c - b'0' + 52),
        b'-' => Some(62),
        b'_' => Some(63),
        _ => None,
    };
    let (mut out, mut bits, mut have) = (Vec::with_capacity(text.len() * 3 / 4), 0u32, 0);
    for c in text.bytes() {
        bits = bits << 6 | u32::from(value(c)?);
        have += 6;
        if have >= 8 {
            have -= 8;
            out.push((bits >> have) as u8);
            bits &= (1 << have) - 1;
        }
    }
    Some(out)
}

/// Whether the server no longer knows the seat: it started again, or ended it.
pub fn lost(code: &str) -> bool {
    matches!(code, "SESSION_NOT_FOUND" | "UNAUTHORIZED")
}

/// What the game reads: the ticket, again at every sign-in, the certificates, the player's friends and the server's
/// rooms. And what it writes: what it shows those friends, and the course it races on.
struct Files {
    folder: PathBuf,
}

impl Files {
    fn ticket(&self) -> PathBuf {
        self.folder.join("ticket")
    }

    fn certificates(&self) -> PathBuf {
        self.folder.join("server.pem")
    }

    fn friends(&self) -> PathBuf {
        self.folder.join("friends")
    }

    fn shown(&self) -> PathBuf {
        self.folder.join("shown")
    }

    fn status(&self) -> PathBuf {
        self.folder.join("status")
    }

    fn race(&self) -> PathBuf {
        self.folder.join("race")
    }

    fn write(path: &Path, text: &str) -> std::io::Result<()> {
        let mut options = fs::OpenOptions::new();
        options.write(true).create(true).truncate(true);
        #[cfg(unix)]
        std::os::unix::fs::OpenOptionsExt::mode(&mut options, 0o600);
        options.open(path)?.write_all(text.as_bytes())
    }

    fn remove(&self) {
        for file in [
            self.ticket(),
            self.certificates(),
            self.friends(),
            self.friends().with_extension("new"),
            self.shown(),
            self.status(),
            self.status().with_extension("new"),
            self.race(),
        ] {
            let _ = fs::remove_file(file);
        }
        let _ = fs::remove_dir(&self.folder);
    }
}

/// Keeps a seat until it is dropped, then gives it back.
pub struct Keeper {
    stop: Vec<Sender<()>>,
    threads: Vec<JoinHandle<()>>,
    files: Files,
    environment: Vec<(&'static str, OsString)>,
}

impl Keeper {
    /// `accounts` and `account`: where the player's friends are. `again` takes a new seat when the server lost this one.
    pub fn new(
        seat: Seat,
        local: &Path,
        accounts: &str,
        account: Box<dyn Fn() -> Option<Account> + Send>,
        again: impl Fn(&str) -> Result<Seat, String> + Send + 'static,
    ) -> Result<Self, String> {
        let files = Files {
            folder: local.join("infinity-session"),
        };
        files.remove(); // left by a launcher that was ended
        let stored = fs::create_dir_all(&files.folder)
            .and_then(|()| Files::write(&files.ticket(), &seat.ticket))
            .and_then(|()| Files::write(&files.certificates(), &seat.certificates));
        if let Err(error) = stored {
            files.remove();
            seat.leave();
            return Err(error.to_string());
        }
        let certificates = match seat.certificates.is_empty() {
            true => OsString::new(),
            false => files.certificates().into(),
        };
        let Some(gamertag) = seat.gamertag() else {
            files.remove();
            seat.leave();
            return Err("O servidor deu um ingresso sem gamertag.".into());
        };
        let environment = vec![
            // Others see this player by the gamertag alone: as the account's name and its Mii's (runtime local_mii.inc).
            ("MK8_INFINITY_GAMERTAG", gamertag.into()),
            ("RECOMP_NET_BACKEND", "infinity".into()),
            ("RECOMP_INFINITY_SERVER", seat.address.clone().into()),
            ("RECOMP_INFINITY_NAME", seat.name.clone().into()),
            ("RECOMP_NET_TLS_CA", certificates),
            ("RECOMP_NET_ID_TOKEN_FILE", files.ticket().into()),
            ("RECOMP_INFINITY_FRIENDS", files.friends().into()),
            ("RECOMP_INFINITY_SHOWN", files.shown().into()),
            ("RECOMP_INFINITY_STATUS", files.status().into()),
            ("RECOMP_INFINITY_RACE", files.race().into()),
        ];
        let current = Arc::new(Mutex::new(seat.clone()));
        let presence = Arc::new(Mutex::new(None));
        let watch = Watch {
            accounts: accounts.to_owned(),
            account,
            seat: current.clone(),
            presence: presence.clone(),
            friends: files.friends(),
            shown: files.shown(),
            status: files.status(),
            race: files.race(),
        };
        let (stop_friends, friends_stopped) = channel();
        let friends = std::thread::spawn(move || watch.run(&friends_stopped));
        let (stop, stopped) = channel();
        let ticket = files.ticket();
        let accounts = accounts.to_owned();
        let thread = std::thread::spawn(move || {
            let mut seat = seat;
            let mut wait = seat.wait();
            while stopped.recv_timeout(wait) == Err(RecvTimeoutError::Timeout) {
                wait = RETRY;
                let before = seat.ticket.clone();
                match seat.poll() {
                    Ok(()) => wait = seat.wait(),
                    Err(code) if lost(&code) => {
                        // Refused: the server has already ended this game. It may take the player again later.
                        let held = presence
                            .lock()
                            .unwrap_or_else(PoisonError::into_inner)
                            .clone();
                        let new = match held {
                            Some(signed_in) => {
                                Seat::join_signed_in(&accounts, &signed_in, &seat.server)
                            }
                            None => again(&seat.server),
                        };
                        let Ok(new) = new else {
                            continue;
                        };
                        seat = new;
                        wait = seat.wait();
                        current
                            .lock()
                            .unwrap_or_else(PoisonError::into_inner)
                            .clone_from(&seat);
                    }
                    Err(_) => continue, // away: the game goes on
                }
                if seat.ticket != before && seat.seated() {
                    let _ = Files::write(&ticket, &seat.ticket);
                }
            }
            seat.leave();
        });
        Ok(Self {
            stop: vec![stop, stop_friends],
            threads: vec![thread, friends],
            files,
            environment,
        })
    }

    /// How the game is told of the server.
    pub fn environment(&self) -> &[(&'static str, OsString)] {
        &self.environment
    }
}

impl Drop for Keeper {
    fn drop(&mut self) {
        self.stop.clear();
        for thread in self.threads.drain(..) {
            let _ = thread.join();
        }
        self.files.remove();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn addresses() {
        assert!(server_ok("https://play.example.net") && server_ok("http://127.0.0.1:7000"));
        for bad in [
            "http://play.example.net",
            "https://",
            "https://a/b",
            "https://u@h",
            "http://127.0.0.1:7/x",
        ] {
            assert!(!server_ok(bad), "{bad}");
        }
        assert_eq!(
            resolve("127.0.0.1:44300", true),
            Some(("127.0.0.1:44300".into(), "127.0.0.1".into()))
        );
        assert!(resolve("127.0.0.1:65533", true).is_none() && resolve("127.0.0.1", true).is_none());
        // A server on the internet can't send the game into the player's own network.
        for private in [
            "127.0.0.1:44300",
            "10.0.0.2:44300",
            "192.168.1.20:44300",
            "172.16.0.1:44300",
            "169.254.1.1:44300",
            "100.64.0.1:44300",
            "0.0.0.0:44300",
        ] {
            assert!(resolve(private, false).is_none(), "{private}");
        }
        assert_eq!(
            resolve("203.0.113.5:44300", false),
            Some(("203.0.113.5:44300".into(), "203.0.113.5".into()))
        );
    }

    #[test]
    fn a_view_seats_or_queues() {
        let mut seat = Seat::default();
        seat.update(&json!({"state": "queued", "position": 3, "nextPollMs": 5000}));
        assert!(!seat.seated() && seat.position == 3 && seat.wait() == Duration::from_secs(5));
        seat.update(&json!({"ticket": {"token": "a.b-c_d"}, "nextPollMs": 1}));
        assert!(seat.seated() && seat.wait() == Duration::from_secs(1));
        seat.update(&json!({"ticket": {"token": "a\"b"}}));
        assert!(!seat.seated());
    }

    #[test]
    fn the_gamertag_is_the_tickets() {
        let ticket = |payload: &str| format!("npln-t1.{payload}.c2lnbmF0dXJl");
        let good = ticket("eyJ2IjoxLCJuYW1lIjoiSGFsb19jaGlzdC04NzQyIiwiZXhwIjo5fQ");
        assert_eq!(gamertag(&good).as_deref(), Some("Halo_chist-8742"));
        let mut seat = Seat::default();
        seat.update(&json!({"ticket": {"token": good}}));
        assert_eq!(seat.gamertag().as_deref(), Some("Halo_chist-8742"));
        // Not a gamertag, not JSON, not base64, no signature: none.
        for bad in [
            ticket("eyJ2IjoxLCJuYW1lIjoiYmFkIG5hbWUifQ"),
            ticket("bm90IGpzb24"),
            ticket("e30*"),
            "eyJ2IjoxLCJuYW1lIjoiSGFsb19jaGlzdC04NzQyIiwiZXhwIjo5fQ".into(),
        ] {
            assert_eq!(gamertag(&bad), None, "{bad}");
        }
    }
}

// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 anarqz (InfinityMP) and contributors. Part of MK8-online, GPL-3.0-or-later (see LICENSE).
//! The player's Infinity friends inside the game, while it runs. The Identity Provider says who they are and who is
//! playing; the game server passes on what each friend's game shows of where they are (the room to join). The game
//! reads one file and writes another (runtime/mk8/net/infinity_friends.h).
use super::{
    request,
    rooms::{self, Rooms},
    seat::Seat,
    store::Account,
    GAME,
};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::{HashMap, HashSet},
    fs,
    path::{Path, PathBuf},
    sync::{
        mpsc::{Receiver, RecvTimeoutError},
        Arc, Mutex, PoisonError,
    },
    time::{Duration, Instant},
};

/// How often the game server is asked where friends are, and the Identity Provider who they are.
const EXCHANGE: Duration = Duration::from_secs(5);
const LIST: Duration = Duration::from_secs(15);
/// How often the game server is asked for its rooms. It is told at once where the player races.
const ROOMS: Duration = Duration::from_secs(15);
/// After a refused sign-in.
const SIGN_IN_AGAIN: Duration = Duration::from_secs(30);
/// The game server reads a player's friends again at most once a minute.
const TELL_SERVER: Duration = Duration::from_secs(65);
/// The most friends the game shows.
const MAX: usize = 300;
/// What a game shows: its own list of `key\0value\0`, in this many bytes.
const SHOWN: usize = 0xc0;

/// The id a game server gives the player with this gamertag (NPLN `nex::seats::pid`).
fn pid(name: &str) -> u64 {
    let hash = Sha256::digest(name.to_ascii_lowercase());
    let id = u64::from_le_bytes(hash[..8].try_into().expect("32 bytes"));
    (id >> 1) | 1 << 32
}

/// Whether what a friend's game shows may go to this one: hex of complete pairs of short texts. It comes from another
/// player's computer.
fn shown_ok(data: &str) -> bool {
    let bytes: Option<Vec<u8>> = (data.len() == SHOWN * 2 && data.is_ascii())
        .then(|| {
            (0..SHOWN)
                .map(|i| u8::from_str_radix(&data[i * 2..i * 2 + 2], 16).ok())
                .collect()
        })
        .flatten();
    let Some(bytes) = bytes else { return false };
    let used = bytes
        .iter()
        .rposition(|b| *b != 0)
        .map_or(0, |last| last + 1);
    let texts: Vec<_> = bytes[..used].split(|b| *b == 0).collect();
    used > 0
        && used < SHOWN
        && texts.len() % 2 == 0
        && texts.iter().enumerate().all(|(i, text)| {
            // A value may be empty, a key may not.
            (i % 2 == 1 || !text.is_empty())
                && text.len() <= 32
                && text.iter().all(|c| matches!(c, b' '..=b'~'))
        })
}

struct Friend {
    name: String,
    online: bool,
    here: bool,
}

/// The friends of an Identity Provider's answer. `here`: in this game, on whichever server.
fn friends(body: &Value) -> Option<Vec<Friend>> {
    let list = body["friends"].as_array()?;
    let friends = list.iter().take(MAX).filter_map(|f| {
        let state = f["state"].as_str().unwrap_or("offline");
        Some(Friend {
            name: f["name"]
                .as_str()
                .filter(|n| super::store::name_ok(n))?
                .to_owned(),
            online: state != "offline",
            here: state == "playing" && f["game"] == GAME,
        })
    });
    Some(friends.collect())
}

/// What the game reads, a line for each friend: id, state (0 offline, 1 online, 2 playing online), whether in this
/// game, what their game shows (`-`: nothing), gamertag.
fn text(friends: &[Friend], shown: &HashMap<String, String>) -> String {
    let line = |f: &Friend| {
        let data = shown.get(&f.name.to_ascii_lowercase());
        let online = f.online || data.is_some();
        let here = f.here || data.is_some();
        let data = data.filter(|d| shown_ok(d));
        let state = if data.is_some() { 2 } else { u8::from(online) };
        let data = data.map_or("-", String::as_str);
        format!(
            "{} {state} {} {data} {}\n",
            pid(&f.name),
            u8::from(here),
            f.name
        )
    };
    friends.iter().map(line).collect()
}

pub struct Watch {
    pub accounts: String,
    pub account: Box<dyn Fn() -> Option<Account> + Send>,
    /// The seat the game plays on: another one when the server was entered again.
    pub seat: Arc<Mutex<Seat>>,
    /// This player's sign-in while the game runs. The Identity Provider takes one at a time, so a new seat is asked
    /// for with it ([`super::seat::Keeper`]).
    pub presence: Arc<Mutex<Option<String>>>,
    /// What the game reads, and what it writes.
    pub friends: PathBuf,
    pub shown: PathBuf,
    pub status: PathBuf,
    pub race: PathBuf,
}

impl Watch {
    fn seat(&self) -> Seat {
        self.seat
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .clone()
    }

    fn hold(&self, token: Option<&String>) {
        *self.presence.lock().unwrap_or_else(PoisonError::into_inner) = token.cloned();
    }

    fn url(&self, path: &str) -> String {
        format!("{}/identity/v1/{path}", self.accounts)
    }

    /// Signs in for as long as the game runs: friends see that this player is online, in which game and where.
    fn sign_in(&self) -> Option<String> {
        let account = (self.account)()?;
        let body = json!({"name": account.name, "pin": account.secret});
        let answer = request("POST", &self.url("presence"), None, Some(&body));
        let token = answer.text("token").to_owned();
        if !answer.ok() || token.is_empty() {
            return None;
        }
        let activity = json!({"game": GAME, "server": self.seat().server, "joinable": false});
        request(
            "PUT",
            &self.url("presence/activity"),
            Some(&token),
            Some(&activity),
        );
        Some(token)
    }

    /// The game server reads this player's friends again, so a new one can join them at once.
    fn tell_server(&self, token: &str) {
        let seat = self.seat();
        let body = json!({"aud": seat.server});
        let answer = request("POST", &self.url("tokens"), Some(token), Some(&body));
        if answer.ok() {
            let body = json!({"identityToken": answer.text("token")});
            let url = format!("{}/identity", seat.url());
            request("PUT", &url, Some(&seat.key), Some(&body));
        }
    }

    /// Shows friends where this game's player is, and says where they are. `None`: the server did not answer.
    fn exchange(&self) -> Option<HashMap<String, String>> {
        let mine = fs::read_to_string(&self.shown).unwrap_or_default();
        let mine = mine.trim();
        let data = if shown_ok(mine) { mine } else { "" };
        let seat = self.seat();
        let url = format!("{}/presence", seat.url());
        let answer = request("PUT", &url, Some(&seat.key), Some(&json!({"data": data})));
        let friends = answer.body["friends"].as_array().filter(|_| answer.ok())?;
        let shown = friends.iter().filter_map(|f| {
            let name = f["name"].as_str()?.to_ascii_lowercase();
            Some((name, f["data"].as_str()?.to_owned()))
        });
        Some(shown.collect())
    }

    /// Replaced in one step: the game never reads half a list.
    fn write(path: &Path, text: &str) -> bool {
        let new = path.with_extension("new");
        fs::write(&new, text)
            .and_then(|()| fs::rename(&new, path))
            .is_ok()
    }

    /// Until `stopped` ends.
    pub fn run(&self, stopped: &Receiver<()>) {
        let mut token: Option<String> = None;
        let mut tried: Option<Instant> = None;
        let mut listed: Option<Instant> = None;
        let mut list = Vec::new();
        let mut shown = HashMap::new();
        // The friends the game server has: it read them with the seat.
        let mut told: Option<HashSet<String>> = None;
        let mut told_at = Instant::now();
        let mut written = None;
        let gamertag = (self.account)().map(|a| a.name).unwrap_or_default();
        let mut rooms = Rooms::default();
        let mut raced: Option<(Option<u32>, Instant)> = None;
        let mut status = None;
        loop {
            let due = |last: Option<Instant>, every| last.is_none_or(|at| at.elapsed() >= every);
            if token.is_none() && due(tried, SIGN_IN_AGAIN) {
                tried = Some(Instant::now());
                token = self.sign_in();
                self.hold(token.as_ref());
                listed = None;
            }
            if let Some(bearer) = token.clone().filter(|_| due(listed, LIST)) {
                listed = Some(Instant::now());
                let answer = request("GET", &self.url("friends"), Some(&bearer), None);
                if answer.status == 401 {
                    token = None;
                    self.hold(None);
                } else if let Some(new) = friends(&answer.body).filter(|_| answer.ok()) {
                    let names: HashSet<_> =
                        new.iter().map(|f| f.name.to_ascii_lowercase()).collect();
                    list = new;
                    if *told.get_or_insert_with(|| names.clone()) != names
                        && told_at.elapsed() >= TELL_SERVER
                    {
                        self.tell_server(&bearer);
                        (told, told_at) = (Some(names), Instant::now());
                    }
                }
            }
            shown = self.exchange().unwrap_or(shown);
            let text = text(&list, &shown);
            if written.as_ref() != Some(&text) && Self::write(&self.friends, &text) {
                written = Some(text);
            }
            let course = rooms::course(&self.race);
            if raced.is_none_or(|(last, at)| last != course || at.elapsed() >= ROOMS) {
                raced = Some((course, Instant::now()));
                rooms = rooms::exchange(&self.seat(), course).unwrap_or(rooms);
            }
            let text = rooms::text(&gamertag, &rooms);
            if status.as_ref() != Some(&text) && Self::write(&self.status, &text) {
                status = Some(text);
            }
            if stopped.recv_timeout(EXCHANGE) != Err(RecvTimeoutError::Timeout) {
                break;
            }
        }
        self.hold(None);
        if let Some(token) = token {
            request("DELETE", &self.url("presence"), Some(&token), None);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn hex(text: &str) -> String {
        let mut bytes = text.as_bytes().to_vec();
        bytes.resize(SHOWN, 0);
        bytes.iter().map(|b| format!("{b:02x}")).collect()
    }

    #[test]
    fn a_friend_has_the_id_the_game_server_gives() {
        // The same numbers as in NPLN's `nex::seats`.
        assert_eq!(
            (pid("Ana"), pid("ANA")),
            (2681591406612245010, 2681591406612245010)
        );
    }

    #[test]
    fn only_whole_texts_reach_the_game() {
        assert!(shown_ok(&hex(
            "GameMode\x003\0GID\x0012\0CompeID\0\0EnableJoin\x001\0"
        )));
        // What the game shows of a room for friends.
        assert!(shown_ok(&hex(
            "sys_description\0Playing with Friends\0GameMode\x006\0GID\x001\0CompeID\x000\0EnableJoin\x001\0"
        )));
        for bad in [
            String::new(),
            hex(""),
            hex("GID"),
            hex("GID\x005\0odd"),
            hex("\x005"),
            hex("GID\x00a\tb"),
            hex(&"x".repeat(SHOWN)),
            hex("GID\x005")[2..].to_owned(),
            "é".repeat(SHOWN),
            "zz".repeat(SHOWN),
        ] {
            assert!(!shown_ok(&bad), "{bad}");
        }
    }

    #[test]
    fn what_the_game_reads() {
        let body = json!({"friends": [
            {"name": "Ana", "state": "playing", "game": GAME},
            {"name": "Bia", "state": "playing", "game": "another"},
            {"name": "Cai", "state": "offline"},
            {"name": "Dio", "state": "playing", "game": GAME},
            {"name": "two words", "state": "online"}]});
        let room = hex("GID\x005");
        let shown = HashMap::from([
            ("ana".to_owned(), room.clone()),
            ("dio".to_owned(), "broken".to_owned()),
        ]);
        let read = text(&friends(&body).unwrap(), &shown);
        let lines = [
            format!("{} 2 1 {room} Ana\n", pid("Ana")),
            format!("{} 1 0 - Bia\n", pid("Bia")),
            format!("{} 0 0 - Cai\n", pid("Cai")),
            format!("{} 1 1 - Dio\n", pid("Dio")),
        ];
        assert_eq!(read, lines.concat());
        assert!(friends(&json!({"error": {}})).is_none());
    }
}

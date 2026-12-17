// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 anarqz (InfinityMP) and contributors. Part of MK8-online, GPL-3.0-or-later (see LICENSE).
//! Infinity: one account for every game of the network, made or signed in with Discord. The Identity Provider joins
//! the player to the Discord server, asks them to accept its rules and checks how old their Discord account is; the
//! launcher only starts the sign-in and keeps the account it gives. Game servers ask the Identity Provider again
//! while someone plays, so leaving the Discord server also ends that.
mod friends;
mod rooms;
mod seat;
mod store;

pub use seat::{Keeper, Seat};

use mk8_manifest::{load, save, Result};
use serde_json::{json, Value};
use std::{
    io::Write,
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::{Arc, Mutex, MutexGuard, PoisonError},
    time::{Duration, Instant, SystemTime},
};
use store::{Account, Store};

const ACCOUNTS: &str = "https://id.infinitymp.dev";
const DIRECTORY: &str = "https://beholder.infinitymp.dev";
/// The first addresses of the same Identity Provider and directory. A request that gets no answer from the address
/// above goes to the one here instead, and the player sees nothing of it ([`request`]).
const FALLBACKS: [(&str, &str); 2] = [
    (ACCOUNTS, ORIGIN),
    (DIRECTORY, "https://beholder.anarqz.dev"),
];
/// The Identity Provider's first address: how servers in the directory name it, and what the accounts every Infinity
/// game of this user shares are kept under (store.rs), so a new address signs nobody out.
const ORIGIN: &str = "https://id.anarqz.dev";
pub const DISCORD: &str = "https://discord.gg/ZQqmRuD4MJ";
pub const PRIVACY: &str = "https://id.infinitymp.dev/privacy";
/// This game's id in the server directory.
const GAME: &str = "deluxekartmp";

const RECHECK: Duration = Duration::from_secs(60);
const RELIST: Duration = Duration::from_secs(15);
const MAX_SERVERS: usize = 50;

#[derive(Clone, Copy, Default, PartialEq)]
enum Stage {
    #[default]
    Idle,
    Starting,
    /// The browser has not come back from Discord.
    Waiting,
    /// The browser shows the rules and the confirmation.
    Confirming,
    /// A new account needs a gamertag.
    Choose,
    Finishing,
}

impl Stage {
    fn name(self) -> &'static str {
        match self {
            Self::Idle => "idle",
            Self::Starting => "starting",
            Self::Waiting => "waiting",
            Self::Confirming => "confirming",
            Self::Choose => "choose",
            Self::Finishing => "finishing",
        }
    }
}

#[derive(Default)]
struct State {
    /// The sign-in running: the answers of an older one are dropped.
    attempt: u64,
    stage: Stage,
    code: String,
    url: String,
    poll_token: String,
    ends: Option<Instant>,
    suggested: String,
    discord_name: String,
    error: Option<String>,

    account: Option<Account>,
    stamp: Option<Option<SystemTime>>,
    /// Why the account can't play now: the Identity Provider's code. `None` with `checked`: it can.
    refusal: Option<String>,
    checked: Option<Instant>,
    verified: bool,
    checking: bool,

    servers: Option<Vec<Value>>,
    listed: Option<Instant>,
    listing: bool,
    /// The address of the server the player chose. `None`: an official one is chosen for them.
    chosen: Option<String>,

    /// Each press of Play, or leaving: the answers for an older one are dropped.
    joins: u64,
    play: Option<Play>,
    play_error: Option<String>,
}

/// A server the player is entering.
struct Play {
    name: String,
    endpoint: String,
    /// `None` until the server answered.
    seat: Option<Seat>,
}

impl State {
    fn end(&mut self, error: Option<String>) {
        self.attempt += 1;
        self.stage = Stage::Idle;
        self.error = error;
        self.ends = None;
        for text in [
            &mut self.code,
            &mut self.url,
            &mut self.poll_token,
            &mut self.suggested,
            &mut self.discord_name,
        ] {
            text.clear();
        }
    }

    fn keep(&mut self, account: Option<Account>) {
        if self.account != account {
            self.account = account;
            (self.refusal, self.checked, self.verified) = (None, None, false);
        }
    }

    /// The address of the server the game starts on.
    fn selected(&self) -> Option<&str> {
        let servers = self.servers.as_deref().filter(|_| self.verified)?;
        select(servers, self.chosen.as_deref())?["endpoint"].as_str()
    }
}

/// The server the player chose while it is listed, else the first official one with a free place. When all of them are
/// full, the first: it has a line. Nobody is sent to a community server they did not choose.
fn select<'a>(servers: &'a [Value], chosen: Option<&str>) -> Option<&'a Value> {
    let chosen = chosen.and_then(|endpoint| servers.iter().find(|s| s["endpoint"] == endpoint));
    let mut official = servers.iter().filter(|s| s["official"] == true);
    let free = |s: &&Value| s["players"].as_u64() < s["capacity"].as_u64() && s["queued"] == 0;
    chosen
        .or_else(|| official.clone().find(free))
        .or_else(|| official.next())
}

struct Inner {
    accounts: String,
    directory: String,
    store: Option<Store>,
    /// Where this launcher keeps the server the player chose.
    choice: PathBuf,
    state: Mutex<State>,
}

pub struct Infinity(Arc<Inner>);

struct Answer {
    /// 0: nobody answered.
    status: u16,
    body: Value,
}

impl Answer {
    fn text(&self, key: &str) -> &str {
        self.body[key].as_str().unwrap_or("")
    }
    fn ok(&self) -> bool {
        (200..300).contains(&self.status)
    }
    fn code(&self) -> &str {
        match self.body["error"]["code"].as_str() {
            Some(code) => code,
            None if self.status == 0 => "OFFLINE",
            None if self.status == 429 => "RATE_LIMITED",
            None => "BAD_ANSWER",
        }
    }
}

/// What the player reads for a code of the Identity Provider.
fn message(code: &str) -> String {
    match code {
        "OFFLINE" | "BAD_ANSWER" | "DISCORD_UNREACHABLE" | "BUSY" => {
            "O Infinity não respondeu. Verifique a conexão e tente de novo."
        }
        "CANCELLED" => "O login foi cancelado no navegador.",
        "EXPIRED" | "SIGN_IN_NOT_FOUND" => "O login expirou. Tente de novo.",
        "BANNED" => "Esta conta está banida do Infinity.",
        "DISCORD_TOO_NEW" => "Sua conta do Discord precisa ter pelo menos 7 dias.",
        "NOT_JOINED" => "Não foi possível colocar você no servidor do Discord. Tente de novo.",
        "DISCORD_REQUIRED" => {
            "Para jogar online, esteja no servidor do Infinity no Discord e aceite as regras. Entre com o Discord de novo."
        }
        "PRIVACY_REQUIRED" | "PRIVACY_VERSION" => {
            "A política de privacidade do Infinity mudou. Entre com o Discord de novo."
        }
        "PROFILE_NOT_FOUND" | "PIN_WRONG" | "PIN_WAIT" => {
            "O Infinity não reconhece mais esta conta. Entre com o Discord de novo."
        }
        "DISCORD_HAS_GAMERTAG" => "Sua conta do Discord já tem outro gamertag. Saia e entre com ele.",
        "NAME_INVALID" => "Use de 3 a 16 letras, números, - ou _.",
        "NAME_REGISTERED" | "NAME_RESERVED" => "Este gamertag já está em uso. Escolha outro.",
        "SERVER_OFFLINE" | "IDENTITY_UNAVAILABLE" => "O servidor não respondeu. Tente de novo.",
        "NAME_TAKEN" => "Esta conta já está jogando em outro lugar. Feche o outro jogo e espere um minuto.",
        "QUEUE_FULL" => "O servidor e a fila estão cheios. Tente mais tarde.",
        "RATE_LIMITED" | "CREATE_WAIT" => "Muitas tentativas. Espere alguns minutos e tente de novo.",
        other => return format!("O Infinity recusou o acesso: {other}"),
    }
    .into()
}

/// An address from the environment, for tests: only this computer.
fn local_override(variable: &str, official: &str) -> String {
    std::env::var(variable)
        .ok()
        .filter(|url| {
            url.strip_prefix("http://127.0.0.1:")
                .is_some_and(|port| port.parse::<u16>().is_ok())
        })
        .unwrap_or_else(|| official.to_owned())
}

/// Whether `a` and `b` are addresses of the same Identity Provider.
fn same_accounts(a: &str, b: &str) -> bool {
    a == b || [a, b].iter().all(|url| [ACCOUNTS, ORIGIN].contains(url))
}

/// The same address at InfinityMP's first domain, for one on its own domain.
fn fallback(url: &str) -> Option<String> {
    FALLBACKS.iter().find_map(|(new, old)| {
        let rest = url.strip_prefix(new)?;
        (rest.is_empty() || rest.starts_with(['/', '?'])).then(|| format!("{old}{rest}"))
    })
}

/// One request. When the address gets no answer at all and has an older one ([`FALLBACKS`]), the request goes there.
fn request(method: &str, url: &str, bearer: Option<&str>, body: Option<&Value>) -> Answer {
    let answer = fetch(method, url, bearer, body);
    match fallback(url) {
        Some(older) if answer.status == 0 => fetch(method, &older, bearer, body),
        _ => answer,
    }
}

/// Address, sign-in and contents go through curl's standard input: a command line is no secret.
fn fetch(method: &str, url: &str, bearer: Option<&str>, body: Option<&Value>) -> Answer {
    let quoted = |text: &str| {
        let text = text.replace('\\', "\\\\").replace('"', "\\\"");
        format!("\"{}\"", text.replace(['\r', '\n'], " "))
    };
    let mut config = format!("url = {}\nrequest = {method}\n", quoted(url));
    if let Some(bearer) = bearer {
        config += &format!(
            "header = {}\n",
            quoted(&format!("Authorization: Bearer {bearer}"))
        );
    }
    if let Some(body) = body {
        config += "header = \"Content-Type: application/json\"\n";
        config += &format!("data-raw = {}\n", quoted(&body.to_string()));
    }
    let scheme = if url.starts_with("http://127.0.0.1:") {
        "=http"
    } else {
        "=https"
    };
    let none = Answer {
        status: 0,
        body: Value::Null,
    };
    let mut curl = Command::new("curl");
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        curl.creation_flags(0x08000000);
    }
    let child = curl
        .args(["--disable", "--silent", "--max-time", "15"])
        .args(["--max-filesize", "262144", "--proto", scheme])
        .args(["--user-agent", "MK8-online-launcher"])
        .args(["--write-out", "\n%{http_code}", "--config", "-"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn();
    let Ok(mut child) = child else { return none };
    let sent = child
        .stdin
        .take()
        .expect("configured child pipe")
        .write_all(config.as_bytes());
    let Ok(output) = child.wait_with_output() else {
        return none;
    };
    if sent.is_err() || !output.status.success() {
        return none;
    }
    let text = String::from_utf8_lossy(&output.stdout);
    let (body, status) = text.rsplit_once('\n').unwrap_or(("", "0"));
    Answer {
        status: status.trim().parse().unwrap_or(0),
        body: serde_json::from_str(body).unwrap_or(Value::Null),
    }
}

impl Inner {
    fn state(&self) -> MutexGuard<'_, State> {
        self.state.lock().unwrap_or_else(PoisonError::into_inner)
    }

    /// The state, while sign-in `attempt` is still the one running.
    fn during(&self, attempt: u64) -> Option<MutexGuard<'_, State>> {
        Some(self.state()).filter(|state| state.attempt == attempt)
    }

    fn account_call(&self, path: &str, body: &Value) -> Answer {
        let url = format!("{}/identity/v1/{path}", self.accounts);
        request("POST", &url, None, Some(body))
    }

    fn sign_in(&self, attempt: u64, link: Option<Account>, open: bool) {
        let device = if cfg!(windows) {
            "Windows PC"
        } else {
            "Linux PC"
        };
        let body = match &link {
            Some(a) => json!({"device": device, "mode": "link", "name": a.name, "pin": a.secret}),
            None => json!({"device": device}),
        };
        let begun = self.account_call("discord/oauth/begin", &body);
        let token = begun.text("pollToken").to_owned();
        let url = begun.text("url").to_owned();
        {
            let Some(mut state) = self.during(attempt) else {
                return;
            };
            if !begun.ok() {
                return state.end(Some(message(begun.code())));
            }
            // The page must be the Identity Provider's own, at any of its addresses.
            let own = [self.accounts.as_str(), ACCOUNTS, ORIGIN]
                .into_iter()
                .filter(|address| same_accounts(address, &self.accounts))
                .any(|address| {
                    url.strip_prefix(address)
                        .is_some_and(|rest| rest.starts_with('/'))
                });
            if !own || token.is_empty() {
                return state.end(Some(message("BAD_ANSWER")));
            }
            let seconds = begun.body["expiresIn"].as_u64().unwrap_or(600).min(3600);
            state.stage = Stage::Waiting;
            state.code = begun.text("shownCode").to_owned();
            state.url.clone_from(&url);
            state.poll_token.clone_from(&token);
            state.ends = Some(Instant::now() + Duration::from_secs(seconds));
        }
        if open {
            let _ = crate::server::open_url(&url);
        }
        let interval = begun.body["interval"].as_u64().unwrap_or(2).clamp(1, 30);
        loop {
            std::thread::sleep(Duration::from_secs(interval));
            if self.during(attempt).is_none() {
                return;
            }
            let answer = self.account_call("discord/oauth/poll", &json!({"pollToken": token}));
            let Some(mut state) = self.during(attempt) else {
                return;
            };
            if state.ends.is_some_and(|ends| ends <= Instant::now()) || answer.status == 404 {
                return state.end(Some(message("EXPIRED")));
            }
            if !answer.ok() {
                continue; // a moment without an answer ends nothing
            }
            match answer.text("state") {
                "waiting" => state.stage = Stage::Waiting,
                "confirming" => state.stage = Stage::Confirming,
                "choose" => {
                    state.stage = Stage::Choose;
                    state.suggested = answer.text("suggested").to_owned();
                    state.discord_name = answer.text("discordName").to_owned();
                    return;
                }
                _ => {
                    drop(state);
                    return self.signed_in(attempt, &answer, link);
                }
            }
        }
    }

    /// `done` or `failed`.
    fn signed_in(&self, attempt: u64, answer: &Answer, link: Option<Account>) {
        let account = if answer.text("state") != "done" {
            let code = match answer.text("code") {
                "" => "BAD_ANSWER",
                code => code,
            };
            Err(message(code))
        } else if let Some(linked) = link {
            // The gamertag is tied now, and keeps what signs it in.
            Ok(Account {
                discord: true,
                ..linked
            })
        } else {
            let secret = match answer.text("deviceKey") {
                "" => answer.text("pin"),
                key => key,
            };
            Ok(Account {
                name: answer.text("name").to_owned(),
                secret: secret.to_owned(),
                discord: true,
                ..Account::default()
            })
        };
        let account = account.and_then(|account| {
            if !store::name_ok(&account.name) || !store::secret_ok(&account.secret) {
                return Err(message("BAD_ANSWER"));
            }
            self.store()?.put(&account)?;
            Ok(account)
        });
        let Some(mut state) = self.during(attempt) else {
            return;
        };
        match account {
            Ok(account) => {
                state.end(None);
                state.keep(Some(account));
                state.stamp = None;
                (state.refusal, state.checked, state.verified) = (None, None, false);
                // Whoever signs in starts on an official server.
                state.chosen = None;
                let _ = std::fs::remove_file(&self.choice);
            }
            Err(error) => state.end(Some(error)),
        }
    }

    fn finish(&self, attempt: u64, token: &str, name: &str) {
        let answer = self.account_call(
            "discord/oauth/finish",
            &json!({"pollToken": token, "name": name}),
        );
        if answer.ok() {
            return self.signed_in(attempt, &answer, None);
        }
        let Some(mut state) = self.during(attempt) else {
            return;
        };
        if answer.status == 404 {
            return state.end(Some(message("EXPIRED")));
        }
        // The name was refused: another may be asked for.
        state.stage = Stage::Choose;
        state.suggested = name.to_owned();
        state.error = Some(message(answer.code()));
    }

    fn store(&self) -> Result<&Store> {
        Ok(self
            .store
            .as_ref()
            .ok_or("Não foi possível salvar a conta do Infinity.")?)
    }

    /// Whether `account` may play: still in the Discord server, not banned, not deleted.
    fn check(&self, account: Account) {
        let body = json!({"name": account.name, "pin": account.secret});
        let answer = self.account_call("presence", &body);
        if answer.ok() {
            let url = format!("{}/identity/v1/presence", self.accounts);
            request("DELETE", &url, Some(answer.text("token")), None);
        }
        let mut state = self.state();
        state.checking = false;
        if state.account.as_ref() != Some(&account) {
            return;
        }
        state.checked = Some(Instant::now());
        if answer.ok() || answer.code() == "NAME_TAKEN" {
            (state.verified, state.refusal) = (true, None);
            if let Some(accepted) = answer.body["privacyAccepted"].as_bool() {
                let known = Account {
                    consent: accepted,
                    privacy: match accepted {
                        true => answer.text("privacyVersion").to_owned(),
                        false => String::new(),
                    },
                    ..account.clone()
                };
                if known != account && self.store().and_then(|s| s.put(&known)).is_ok() {
                    state.account = Some(known);
                    state.stamp = None;
                }
            }
        } else if answer.status == 0 || answer.status == 429 || answer.status >= 500 {
            // Nothing was said about the account.
            state.refusal = Some("OFFLINE".into());
        } else {
            (state.verified, state.refusal) = (false, Some(answer.code().to_owned()));
        }
    }

    /// Takes a seat on the server of press `joins` of Play, waiting in line for one.
    fn join(&self, joins: u64, account: &Account, endpoint: &str) {
        let mut joined = Seat::join(&self.accounts, account, endpoint);
        loop {
            let mut state = self.state();
            if state.joins != joins {
                drop(state);
                if let Ok(seat) = joined {
                    seat.leave();
                }
                return;
            }
            let mut seat = match joined {
                Ok(seat) => seat,
                Err(code) => {
                    state.play = None;
                    state.play_error = Some(message(&code));
                    return;
                }
            };
            if let Some(play) = &mut state.play {
                play.seat = Some(seat.clone());
            }
            drop(state);
            if seat.seated() {
                return;
            }
            std::thread::sleep(seat.wait());
            joined = match seat.poll() {
                Err(code) if seat::lost(&code) => Seat::join(&self.accounts, account, endpoint),
                // A moment without an answer loses no place.
                _ => Ok(seat),
            };
        }
    }

    fn list(&self) {
        let url = format!("{}/v2/{GAME}/listings", self.directory);
        let answer = request("GET", &url, None, None);
        let servers = match answer.status {
            200 => Some(servers(&answer.body, &self.accounts)),
            404 => Some(Vec::new()), // the directory does not know this game yet
            _ => None,
        };
        let mut state = self.state();
        state.listing = false;
        state.listed = Some(Instant::now());
        state.servers = servers;
    }
}

/// The servers whose players are this account's, the official ones first: no number of others pushes them out.
fn servers(body: &Value, accounts: &str) -> Vec<Value> {
    let items = body["items"].as_array().map_or(&[][..], Vec::as_slice);
    let mut items: Vec<_> = items
        .iter()
        .filter(|s| {
            s["identity"]
                .as_str()
                .is_some_and(|id| same_accounts(id, accounts))
        })
        .filter(|s| s["name"].is_string())
        .filter(|s| s["endpoint"].as_str().is_some_and(seat::server_ok))
        .collect();
    items.sort_by_key(|s| s["official"] != true);
    items
        .into_iter()
        .take(MAX_SERVERS)
        .map(|s| {
            json!({"name": s["name"], "endpoint": s["endpoint"], "players": s["players"].as_u64().unwrap_or(0),
                "capacity": s["capacity"].as_u64().unwrap_or(0),
                "queued": s["meta"]["queued"].as_u64().unwrap_or(0), "official": s["official"] == true})
        })
        .collect()
}

impl Infinity {
    pub fn new(local: &Path) -> Self {
        let accounts = local_override("MK8_INFINITY_ACCOUNTS", ACCOUNTS);
        // A test service never meets the user's own accounts.
        let (folder, origin) = match accounts.as_str() {
            ACCOUNTS => (store::folder(), ORIGIN),
            _ => (
                std::env::var_os("MK8_INFINITY_STORE").map(Into::into),
                accounts.as_str(),
            ),
        };
        let store = folder.map(|folder| Store::new(folder, origin));
        let choice = local.join("infinity-server.json");
        let state = State {
            chosen: load(&choice).ok(),
            ..State::default()
        };
        Self(Arc::new(Inner {
            choice,
            store,
            directory: local_override("MK8_INFINITY_DIRECTORY", DIRECTORY),
            accounts,
            state: Mutex::new(state),
        }))
    }

    fn spawn(&self, work: impl FnOnce(&Inner) + Send + 'static) {
        let inner = self.0.clone();
        std::thread::spawn(move || work(&inner));
    }

    /// What the Online and Play pages show. Looks after the account and the server list in the background. `browsing`:
    /// the player is looking at the servers. Otherwise only who has an account needs them.
    pub fn status(&self, browsing: bool) -> Value {
        let mut state = self.0.state();
        if state.ends.is_some_and(|ends| ends <= Instant::now()) {
            state.end(Some(message("EXPIRED")));
        }
        if let Some(store) = &self.0.store {
            let stamp = store.stamp();
            if state.stamp != Some(stamp) {
                match store.get() {
                    Ok(account) => {
                        state.stamp = Some(stamp);
                        state.keep(account);
                    }
                    Err(error) if state.error.is_none() => state.error = Some(error),
                    Err(_) => {}
                }
            }
        }
        let due = |last: Option<Instant>, every| last.is_none_or(|at| at.elapsed() >= every);
        if !state.checking && due(state.checked, RECHECK) {
            if let Some(account) = state.account.clone() {
                state.checking = true;
                self.spawn(move |inner| inner.check(account));
            }
        }
        let wanted = browsing || state.account.is_some();
        if wanted && !state.listing && due(state.listed, RELIST) {
            state.listing = true;
            self.spawn(Inner::list);
        }
        let seconds = state
            .ends
            .map(|ends| ends.saturating_duration_since(Instant::now()).as_secs());
        json!({
            "stage": state.stage.name(), "code": state.code, "url": state.url, "seconds": seconds,
            "suggested": state.suggested, "discord_name": state.discord_name, "error": state.error,
            "name": state.account.as_ref().map(|a| &a.name),
            "verified": state.verified,
            "refusal": state.refusal.as_deref().map(message),
            "servers": state.servers, "selected": state.selected(), "listed": state.listed.is_some(),
            "play": state.play.as_ref().map(|play| json!({
                "name": play.name, "endpoint": play.endpoint,
                "position": play.seat.as_ref().map_or(0, |seat| seat.position)})),
            "play_error": state.play_error,
            // A sign-in can fix what the Identity Provider refused, not a lost connection.
            "can_sign_in": state.account.is_none()
                || state.refusal.as_deref().is_some_and(|code| code != "OFFLINE"),
        })
    }

    /// Starts a sign-in with Discord. `open`: the page opens in the browser.
    pub fn login(&self, open: bool) -> Result<()> {
        self.0.store()?;
        let mut state = self.0.state();
        state.end(None);
        state.stage = Stage::Starting;
        let attempt = state.attempt;
        // A gamertag with a PIN that is not tied to Discord is tied now, instead of asking for a new one.
        let link = state.account.clone().filter(|a| {
            store::is_pin(&a.secret) && state.refusal.as_deref() == Some("DISCORD_REQUIRED")
        });
        self.spawn(move |inner| inner.sign_in(attempt, link, open));
        Ok(())
    }

    pub fn cancel(&self) {
        self.0.state().end(None);
    }

    pub fn reopen(&self) -> Result<()> {
        let url = self.0.state().url.clone();
        if url.is_empty() {
            return Err(message("EXPIRED"));
        }
        crate::server::open_url(&url)
    }

    /// The gamertag of a new account.
    pub fn choose(&self, name: &str) -> Result<()> {
        let name = name.trim().to_owned();
        if !store::name_ok(&name) {
            return Err(message("NAME_INVALID"));
        }
        let mut state = self.0.state();
        if state.stage != Stage::Choose {
            return Err(message("EXPIRED"));
        }
        state.stage = Stage::Finishing;
        state.error = None;
        let (attempt, token) = (state.attempt, state.poll_token.clone());
        self.spawn(move |inner| inner.finish(attempt, &token, &name));
        Ok(())
    }

    /// Chooses the server the game starts on, from now on.
    pub fn choose_server(&self, endpoint: &str) -> Result<()> {
        let mut state = self.0.state();
        let listed = state.servers.iter().flatten();
        if !listed.into_iter().any(|s| s["endpoint"] == endpoint) {
            return Err(message("SERVER_OFFLINE"));
        }
        save(&self.0.choice, &endpoint)?;
        state.chosen = Some(endpoint.to_owned());
        state.play_error = None;
        Ok(())
    }

    /// Enters a listed server. The game starts once [`Self::seated`] gives the seat.
    pub fn play(&self, endpoint: &str) -> Result<()> {
        let mut state = self.0.state();
        if state.play.is_some() {
            return Err("Você já está entrando em um servidor.".into());
        }
        let account = state.account.clone().filter(|_| state.verified);
        let account = account.ok_or("Entre no Infinity com o Discord antes de jogar.")?;
        let server = state.servers.iter().flatten();
        let name = server
            .filter(|server| server["endpoint"] == endpoint)
            .find_map(|server| server["name"].as_str())
            .ok_or_else(|| message("SERVER_OFFLINE"))?
            .to_owned();
        let endpoint = endpoint.to_owned();
        state.play = Some(Play {
            name,
            endpoint: endpoint.clone(),
            seat: None,
        });
        state.play_error = None;
        state.joins += 1;
        let joins = state.joins;
        self.spawn(move |inner| inner.join(joins, &account, &endpoint));
        Ok(())
    }

    /// The seat, once there is one.
    pub fn seated(&self) -> Option<Seat> {
        let mut state = self.0.state();
        let ready = |play: &Play| play.seat.as_ref().is_some_and(Seat::seated);
        state.play.take_if(|play| ready(play))?.seat
    }

    /// The game did not start: the seat goes back.
    pub fn give_back(&self, seat: Seat, error: String) {
        self.0.state().play_error = Some(error);
        self.spawn(move |_| seat.leave());
    }

    /// Leaves the line, or the seat the game has not started with.
    pub fn leave(&self) {
        if let Some(seat) = self.seated() {
            self.spawn(move |_| seat.leave());
        }
        let mut state = self.0.state();
        state.joins += 1;
        state.play = None;
        state.play_error = None;
    }

    /// Keeps `seat` while the game runs, with the same player's account when the server has to be entered again.
    pub fn keep(self, seat: Seat, local: &std::path::Path) -> Result<Keeper> {
        let accounts = self.0.accounts.clone();
        let inner = self.0;
        let account = move || inner.store().and_then(Store::get);
        Keeper::new(
            seat,
            local,
            &accounts.clone(),
            Box::new({
                let account = account.clone();
                move || account().ok().flatten()
            }),
            move |server| {
                let account = account()?.ok_or("PROFILE_NOT_FOUND")?;
                Seat::join(&accounts, &account, server)
            },
        )
    }

    /// Signs out of every Infinity game of this user.
    pub fn logout(&self) -> Result<()> {
        let mut state = self.0.state();
        if let Some(account) = &state.account {
            self.0.store()?.remove(&account.name)?;
        }
        state.end(None);
        state.keep(None);
        state.stamp = None;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_servers_of_the_same_accounts_are_listed() {
        let body = json!({"items": [
            {"name": "Official", "endpoint": "https://play.example.net", "identity": ACCOUNTS, "players": 3, "capacity": 50, "meta": {"queued": 1}, "official": true},
            {"name": "Not encrypted", "endpoint": "http://play.example.net", "identity": ACCOUNTS},
            {"name": "Elsewhere", "endpoint": "https://play.example.net", "identity": "https://id.example.net", "players": 9, "capacity": 9},
            {"name": "Own accounts", "players": 9, "capacity": 9},
        ]});
        assert_eq!(
            servers(&body, ACCOUNTS),
            [
                json!({"name": "Official", "endpoint": "https://play.example.net", "players": 3, "capacity": 50, "queued": 1, "official": true})
            ]
        );
        assert!(servers(&Value::Null, ACCOUNTS).is_empty());
        // The directory still names the Identity Provider by its first address.
        let first = json!({"items": [{"name": "Official", "endpoint": "https://play.example.net", "identity": ORIGIN}]});
        assert_eq!(servers(&first, ACCOUNTS).len(), 1);
        assert!(servers(&first, "http://127.0.0.1:9").is_empty());

        let server = |name: &str, official: bool| json!({"name": name, "endpoint": "https://play.example.net", "identity": ACCOUNTS, "official": official});
        let mut many = vec![server("Community", false); MAX_SERVERS];
        many.push(server("Official", true));
        let listed = servers(&json!({"items": many}), ACCOUNTS);
        assert_eq!(
            (listed.len(), &listed[0]["name"]),
            (MAX_SERVERS, &json!("Official"))
        );
    }

    #[test]
    fn infinitymp_addresses_fall_back_to_the_first_domain() {
        assert_eq!(
            fallback("https://id.infinitymp.dev/identity/v1/presence").as_deref(),
            Some("https://id.anarqz.dev/identity/v1/presence")
        );
        assert_eq!(
            fallback("https://beholder.infinitymp.dev/v2/deluxekartmp/listings").as_deref(),
            Some("https://beholder.anarqz.dev/v2/deluxekartmp/listings")
        );
        assert_eq!(fallback("https://id.infinitymp.dev.example.net/x"), None);
        assert_eq!(fallback("https://id.anarqz.dev/identity/v1/presence"), None);
        assert_eq!(
            fallback("https://deluxekartmp.anarqz.dev/seat/v1/status"),
            None
        );
        assert!(same_accounts(ACCOUNTS, ORIGIN) && same_accounts(ORIGIN, ACCOUNTS));
        assert!(!same_accounts(ACCOUNTS, "https://id.example.net"));
    }

    #[test]
    fn the_server_a_game_starts_on() {
        let server = |endpoint: &str, players: u64, queued: u64, official: bool| json!({"endpoint": endpoint, "players": players, "capacity": 2, "queued": queued, "official": official});
        let servers = [
            server("full", 2, 0, true),
            server("line", 1, 1, true),
            server("free", 1, 0, true),
            server("community", 0, 0, false),
        ];
        let select =
            |servers, chosen| select(servers, chosen).and_then(|s: &Value| s["endpoint"].as_str());
        assert_eq!(select(&servers, None), Some("free"));
        assert_eq!(select(&servers[..2], None), Some("full"), "there is a line");
        assert_eq!(select(&servers[3..], None), None, "only by choice");
        assert_eq!(select(&servers, Some("community")), Some("community"));
        assert_eq!(select(&servers, Some("full")), Some("full"));
        assert_eq!(select(&servers, Some("gone")), Some("free"));
    }

    #[test]
    fn an_older_sign_in_changes_nothing() {
        let inner = Inner {
            accounts: ACCOUNTS.into(),
            directory: DIRECTORY.into(),
            store: None,
            choice: PathBuf::new(),
            state: Mutex::default(),
        };
        inner.state().end(None);
        inner.state().end(None);
        assert!(inner.during(1).is_none() && inner.during(2).is_some());
    }
}

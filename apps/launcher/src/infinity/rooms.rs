// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 anarqz (InfinityMP) and contributors. Part of MK8-online, GPL-3.0-or-later (see LICENSE).
//! Where the player races, for the game server, and the server's rooms, for the game's own menu. The game writes the
//! course it races on (runtime/mk8/support/infinity_race.h) and reads the rooms (runtime/mk8/ui/menu_infinity.h).
use super::{request, seat::Seat};
use serde_json::{json, Value};
use std::path::Path;

/// The most rooms the game's menu shows.
const MAX: usize = 128;
/// Course ids of MK8 Deluxe 4.0.1, from [`FIRST_COURSE`].
const FIRST_COURSE: usize = 16;
#[rustfmt::skip]
const COURSES: [&str; 107] = [
    "Mario Circuit",
    "Thwomp Ruins",
    "Toad Harbor",
    "Sweet Sweet Canyon",
    "Twisted Mansion",
    "Shy Guy Falls",
    "Bone-Dry Dunes",
    "Cloudtop Cruise",
    "Mount Wario",
    "Electrodrome",
    "Sunshine Airport",
    "Mario Kart Stadium",
    "Water Park",
    "Dolphin Shoals",
    "Bowser's Castle",
    "Rainbow Road",
    "3DS DK Jungle",
    "Wii Moo Moo Meadows",
    "N64 Royal Raceway",
    "N64 Toad's Turnpike",
    "DS Cheep Cheep Beach",
    "GCN Sherbet Land",
    "GBA Mario Circuit",
    "3DS Music Park",
    "Wii Grumble Volcano",
    "SNES Donut Plains 3",
    "GCN Dry Dry Desert",
    "3DS Piranha Plant Slide",
    "DS Tick-Tock Clock",
    "N64 Yoshi Valley",
    "DS Wario Stadium",
    "N64 Rainbow Road",
    "Super Bell Subway",
    "Mute City",
    "Dragon Driftway",
    "Hyrule Circuit",
    "Animal Crossing",
    "Excitebike Arena",
    "Wild Woods",
    "Ice Ice Outpost",
    "GCN Yoshi Circuit",
    "Wii Wario's Gold Mine",
    "SNES Rainbow Road",
    "GBA Ribbon Road",
    "3DS Neo Bowser City",
    "GCN Baby Park",
    "GBA Cheese Land",
    "Big Blue",
    "Animal Crossing",
    "Animal Crossing",
    "Animal Crossing",
    "3DS Wuhu Town",
    "GCN Luigi's Mansion",
    "SNES Battle Course 1",
    "Urchin Underpass",
    "Lunar Colony",
    "Battle Stadium",
    "Dragon Palace",
    "Sweet Sweet Kingdom",
    "Tour Paris Promenade",
    "3DS Toad Circuit",
    "N64 Choco Mountain",
    "Wii Coconut Mall",
    "Tour Tokyo Blur",
    "DS Shroom Ridge",
    "GBA Sky Garden",
    "Ninja Hideaway",
    "Tour New York Minute",
    "SNES Mario Circuit 3",
    "N64 Kalimari Desert",
    "DS Waluigi Pinball",
    "Tour Sydney Sprint",
    "GBA Snow Land",
    "Wii Mushroom Gorge",
    "Sky-High Sundae",
    "Tour London Loop",
    "GBA Boo Lake",
    "3DS Rock Rock Mountain",
    "Wii Maple Treeway",
    "Tour Berlin Byways",
    "DS Peach Gardens",
    "Merry Mountain",
    "3DS Rainbow Road",
    "Tour Amsterdam Drift",
    "GBA Riverside Park",
    "Wii DK Summit",
    "Yoshi's Island",
    "Tour Bangkok Rush",
    "DS Mario Circuit",
    "GCN Waluigi Stadium",
    "Tour Singapore Speedway",
    "Tour Athens Dash",
    "GCN Daisy Cruiser",
    "Wii Moonview Highway",
    "Squeaky Clean Sprint",
    "Tour Los Angeles Laps",
    "GBA Sunset Wilds",
    "Wii Koopa Cape",
    "Tour Vancouver Velocity",
    "Tour Rome Avanti",
    "GCN DK Mountain",
    "Wii Daisy Circuit",
    "Piranha Plant Cove",
    "Tour Madrid Drive",
    "3DS Rosalina's Ice World",
    "SNES Bowser Castle 3",
    "Wii Rainbow Road",
];

/// The course in what the game wrote: its id, or 0 outside a race.
pub fn course(race: &Path) -> Option<u32> {
    let text = std::fs::read_to_string(race).ok()?;
    text.trim().parse().ok().filter(|id| *id != 0)
}

fn course_name(id: &Value) -> Option<&'static str> {
    let index = usize::try_from(id.as_u64()?)
        .ok()?
        .checked_sub(FIRST_COURSE)?;
    COURSES.get(index).copied()
}

/// What the game's menu shows of the server.
#[derive(Debug, Default, PartialEq)]
pub enum Rooms {
    /// It has not answered yet.
    #[default]
    Asking,
    /// It is too old to say.
    Unlisted,
    Listed(Value),
}

/// Says which course the player races on. The answer is the rooms they may know of; `None`: keep the last ones.
pub fn exchange(seat: &Seat, course: Option<u32>) -> Option<Rooms> {
    let body = json!({"course": course});
    let answer = request(
        "PUT",
        &format!("{}/game", seat.url()),
        Some(&seat.key),
        Some(&body),
    );
    if answer.ok() {
        return Some(Rooms::Listed(answer.body));
    }
    // A seat that is lost is taken again; only an address the server does not have means that it can't tell.
    (answer.status == 404 && !super::seat::lost(answer.code())).then_some(Rooms::Unlisted)
}

/// What the game reads: lines of words with a tab between them. Community servers are anyone's, so only short plain
/// words of theirs reach it.
pub fn text(gamertag: &str, rooms: &Rooms) -> String {
    let mut text = format!("player\t{gamertag}\n");
    let listed = match rooms {
        Rooms::Asking => return text,
        Rooms::Unlisted => return text + "unlisted\n",
        Rooms::Listed(listed) => listed,
    };
    let number = |value: &Value| value.as_u64().unwrap_or(0).min(9999);
    let word = |value: &Value| {
        let word = value.as_str().unwrap_or("");
        let plain = (1..=16).contains(&word.len())
            && word.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_');
        if plain { word } else { "-" }.to_owned()
    };
    let known = listed["known"].as_bool().unwrap_or(false);
    text += &format!(
        "online\t{}\t{}\n",
        number(&listed["online"]),
        u8::from(known)
    );
    for room in listed["rooms"].as_array().into_iter().flatten().take(MAX) {
        text += &format!(
            "room\t{}\t{}\t{}\t{}\t{}\t{}\t{}\n",
            word(&room["kind"]),
            word(&room["state"]),
            number(&room["players"]),
            number(&room["capacity"]),
            u8::from(room["yours"] == true),
            word(&room["code"]),
            course_name(&room["course"]).unwrap_or("-"),
        );
    }
    text
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn what_the_game_reads() {
        assert_eq!(text("Ana", &Rooms::Asking), "player\tAna\n");
        assert_eq!(text("Ana", &Rooms::Unlisted), "player\tAna\nunlisted\n");
        let listed = json!({"known": true, "online": 5, "rooms": [
            {"yours": false, "kind": "race", "state": "racing", "players": 4, "capacity": 12, "course": 27},
            {"yours": true, "code": "54321", "kind": "friend", "state": "waiting", "players": 1, "capacity": 8,
             "course": null},
            {"kind": "two words\n", "state": "x".repeat(17), "players": 100_000, "course": 4_000_000_000u64}]});
        assert_eq!(
            text("Ana", &Rooms::Listed(listed)),
            "player\tAna\nonline\t5\t1\n\
             room\trace\tracing\t4\t12\t0\t-\tMario Kart Stadium\n\
             room\tfriend\twaiting\t1\t8\t1\t54321\t-\n\
             room\t-\t-\t9999\t0\t0\t-\t-\n"
        );
    }

    #[test]
    fn courses() {
        assert_eq!(course_name(&json!(16)), Some("Mario Circuit"));
        assert_eq!(course_name(&json!(122)), Some("Wii Rainbow Road"));
        for id in [0, 15, 123] {
            assert_eq!(course_name(&json!(id)), None);
        }
        let file = std::env::temp_dir().join(format!("mk8-course-{}", std::process::id()));
        assert_eq!(course(&file), None);
        for (written, read) in [("27\n", Some(27)), ("0\n", None), ("", None), ("x", None)] {
            std::fs::write(&file, written).unwrap();
            assert_eq!(course(&file), read);
        }
        std::fs::remove_file(file).unwrap();
    }
}

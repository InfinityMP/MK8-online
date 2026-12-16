# User guide

**English** · [Português](../pt-BR/GUIDE.md)

**English** · [Português](../pt-BR/GUIDE.md)

This guide covers installing, configuring and playing MK8-online. On Linux, start with the [Linux guide](LINUX.md) and come back here for the launcher and in-game features. Everything below is experimental; the [technical status](STATUS.md) (in Portuguese) records what has been verified and every change.

- [Requirements](#requirements)
- [Install and play](#install-and-play)
- [Updating, portable mode and uninstalling](#updating-portable-mode-and-uninstalling)
- [Importing save data](#importing-save-data)
- [Mii](#mii)
- [Graphics](#graphics)
- [Controllers](#controllers)
- [In-game menu and settings](#in-game-menu-and-settings)
- [Infinity account](#infinity-account)
- [Online play with Nextendo](#online-play-with-nextendo)
- [Steam rooms with friends](#steam-rooms-with-friends)
- [Booster Course Pass DLC](#booster-course-pass-dlc)
- [CTGP Deluxe course pack](#ctgp-deluxe-course-pack)
- [RomFS mods](#romfs-mods)
- [Console fonts](#console-fonts)
- [Reporting a problem](#reporting-a-problem)
- [Troubleshooting](#troubleshooting)

## Requirements

- **Windows x64** with WebView2. The launcher installs its own private **Python 3.12 x64**.
- **Linux amd64 (experimental):** the AppImage or tarball plus the packages in the [Linux guide](LINUX.md), including **Python 3.12**.
- A GPU and driver exposing **Vulkan 1.3 or newer**. No general minimum CPU/GPU specification has been qualified.
- Your own base game, the **4.0.1 update** and `prod.keys` from your console, or a supported extracted game folder.
- About **28 GiB free** for extraction and preparation (including a 4 GiB safety reserve), plus room for tools and caches. An SSD is recommended.
- Internet for the first tool download (about 0.4 GiB) and for updates.
- **For Miis:** the creator downloads `AFLResHigh_2_3.dat` on first use (see [Mii](#mii)).
- **For Steam rooms:** Steam signed in, plus a compatible 64-bit Steamworks DLL from a game you have installed (see [Steam rooms](#steam-rooms-with-friends)). No Valve file is bundled.

## Install and play

1. Download `MK8-online-<version>-setup.exe` from [Releases](https://github.com/Vnnc1/MK8-online/releases) and choose the application and data folders. Installation is per user and needs no administrator rights. The installer can open the launcher in the same window when it finishes.
2. In **Install → Game files**, select the base game and the 4.0.1 update. The launcher finds keys next to the game, or you can select your own. You can also add an optional Booster Course Pass NSP/NSZ here.
3. Choose **Prepare game**. The launcher downloads missing tools, builds the game and imports any selected DLC. A clean build takes around 30 minutes. If preparation stops, **Try again** reuses finished work.
4. Choose **Play now**, then **Start game**. The launcher skips Nextendo sign-in and connects to Steam when its client is already running. Choose **Start offline** from the arrow to start a local game with online integration off. While the game is running, **Stop game** asks it to close normally. The launcher opens in **Play** on later starts when the build is current.

**Already extracted folder.** Select the parent folder containing `exefs`, `romfs` and `control.nacp` (or `control/control.nacp`). The launcher displays what it finds for the executable, `romfs/Course` and the version read from `control.nacp` before you build. Extract the game with the 4.0.1 update applied. The launcher uses system fonts when no console font folder is configured.

**Game packages.** Select the base game and the 4.0.1 update, plus `prod.keys` if the launcher needs them. The launcher extracts the files during preparation. Direct NSP/NSZ import accepts two verified variants of the base program. The active profile is 4.0.1 AArch64; other game versions and XCI/XCZ import are not validated.

**Data folder:** defaults to `%LOCALAPPDATA%\MK8-online` and survives updates and uninstalling.

**Language:** the launcher and installer offer English, Português (Brasil) and Español (**Language / Idioma**). The game's language is set separately, in **Play → Language**.

**Install → Prepare game → Tools** shows tool progress and logs and lets you install tools separately. CPython comes from the pinned official NuGet package. The launcher verifies the archive and dependency hashes and tries a second source if the pinned Zig download fails on Windows. Keep your antivirus enabled.

## Discord Rich Presence

Discord Rich Presence is off by default. Under **Settings → Launcher settings**, turn on **Discord Rich Presence** to show **Playing MK8 Online** with the project icon, the game title and elapsed time. Changes apply the next time you start the game. Open Discord desktop and allow activity sharing. If the switch is unavailable, `MK8_DISCORD_APP_ID` was set to `0` or to an invalid value.

## Updating, portable mode and uninstalling

**Updating:** use **Support → Update now** for an installed copy. Your data folder and saves are kept. If **Prepare game** offers **Update the build**, choose it to install any missing tools and update the runtime. A compatible game library is reused. The launcher does a full preparation when the library or its build receipt is missing or incompatible. A full preparation records compatibility for later updates.

**Direct play:** `Launcher.exe --play` starts an already prepared solo game without the launcher window. Add `--data-dir "D:\MK8\data"` to select existing data. It still validates files, Vulkan and resource locks, but does not install tools or build the game. Errors return a nonzero exit code. Steam rooms still need the launcher.

**Start with the Windows Portable ZIP.** Extract `MK8-online-<version>-windows-x64-portable.zip` (`MK8-online-<version>-portable.zip` through 0.6.4) to a writable folder before opening `Launcher.exe`. The included `portable.txt` enables portable mode. On first launch, it creates `portable/` beside the executable for the launcher files, tools, and game data. Saves and settings live in `portable/data/` by default. Open the launcher from the same extracted folder each time. A separate installed copy keeps its own data.

**Update a portable copy.** In **Support**, check for updates and choose **Download portable ZIP**. The launcher verifies the download with the release's SHA-256 and shows where it saved the ZIP. Open that folder, close the game and launcher, and replace only `Launcher.exe` using the file from the new ZIP. Keep `portable.txt` and `portable/`. Reopen the launcher and choose **Update the build** if prompted. For older launchers, get the portable ZIP from GitHub Releases and follow the same replacement steps.

**Move or back up a portable copy.** Open the launcher once before moving it. In **Support → Portable mode**, choose **Open portable folder**. Close the game and launcher, then copy or move the whole folder, including `Launcher.exe`, `portable.txt`, and `portable/`. Restart from the new location to repair internal paths and the Python environment. The launcher keeps the previous metadata in `portable/.relocation-backups/`. Update any desktop or Steam shortcuts to point to the new executable. Files selected outside `portable/` stay at their original paths. If you use `--data-dir` outside the portable folder, back up that folder separately and keep the shortcut pointed to it.

**Disk usage on Windows.** On `fix-chore`, a fresh import of the base game and 4.0.1 update stores the playable assets once, in `portable/data/imports/mk8-4.0.1/extracted/romfs` when using the default portable data folder. One NTFS installation used **12.83 GiB on disk** after preparation. Adding the file sizes by path gave **12.93 GiB**. This includes the launcher, tools and build caches, with the source packages stored elsewhere and no DLC installed. Allow the 28 GiB of free space listed above for extraction and preparation.

**Existing installations.** You can keep playing without reimporting. Older installs can show a RomFS under both `imports` and `game-data`. In our previous measurement, those paths shared 11.31 GiB of game assets through NTFS hard links. Keep both folders. When copying an older install to another drive, use a tool that preserves hard links to avoid duplicating the assets.

After an update, completing **Install → Prepare game → Tools** removes recognized obsolete tool versions once the active tools pass verification. Keep the active tools for repairs and rebuilds.

**Uninstalling:** run **Uninstall.exe** next to **Launcher.exe**. By default it keeps saves, Miis, settings and the prepared game; select the same data folder when reinstalling to use them again. Full removal shows the data location and asks for confirmation.

## Importing save data

Close the game and open **Play → Saves → Import save**. Choose the extracted Mario Kart 8 Deluxe 4.0.1 account save folder that directly contains `userdata.dat`. For a ZIP backup, extract it first. Choose **Regular game** or **CTGP Deluxe**, then confirm. The launcher copies the validated progress file and any supported ghost index, ghost files and MKTV replays in that folder. The existing save for the selected mode is replaced as a set.

In **Play → Saves**, **Open active saves** opens the live data used by the game. **Open import backups** opens the snapshots saved before an import replaces an existing save in the chosen mode.

If that mode already has a save, the launcher shows the backup location under `save-backups` in the data folder. To restore a compatible backup, import that folder into the same mode. For manual recovery, close the game and launcher, move the current `save_0` aside and copy the backup in as `save_0`. Use `user-no-mii/save` for Regular or `user-no-mii/save-ctgp` for CTGP.

Imports accept the 4.0.1 save format. An emulator can write a different format when it runs an older game version. Before exporting from a game running 4.0.1, check that it shows the progress you want to import.

## Mii

1. Open **Mii profile** and wait for the first library download. The creator fetches `AFLResHigh_2_3.dat` from an Internet Archive copy of the former Miitomo CDN, checks the ZIP and library by size and SHA-256, and caches it in your data folder for offline use. To use a file you already have, expand **Use a local file**, then **Browse** and **Use**.
2. Type a name (1–10 characters) and choose **Create Mii**. Go through the tabs and pick options; each button previews your Mii with that option. **Body** has type, height, build and favourite colour.
3. Choose **Save Mii**. The launcher prepares the in-game Mii models the first time; **Play** shows progress and unlocks when it finishes.


To move a Mii between builds or PCs, select it under **Mii profile**, save any edits and choose **Export .charinfo**. In the other launcher, choose **Import Switch Mii (.charinfo)** and open the saved file. The imported Mii becomes active. If it already exists, select it in your list.

Solo and Steam rooms use the active Mii. You can keep several Miis and switch between them at the top of the screen. **Mii profile** in the in-game **F1** menu brings this screen forward. Without the library, options stay numbered and faces are not drawn.

To read your own amiibo `.bin` files, open the game's **amiibo** screen and choose **Scan amiibo (F2)**. Pick one file or a folder. Racing Suits unlocked in this menu are stored in the game's save.

## Graphics

Open **Settings → In-game settings → Image**. Original 16:9 is the default. Select Menu theme, Aspect ratio or Bloom for an in-game screenshot.

**Upscaling:** choose a lower internal resolution such as **75%**, then a method:

| Method | Availability |
| --- | --- |
| Bilinear, FSR 1 | Built in |
| FSR 3.1.6 | Optional component |
| FSR 4.1.2 | Optional component, compatible RDNA 4 GPUs |
| DLSS Super Resolution | Optional component, compatible RTX GPUs |

Optional components are downloaded from the vendor after you accept their terms in the launcher. The panel shows the method and dimensions reported by the game; actual input dimensions can be rounded to fit the game's render targets. If a provider is rejected, the game falls back to built-in scaling. In game, **F1 → Settings → Video** lists the same methods; reopen the game through the launcher to load a different temporal provider.

On Linux, the temporal upscalers and FSR 3 frame generation are built on your PC from the vendor SDK on the launcher's **FSR** page after you accept the license. Open that page from the sidebar or the link below the upscaler in Video settings, then select **Upscaling → Version**. To test temporal upscaling by itself, turn **Frame generation** off and restart the game.

**Aspect ratio:** Original 16:9, Stretch, or **Ultrawide (experimental)**. On Windows, Ultrawide shows more of the course between 16:9 and 32:9 and keeps the HUD proportional. With one local driver, it supports Time Trial, Grand Prix, local VS with or without teams, all five local battle modes and Nextendo Worldwide VS. Spectating, split-screen and replays keep their 16:9 framing. Click **Save settings** before starting the game.

**Driving camera distance:** 75% to 150% (100% is the original). It moves the forward and rear driving cameras in those same races. The opening close-up keeps its original distance.

**Split-screen 60 FPS:** off by default. Overrides the 30 FPS cap for three or four local players. A strong GPU is recommended.

**Bloom:** on by default. Turning it off removes the glow around bright surfaces while the lights themselves stay lit.

**Frame generation (experimental, off by default):** interpolates one image between real frames while the game stays at 60 Hz. It needs a high-refresh display and GPU headroom, and does not remove shader stutters.

**FPS counter:** shows game FPS, output FPS and milliseconds per game frame.

## Controllers

SDL-compatible controllers, the keyboard and Switch controllers are supported. Steam Input can stay enabled for Spacewar when playing solo or in a Steam room; an idle virtual Steam controller leaves the player slot free for a physical controller detected through Windows GameInput.

Under **Controls → Stick dead zone**, choose 0–50% to ignore small movements near the center of both sticks. The setting applies to all controllers and defaults to 0%, which preserves the existing response. You can change it in the launcher or in the F1 menu during play.

**Choosing player 1:** at the title screen, press a button on the controller you want. A key, mouse click or tap selects the keyboard (**K** on the keyboard also works). Press **SL** or **SR** for a sideways Joy-Con. With one left and one right Joy-Con, a face button selects the pair; with several halves connected, hold **L** on the left half and **R** on the right half you want to pair, then release both. Return to the title to choose again.

**Adding players:** on the way to character selection, **Controller assignment** highlights the first empty slot. Press **L + R** on a controller, **SL + SR** on a sideways Joy-Con, or **Enter** on an available keyboard to join. **Cancel**, **Esc** or P1's Back button cancels; when everyone has joined, P1 confirms with **OK**.

**Reassigning:** at character selection with two to four local players, press **+** on P1's controller (or the mapped Start key, or click **−/+**) to open the controller menu. Select a row to assign a spare controller or swap two players, then **Apply**.

**Keyboard Splitter on Windows:** MK8-online has one native keyboard slot. If a key moves two players, open the controller menu at character selection and choose **Clear all**. Press the mapped **L + R** on each of the two virtual controllers, in player order, then choose **Apply**. This removes the native keyboard assignment, so only the virtual controllers send input to those players.

**Splitting a pair of Joy-Cons:** in the controller menu, select the player who will receive a half and hold **SL + SR** on that Joy-Con. **Apply** splits the pair and **Cancel** keeps it. Each half then controls its own player. A Pro Controller and the keyboard can be mixed with Joy-Cons in any order.

**Disconnects:** in a local split-screen race, a disconnected player's controls go neutral and others keep racing. An identifiable controller returns to its slot on reconnect.

In an active solo race, if the only assigned controller disconnects, you can reconnect it wirelessly or connect a different controller to take over Player 1. This also works when USB and Bluetooth report different device identities. Explicit player assignments and paired Joy-Cons retain their reservations.

**HD Rumble** works on the original Switch Pro Controller, individual Joy-Cons and one identifiable pair of official Bluetooth Joy-Cons. Windows also has an optional USB mode for DualSense controllers. Other controllers use standard SDL rumble.

The analog stick dead zone defaults to 10%. **Rumble intensity** defaults to 25% for standard rumble and Nintendo controllers, and 50% for DualSense HD over USB. A saved slider value applies to all players, including when you change modes. Set it to 0% to mute all controllers. Earlier On and Off selections carry over to 100% and 0%.

**DualSense HD Rumble over USB (Windows)**

DualSense HD Rumble is off by default. The launcher downloads the library only after you enable it.

1. Connect the DualSense with a USB data cable. Keep its playback device enabled in Windows. Leave your usual speakers or headphones selected for game audio.
2. In **Settings → In-game settings → Controls**, turn on **DualSense HD Rumble (USB)**, save and start the game. If you enable it in **F1 → Controls** during play and see **Pending**, close the menu to save. Choose **F1 → Quit → Quit to Desktop**, then open the game from the launcher. **Restart the Game** stays in the same process and leaves setup pending.
3. On the first enabled start, the launcher downloads [RenHDrum 0.8.0](THIRD_PARTY.md) from GitHub (about 1 MB) and verifies its size and SHA-256. It reuses the verified copy offline and across game rebuilds. The launcher can stay open.

**Pending** and **Setup failed** both keep standard rumble at its usual 25% default. **On** means the launcher verified RenHDrum for this session. The default then becomes 50% for DualSense USB HD. A saved slider value, including 0%, always takes priority. If setup fails, leave the option selected, quit to desktop and start the game through the launcher with internet access to retry. Once the library is loaded, switch HD off and on in F1 to compare both modes during the same session. Turning it off leaves the cache in place.

If you only feel standard rumble, check that the cable carries data, Windows exposes the controller's four-channel 48 kHz audio device and a remapper or Steam Input is not hiding the physical controller. Check **Rumble intensity** and look for `[RenHDrum] DualSense USB ready` in `game.log`. If the launcher option is disabled, update the Windows game build. Bluetooth uses standard rumble. This mode sends vibration to the grips only and leaves the controller speaker and adaptive triggers alone.

**Motion steering:** connect a controller that exposes a gyroscope and accelerometer to SDL. In the race pause menu, press **Y** to enable **Tilt Controls**, then hold the controller like a steering wheel.

For an XInput controller with a local Cemuhook/DSU server, keep your existing button mapping. Close the launcher, set `MK8_DSU=1:0` in its environment and reopen it. This pairs player 1 with server slot 0 at `127.0.0.1:26760`. The format is `player:slot[:port]` with one player from 1–4 and one slot from 0–3. Enable **Tilt Controls** as above. Native SDL sensors and Steam motion take priority. Remove the variable and restart to disable DSU.

On Windows, the game can read motion from one Bluetooth Switch Pro Controller while Steam Input handles its buttons and sticks. The motion reader starts automatically. If the controller disconnects, reconnect it through Bluetooth to resume steering. If motion is unavailable with your setup, you can select **Disable Steam Input** in the game's **Properties → Controller** in Steam and restart to use the native controller. [Steam Input report #164](https://github.com/Vnnc1/MK8-online/issues/164)

## In-game menu and settings

Native is the default in-game menu theme. Neon pairs violet with teal, Glacier uses ice blue, and Ember pairs copper with burgundy. All three use the game’s panels and cursors. In-game notices follow the selected colors.

Open the menu with **Home/Guide**, **Back + Start**, **F1** or the wrench. If Home should stay with the system (on Steam it opens Steam's own menu, for example to quit the game), turn off **Controls → Home opens settings**; Back + Start still opens the menu. In **Settings → Video → Menu theme**, use left and right to try the colors. The shoulder buttons (L/R or LB/RB) switch sections. B goes back one level. You can also choose a theme under **Settings → Video** in the launcher.

Press **F1** or **Back + Start** to open the in-game menu. **Play** resumes or opens your Mii profile; **Settings** has video, audio, controls and mods. Open **Quit** from the main menu to restart, return to the start screen, or quit to desktop. Each action asks for confirmation. The optional **native settings menu** adds a wrench entry to the game's main menu.

The main menu's **Info** button opens a local **How to Play** window covering controls, drifting, items, assists and modes. Close it with **Back to game** or Esc.

In the launcher, **In-game settings** covers video, audio, button icons, and input bindings. Select a binding and press the new input on the corresponding device. **Launcher settings** lets you change the color scheme or enable **Rounded corners**. In-game settings share `user-no-mii/mk8d.ini` with the F1 menu. **Play → Language** offers separate choices for Spanish (Spain), Spanish (Latin America), and Portuguese (Portugal). **Save settings** applies changes on the next start. **Reload from game** reads values saved by the F1 menu. Settings cannot be saved while the game or a preparation is using the data.

**Video → Auto-hide cursor** is on by default. In fullscreen, the pointer hides after two seconds of inactivity. Mouse activity, opening the F1 menu, or leaving fullscreen restores it.

## Infinity account

**Online → Infinity** signs you in with Discord. Online opens on Steam: the launcher contacts Infinity only once you choose it or have an account. Infinity is in **testing (beta)**: InfinityMP runs the official server, in South America. Report problems in the [project issues](https://github.com/Vnnc1/MK8-online/issues) and say whether you played over a direct connection or the relay.

1. Choose **Sign in with Discord** and finish in your browser. Check that the page shows the same code as the launcher.
2. Accept the rules. Signing in adds you to the Infinity Discord server, and your Discord account must be at least 7 days old.
3. Choose a gamertag if this is your first Infinity game.

After you sign in, the launcher selects the first official server with a free place and returns to **Play**, which shows the server under **Start game**. **Play on Infinity** takes your place there, or puts you in line when it is full (**Leave the line** leaves it), and starts the game; then choose **Online Play** in the game. **Start game** works as before and needs no account.

To play on another server, choose **Change server**, then **Use this server**. The official servers come first; open **Community servers** for the ones other people run. The launcher remembers your choice until you sign in again.

In the game, open the **Menu** and choose **Infinity** to see who is on the server, the rooms anyone can join with the course being raced, your own room with its Room ID, and your friends. A room for friends is listed only for who is in it. To join a race or a friend, use **Online Play** in the game. A server older than DeluxeKartMP 0.3.0 does not list its rooms there.

You can only play online while you are in the Discord server. Every Infinity game on this computer shares the account, so **Sign out of Infinity** signs out of all of them. It is saved encrypted for your Windows user, or in a file only your user can read on Linux.

## Online play with Nextendo

Nextendo is unavailable on this branch. **Start game** skips Nextendo sign-in. Use **Online → Infinity**, or **Online → Steam** and LAN Play in the game to race friends.

Under **Online**, select **Remove saved Nextendo sign-in** to clear the local credential for this profile without contacting the service. On Linux this requires a prepared game with keyring support.

## Steam rooms with friends

Each player needs their own prepared game (same 4.0.1 version and DLC setting, with CTGP Deluxe off), a Mii and Steam open. Open **Online → Steam** for invites and rooms. Steam shows the launcher as **Spacewar** (AppID 480, Steam's test app). The launcher lists marked MK8-online rooms from friends as their Steam presence becomes available. Choose **Join** or accept an invite to connect to that Steam room before its host appears in the game's LAN list.

1. As host, choose **Online → Steam → Create room**, then **Invite** next to a friend under **Steam friends**, or use **Invite through Steam**. The host's game opens and creates the LAN room.
2. **Friend:** accept the invite in the launcher (**Accept**), in Steam chat, or with **Join** under the friend's room, and choose **one or two local players**. The game opens the LAN room list and joins; with two players, the second one registers and picks a Mii first.
3. Everyone picks a character and kart; the host sets the rules.

If automatic entry stops, continue by hand: at the main menu hold **L + R** and click the **left stick** to reveal **LAN Play**. The host uses **Create Room**; guests pick the host's room in **Lobby**.

**Steam DLL:** the launcher tries the configured DLL, the data folder and the executable folder, then searches installed Steam libraries, moving to the next candidate if one cannot initialize the required interfaces. If it still reports a missing `SteamAPI_SteamFriends_v017`, set `MK8_STEAM_DLL` to the full path of a compatible `steam_api64.dll` (`libsteam_api.so` on Linux) and restart the launcher.

**Known limits:** a friend whose launcher is closed will see Steam try to open Spacewar; open the launcher and use **Join** instead. A full race between two PCs is not yet qualified, and only two players have been tested (the game supports up to 12 on LAN).

## Booster Course Pass DLC

Import it during preparation (**Game files**) or later in **Play → Additional content → Booster Course Pass**: select the Booster Course Pass v65536 NSP or NSZ (title `0100152000023001`) and, if needed, your keys, then **Import DLC NSP/NSZ…**. The importer verifies NCA hashes, the CNMT and the extracted files. A failed reinstall keeps the previous installation.

In **Play → Additional Content → Booster Course Pass**, use the switch after the launcher verifies the installation. A new import starts disabled. Disabling keeps the imported files and saves. **Reinstall or select another NSP/NSZ** lets you pick a new package. The launcher replaces files after validation.

## CTGP Deluxe course pack

CTGP Deluxe 1.1.1 targets MK8 3.0.3. MK8-online adapts its course resources to 4.0.1 without running the original plugin. Compatibility is incomplete: track-specific bugs, graphical defects and performance drops remain.

1. Download CTGP Deluxe from [ctgpdx.com](https://www.ctgpdx.com/download) (personal use) and extract it.
2. **Play → Additional content → CTGP Deluxe**: choose the extracted folder (the one with `atmosphere/`) and click **Import CTGP…**. On the same disk as the data folder it takes seconds and no extra space (hard links). Choose where the courses go:
   - **16 new cups (default)** — all 64 courses on two more cup pages (L/R), with their own names, images, music and icons.
   - **Replace the base game's cups** — 48 courses, +16 with the DLC.
   - **Replace the DLC's cups** — 48 courses next to the 48 originals; needs the Booster Course Pass.
3. In **Play → Additional Content → CTGP Deluxe**, turn on the switch after the launcher verifies the import. A new import starts disabled. Turn it off to play the original game. With CTGP on, the game uses its own saves, created once as a copy of yours.

When CTGP Deluxe is enabled, **Start game** opens offline and keeps your DLC setting. CTGP's own menus and random button are unavailable. Time Trial staff ghosts are the original course's. MK8-online does not distribute CTGP.

If you imported the pack before 0.7.1, choose the same extracted CTGP folder with **Import again…** to refresh the cup colors, course music, localized names and console labels. Your CTGP save is kept.

## RomFS mods

Use mods for MK8 Deluxe 4.0.1. In **Play → Additional Content → RomFS mods**, choose **Install from ZIP**, enter a name, and choose the ZIP. It can contain a `romfs/` folder or loose asset folders such as `Driver/`, `Audio/`, or `Model/`, including inside a wrapper folder. New mods start disabled. **Open mods folder** also supports manual installs in `<mod name>/romfs/`.

Use the table to enable, rename, delete or reorder mods. Changes take effect at the next launch. Mods lower in the list take priority when they replace the same file. When a crash leaves a mod report, the launcher automatically tries to reproduce it through the title screen in an offline test profile. It disables the mod or combination it isolates and shows the result with **Open log**. If the startup check cannot isolate the crash, the message lists all the active mods it disabled for recovery. Crashes during a race or online may need the original scenario to reproduce.

When Nextendo is available and RomFS mods are enabled, **Start game** lets you load them or start without them. **Don't show this again** remembers the choice. To ask again, use **Settings → Launcher settings → Reset Nextendo mods prompt**. **Start offline** loads enabled mods. Use only cosmetic mods on Nextendo. [Nextendo terms](https://nextendo.network/tos)

Only RomFS files are loaded: ExeFS patches, IPS patches, cheats and executable plugins are not supported. A mod that replaces the menu layout (`UI/cmn/common.sarc` or `menu.sarc`) turns off the launcher's native Menu entry while it is on. Agree on any manually installed mods with your Steam friends. Use the importer above for CTGP Deluxe.

## Console fonts

By default, dialogs use substitute fonts (Segoe UI before Arial on Windows). To use fonts dumped from your own Switch:

1. With homebrew working, put the `.nro` from [SharedFontDumper releases](https://github.com/simontime/SharedFontDumper/releases) under `switch/` on the SD card and launch it from the Homebrew Menu. Press **A** to extract individual TTF files, then **+** to exit.
2. Copy the SD card's `fonts` folder to your PC.
3. In **Play → Additional Content → Game fonts**, use **Import Font Folder**. `FontStandard.ttf` or `nintendo_udsg-r_std_003.ttf/.bfttf` is required; regional/button fonts are optional.

The **Use imported fonts** switch selects the console fonts. Turn it off to use the system font and keep the imported files. Changes apply on the next launch. Combined `shared_font.bin` dumps and firmware archives are not accepted.

## Reporting a problem

In **Support → Create report**, create a diagnostic ZIP and attach it to an [issue](https://github.com/Vnnc1/MK8-online/issues) with your CPU/GPU, launcher version, what you did and what happened. For multiplayer, attach reports from **both** PCs. Reports include game, build, tool and DLC logs; personal paths and account names are redacted, and saves and keys are excluded. Review attachments before sharing. Never post ROMs, console keys or private files.

The **Support** tab can also prepare a GitHub issue draft for you to review and publish yourself; nothing is uploaded automatically.

If the game freezes, leave its window open and switch back to the launcher with **Alt+Tab**. Select **Support → Create report** before closing the game. The launcher requests a snapshot of the running game's guest threads and creates the ZIP even if the snapshot times out. Startup errors can include the failed stage and the executable and working directory involved. On Vulkan device loss, `game.log` includes a summary of up to 64 recent submission attempts.

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| Build stopped with the RomFS `MAX_PATH` message | Install 0.5.0 or later, keep the same data folder and retry **Install → Prepare game**. Completed work is reused. |
| Game exits unexpectedly | The launcher shows the last fatal runtime message and saves a diagnostic ZIP under **Support**. Attach it to an issue. |
| A fix from a new version does not appear | Choose **Update the build** under **Install → Prepare game**. Most runtime fixes need a rebuild. |
| Stutter the first time an effect appears | Expected with a cold shader cache; the disk cache helps on later races. |
| Steam friends list is empty or `SteamAPI_SteamFriends_v017` is missing | See [Steam DLL](#steam-rooms-with-friends). |
| Controller does not respond | Include its model and connection type with the report from **Support**. |
| Linux: **Tools** says Python 3.12 was not found | Since 0.7.1 the launcher downloads a private Python 3.12 when the system has none. If the error still appears, check the connection, or set `MK8_PYTHON312` to a Python 3.12 path and reopen the launcher. The launcher also checks uv installs in `UV_PYTHON_INSTALL_DIR` or `XDG_DATA_HOME/uv/python`. |

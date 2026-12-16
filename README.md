<div align="center">

<img src="docs/tag-ratone-tend.png" alt="RatOne — creator and maintainer of MK8-online" width="560">

# MK8-online

### Prepare once. Race natively. Connect with friends.

**Created and maintained by [RatOne](https://github.com/Vnnc1)**

**English** · [Português (Brasil)](README.pt-BR.md)

![Release](https://img.shields.io/badge/Release-0.7.1-ef795d)
![Status](https://img.shields.io/badge/Status-Public_test-e6a23c)
![Platforms](https://img.shields.io/badge/Windows_x64-Linux_amd64_%28experimental%29-0078D6)
![Graphics](https://img.shields.io/badge/Graphics-Vulkan-AC162C)
[![License](https://img.shields.io/badge/License-GPL--3.0--or--later-blue)](LICENSE)
[![Discord](https://img.shields.io/badge/Discord-Join-5865F2?logo=discord&logoColor=white)](https://discord.gg/Ge6uuhhd7s)

[Download](https://github.com/Vnnc1/MK8-online/releases) · [User guide](docs/en/GUIDE.md) · [Status](docs/en/STATUS.md) · [Roadmap](docs/en/ROADMAP.md) · [Report an issue](https://github.com/Vnnc1/MK8-online/issues) · [Discord](https://discord.gg/Ge6uuhhd7s)

</div>

MK8-online is an experimental static recompilation of **Mario Kart 8 Deluxe 4.0.1** for Windows x64 and Linux amd64. The game's AArch64 executable is translated to C and compiled on your PC. A Vulkan runtime supplies graphics, audio, input and system services. A Rust/Tauri launcher handles preparation, builds, updates, Miis and online play.

> [!IMPORTANT]
> Bring your own game files and console keys. This repository and its releases contain no ROMs, game assets, keys, saves or recompiled game code. The game is compiled locally from your own files.

## Features

- **Native build:** the game runs as a native Windows or Linux executable, with no emulator.
- **Guided launcher:** installation, game build, updates, uninstall and diagnostic reports, in English, Brazilian Portuguese and Spanish. Tool jobs inherit the selected launcher language; unsupported languages fall back to English.
- **Mii creator:** your Mii appears in game portraits, suits, the driver and the minimap. In the preview, the body plays the game's own animations and shows the chosen height and build. The 3D preview starts when you open the Mii editor. On Linux, if the WebKit page crashes, the launcher reloads once with WebGL off for the rest of that window’s session. Unsaved edits may be lost.
- **Multiplayer:** Nextendo is unavailable on this branch. **Start game** skips Nextendo sign-in. Use **Online → Infinity**, or **Online → Steam** and LAN Play in the game to race friends.
- **Graphics:** internal resolution scaling with FSR 1/3/4 and DLSS, anisotropic filtering up to 16x, plus experimental ultrawide and frame generation. Camera distance and ultrawide framing also work in local Team VS, all five local battle modes and Nextendo Worldwide VS with one local driver. The scaled bloom correction also covers the tree lights in Vancouver Velocity. MKTV also keeps its theater lighting after returning from VS races.
- **Camera selector:** Each local player starts in Third Person. Open kart stats or pause and tilt the right stick left or right to select Third Person, First Person (Vehicle), or First Person (Character). On a sideways Joy-Con, press the stick to advance to the next view. Clicking a player's Camera panel also advances that player's view.
- **Frame skipping:** Turn this on in Video settings to reuse rendered views when race rendering falls behind. It works in solo and split-screen and defaults to Off.
- **Fullscreen:** the idle mouse pointer hides by default. Change this in Video settings.
- **Course music:** turn it off in Audio settings to mute track and Super Star music while keeping sound effects.
- **Controllers:** SDL gamepads, keyboard, Switch Pro Controller and Joy-Cons, with HD Rumble, motion steering and local split-screen. See the [controller guide](docs/en/GUIDE.md#controllers) for motion steering with Steam Input on Windows. The in-game settings menu offers four native themes and L/R section switching. **Quit** is on the main F1 menu. Home/Guide opens settings by default. Turn off **Home opens settings** under Controls to leave it to the system. Back + Start and F1 still work. Switching from gamepad to keyboard during menu navigation no longer triggers an ImGui key assertion.
- **Extra content:** optional Booster Course Pass DLC and an experimental CTGP Deluxe course pack, both from your own files, plus RomFS mods you install yourself (textures, models, music). The launcher defaults to 16 additional CTGP cups with localized course names and console labels.
- **DSU:** XInput users can add motion from one local DSU server. See the [controller guide](docs/en/GUIDE.md#controllers).

Development builds report the actual and expected DLC file sizes or flag a SHA-256 mismatch when the sizes agree.

## Download

| Platform | Package |
| --- | --- |
| Windows x64 | [Installer](https://github.com/Vnnc1/MK8-online/releases/download/v0.7.1/MK8-online-0.7.1-setup.exe) · [Portable ZIP](https://github.com/Vnnc1/MK8-online/releases/download/v0.7.1/MK8-online-0.7.1-windows-x64-portable.zip) |
| Linux amd64 (experimental) | [AppImage](https://github.com/Vnnc1/MK8-online/releases/download/v0.7.1/MK8-online-0.7.1-linux-x86_64.AppImage) · [tar.gz](https://github.com/Vnnc1/MK8-online/releases/download/v0.7.1/MK8-online-0.7.1-linux-x86_64.tar.gz) · [Linux guide](docs/en/LINUX.md) |

[Public release 0.7.1](https://github.com/Vnnc1/MK8-online/releases/tag/v0.7.1) · [0.7.1 release notes](docs/releases/0.7.1.md) · [All releases](https://github.com/Vnnc1/MK8-online/releases)

In development builds on Ubuntu 24.04, **Prepare game** can ask the desktop to authorize installing missing packages. Preparation resumes after the checks pass.

On Linux without Python 3.12, the development launcher installs its private interpreter without the optional symbolic links that blocked setup in 0.7.1.

If the installer finds a different AppImage with the same name, it shows the path and leaves the file untouched. Choose another program folder. An identical copy can be reused.

**Steam Deck (new, in testing):** in Desktop Mode, open the AppImage and accept creating the Ubuntu environment; it prepares everything itself and adds a **MK8-online — Play** entry to add to Steam for Game Mode. [Step by step](docs/en/LINUX.md#steam-deck-ubuntu-via-distrobox)

On Bazzite and other OSTree systems with Distrobox, the development package offers the Ubuntu environment even when the launcher can already open on the host.

## Requirements

- Windows x64 with WebView2, or Linux amd64 ([details](docs/en/LINUX.md))
- A GPU and driver with **Vulkan 1.3** or newer
- Your own base game, **4.0.1 update** and `prod.keys`
- About **28 GiB** of free disk space (SSD recommended) and an internet connection for the first setup

## Quick start

The launcher saves your package and key paths automatically in **Game files**.

1. Run the installer and choose the application and data folders. No administrator rights are needed.
2. In **Install → Game files**, choose **Game packages** to extract your base game and 4.0.1 update with your console keys, or **Already extracted folder** to use a folder the launcher checks for the executable, assets and 4.0.1 metadata.
3. Choose **Prepare game**. It downloads any missing tools and builds the game in one operation. The first build takes around 30 minutes. A new package import also serves as the game's playable asset folder.
4. Create a Mii or import a saved `.charinfo` in **Mii profile**. Nextendo is unavailable on this branch. **Start game** skips Nextendo sign-in. Use **Online → Infinity**, or **Online → Steam** and LAN Play in the game to race friends. Opening a saved profile with the parts library installed prepares missing game models automatically. If the game was running during Mii model preparation, close it and reopen **Mii profile** to retry. If the 3D preview is unavailable, you can still edit and save using the numbered options.

If you select an already extracted game folder, use one with the 4.0.1 update applied. The launcher checks its `control.nacp` before preparing the build.

Under **Settings → In-game settings → Controls**, adjust the stick dead zone and rumble intensity or select a binding and press the new input.
Under **Image**, preview bloom on N64 Rainbow Road and optionally enable 60 FPS for split-screen with three to eight players. Off, races keep the game's 30 FPS cadence (experimental 5–8-player races alternate views 1–4 and 5–8), which holds full game speed on slower machines. Parallel draw recording remains a test-only prototype, not an enabled gameplay optimization.
Launcher game settings include short descriptions, lock while the game runs, and refresh from the game when it closes. To delete a saved Mii, select it in **Mii Profile** and confirm using the trash button.

Bring existing 4.0.1 progress over with **Play → Saves → Import save**. Choose the regular game or CTGP Deluxe. [Save import guide](docs/en/GUIDE.md#importing-save-data)

Use **Play → Additional Content** to import and enable Booster Course Pass or CTGP Deluxe, import console fonts, or install and manage RomFS mods.

The Linux packages include the Booster Course Pass importer and its .NET runtime. If an earlier development build asks for the .NET 10 SDK during import, open the corrected launcher with your existing data folder and retry.

Reimport an existing CTGP Deluxe pack to pick up the 0.7.1 course audio fixes, including the assigned soundtracks for courses that reuse the original game's music. Your CTGP save stays in place.
After a mod-related startup crash, the launcher checks which mods reproduce the crash and shows what it disabled. [RomFS mod recovery](docs/en/GUIDE.md#romfs-mods)
CTGP Deluxe works offline only.

If an installed Booster Course Pass fails verification, turn it off under **Play → Additional Content** to play the base game while you repair the import.

**Settings → Audio → Movie audio** enables the soundtrack embedded in the base-game credits.

**Using the Windows Portable ZIP?** Extract it into a writable folder and open `Launcher.exe`. Under **Support → Portable mode**, you can find the folder to move and see where your saves live. [Portable mode guide](docs/en/GUIDE.md#updating-portable-mode-and-uninstalling)

**Upgrading?** Use **Support → Update now** for an installed copy or **Download portable ZIP** for a Windows portable copy. Keep your data folder, then run **Update the build** if the launcher asks. It reuses a compatible game library or runs a full build automatically. If the wrench entry is missing with a custom CTGP menu, open **Install → Prepare game → Tools**. The [user guide](docs/en/GUIDE.md) covers graphics, controllers, online play, DLC, CTGP, portable mode and troubleshooting.

## Project status

MK8-online is a **public test**. It reaches the menu and completes full cups, and online races have been played on Nextendo, but it has known defects and is **not qualified**: `gameplay_verified` and `multiplayer_verified` remain `false`. On the reference PC (RX 580), measured race sections hold around 60 FPS. First-use shader stutters and VRAM growth between courses are still open.

[Current status](docs/en/STATUS.md) · [Roadmap](docs/en/ROADMAP.md)

## Contributing

The project credits are at the bottom of **Support**.

Review the ZIP before sharing it. Development builds include CTGP and FSR installation logs when available. On Linux, Python 3 can create the report if `bsdtar` is missing.

Attach a diagnostic ZIP from **Support → Create report** when reporting a bug. If the game freezes, leave it open while creating the ZIP so the launcher can request a thread snapshot ([how to report](docs/en/GUIDE.md#reporting-a-problem)). To build from source or send changes, read [CONTRIBUTING.md](CONTRIBUTING.md). AI agents should also follow [AGENTS.md](AGENTS.md).

The development launcher identifies Intel Vulkan access violations when the crash log places the faulting instruction in `igvk64.dll`.

## Credits and license

**MK8-online is created and maintained by RatOne.** The translation and runtime foundation comes from **SMM2Recomp** and **LASRecomp**, with additional credited work from other projects and contributors. Upstream authors keep credit and ownership of their contributions. The Mii creator draws faces with [FFL.js](https://github.com/ariankordi/FFL.js) (AGPL-3.0). See [third-party sources and licenses](docs/en/THIRD_PARTY.md) and [docs/licenses](docs/licenses).

Project code is licensed under **[GPL-3.0-or-later](LICENSE)**. Dependencies keep their own licenses: the SMM2Recomp snapshot includes GPLv3, LASRecomp includes MIT notices, and the setup carries FFmpeg (LGPL 2.1), with its source attached to each release. The license grants no rights to Nintendo's game code, assets or trademarks.

MK8-online is an independent community project. It is not affiliated with or endorsed by Nintendo or Valve. Mario Kart and related names belong to their respective owners.

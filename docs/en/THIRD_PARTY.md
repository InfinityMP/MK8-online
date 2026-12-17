# Dependencies and attributions

**English** · [Português](../pt-BR/THIRD_PARTY.md)

> Translation of the Portuguese file, which remains the reference record. If the two disagree, the Portuguese text and the license files in [docs/licenses](../licenses/) prevail.

## DualSense USB haptics (Windows, optional)

[RenHDrum 0.8.0](https://github.com/trzz1214/RenHDrum/releases/tag/v0.8.0) by Three-Dola translates vibration into left and right actuator signals through its [C API](https://github.com/trzz1214/RenHDrum/tree/0f6875bd193f215271b6f44fe3566211e7615d6d). The Windows launcher fetches the official `renhdrum.dll` only after opt-in. The launcher includes the [MIT license, project notices and Opus BSD license](../licenses/RenHDrum-0.8.0.txt) and writes them to `NOTICES.txt` alongside the cached library.

The pinned Windows x64 release is 1,053,696 bytes with SHA-256 `cbacf4eae2527bda6835b155c5d03da519723dfef4aa0b61d61ac796645c7338`. See the [USB setup guide](GUIDE.md#controllers).

## Community icons

The launcher sidebar uses the GitHub and Discord marks from Bootstrap Icons 1.11.3. [Project](https://github.com/twbs/icons/tree/v1.11.3) · [MIT license](../licenses/bootstrap-icons-MIT.txt)

## Online service icons

The launcher uses the supplied Steam and Nextendo service marks to identify the two Online selectors.

## Infinity online play

Infinity online play was written by anarqz for [InfinityMP](https://github.com/InfinityMP): the launcher's account, seats, friends and rooms (`apps/launcher/src/infinity/`), the runtime's Infinity network backend and menu (`runtime/mk8/net/infinity.h`, `runtime/mk8/net/infinity_friends.h`, `runtime/mk8/support/infinity_race.h`, `runtime/mk8/ui/menu_infinity.h`) and its build step (`toolchain/infinity.py`). It is released here under the project's GPL-3.0-or-later. Its game server is [DeluxeKartMP](https://github.com/InfinityMP/DeluxeKartMP), built on [NobodyPlaysLonelyNow](https://github.com/InfinityMP/NobodyPlaysLonelyNow).

Each of those files carries its copyright notice: keep it when the code is reused or adapted, as GPL-3.0 requires. Please also credit InfinityMP here when another online service is built on this backend.

## Mii creator

Arian Kordi’s FFL.js draws the Mii head with the local AFL parts library. The body preview reads the model from the player’s prepared game. The parts download uses the Internet Archive copy of the Miitomo CDN described below. The launcher still serves the FFL.js AGPL-3.0 license at `/vendor/ffl/LICENSE`.

## Launcher Settings

Gohanlevi7 contributed the controller diagrams, single volume slider and single-scroll Settings layout adapted for 0.7.0. [Original contribution](https://github.com/Vnnc1/MK8-online/pull/277)

## Start game typeface

The launcher's main Play button uses the Orbitron Project Authors' Orbitron font. [Google Fonts snapshot](https://github.com/google/fonts/tree/8b0a1d0f5983c89bc2b93f1b5fb55f9e252744b5/ofl/orbitron) · [SIL Open Font License 1.1](../licenses/Orbitron-OFL.txt)

## In-game menu colors

The Neon, Glacier and Ember palettes draw on the colors of Electrodrome, Mount Wario and Grumble Volcano. The launcher previews are captures of the local Windows build. [Nintendo course guide](https://www.nintendo.com/my/switch/aabp/course/index.html)

The Play banner is decoded from the player's Mario Kart 8 Deluxe 4.0.1 title artwork. Its BC7 decoder uses Sergii Kudlai's bcdec from the pinned SMM2Recomp snapshot. The license is preserved in `upstream/smm2recomp/recomp/third_party/bcdec/LICENSE`.

## Nextendo account country

Native friends IPC and presence format references: [Nextendo reference emulator](https://git.nextendo.network/NextendoNetwork/Ryujinx-Nextendo/src/commit/95b8be0b486f0321e3667d39a0317f456c37e5af/src/Ryujinx.Horizon/Sdk/Friends/Detail/Ipc/FriendService.cs) and [Nextendo permissions](https://wiki.nextendo.network/developers). The MK8 4.0.1 request and record offsets were independently checked against the local SDK.

The [reference client's account layout](https://git.nextendo.network/NextendoNetwork/Ryujinx-Nextendo/src/commit/95b8be0b486f0321e3667d39a0317f456c37e5af/src/Ryujinx.HLE/HOS/Services/Account/Acc/AccountService/CachedAccountInfo.cs) documents the 0x68-byte Nintendo account record and the country at offset 0x20. MK8-online implements the response in its own account service and reads the signed-in player's country through the existing OAuth session.

## 5–8 player split screen (experimental branch)

`runtime/mk8/eight_players/mk8dx8p.cpp` is the [mk8dx-8p](https://github.com/LorenzoMorelli/mk8dx-8p) mod by LorenzoMorelli, commit `87856f9b5ce6e8043a61af39b4c78acd628694a1`, adapted to run inside the recompiled game (changes marked `MK8-online:`). It is distributed under the [GPL-2.0](../licenses/mk8dx-8p-GPL-2.0.txt); no "or later" notice was found, so the port stays out of public releases until the author agrees to a licence compatible with GPL-3.0-or-later. [Port notes](../../runtime/mk8/eight_players/README.md)

## Game language codes

The system language names and NACP indices for Latin American Spanish and European Portuguese were checked against libnx. [System language declarations](https://github.com/switchbrew/libnx/blob/master/nx/include/switch/services/set.h) · [NACP language table](https://github.com/switchbrew/libnx/blob/master/nx/source/runtime/nacp.c)

## Core sources and licenses

Project code is licensed under GPL-3.0-or-later ([LICENSE](../../LICENSE)). Snapshots and libraries keep their original licenses. Names in paths, symbols and serialized identifiers are integration contracts, not claims of equivalence between projects.

Licensing checked on 2026-11-08: the SMM2Recomp snapshot's `LICENSE` contains GPLv3; LASRecomp's contains MIT. The MIT origin of parts of the runtime does not relicense the GPL changes incorporated later. Any MIT offer of independent own code would require separating its provenance; changing only the main `LICENSE` does not turn the whole into MIT. The current license was preserved. Reference: [GNU — ownership and alternative licensing](https://www.gnu.org/licenses/gpl-faq.en.html#HeardOtherLicense).

| Source actually used | Revision / use | Preserved license |
| --- | --- | --- |
| [SMM2Recomp](https://github.com/smm2recomp/smm2recomp) | `9dd1858fe8f4688ae5daa390c5e18d027300ada6`; translator/runtime snapshot, verified by `upstream/manifests/smm2recomp.json` | `upstream/smm2recomp/LICENSE`, `upstream/smm2recomp/recomp/UPSTREAM.md` |
| [LASRecomp](https://github.com/peiikai/LASRecomp) | `a6b4f03844ecfb4012f18deff96da8b410aeafcd`; origin of the derived infrastructure | `upstream/LASRecomp/LICENSE` and snapshot notices |
| [Power Moon Recomp](https://gitlab.com/zzzarathustra-dev/power-moon-recomp) | `cdbe05c9df0e2ff4bfbecece89ad3f0fd9806193`; always-protected heap adaptation in `toolchain/experimental.py` | [MIT / credits](../licenses/power-moon-recomp.txt) |
| [SkyRecomp](https://github.com/Apolinario-coder/SkyRecomp) | `ad649b4fd319b7f7c309857b2d14353d2e5dcd79`; TLD4S F32 adapted in `runtime/mk8/graphics/maxwell_gather.inc` | [MIT, Apolinario-coder, 2026](../licenses/SkyRecomp-MIT.txt), [LAS notice](../licenses/SkyRecomp-LASRecomp-MIT.txt) |
| [LibHac](https://www.nuget.org/packages/LibHac/0.18.0) | 0.18.0, package checked by SHA-256; reading and applying the NCA update | [MIT](../licenses/LibHac-MIT.txt) |

The setup ships the prebuilt runtime executable (`prebuilt/host`, generated by `scripts/prebuild-host.py` from the same sources that go into the package, without any game file). It statically includes mbedTLS, Dear ImGui and SMAA (licenses in the upstream snapshots), plus LLVM libc++/libunwind (Apache-2.0 with LLVM Exception) and the mingw-w64 CRT supplied by Zig 0.17.0. The corresponding source code accompanies the package.

The setup also ships a minimal FFmpeg 9.0.2 (`prebuilt/ffmpeg`: avcodec, avformat, avutil and swscale, only with mov/matroska, h264/vp8/aac and the file protocol), built by `scripts/build-ffmpeg.sh` from the official package ([ffmpeg.org](https://ffmpeg.org/releases/ffmpeg-9.0.2.tar.xz), SHA-256 checked) with nasm 2.16.03 assembly. License LGPL 2.1 or later (no GPL or non-free component enabled); `LICENSE.md` and `COPYING.LGPLv2.1` sit next to the DLLs, and each release attaches the source code and build script. Headers and import libraries remain those of the pinned MSYS2 package of the same version.

The full MIT notices in [docs/licenses](../licenses/) accompany the adapted excerpts. Do not remove snapshot licenses when reorganizing code. Rust dependencies are pinned by `Cargo.lock`; the compiler and native dependencies by the local scripts/manifests.

Other historical evaluations are not runtime dependencies nor evidence of FPS or compatibility for this project. Do not copy DLLs, addresses or results from different games. ROM, keys, generated code and dump models stay private.

## Contributions

In-game controller assignment and player position recovery come from PlugNChug's contribution. Verification of generated C units with LF or CRLF line endings was adapted from DieMitchell's contribution. [PR #75](https://github.com/Vnnc1/MK8-online/pull/75) · [PR #83](https://github.com/Vnnc1/MK8-online/pull/83)

## Native Linux distribution

The amd64 AppImage and tarball come from mitch030504's (DieMitchell) port. Packaging pins the SHA-256 of appimagetool and of the AppImage Type 2 runtime and includes the runtime's MIT license in the AppImage. The port's licenses and credits accompany the Linux revision. [PR #83](https://github.com/Vnnc1/MK8-online/pull/83) · [Port licenses and dependencies](https://github.com/Vnnc1/MK8-online/blob/edfc423697977594b49db64b67c433c73086664f/docs/THIRD_PARTY.md)

## Temporal upscaling on Vulkan

The Windows Super Resolution integration derives from DieMitchell's work in [PR #83](https://github.com/Vnnc1/MK8-online/pull/83), revision `93b817d`. The AMD API headers in `runtime/mk8/graphics/ffx` carry the notice and license of the [FidelityFX SDK 2.4.0](https://github.com/GPUOpen-LibrariesAndSDKs/FidelityFX-SDK/tree/v2.4.0). The NGX interface used by the runtime is in `runtime/mk8/graphics/ngx`. The launcher fetches the optional components from the vendors' repositories after the user accepts their terms. [AMD component license](https://github.com/GPUOpen-LibrariesAndSDKs/FidelityFX-SDK/blob/v2.4.0/docs/license.md) · [NVIDIA component license](https://github.com/NVIDIA/DLSS/blob/v310.9.16/LICENSE.txt)

## Steam controllers on Windows

The integration uses the GameInput v0 interface provided by Windows and SDL 3's public virtual-controller API. COM signatures and the read and vibration formats were checked against Windows SDK 10.0.26100.0. [Windows SDK — GameInput.h](https://github.com/microsoft/win32metadata/blob/main/generation/WinSDK/RecompiledIdlHeaders/um/GameInput.h) · [SDL — virtual controllers](https://wiki.libsdl.org/SDL3/SDL_AttachVirtualJoystick)

## Motion steering — 2026-11-18

Input units and axes follow the [SDL sensor documentation](https://wiki.libsdl.org/SDL3/SDL_SensorType). The sampling clock comes from the [gamepad sensor event](https://wiki.libsdl.org/SDL3/SDL_GamepadSensorEvent). The conversion to revolutions per second and the gravity convention were checked in the [history of yuzu's SDL backend](https://ni.4a.si/anonymous/yuzu/commit/?id=6c78c2ae38cbcdf80f2dcab40513110a072c6c18). The output structure and matrix column order were checked in the [switchbrew sixaxis example](https://github.com/switchbrew/switch-examples/blob/master/hid/sixaxis/source/main.c). The integration and tests are original.

## Nintendo Switch HD Rumble

Joy-Con switching uses SDL 3.4.18's combine and orientation modes. Pair identification and the Bluetooth vibration report format were checked in the HIDAPI drivers of the same version. [Joy-Con combining in SDL](https://wiki.libsdl.org/SDL3/SDL_HINT_JOYSTICK_HIDAPI_COMBINE_JOY_CONS) · [Pairing driver](https://github.com/libsdl-org/SDL/blob/release-3.4.18/src/joystick/hidapi/SDL_hidapijoystick.c) · [Switch driver](https://github.com/libsdl-org/SDL/blob/release-3.4.18/src/joystick/hidapi/SDL_hidapi_switch.c)

HIDAPI device identification, report format and send interval were checked in the [SDL 3.4.18 Switch driver](https://github.com/libsdl-org/SDL/blob/release-3.4.18/src/joystick/hidapi/SDL_hidapi_switch.c). The original frequency and amplitude encoding uses the [measurements by dekuNukem and contributors](https://github.com/dekuNukem/Nintendo_Switch_Reverse_Engineering/blob/252b51b1d88d708565b100a1bf48927df64f7793/rumble_data_table.md) as reference. Physical validation depends on the controller.

## Controller vibration — 2026-11-18

The identifier and HID command formats were checked in libnx's declarations and implementation. Amplitude conversion to the two motors uses the SDL3 gamepad API already shipped with the runtime. The local implementation was tested with virtual devices. [libnx — HID types](https://github.com/switchbrew/libnx/blob/master/nx/include/switch/services/hid.h) · [libnx — HID calls](https://github.com/switchbrew/libnx/blob/master/nx/source/services/hid.c) · [SDL_RumbleGamepad](https://wiki.libsdl.org/SDL3/SDL_RumbleGamepad)

## Installer transition and texture-size queries — 2026-11-18

The installer-to-launcher transition was adapted from [DieMitchell's PR #56](https://github.com/Vnnc1/MK8-online/pull/56). The texture-size query adjustment in the Maxwell translator comes from [lorenzo-zurini's PR #62](https://github.com/Vnnc1/MK8-online/pull/62). [NVIDIA's GPU list](https://download.nvidia.com/XFree86/Linux-x86_64/418.56/README/supportedchips.html) was consulted to limit activation to device `10de:1b81`. Both adaptations use dependencies already present in the project.

## Vulkan depth bias — 2026-11-18

Consulted the [Khronos depth bias specification](https://docs.vulkan.org/spec/latest/chapters/primsrast.html#primsrast-depthbias): the slope term depends on the largest depth gradient in framebuffer coordinates; the constant term is separate. The original compensation takes the target's real uniform scale into account and preserves the other terms. The private replay also follows the [render pass store rules](https://docs.vulkan.org/spec/latest/chapters/renderpass.html#renderpass-store-operations) to synchronize the depth image. No code from these pages was copied; commercial data stays private and external results do not qualify this build.

## Vulkan depth clamp — 2026-11-18

Consulted the Khronos references for [VkPipelineRasterizationStateCreateInfo](https://docs.vulkan.org/refpages/latest/refpages/source/VkPipelineRasterizationStateCreateInfo.html) and [VkPhysicalDeviceFeatures](https://docs.vulkan.org/refpages/latest/refpages/source/VkPhysicalDeviceFeatures.html): enabling clamp changes how the Z planes are handled and requires the device's `depthClamp` feature. The original adaptation keeps the command contract of the Metal backend already included in the pinned upstream; no new external code was copied. Existing notices and licenses remain intact; external results do not qualify this runtime.

## SDL/Vulkan preflight diagnosis — 2026-11-18

Consulted [SDL Windows thread naming](https://github.com/libsdl-org/SDL/blob/main/src/thread/windows/SDL_systhread.c) to identify the legacy debugger notification `0x406d1388`. The launcher uses its own restricted handler based on the existing runtime treatment. Existing SDL and dependency licenses are preserved.

## Native ultrawide study — 2026-11-17

Private window trials: consulted Microsoft references for [SetWindowPos](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setwindowpos), [WM_WINDOWPOSCHANGING](https://learn.microsoft.com/en-us/windows/win32/winmsg/wm-windowposchanging), [ShowWindowAsync](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-showwindowasync) and [thread DPI context](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setthreaddpiawarenesscontext), plus [SDL 3.4.18's Windows event handling](https://github.com/libsdl-org/SDL/blob/release-3.4.18/src/video/windows/SDL_windowsevents.c). The private helper restricts actions to the test process's window and checks the real size. Avoiding the automation desktop's tracking limit does not qualify interactive resizing or a physical ultrawide monitor. No external excerpt was incorporated.

Variable aspect ratio: consulted the official SDL3 references for [SDL_GetWindowSizeInPixels](https://wiki.libsdl.org/SDL3/SDL_GetWindowSizeInPixels) and [SDL_GetWindowFlags](https://wiki.libsdl.org/SDL3/SDL_GetWindowFlags) to get the real drawable and detect minimization on the UI thread. The original implementation reuses the SDL already shipped; no external code or new dependency was incorporated.

Trial controls: consulted Nintendo's [official techniques/rear-view guide](https://www.nintendo.com/jp/ichikara/aabpa/02_en.html) and the [official controls reference](https://support-jp.nintendo.com/app/answers/detail/a_id/34439) to confirm X and L. These references guide the input script; they do not demonstrate camera identity or qualify this build. No content or code from the guides was incorporated.

Windows prototype memory validation: consulted Microsoft's [QueryWorkingSetEx](https://learn.microsoft.com/en-us/windows/win32/api/psapi/nf-psapi-queryworkingsetex) and [PSAPI_WORKING_SET_EX_BLOCK](https://learn.microsoft.com/en-us/windows/win32/api/psapi/ns-psapi-psapi_working_set_ex_block). Protection fields are used only when `Valid` is set; unavailable information falls through to the existing `VirtualQuery` validation. Original implementation with system APIs, without copying external code or adding a shipped dependency.

Consulted [MK8D-AAR by Fayaz Shaikh](https://github.com/fayaz12g/mk8d-aar/tree/22efc04ae276c256a2241cf9eda61e8260a323b2), revision `22efc04ae276c256a2241cf9eda61e8260a323b2`, only as a scope reference. Its `patch.py` generator lists versions 3.0.1, 3.0.3, 3.0.4 and 3.0.5; `script.py` handles HUD/menu layouts separately. This does not prove compatibility with MK8 4.0.1 or with this recompilation. No external patch, address, code or resource was incorporated. The consulted metadata declares no license; any reuse would require clarifying the license and validating the version. The local investigation remains independent, using verified private inputs and the existing original adaptations.

## Saves and Mii queries — 2026-11-17

The `FsSaveDataAttribute` layout, types and the payload of commands 51/53 were checked in the [libnx header](https://github.com/switchbrew/libnx/blob/master/nx/include/switch/services/fs.h) and the [FSP wrappers](https://github.com/switchbrew/libnx/blob/master/nx/source/services/fs.c). [NX Native's account of CommonSave/UserSave](https://nx-native.com/games/mario-kart-8-deluxe#files-and-saves) guided the earlier investigation on the saves branch; the offset and effects were checked locally.

`UpdateLatest`/`GetIndex` contracts and Mii results were consulted in Ryujinx/Ryubing's [IDatabaseService](https://git.ryujinx.app/ryubing/ryujinx/src/branch/master/src/Ryujinx.HLE/HOS/Services/Mii/StaticService/IDatabaseService.cs), [DatabaseImpl](https://git.ryujinx.app/ryubing/ryujinx/src/branch/master/src/Ryujinx.HLE/HOS/Services/Mii/DatabaseImpl.cs) and [ResultCode](https://git.ryujinx.app/ryubing/ryujinx/src/branch/master/src/Ryujinx.HLE/HOS/Services/Mii/ResultCode.cs), and in the [Switchbrew list](https://switchbrew.org/wiki/Shared_Database_services#IDatabaseService). Original C implementation for the existing local entry; no C# code or additional dependency incorporated. Existing notices preserved; external results do not qualify this build.

## Nextendo Social — 2026-11-16

The launcher resolves `nex.nextendo.network` for general services and `nat.nextendo.network` for MK8 and NAT, per the [integration guide](https://wiki.nextendo.network/integration). The runtime includes the [public Nextendo Network CA certificate](https://wiki.nextendo.network/media/certs/nextendo-network-ca.pem), DER SHA-256 `a654c0eff8aa20a72280ea0ef2b5c2a17392922dd78ffbb113862e1ad2c66d49`. The certificate presented for the MK8 racing host is self-signed. For that specific name, the launcher asks for local trust in the key observed in testing. A key change requires a new verification.

Room listing: the `/api/status/live` contract and handling of `games[].titles`, `lobbies`, `players` and `roomsAvailable` were checked against the [public Nextendo status client](https://nextendo.network/assets/js/pages.js). Original implementation, without copying the client. `0100152000022000` filters exclusively MK8 Deluxe; a room's position in the list is never treated as a NEX identifier. Join research: [Matchmake Extension](https://github.com/Kinnay/NintendoClients/wiki/Matchmake-Extension-Protocol) and [MK8D extensions](https://github.com/kinnay/NintendoClients/wiki/Matchmake-Extension-Protocol-%28MK8D%29), protocol references, without incorporating a library or code. Documented methods do not constitute validation against the current Nextendo server or this build.

Contract consulted in the [official developer documentation](https://wiki.nextendo.network/developers) and the [integration guide](https://wiki.nextendo.network/integration): OAuth scope `friends`, reading `/api/friends?images=0`, per-friend presence and the `/api/my-lobby` query with `game.matchmaking`. Original implementation in `runtime/mk8/net/social.inc`, without copying service code. Tokens stay in memory. The reference documents reading the current room; it documents no HTTP operation to join a room. It is not inferred that an HTTP query replaces MK8's NEX matchmaking.

## Compatibility review — 2026-11-16

Reports, comments and attachments from the [project's open issues](https://github.com/Vnnc1/MK8-online/issues) were consulted for the triage recorded in the status log; attachments remain private. Allocation failure codes were checked in the [official Khronos VkResult reference](https://docs.vulkan.org/refpages/latest/refpages/source/VkResult.html). No external code or resource incorporated; reconnection reproduction uses the project's own APIs and test backend.

## Frame generation investigation — 2026-11-16

Analyzed the existing interpolation in `runtime/nvn/framegen*` and in the pinned upstream's Vulkan backend, with their license notices preserved. FSR Frame Generation was not incorporated. Consulted the [SDL3 display mode documentation](https://wiki.libsdl.org/SDL3/SDL_DisplayMode) and [AMD's guidance on interpolation input rate and latency](https://gpuopen.com/fidelityfx-super-resolution-3/); other projects' results do not qualify this implementation.

External measurement with Intel's [PresentMon Console 2.6.0](https://github.com/GameTechDev/PresentMon/releases/tag/v2.6.0), license [MIT](https://github.com/GameTechDev/PresentMon/blob/v2.6.0/LICENSE.txt). Official executable verified against the published SHA-256 `b2a706bc6ad475749e3b7e3409263aa1e6906d45bdcf993f6dbc0f660188f1af`, used only as a local tool with its license preserved; not included in the launcher. Private CSVs analyzed per the [metrics documentation](https://github.com/GameTechDev/PresentMon/blob/v2.6.0/README-ConsoleApplication.md), within the limits of Vulkan instrumentation. Presentation rate is not simulation rate nor a measurement of physical controller latency.

## Reports via GitHub Issues — 2026-11-16

Consulted GitHub's official guides on [creating issues via URL parameters](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/creating-an-issue) and [attachments](https://docs.github.com/en/get-started/writing-on-github/working-with-advanced-formatting/attaching-files), for prefilled title/description, manual ZIP attachment and the 25 MB limit. Original interface and integration; no external code, image, token or SDK incorporated.

## Steam integration and transport — contribution of 2026-11-16

Primary Valve references: [C interface and versioning](https://partner.steamgames.com/doc/sdk/api#flat_interface_for_binding_to_other_languages), [ISteamNetworking — EP2PSend](https://partner.steamgames.com/doc/api/ISteamNetworking#EP2PSend), [ISteamFriends](https://partner.steamgames.com/doc/api/ISteamFriends) and [InviteUserToLobby](https://partner.steamgames.com/doc/api/ISteamMatchmaking#InviteUserToLobby). The unreliable send limit is 1200 bytes; larger messages use reliable fragmentation. The list keeps Immediate friends, including offline ones; it does not try to distinguish or reveal who chose to appear invisible. The loader resolves versioned C accessors from the local library and rejects missing interfaces. No Valve DLL, SDK or proprietary implementation was added in the contribution; tests use original backends and files. The real Steam test is optional and does not qualify a race between machines.

## Controller applet — 2026-11-16

Consulted the [HID applet contract in libnx](https://github.com/switchbrew/libnx/blob/master/nx/source/applets/hid_la.c) and the [ControllerSupportCanceled technical note in nxnative_patch](https://git.dukantic.fr/dukantic/nxnative_patch/src/commit/7249ee9f95ed728aff9a86395330d10d4c91fb5c/docs/reference/services.md) to identify result `2202-3101` when setup is cancelled. The original adaptation in `toolchain/controller_applet.py` refuses success with fewer players than the requested minimum. No code from these references was copied; external test results do not qualify this runtime.

## Semantic texture comparison — 2026-11-15

The `nvnTextureCompare` adaptation uses the property, swizzle and storage comparison from [SavageWindRecomp, `runtime/nvn/objects.c`](https://github.com/Revivedx/SavageWindRecomp/blob/740b18025fe11ba03c117dbb56668db304b5043e/runtime/nvn/objects.c), commit `740b18025fe11ba03c117dbb56668db304b5043e`. Credits: Revivedx and Savage Wind Recomp contributors; Peiikai, for the LAS Recomp base. The [full MIT notice](../licenses/SavageWindRecomp-MIT.txt) was preserved, including its limits regarding Nintendo properties and third-party components. The adaptation lives in the project's own runtime preparation; no BOTW address, test or resource was copied.

The local motivation comes from private MK8 probe `1267wfvj`: 18 pairs of environment cube maps with identical recorded descriptions returned 0, and slot 8036→8054 was duplicated; the first comparison between a 2D texture and a cube map was correctly unequal. This evidence identifies the false negative; local validation and its limits are recorded in the status log. SavageWindRecomp's results in BOTW do not qualify MK8-online nor show that this game's flashes are resolved.

## TMML.B mip query — 2026-11-15

Consulted Ryubing's [decoders](https://github.com/Leuconoe/Ryubing/blob/7231e00ea0302dd61b617b4edc29672b3dbcda30/src/Ryujinx.Graphics.Shader/Decoders/InstDecoders.cs) and [texture semantics](https://github.com/Leuconoe/Ryubing/blob/7231e00ea0302dd61b617b4edc29672b3dbcda30/src/Ryujinx.Graphics.Shader/Instructions/InstEmitTexture.cs), revision `7231e00ea0302dd61b617b4edc29672b3dbcda30`, [MIT](https://github.com/Leuconoe/Ryubing/blob/7231e00ea0302dd61b617b4edc29672b3dbcda30/LICENSE.txt): TMML.B fields, NODEP, EXIT condition and handle origin. No C# code was copied; the original implementation proves the static origin and reuses the already-attributed SMM2Recomp emitter. Another renderer's results do not qualify this build, and commercial shaders used in the comparison remain private.

## CTGP Deluxe — optional course pack, 2026-11-15

[CTGP Deluxe](https://www.ctgpdx.com/download) (CTGP Deluxe Team and the authors of each course and song, credited in the pack itself) is a personal-use mod, not for sale or redistribution. None of it is in this repository, public tests, releases or the setup: `toolchain/import_ctgp.py` reads the copy the player downloaded and assembles the overlay only in their data folder. The repository stores only numbers (which name label each CT course uses, obtained by statically reading the user's 1.1.1 plugin, without running it) and file names. SARC, MSBT and BYAML are read/written by an original implementation (`toolchain/ctgp_pack.py`); tests use only synthetic files.

The course origins and the seven reused soundtrack assignments follow the [CTGP Deluxe track credits](https://www.ctgpdx.com/credits). The importer uses the locally prepared 4.0.1 music files.

## Local manual and OfflineWeb — 2026-11-13

Consulted [libnx web.h](https://github.com/switchbrew/libnx/blob/master/nx/include/switch/applets/web.h) for the Offline shim TLVs and the WebCommonReturnValue layout, and Nintendo's official [basics](https://www.nintendo.com/jp/ichikara/aabpa/index_en.html) and [techniques](https://www.nintendo.com/jp/ichikara/aabpa/02_en.html) guides to check controls/actions. The local manual's text, UI, adapter and viewer are original; they incorporate no HTML, images or implementation code from these pages. Existing WebView/Tauri/SDL and dependency licenses remain preserved.

## Console font import — 2026-11-13

Consulted the README, releases and [source/main.c of SharedFontDumper](https://github.com/simontime/SharedFontDumper/blob/master/source/main.c) by simontime: names `FontStandard.ttf`, `FontNintendoExtended.ttf` and regional fonts, extraction with A and exit with +. No code was copied and the tool/fonts are not distributed. BFTTF decoding follows the format already implemented in the pinned upstream loader. Importer and selector are original; fonts/dumps stay private, and structural validation does not authenticate Nintendo origin. Tool compatibility with current firmware and rendering of authentic fonts await user evidence.

## Native controllers and Steam — 2026-11-13

The separation of controller filters between launcher and runtime was verified with SDL3 and a GameSir via USB receiver. Primary references: [SDL3 gamepad support](https://wiki.libsdl.org/SDL3/CategoryGamepad), [ignored devices filter](https://wiki.libsdl.org/SDL3/SDL_HINT_GAMECONTROLLER_IGNORE_DEVICES) and [allowed devices filter](https://wiki.libsdl.org/SDL3/SDL_HINT_GAMECONTROLLER_IGNORE_DEVICES_EXCEPT). Steam remains responsible for rooms in the launcher; the game process uses native SDL input and does not inherit those two filters. No additional SDL code was copied.

## Native Python preparation — 2026-11-13

`apps/launcher/src/python_setup.rs` replaces the PowerShell call in the Tools step. It keeps the official CPython 3.12.10 x64 from NuGet and its SHA-256 documented below (14,515,433 bytes); it extracts the full package, including licenses, with Windows tar after checking the hash. It creates the venv and installs only wheels with pinned hashes, through Python itself. It adds no external library and does not change antivirus settings. Process enumeration uses the [Windows Tool Help APIs](https://learn.microsoft.com/en-us/windows/win32/toolhelp/tool-help-functions) to refuse repairing environments in use. The development PowerShell scripts remain separate; the launcher does not call them in this step.

## Mii library download — 2026-11-13

The creator downloads directly from the [archived copy of the Miitomo CDN](https://web.archive.org/web/20180502054513id_/http://download-cdn.miitomo.com/native/20180125111639/android/v2/asset_model_character_mii_AFLResHigh_2_3_dat.zip), pointed to by [FFL-Testing](https://github.com/ariankordi/FFL-Testing#running). The interface identifies the Internet Archive; it is not the original live server. ZIP: 4,393,464 bytes, SHA-256 `42c106511e8d520583dd4f43360386aa77a5080e4ca8574e7e3d2288e2786d43`. After checking the ZIP, it extracts only `asset/model/character/mii/AFLResHigh_2_3.dat` and checks the library's size and hash documented below again. HTTPS via curl and extraction via Windows tar; no new dependency and no execution of downloaded code. The file stays in `mii-library/` in the private data folder, outside the repository and installer. Availability in the archive does not change the resources' license. The download may fail; local selection remains available.

## Audio — initial voice volume, 2026-11-12

Behaviour references from the Ryujinx renderer, consulted in the published history, without incorporating C# code or a new dependency:

- [StateUpdater, revision `9f1cf6458c78a42256b1f390f5b3b9159b00a7cb`](https://www.git.axenov.dev/Museum/ryujinx/src/commit/9f1cf6458c78a42256b1f390f5b3b9159b00a7cb/Ryujinx.Audio/Renderer/Server/StateUpdater.cs): state reset for `IsNew` before the current parameters.
- [VoiceState, history at revision `a5ff0024fb33964c802e1712e5b11a52390603e7`](https://www.git.axenov.dev/Museum/ryujinx/commit/a5ff0024fb33964c802e1712e5b11a52390603e7?files=Ryujinx.Audio): initial previous volume zero and current volume taken from the parameters.
- [CommandGenerator, revision `f556c80d0230056335632b60c71f1567e177239e`](https://git.axenov.dev/Museum/ryujinx/commit/f556c80d0230056335632b60c71f1567e177239e?files=Ryujinx.Audio%2FRenderer%2FServer): voice volume ramp, updating the previous value after use, and separate routing ramps. The local mixer already had ramps; the original adaptation in `toolchain/host.py` only fixes the initialization of a new voice's previous volume. This does not establish full equivalence to the renderer/hardware, nor by itself attribute the cause of the audible pop.

Attempts to download the full files received an anti-bot challenge HTML and were not used as C# source. The excerpts consulted are the indexed histories above. Analyzed `Ground_Tcroad.bars` resources, WAVs and commercial coefficients remain private in `local/`; public tests use only synthetic PCM/ADPCM. Notices/licenses of the existing upstream sources were preserved.

## Mii research and integration — 2026-11-10

### Launcher conversion automation — phase 5

The Rust module `crates/installer/src/mii_native.rs` and its server integration are original adaptations; they reuse the existing Python/C# converter and process supervision. No external dependency was added. The composition interface keeps its AGPL-3.0-or-later notice and the FFL.js/Three.js notices below. Python/Pillow, BfresLibrary and DLLs remain local with their licenses preserved; none of these binaries, AFL, original body or derived model was included in the installer in this phase. Private manifests record the hashes used.

### Launcher head conversion — phase 4

`toolchain/mii_native_head.py` is an original adapter for the GLBs exported by the FFL.js module attributed below. It uses the part metadata and node transforms of the file; it incorporates no resource tables or code from the unlicensed extractor. PNG decoding/resizing uses the already-registered private Pillow. The `mii_head_builder.cs` builder still uses BfresLibrary 1.6.0 and the Syroot DLLs from the private package with their notices preserved.

GLBs, CharInfo, derived PNG/RGBA, BFRES, Yaz0 overlays and captures of the two test profiles stay in `local/`. The original BFRES is validated by the same hash recorded earlier. No game/AFL resource or tool binary was added to public sources. The conversion manifest records hashes of the GLB, original BFRES, builder and overlay.

### Composition integrated into the launcher — phase 3

The same FFL.js revision `4b62d7e6bb7b5ba3932b5236a2c05a2ef1b02fec` from phase 2 is now in `apps/launcher/web/vendor/ffl`: bindings, the author-distributed WASM, GeometryConverter, FFLShaderMaterial, the AGPL-3.0 LICENSE and README with FFL build/origin instructions. Credits: Arian Kordi and aboood40091's FFL decompilation. Hashes of all files and the source URL are in the local manifest. Files copied unchanged; when serving the modules, the launcher resolves the `three` import to the local version. Corresponding sources: [FFL.js at this revision](https://github.com/ariankordi/FFL.js/tree/4b62d7e6bb7b5ba3932b5236a2c05a2ef1b02fec); WASM instructions and dependencies are in the preserved README. The modal links to the source and license.

The new adapter `apps/launcher/web/mii-composer.js` uses SPDX `AGPL-3.0-or-later`; do not treat the module combined with FFL.js as an MIT dependency. The AGPL notice and license are embedded in the launcher and served locally. The declared license of the other components stays as it was. The original GLTFExporter r183 was also added to `web/vendor/three` under the already-preserved MIT notice; origin/hash added to the Three.js manifest. Linear→sRGB conversion, controls and the GLB/CharInfo link are in the original adapter.

No AFL, personal GLB, extracted part/texture or game data was copied to public sources. `mii-composer.json` references the private file; SHA-256 and size bound the supported revision. The code libraries' license grants no license to the graphic resources.

### Mii composition — phase 2

[FFL.js](https://github.com/ariankordi/FFL.js/tree/4b62d7e6bb7b5ba3932b5236a2c05a2ef1b02fec), revision `4b62d7e6bb7b5ba3932b5236a2c05a2ef1b02fec`, AGPL-3.0, Arian Kordi, based on aboood40091's FFL decompilation. Intact checkout preserved in `local/mii-library-research/FFL.js`; the test copies only bindings, WASM, shader, geometry converter and LICENSE to the temporary folder. No external source was edited or added to the installer. The original adaptation calls CharModel with an 88-byte CharInfo and uses FFL to select/position parts and compose masks; it does not copy the part tables of the extractor without an explicit license.

[Three.js GLTFExporter r183](https://github.com/mrdoob/three.js/blob/r183/examples/jsm/exporters/GLTFExporter.js), MIT; private original file, SHA-256 `0dd325edc550303a2955012f7aa07988e6da8e7b86d4743454c87105cafe058b`. Uses the Three.js r183 and GLTFLoader already present in the project, whose MIT notices are kept with the temporary copy. The generation/export adaptations are in `toolchain/mii_assembly.html`. AFL resources and derived models remain private; the FFL.js code license was not treated as a license for the graphic resources.

### Mii library — investigation and local extraction

- [jaames/mii-assets](https://github.com/jaames/mii-assets/tree/c2811a81cad8be5330d8153ef3fc5b51e651e9e2), revision `c2811a81cad8be5330d8153ef3fc5b51e651e9e2`, archived. Declared credits: Jaames, Cholip and Kinnay. Extracts GLB/PNG from AFL/FFL; no explicit license was found in the consulted checkout. Sources kept only in `local/mii-library-research/mii-assets`, not copied to public sources/package. The original adapter verifies hashes before running this external checkout.
- Resource obtained from the [public archive of the Miitomo CDN](https://web.archive.org/web/20180502054513id_/http://download-cdn.miitomo.com/native/20180125111639/android/v2/asset_model_character_mii_AFLResHigh_2_3_dat.zip), a link documented by the research projects. `AFLResHigh_2_3.dat`, 4,579,008 bytes, SHA-256 `4a4be71d75162c20b48720ef89cd3d4e6cd4e8e21bcbc2aed63ee08d96de7722`. The resource and derivatives stay private; download availability was not treated as a license to distribute the parts in the launcher.
- [FFL.js](https://github.com/ariankordi/FFL.js), AGPL-3.0: candidate for composition/rendering from Mii data; the README confirms dependence on a separate AFL/FFL. Not incorporated in that phase.
- [Resource Shape Viewer](https://ariankordi.net/uploads/2026-q2-update/2026-05-23-mii-fusion-shape-viewer): Fusion demo with individual export, support for different resources and without full texture handling; the page states it is not yet a public library and asks that its code not be extracted. Consulted as an availability reference, without copying code.
- [Public Mii Creator](https://github.com/datkat21/mii-creator): identified by the author as a very old version. The public query to the current site redirected to a login. It was not assumed that the current API or internal format matches the old repository.

NumPy 2.5.4 and Pillow 13.0.0 were installed from wheels only in `local/mii-library-research/python-libs`; their metadata and licenses remain with the dependencies. No package or resource from this research was added to the installer.

### Mii Creator export, GLB viewer and references

Mii Creator export: consulted [datkat21/mii-creator](https://github.com/datkat21/mii-creator/tree/9e009a614241c1326fee0b244d8bb4e662ec8c07), revision `9e009a614241c1326fee0b244d8bb4e662ec8c07`, in particular `src/class/3DScene.ts`, `src/util/MiiRendering.ts` and `src/external/mii-js/mii.ts`. The old public code loads GLB bodies and can fetch GLB heads from a server; the alternative local path is a test cube. The README states the current version is not open. No code or model from this repository was copied. The personal export provided by the maintainer is from the Summer 2026 Update, with a 140-byte `.miic`, and does not match the old FFSD/MiiC decoder consulted. Neither binary compatibility nor permission to redistribute its resources was assumed.

Original GLB viewer: [Three.js r183 / 0.183.0](https://github.com/mrdoob/three.js/tree/r183), MIT. Core/module, GLTFLoader, OrbitControls, BufferGeometryUtils and SkeletonUtils live in `apps/launcher/web/vendor/three`; `manifest.json` records pinned URLs and hashes of the sources and local copies. Only imports were adjusted to relative paths. Full license in [licenses/three-MIT.txt](../licenses/three-MIT.txt) and next to the sources. The viewer uses local resources embedded in the GLB; it queries no external renderer. The personal files tested stay outside the repository and public fixtures.

- [RussoPhone/tomodachi-ltd-recomp](https://github.com/RussoPhone/tomodachi-ltd-recomp), revision `53764554dfcef8f374af7f2d1bc5fed029f82102`, GPL-3.0-or-later. Consulted `runtime/src/services/mii.cpp`, `runtime/src/render/nvn_renderer.cpp` and `runtime/third_party/suyu/core/hle/service/mii`: data service, CharInfo limits and face compositor quirks. The editor and models belong to the user's game; the repository offers no ready model pack to incorporate into MK8. The whole renderer was not transplanted.
- [c22dev/mush8](https://github.com/c22dev/mush8), revision `38beab3d88605e19910adf491dd1f9fcb9bd1bef`, GPLv3. Consulted `crates/nxhost/src/services/mii.rs`, `launcher/Miis.swift` and `launcher/Nextendo.swift`: import formats and the separation between Mii data, firmware resources and OAuth/PKCE login. Local CharInfo import/export implementation, without incorporating Swift code, Mush8's OAuth identity or its Metal implementations. The project requires the user's own firmware for the models. Mush8's gameplay/online results do not qualify this Windows build.
- [suyu, Mii code referenced by Tomodachi](https://github.com/RussoPhone/tomodachi-ltd-recomp/tree/53764554dfcef8f374af7f2d1bc5fed029f82102/runtime/third_party/suyu/core/hle/service/mii), originally from the yuzu Emulator Project, GPL-2.0-or-later per the original notices. Factual layout and limits consulted in `mii_types.h` and `types/char_info.cpp`; in particular, the eyebrow Y coordinate uses a three-unit offset in CharInfo. `mii_data.rs` encodes those limits; the base table follows the representation already present in the pinned SMM2Recomp upstream. No additional suyu library was linked.
- [ariankordi/FFL.js](https://github.com/ariankordi/FFL.js) and [FFL-Testing](https://github.com/ariankordi/FFL-Testing): head-rendering alternatives, dependent on FFL/AFL resources and material adaptation. Consulted as alternatives at that stage; not added as a dependency then, and no AFL resource was downloaded. A GLB/Three.js head does not automatically replace MK8's NVN objects, portraits and animations.
- [NX Native — services and SDK](https://nx-native.com/docs/reference/services): reference for the names `ShapeMid.dat`, `ShapeHigh.dat` and `NXTexture{Low,Mid}{Linear,SRGB}.dat`, MiiModel title `0100000000000802`, and the resource envelope. The documentation also describes a substitute with degenerate geometry; that substitute was not adopted. Local presence/envelope/hash checks are not equivalent to SDK validation or rendering.
- [Nextendo — developer documentation](https://wiki.nextendo.network/developers) and the Mush8 client above: OAuth with PKCE, identity/NEX tokens and account/network services are separate steps. There is no proof that supplying a 3D model is, alone, a sufficient criterion for online acceptance. No authentication integration was published and no endpoint received user data in this research.

The research repositories stay in `local/`, outside the distributed sources. The launcher preview uses the original procedural geometry from `crates/installer/src/avatar.rs`. Nintendo resources, firmware, personal Miis and credentials were not added to the repository.

Review after consolidation into `fix-chore` (2026-11-10): the [Mush8 README](https://github.com/c22dev/mush8#game-files) requires firmware extracted from the user's own Switch for fonts and Miis. [FFL.js](https://github.com/ariankordi/FFL.js#usage), under AGPL-3.0, offers heads, expressions and CharInfo reading via FFL/WASM/Three.js, but requires separate FFL/AFL resources. [FFL-Testing](https://github.com/ariankordi/FFL-Testing#running) documents extraction from Wii U/Miitomo and an archived copy of the old Miitomo CDN. That AFL is not the Switch SDK's Shape/NXTexture file. Using it here would require an alternative renderer and engine adaptation, plus a license review; no resource was downloaded or incorporated in that check. The alternative could help the preview, but proves neither MK8 integration nor online operation.

### Experimental Mii head conversion to BFRES

[BfresLibrary](https://github.com/KillzXGaming/BfresLibrary), [NuGet package 1.6.0](https://www.nuget.org/packages/BfresLibrary/1.6.0), MIT. Package consulted/used locally, SHA-256 `f246476ee5329a635a202b183083e6b4fe6833fccce1c8560806ae0ac726fae7`; the nuspec points to revision `29c05602e6e8ce8f0b53bfc858f63ae6d9a50f74`. The Switch BFRES read/write APIs, VertexBufferHelper, BNTX and swizzle were used, with the Syroot DLLs included in the package. The LICENSE file and other notices remain in the full private extraction; the DLLs were not copied to sources or a distribution package. Preserve those notices if the tool is ever distributed.

`toolchain/mii_head_builder.cs` and `toolchain/mii_head_bake.py` are original adaptations. The mesh and images come from the personal export already provided; the body model, skeleton and shader come from the user's local game, validated by hash. None of this data was added to public fixtures/sources. The mask projection is static and calibrated for this export; it incorporates no FFL renderer and proves neither expressions, portraits nor online compatibility.

## DLC investigation — 2026-11-10

References consulted: [Switchbrew — `aoc:u` service](https://switchbrew.org/wiki/NS_services#aoc:u), for discovery, preparation and notifications of additional content, and [Nintendo — accessing the Booster Course Pass](https://www.nintendo.com/en-gb/Support/Purchases-Subscriptions/Games/How-to-Access-Mario-Kart-8-Deluxe-Booster-Course-Pass-DLC-Content-2178331.html), for the official access flow. These are protocol and usage references, not evidence of this runtime's compatibility. The local inspection reused the LibHac 0.18.0 attributed above; no code from these pages was incorporated. NSP, tickets, keys and DLC files remain private.

The prototype also consults the IPC signatures of [`nn::aocsrv::detail::IAddOnContentManager` in SwIPC](https://reswitched.github.io/SwIPC/ifaces.html#nn::aocsrv::detail::IAddOnContentManager): commands, arguments and output descriptors. The original implementation is in `runtime/mk8/services/dlc.c` and is applied to build copies by `toolchain/dlc.py`; no implementation from other emulators was copied.

## Nextendo Network — 2026-11-08 to 2026-11-16

Integration requested by the maintainer: [Nextendo Network](https://nextendo.network/), consulted on 2026-11-08–09. There is a local opt-in OAuth/NEX prototype in MK8-online; matchmaking and racing are not qualified and the projects are not affiliated. The adaptation reuses the generic client from the pinned upstream base; other clients' results do not qualify this project.

Review on 2026-11-16: [official guide for independent clients](https://wiki.nextendo.network/integration), content served by `assets/js/pages/integration-guide.js`. Protocol reference for the `/api/oauth/authorize` and `/api/oauth/token` endpoints, the `X-Nextendo-Client-Id` header, NEX identity and MK8 version 4.0.1. Original adaptation, without copying fork implementations. The public CA `media/certs/nextendo-network-ca.pem` matches the published fingerprint `A654C0EFF8AA20A72280EA0EF2B5C2A17392922DD78FFBB11386E2E1AD2C66D49`, but still does not authenticate the observed self-signed certificate of the MK8 endpoint. The guide does not list MK8 among that CA's services; trust was not inferred from the name. No CA was installed in Windows or embedded in that change.

The [developer documentation](https://wiki.nextendo.network/developers) confirms PKCE, loopback callback, the `game.matchmaking` scope, `/api/nex-token` and renewal. The [connection chain](https://wiki.nextendo.network/architecture/connection-chain) explains TLS passthrough by SNI; the [game catalogue](https://wiki.nextendo.network/architecture/game-catalogue) lists MK8 4.0.0, differing from the earlier 4.0.1 reference. No external example or fork code under PolyForm Shield was copied into this adaptation.

Additional validation on 2026-11-09: [current Forgejo releases](https://git.nextendo.network/NextendoNetwork/Ryujinx-Nextendo/releases), including 1.9.6/1.9.7, confirm exact MK8 4.0.1, superseding the 4.0.0 catalogue. The [TLS implementation consulted at commit 62ad252](https://git.nextendo.network/NextendoNetwork/Ryujinx-Nextendo/src/commit/62ad252c9b7379a6d83228ec46cbc65e4d30bbde/src/Ryujinx.HLE/HOS/Services/Ssl/SslService/SslManagedSocketConnection.cs) accepts certificates without validation on that path; this does not authenticate the observed MK8 pin and was not incorporated into the project. Our verification remains active.

Nextendo investigation (2026-11-09): the [developer portal](https://nextendo.network/developers) offers OAuth/PKCE and registration of public applications; the [official Forgejo](https://git.nextendo.network/NextendoNetwork) and [Ryujinx-Nextendo](https://git.nextendo.network/NextendoNetwork/Ryujinx-Nextendo) document DNS, identity, NAT/Pia and attestation. The [consulted release notes](https://github.com/NextendoNetwork/Ryujinx-Nextendo/releases) record exact MK8 4.0.1 in 1.9.7, but direct GitHub links returned 404 at the time; confirm the required version before enabling production. [Architecture](https://github.com/NextendoNetwork/nextendo-docs/blob/main/ARCHITECTURE.md) and [deployment](https://github.com/NextendoNetwork/nextendo-docs/blob/main/DEPLOYMENT.md) describe NEX/PRUDP, account services and NAT; the port/IP examples are not a production contract. The Nextendo additions declare [PolyForm Shield](https://git.nextendo.network/NextendoNetwork/Ryujinx-Nextendo/src/branch/main/LICENSE.md); the original Ryujinx MIT license is preserved separately. No code from these repositories was copied in this investigation. Code already present upstream follows its existing manifests and notices.

Additional TLS reference, 2026-11-09: [Prelude's public CA at commit baff45e](https://git.nextendo.network/NextendoNetwork/Prelude-Nextendo/src/commit/baff45e831bb99ccf9ffd8a374eeaeb5ae01771e/romfs/sd/rootCA.pem). Local verification showed it does not authenticate the observed self-signed certificate of the MK8 endpoint. The [official deployment guide](https://git.nextendo.network/NextendoNetwork/nextendo-docs/src/branch/main/DEPLOYMENT.md) describes per-service certificates and trust configuration, but does not provide the MK8 production key. No code, bypass patch or certificate from that client was incorporated into the runtime.

## Multiplayer references — 2026-11-07

Multiplayer operational reference: [Nintendo — How to Use the LAN Play Feature of Mario Kart 8 Deluxe](https://en-americas-support.nintendo.com/app/answers/detail/a_id/25961/p/897). Documents the L + R + left-stick-click shortcut and the 12-player limit. That game limit does not qualify our implementation.

Methodology reference requested by the user: [Co-op Anything](https://github.com/cranebeaker/coop-anything), especially [network failures](https://github.com/cranebeaker/coop-anything/blob/main/playbook/network-chaos-testing.md), [desync diagnosis](https://github.com/cranebeaker/coop-anything/blob/main/playbook/desync-hunting.md) and [isolated instances](https://github.com/cranebeaker/coop-anything/blob/main/playbook/multi-instance-testing.md). Useful for extending the tests of the existing LAN bridge. No code, MCP or Steam relay from that project was incorporated; its results in other games are not evidence for MK8.

## Vulkan Loader shipped with the runtime

The MSYS2 package `vulkan-loader-1~1.4.363.0-1` is already pinned in the upstream dependency manifest with SHA-256 `065076fe13d39ab97eea4740596426d5ae741b5044e48e1c9495d04835c92dbe`. The original DLL ships in the game folder; [original license](../licenses/Vulkan-Loader.txt) preserved (Apache 2.0 and project notices). References: [SDL_Vulkan_LoadLibrary](https://wiki.libsdl.org/SDL3/SDL_Vulkan_LoadLibrary) and [LunarG — Loader Application Interface](https://vulkan.lunarg.com/doc/view/1.4.309.0/windows/LoaderApplicationInterface.html). The loader is separate from the GPU's Vulkan driver; no driver implementation was added.

Local load check (2026-11-09): [Microsoft — LoadLibraryExW](https://learn.microsoft.com/en-us/windows/win32/api/libloaderapi/nf-libloaderapi-loadlibraryexw), using the DLL's folder and default directories to resolve dependencies; [SDL_HINT_VULKAN_LIBRARY](https://wiki.libsdl.org/SDL3/SDL_HINT_VULKAN_LIBRARY), set to select the verified local copy. Error 126 alone does not identify which dependency is missing. Loading libraries does not qualify a GPU or gameplay.

Hardware diagnosis reference (2026-11-08): [Intel — graphics driver for 7th–10th gen processors](https://www.intel.com/content/www/us/en/download/776137/intel-7th-10th-gen-processor-graphics-windows.html), a package that includes the i3-10110U and Windows 10. Consulted for the Vulkan 1.2.131 block described in the status log; the driver is not distributed by the project, and its compatibility with the runtime on that machine still needs testing.

## Windows process supervision

File access diagnosis (2026-11-09): [Microsoft — System Error Codes 0–499](https://learn.microsoft.com/en-us/windows/win32/debug/system-error-codes--0-499-) and [1000–1299](https://learn.microsoft.com/en-us/windows/win32/debug/system-error-codes--1000-1299-). References to distinguish sharing/lock violations, access denied and unavailable device. The returned code does not identify which product or process caused the lock.

Windows process supervision (2026-11-09): [Microsoft — Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) and [AssignProcessToJobObject](https://learn.microsoft.com/en-us/windows/win32/api/jobapi2/nf-jobapi2-assignprocesstojobobject). They underpin job inheritance by descendants and termination with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`. Calls go through `windows-sys 0.61.2`, already in the lockfile; the game is not terminated automatically when only the launcher window closes.

## Private Python for tools

Issue #4 diagnosis (2026-11-09): the [official lz4 4.4.5 metadata](https://pypi.org/pypi/lz4/4.4.5/json) distinguish the SHA-256 of the source archive and of the CPython 3.12 Windows x64 wheel. Installation follows pip's documentation on [configuration and PIP_CONFIG_FILE](https://pip.pypa.io/en/stable/topics/configuration/) and [only-binary](https://pip.pypa.io/en/stable/cli/pip_install/#cmdoption-only-binary). Dependency hashes and notices remain preserved.

[CPython 3.12.10 x64 on NuGet](https://www.nuget.org/packages/python/3.12.10), distributed by the CPython maintainers and documented in [Using Python on Windows](https://docs.python.org/3.12/using/windows.html#the-nuget-org-packages). The bootstrap downloads the original package from `api.nuget.org`, SHA-256 `0eb85c2dfccccf1b17352de4c397f69194035b7d37149eacc16f1147d93de3b8`. Full extraction preserves `tools/LICENSE.txt` and the included notices (Python Software Foundation License and component licenses). The interpreter is not redistributed in the repository.

## Cemuhook / DSU (#377)

The optional motion client follows the [Cemuhook protocol description](https://v1993.github.io/cemuhook-protocol/).

# Technical log — Performance and memory

[Index](README.md) · [Português](../../pt-BR/log/performance.md)

## CPUs with few cores: the shader build pool — 2026-12-07

The pool that builds shaders and pipelines had `logical cores − 4` threads (at least 4) at normal priority. On a 4-thread CPU those 4 competed with the game's threads for the cores; a process limited to 4 cores of a larger CPU even got 16.

`toolchain/build_priority.py` changes two things:
- **Size:** it counts the cores the process may use (affinity). With 8 or fewer, the pool gets half of them (at least 2).
- **Priority:** on those CPUs, the build threads run below normal. A draw that needs a pipeline still queued builds it itself, so nothing is left unbuilt.

`MK8_BUILD_PRIORITY=0` restores the previous behaviour.

A/B with the game pinned to 4 logical CPUs, cold cache, one-course GP, two runs each:

| | Before | After |
|---|---|---|
| Frames over 33 ms | 49 / 51 | 36 / 32 |
| Frames over 50 ms | 27 / 29 | 15 / 14 |
| Frames over 100 ms | 6 / 8 | 4 / 6 |
| 0.1% low | 14 / 12 FPS | 18 / 16 FPS |

Average FPS stayed the same (about 58.5–59.1).

## Weaker PCs: slow motion, course entry and dynamic resolution — 2026-12-07

**Game time follows frames.** In a Time Trial forced to ~22 FPS (4x internal resolution on an RX 580), the race clock read 0:13.79 at frame 3600, the same as at 60 FPS. Below 60 FPS the game runs in slow motion (30 FPS is half speed). That is why the `[mk8:perf]` lines now show the game speed.

**"Stuck at 30" (#302) is neither the vsync nor the pacer.** In the same run:
- there was no `[pace]` line;
- frames spread between 33 and 50 ms, not stuck at 33.

The limit is the GPU or CPU itself. The lever is holding 60 FPS.

**Course entry (cold vs warm cache, one-course GP, RX 580):**

| | Cold cache | Warm cache |
|---|---|---|
| Average FPS | 59.4 | 59.7 |
| Frames over 100 ms | 5 | 2 |
| Worst frame | 682 ms | 340 ms |

The long frames all fall in a course's first 5 s (the intro flyover). Mid-race, asynchronous shader compiles and the prefetch hold the pace, even with 53 compiling intervals.

**Dynamic resolution:**
- **Median instead of mean** (`toolchain/dynres_median.py`). Without GPU timing on Vulkan, it decided on the mean of 30 frames, and one loading frame made it oscillate: 8 changes in 50 s on a GPU with headroom. Each change reallocates the render targets, a hitch of its own. With the median there were 0 changes, at the same FPS.
- **Starting point on integrated GPUs** (`toolchain/auto_resolution.py`). While `mk8d.ini` has no `resolution` line, the session starts with Dynamic. The launcher writes only what the player changed, so the line means a choice was made. `game.log` records the decision. When saving settings, the game writes the choice, which then shows in the launcher and in F1. A resolution the player chose, Match display included, is kept.

## Performance summary in game.log — 2026-12-07

Most performance reports (#302, #222) arrived without numbers. `game.log` now carries, with no debug variable:
- **One line per course**, written when the next one starts (it survives a later crash).
- **One line for the session**, at exit.

Real example (RX 580, two-course GP):

```
[mk8:perf] course Gu_FirstCircuit: 12555 frames, 59.7 fps average, 1% low 54 fps, 0.1% low 30 fps; over 33 ms 12, over 50 ms 8, over 100 ms 3 (1 with shader compiles, 2 at course entry); worst 559 ms; pauses over 2 s 0
[mk8:perf] session: 18498 frames, 59.5 fps average, 1% low 54 fps, ...
```

How it works:
- **Current course:** taken from the RomFS reads of `Course/<folder>/` (the upstream hook was empty in MK8). It now also appears in the `level` field of the `[vk] t=` lines.
- **Shader compile:** a long frame is put down to one when a pipeline or program compiled since the previous frame.
- **Course entry:** the first 5 seconds after the course changes.
- **Pauses:** frames over 2 s (a minimized window, a long load) stay out of the averages.

Files: `runtime/mk8/graphics/perf_summary.c` and `toolchain/perf_summary.py`.

## Parallel attachment views (`toolchain/view_batch.py`) — not ported (2026-12-06)

`view_batch.py` creates each pass's image views in parallel. It was measured at 1.19 s on the first race frame (2,221 views at ~0.95 ms each, on Linux), and has been off since #104/#105. Measured on this RX 580 (Windows, `LARECOMP_VK_PROF=1`, time trial):
- 2,041 views created at course entry;
- the longest frame took 295 ms: 130 ms of execution, which contains all the views, plus 126 ms of prefetch;
- so under 0.064 ms per view.

The gain here would be a few tens of ms, at the risk of worker threads creating the R32 shadow copies (#105). It was not ported. The high per-view cost looks specific to the driver it was measured on. If a course-entry report shows a high "views created" count with a high `cpu exec`, reopen this decision.

## Process memory growing per course (#206) — 2026-12-05/06

**Measurement (RX 580, 0.7.1 runtime, four-race Grand Prix, `MK8_TRACE_VRAM=1`).** Private memory goes from 4.4 to 6.5–6.7 GB and the working set from 2.4 to 3.6 GB. The growth comes in steps at each new course load and stays flat during races. The trace now splits committed memory by owner:
- **Game window** (`GUEST_LO..GUEST_HI`): fixed at 3,164 MB from start to finish.
- **Outside it:** 457 → 3,128 MB.
- **Process default heap** (the runtime's `malloc`): 356 → 974 MB at the second course load alone. The other heaps, for drivers and libraries, stay around 1 MB. The VMA-managed system memory barely changes (32 MB).
- **Default heap histogram:** the jump is in 64 KB–1 MB blocks, which go from 1,197 (206 MB) to 2,621 (700 MB), with varied sizes (many near 320 KB). It is not a fixed-size structure.

**Hypotheses ruled out by measurement (none of this was kept in the code):**
- **Graphics pipelines:** they track memory (660 → 1,675, r=0.93). Releasing those idle for 120 s kept only 560–1,000 alive, but private memory ended the same (6.45 GB). The driver does not give that memory back.
- **Programs' GLSL source:** only 14 MB for 578 programs.
- **Recorded command lists:** retiring the lists of finalized memory pools (5,527 lists in 49 pools) did not change the default heap (993 MB vs 974).

**Cause found (2026-12-06).** A diagnostic build (`MK8_MALLOC_SITES=1` when preparing the runtime, `runtime/mk8/support/malloc_sites.c`) records the runtime's `malloc` by file and line. Almost all of it comes from a single line: the copy of each command list in `nvnCommandBufferEndRecording` (`cmdbuf.c:300`). It holds 57–79 MB during the first course and 555–597 MB after the second loads. The block count stays at ~25 thousand (about 20 thousand in the graveyard), but the second course's lists are much larger. The graveyard keeps retired lists by **count** (`GRAVE_DELAY` = 20,000 lists, about 3 s of play), not by bytes. So memory follows the course's command volume per frame.

**Unsafe attempt, reverted:** freeing a retired list as soon as asynchronous translation passes its retirement ticket (256-list margin) crashed the game with `0xc0000005` at 46 s. Retired lists are still called (`CMD_CALL`) by other lists through the old copy's pointer after retirement. The 20,000-list delay masks that use, which also means the call reads stale content.

**Fix (2026-12-06, `toolchain/list_graveyard.py`).** First I measured the re-reads. Every read of a list in the graveyard is now recorded: translation, prefetch scan, `CopyCommands` and fence scan. A four-race GP had 689,900 re-reads, between 0 and 1,325 lists after retirement. 98% came before 256 lists and none went past 4,000.

The graveyard now frees a list when two conditions hold:
- 5,000 lists have passed since its retirement or its last read;
- with asynchronous translation, the translator has finished the newest item that was queued when the list was retired.

A list read again after 5,000 lists (retired by the estimate but still in use) goes back to the end of the queue instead of being freed.

Measured on the same four-race GP, on the RX 580:

| | Before | After |
|---|---|---|
| Default heap at the end | 1,213 MB | 631 MB |
| Memory outside the game window | 2,749 MB | 2,126 MB |
| Process private memory | 6,207 MB | 5,338 MB |
| Retired lists kept | ~17–20 thousand | ~6 thousand |

The race stays at 60 FPS at the same pace (frame 46,000 at ~790 s in both), with no crash and a correct image. The remaining per-course growth is the driver's (pipelines), which this does not change.

**Careful when measuring hitches with `MK8_TRACE_VRAM=1`.** The trace itself causes a long frame every 10 s, 110 to 190 ms, when it walks the process memory (VirtualQuery). Every 30 s the spike reaches 280–350 ms, because HeapWalk locks the heap. The spikes grow with the number of regions, and the exact cadence (t=38.6, 48.7, 58.7…) gives the source away. To measure real hitches, run without the trace or with `LARECOMP_VK_PROF=1`. In a four-race GP without the trace (2026-12-06, RX 580), the average was 59.67 FPS, with 13 frames over 100 ms in 13 minutes, against 82 with the trace. Eleven of those 13 fall on course loads, with shader compiles. The other two fall exactly on the frames where `scripts/test-race.py` saves its screenshot (`--shots`, GPU readback and PNG). No in-race hitch remained that did not come from the test.

**Investigation (history):** measure the oldest age, in lists, at which a retired list is still executed or called, to shorten the delay with a proven margin or cap it by bytes. Another option is to make calls resolve to the newest list recorded at the same guest address, as on the console. The original first question was: identify the call site of these allocations. A diagnostic build can record the runtime's `malloc` by file and line in a side table, or VMMap/WPR can be used with the maintainer's permission. New trace lines: `host` (programs, source, pipelines, private), `committed` (game window, outside it, heaps) and `default heap blocks`/`common 64K-1M sizes` every 30 s.

## Texture uploads at track entry (28 November 2026)

The Windows combined build showed a 532 ms frame at the start of Berlin Byways in Moon Cup. In a separate scripted 50 cc Grand Prix test, rearranging the game's tiled texture data for Vulkan uploads took 26–27 ms of the slowest frame even with a warm shader cache. Copying all four 16-byte sectors of a complete 64-byte row together reduced that work to 10–11 ms. Partial rows use the original copy loop.

Two baseline runs and two runs with the change, in alternating pairs on the same executable and initial Berlin cache, produced worst frames of 235/254 ms and 195/197 ms respectively. Conditions were MK8D 4.0.1, an RTX 5070 Ti Laptop GPU, 1080p internal resolution, a 720p window, frame generation off, and a 4 GiB resident-memory limit. The final screenshot was taken after the measured load. Shader preparation and other rendering work still contribute to the hitch. The native regression compares both upload and readback to the pinned converter, including unaligned buffers, partial rows and 3D layouts.

## Pipeline cache persistence

Later manual validation with Nextendo: the maintainer confirmed the tests ran perfectly in `local/nextendo-playtest-iub0kdkc`, runtime `268ccc00`. Login confirmed by the log; a session of approximately 11 minutes ended with code 0, with no `FATAL`. Seven periodic cache writes recorded, now also exercised in the real game. The last five windows record 60 FPS and a maximum frame time of 18 ms; they are the end of the session, not a measurement of all races. Original saves preserved. Tracks, modes and number of races were not detailed; this confirmation does not automatically close the CTGP, split-screen, Mii or APU issues, nor does it qualify Steam multiplayer between two machines. `gameplay_verified` remains false.

Fixed a potential loss of the cache: the earlier write removed `vk_pipelines.bin` before the rename and ignored close/replace errors. The validated preparation now checks the complete snapshot, allocation, write and close, and uses replacement with `MoveFileExA` on Windows without deleting the destination beforehand. The public wrapper keeps its ABI; the periodic writer receives the real result, keeps builds pending on failure and tries again after the normal 60 s interval. It does not emit fictitious success nor enter fast repetition. This protects work already compiled; it does not demonstrate the cause of the reported stutters nor eliminate compilation on first use.

Six tests passed: five of runtime stalls and one new native test of the prepared function, with real files and failures of incomplete snapshot, partial write, close and blocked destination. The earlier cache remains intact; after unblocking, the replacement works. The scheduler was also tested with an initial failure and a retry without new compilations. Host recompiled (220 units, guest reused), SHA-256 `268ccc0083c572863b2a5006520f88cd23e3216673fc97a3ab9046ed73f24966`. Integration test in progress in `local/race-grand-prix-e9lev31t`, isolated saves and copied cache. No setup/publication. Headlights #49, white Miis, CTGP/split-screen and APU validation #52 remain pending.

## Memory recovery and Vulkan pre-test — continuation

Review of `memory-check-0h2eizvj` after a stutter report: exit 0 at approximately 265 s of runtime, no `FATAL` and no recorded trigger of the snapshot fallback. Capture 6300 confirms a race, lap 1/3; capture 14400 shows loading. The 16 periodic captures were correlated with the next frame summary: 15 coincide with maxima of 368–617 ms (the last, during loading, 131 ms). The synchronous diagnostic introduced pauses; these numbers must not be used as normal performance. During frames 4200–14000 there is also a 570 ms spike without a capture in the same interval, close to detailed VRAM statistics, cause not isolated. Pauses of 1831 ms/3782 ms coincide with transitions, uploads and 630/428 compilations, not proof of time spent exclusively on shaders. At the end, heap 0 records 1776 MB reserved in blocks and 876 MB in allocations; this is not a measurement of the peak nor a guarantee of the absence of memory pressure.

Private helper `open-memory-check.py` adjusted to remove periodic captures and detailed VRAM statistics, keeping the usual frame logs. A correction of the measurement method, not a gameplay patch.

Later automatic test completed in `local/race-grand-prix-jd01947u`: runtime `a92e1d9b`, exit 0 in 216.4 s, isolated saves and cache copied from the manual session. Spot captures at frames 3500 and 12000 confirm a race on Mario Kart Stadium, laps 1/3 and 3/3; there was no periodic capture in the measured stretch nor detailed VRAM statistics. Analysis of 67 windows of approximately 2 s, between 73.8 and 205.9 s (frames 3800–11899, excluding the captures): median 60.0 FPS, per-window minimum 57.6 FPS, maximum frame time 41 ms; two windows with a maximum above 33 ms and none above 50 ms. The 38/41 ms spikes coincide with windows with 3/15 compilations, without isolating the cause. No FATAL and no trigger of the snapshot recovery. Private summary and CSV in `performance-summary.json` and `performance.csv`. Does not measure 1% low, VRAM peak, a full race through to results or a full cup. A different track from the manual session and a reused cache prevent a controlled before/after comparison; it does not qualify CTGP, split-screen or the APU of #52. `gameplay_verified=false`.

Monitored manual rehearsal requested by the maintainer: `local/memory-check-0h2eizvj`, same runtime `a92e1d9b`, saves/profile/cache copied, `MK8_TRACE_VRAM=1` and captures every 900 frames. The process opened and heap/allocation logs are active. A full 150cc cup was requested followed by a normal close. Result still pending; the local RX 580 does not automatically reproduce the limits of the AMD APU of #52.

After `26a6dce`, `snapshot_memory.py` was added: the `snapshot_image` path previously aborted on the first `vmaCreateImage` failure, unlike the main textures. Recovery limited to `VK_ERROR_OUT_OF_DEVICE_MEMORY`: collects already completed deferred resources, repeats the allocation and tries a preference for compatible host memory. Format, dimensions, samples and flags kept; other errors return immediately and exhaustion remains a failure. A C test of the prepared helper covers initial success, recovery after collection, fallback, exhaustion and device-lost/host-OOM without undue repetition. 14 texture tests also passed. This addresses a gap in the snapshot path observed near the point of #52, without proving that the reporter's integrated AMD GPU now completes races.

The launcher's Vulkan pre-test now runs `SDL_Init(VIDEO)` and `SDL_Vulkan_LoadLibrary` with the local DLL in the subprocess, releases SDL/Vulkan when done and reports the real SDL error. Windows error 193 distinguishes an invalid format/architecture from a missing module (126); it does not fictitiously identify the culprit dependency. A test with a synthetic DLL that exports `vkGetInstanceProcAddr` but rejects queries confirms SDL's refusal; the real targeted test passed with missing/corrupted/missing-dependency/valid cases. Full suite: two cases passed, the third failed only in the cleanup of `C:/Users/<user>/AppData/Local/Temp/mk8-vulkan-bundle-h6pptnfo/runtime.exe` with WinError 5; file preserved, without working around the blocked deletion. Do not claim the entire suite passed. Launcher compiled, 36 Rust tests passed, Clippy and formatting passed. #47 requires a new diagnostic from the reporter to determine the causing DLL/architecture.

Host runtime recompiled, SHA-256 `a92e1d9be2087e9404e5f4de420a329728c9772b04381163d162991f060ef9e4`; short rehearsal started in `local/race-time-trial-uq7i4xq7` with isolated saves and `MK8_TRACE_VRAM=1`. No setup, commit or publication in this round. Controllers #50, lighting #49, white Miis, DLC variants #36 and import/portability features remain pending.

Rehearsal result: exit 0 in 70.2 s; the inspected capture `frame-03400.png` shows engine-class selection, not a race. The automatic sequence did not reach the track; the 60 FPS observed at the end are from the menu. No qualification of recovery on a low-memory GPU. Targeted Vulkan test repeated and passed in 6.34 s; the full suite's cleanup failure remains recorded above. No blocked file was removed by another mechanism.

## Stutters and fluctuating FPS in races — 2026-11-14

**Measurement on this machine** (RX 580 8 GB, AMD driver 26.1.1; GP Mushroom Cup, race 1, frames 3000–14000; `scripts/frame-stats.py`):

| Run | Cache | FPS | p99 | Worst | >25 ms |
| --- | --- | --- | --- | --- | --- |
| `race-grand-prix-odwx3qkw` | empty game (warm driver) | 59.95 | 17.74 | 47.4 ms | 17 |
| `xchoj6wg` / `oy047b4c` | warm, FIFO | 59.99 / 59.98 | 17.66 / 17.61 | 30.8 / 32.5 ms | 5 / 7 |
| `a8nu0oou` / `59bxbx65` | warm, FIFO_RELAXED | 59.99 / 60.00 | 17.66 / 17.62 | 29.4 / 30.1 ms | 4 / 3 |

Here the fluctuation in a race is not reproduced. Large stutters are in the transitions: end of the race, with 475–519 ms in `other` while a game thread waits ~265 ms for an emulated core occupied by another (`kernel.c` has no preemption inside guest code), and track loading with hundreds of compilations.

**Presentation mode (`toolchain/present_mode.py`, default).** The AMD driver on Windows does not offer MAILBOX, so the runtime used FIFO without logging it. Now the order is MAILBOX → FIFO_RELAXED → FIFO, the mode appears in the log (`[vk] present mode …`) and `LARECOMP_VK_PRESENT=fifo|relaxed|immediate|mailbox` still chooses. In the table, FIFO and FIFO_RELAXED measure the same, because here almost no frame misses the deadline. **The gain on machines that miss the deadline often is not proven.** `tests/test_present_mode.py` compiles the prepared choice (AMD without MAILBOX, MAILBOX available, FIFO only, explicit choices and refusals). Runtime recompiled with `--runtime-only`, candidate `6dde4ee3…`.

**Remaining spikes in a race (≤ 30 ms, warm cache).** They come mainly from shader prefetch. The first time a program appears *in the session*, `scan_draw` waits for its Maxwell→GLSL translation in the frame path (`job_run_or_wait(g_tq, …)`, a single translator), because the pipeline key depends on the translated text. That is 13–34 new programs per window, 3–7 ms each. This repeats every session because only SPIR-V and pipelines go to disk, not the translation. In addition, the scan costs ~0.6–0.9 ms per frame.

**Translation cache (`toolchain/translation_cache.py`, `runtime/mk8/graphics/translation_cache.c`, default; `MK8_TRANSLATION_CACHE=0` turns it off).**
- **Where it acts:** the four translations of the Vulkan backend in `exec.c` (three program stages and compute) go through `mk8_translate_cached`. `translate.c` (which the tests compile on its own) and `ahead.c` are left intact.
- **Key:** covers everything that `maxwell_translate` reads: header and the code words up to where the scan itself stops (reproduced), `ShaderKey`, translator globals and the runtime executable (size and date). Debug variables that change the output bypass the cache.
- **Format:** a single `cache/xlate.pack`, opened once and indexed in memory. Each record has a second hash of the key and a hash of the content; a record that does not match is translated again. Another runtime starts a new pack. A truncated end (failure during writing) ends the index there and is overwritten.
- **Why a pack:** the first version, with one file per shader, cost 0.2–0.6 ms just to open on Windows (measured), almost the same as translating. In the pack, a read costs ~0.04 ms, against ~0.9 ms of translation.
- **Gain already in the first session:** with an empty cache, more than half of the lookups already hit, because the same shader was translated again for each program and key.
- **Size:** race 1 wrote ~11 MB (615 translations).

A/B on the same build (`cb567004…`), with the same SPIR-V and the same pipelines of `race-grand-prix-a_k0sjcc`, frames 3000–14000:

| Run | Prefetch > 5 ms | > 10 ms | Prefetch before the race | Worst frame | FPS |
| --- | --- | --- | --- | --- | --- |
| `x_caqan8` / `rj4yge6a`, off | 22 / 27 | 10 / 14 | 1,629 / 1,506 ms | 34.8 / 41.2 ms | 59.97 / 59.97 |
| `tnd1lp2e` / `7pfxb1qx`, on | 5 / 7 | 2 / 2 | 1,240 / 1,125 ms | 37.4 / 29.9 ms | 59.94 / 60.00 |

Prefetch spikes fell ~75–85% and loading became ~0.3–0.4 s shorter. The average was already 60 FPS. The worst frame and the count above 17.5 ms vary between identical runs (127–295) and are not attributed to the change. Capture of frame 14200 with the cache on inspected: finish, 3/3, correct image.

`tests/test_translation_cache.py` uses the real translator in several processes over the same folder: field-by-field identical read, bytes beyond the read stretch, different key/code/global, a damaged record (second hash, GLSL text and a `ShaderInfo` field) never served, trailing garbage, new runtime, `=0` and debug bypass. Without the content hash check, the test fails. Runtime recompiled with `--runtime-only`; 49 related tests passed. **Not yet validated:** a weaker machine, where translation weighs more, and a session with all 4 tracks.

When repeating the races, the C: drive fell below the 4 GiB reserve: each session copies ~650 MB of cache, and the script itself interrupted a run. Only the `data/cache` copies of the 15 sessions created in this round were removed (no junctions, no game open); logs and captures stayed.

**Player report (#8, 0.1.8, RTX 3060 laptop, 830 s):** average of 59.3 FPS in a race, with 18 windows below 57 FPS. In 10 of them there were ≥ 10 compilations (up to 759 at the start, cold cache). In an 8 s stretch it stayed locked at 30.0 FPS with no compilation, with GPU waits of 99–495 ms per window, which indicates the GPU at its limit. The presentation mode did not appear in the log; on an NVIDIA it was probably MAILBOX. Reports from 0.2.x with the `[vk] present mode` line and the GPU of whoever sees the fluctuation are missing.

## VRAM in long sessions — 2026-11-14

**Measurement.** `race-grand-prix-ov14d8nd`: 180,000 frames, 50 min, 3 GPs of the Mushroom Cup (12 races) in the same process, `MK8_TRACE_VRAM=1`. Exit 0, no `FATAL`. **There is no exponential growth.**
- **1st GP:** the VMA reserved goes from 752 to 1,520 MB, double, while each track is seen for the first time. In Task Manager this looks "exponential".
- **Afterwards:** usage stays between ~900 and 1,100 MB. The reserved grows slowly, 1,520 → 1,904 MB in GPs 2 and 3, from fragmentation.
- **Vertex cache:** rose without stopping, 31 → 130 MB, up to the 768 MB cap (`VC_BUDGET`). On each load the game's buffers change address, and the old ranges only left on reaching that cap.
- **Allocations:** 4,056 → 10,160.
- **Textures unused for more than 1 minute:** fluctuate between ~340 and 510 MB.

**Retained textures.** The largest are render targets of varying sizes (38 distinct sizes in the session, from 1454×818 to 1905×1071) created over the **same addresses**, `refs 2`, `finalized 0`. The game reuses the memory for targets of another size and abandons the old objects without finalizing them. On the console this costs nothing; here each object has its own Vulkan image.

**Release of idle images (`toolchain/texture_retire.py`, default; `MK8_TEXTURE_IDLE_S=<s>`, 60 by default, 0 turns it off).**
- **When:** every ~10 s, on the translation thread, right after frame submission.
- **What leaves:** images that no use has touched in the last 60 s and that fit one of these cases:
  - content coming from guest memory (not written by the GPU): the next use recreates and reloads the image, as the console reads that memory;
  - a GPU-written target whose address received, after the last use, a texture of another format: on the console the old content also ceased to exist there.
- **What never leaves:** an image that is presented, with pending video or involved in a deferred depth copy.
- **What stays:** the backend record.

**Why it is safe (audit of the 47 direct accesses to `->backend`):**
- The render pass, `copy_texture`, sampling and the per-frame memo go first through `vk_view`/`vk_tex` → `tex_backend`, whose "no image" branch (`pool_release.py`) recreates the image.
- `pass_layout`, the flags and the logs read only metadata.
- The copy aliases validate the handle.
- The depth shadow re-copies on every submission.
- The descriptor sets are per submission.
- The release forgets the views (increments `vk_view_gen`), invalidates the snapshots of that image and defers destruction until the GPU finishes the submissions that could read it.
- The use stamp is now always recorded, not only with `MK8_TRACE_VRAM`, and the new backend is born stamped.

**A/B on the same build** (`bccd7dce…`), full GP with cache `xh0dhyxh`:

| Run | Reserved at the end | Peak in use | In use in races 2–4 | Idle > 1 min | FPS |
| --- | --- | --- | --- | --- | --- |
| `qa8ysx5_`, off | 1,776 MB | 1,249 MB | 731–869 MB | up to 719 MB | 60 |
| `0so9vrpg`, default 60 s | 1,392 MB | 834 MB | 561–690 MB | up to 237 MB | 60 |
| `xlgl6t9w`, stress 10 s | 1,264 MB | 658 MB | 501–549 MB | up to 180 MB | 60 |

In the three runs: exit 0, no `FATAL`/exception/device loss and p99 of 17.4–17.6 ms in all races.
- **Stress:** released 10,300 images, 2.3 GB in total with recreations; the replaced targets were also released.
- **Captures** (Sweet Sweet Canyon, Thwomp Ruins and the 5th race at the Stadium): correct image, no black or missing textures.
- **Cost:** all frames above 100 ms remain in the transitions between races. In the default mode, some transitions gained an extra frame of ~100–250 ms (16 frames/3.4 s against 13/2.9 s off), consistent with recreating textures released during the race when the screen comes back. To trade VRAM for less recreation, `MK8_TEXTURE_IDLE_S` can be higher.

**Test:** `tests/test_texture_retire.py` extracts `mk8_retire_image` from the prepared `textures.c` and covers: an idle CPU texture released, a recent one kept, a non-replaced target kept, a replaced one released if replaced after the last use and kept before, presented, with video or with alias kept, a single end of pass, snapshots forgotten. It also checks the always-on stamp and that recreation comes first in `tex_backend`. `tests/test_pool_release.py` gained the new field and extracts only up to the new code.

**Not validated:** a 4 GB or integrated GPU, where the gain matters most; screens outside the race (menus, MKTV, multiplayer); sessions of several hours.

**Hypothesis discarded.** The variable resolution does not come from the GPU measurement. With `MK8_TIMESTAMP_TOP_GPU=1` (start and end measured on the GPU, instead of mixing host and GPU clocks), `race-grand-prix-a_yjfgwl` used the same ~6 target sizes as the default (`x0sdgcp3`), with the same VRAM and 60 FPS. The default does not change.

**Vertex cache by age (`toolchain/vertex_cache_age.py`, default; `MK8_VCACHE_IDLE_S=<s>`, 60 by default, 0 turns it off).**
- **How it works:** every ~10 s, `vc_flush` marks the pending submission and discards the ranges unused since the mark of ~60 s earlier. The discard goes through `vc_drop`, which only frees the buffer after the GPU finishes the submissions that could read it. The scan stops before filling the discard list, so as not to wait for the GPU.
- **Measurement** (full GP `race-grand-prix-vunwgxoi`, against `race-grand-prix-2avu_1go`): the cache stayed at ~21–26 MB instead of rising to 98 MB, and the allocations fell from ~8,350 to ~4,100. FPS of 59.99–60.00 in the four races, p99 of 17.5 ms, no `FATAL`. The next track copies again only what it uses.
- **Test:** `tests/test_vertex_cache_age.py` uses the real table, `vc_drop` and `vc_free_dead` of the prepared `exec.c`. The idle entry leaves between 60 and 70 s after the last use, the used one stays, the one from the pending submission never leaves, buffers are only destroyed after the GPU and `=0` turns it off.

Runtime `--runtime-only`, candidate `ee1f252a…`.

**CPU headroom in the race.** `MK8_SAMPLE=6000:8`, `race-grand-prix-ofuel2rl`, at 60 FPS on this machine (Xeon E5-2666 v3 Haswell, 2.9 GHz, per core similar to an i7-3770). The translation thread, with draws and the AMD driver, uses 43% of a core, ~7 ms per frame; the game's main thread, 31%; the others, 26% and 18%. A CPU with half the per-core performance would still fit in 60 FPS in the race. The report of 1 FPS (#7: GTX 1070 + i7-3770) is not explained by CPU and needs their log. `LARECOMP_LOG_PACE` does not serve for this: the "busy" comes out equal to the period, because the pacing wait on that thread is not counted as blocking.

## Freeze when crossing the finish line: native Yaz0 and core preemption — 2026-11-14

**Symptom.** At the end of every race (and on the first load), frames of 475–564 ms only in `other`, with the log showing a game thread waiting ~260 ms for an emulated core. The pinned `kernel.c` hands over the core only on kernel calls (`core_check` in `rt_svc`), with no preemption inside guest code.

**Two priority inversions:**
- **Core 2:** a priority-52 worker decompressed the next screen's files in `f_7000a88a44`, which is the game's **Yaz0** decoder (constant `Yaz0`, returns -1/-2). That is two files of ~92 MB at the end of each race. As recompiled code, with registers in memory and accesses through the guest macros, the loop took ~0.5 s with the core held.
- **Core 0:** a priority-45 worker assembles the next screen for ~0.5 s without calling the kernel, while the main thread (44) waits. `MK8_SAMPLE` in the transition window found no dominant function: it is spread-out game logic.

**Native Yaz0 (`toolchain/yaz0_native.py`, `runtime/mk8/support/yaz0.c`; `MK8_YAZ0_GUEST=1` goes back to the guest loop).**
- **Patch:** one line before the loop, in the build copy of `main_230.c`, checked by SHA-256 and with CRLF normalized. The header (magic and size through the game's own byte-order helpers, returns -1/-2 and `size < 1`) remains in the guest.
- **Native loop:** performs the same reads and writes, in the same order, including the overrun of the last copy, and leaves x8–x13 and the flags as the guest left them. `mk8_yaz0_loop` was exported by the executable.
- **Measured:** 94,817 KB in 192 ms and 91,736 KB in 205 ms.
- **Effect:** the wait on core 2 disappeared from the logs. The visible freeze continued, because it came from core 0.
- **Test:** `tests/test_yaz0_native.py` extracts, at test time, the loop from the locally generated `main_230.c` (nothing private enters the repository) and compares the game's loop with the native one, alongside an independent Python decoder. It covers literals, short, long and overlapping copies, and a size smaller than the stream. With a length error or without the flags, the test fails.

**Preemption on indirect calls (`toolchain/core_preempt.py`, default; `MK8_NO_PREEMPT=1` turns it off).**
- **Check point:** `rt_dispatch`, through which every indirect guest call passes (virtuals, function pointers). It reads a global flag, set only while some core has a thread waiting with better priority than the owner's.
- **Slow path:** does the same as `rt_svc` (`core_check` under `g_klock`), with `trylock` so as never to wait for the lock there.
- **Why it is safe:** it remains one thread per core at a time. A better-priority thread taking the core on an indirect call is an interleaving that Horizon allows at any instruction, and a guest call could already yield the core on the next kernel call.
- **Test:** `tests/test_core_preempt.py` runs the real core functions of the prepared `kernel.c` with real threads. The wait of the better-priority thread drops to 0.0 ms (it was ~220 ms), with no overlap on the core. With equal priority or turned off, it waits for the whole job.

A/B on the same build (`b7180f73…`), cache `race-grand-prix-xh0dhyxh`, end of race 1:

| Run | Worst frame in the transition | Frames > 50 ms (sum) | Core wait | Race 3000–14000: > 20 ms |
| --- | --- | --- | --- | --- |
| `yscjaxvn` / `par8c_om`, off | 533 / 564 ms | 1,458 / 1,464 ms | 262 / 264 ms | 30 / 38 |
| `5p3rtv2d` / `3c3pphsa`, on | 337 / 300 ms | 760 / 685 ms | none | 7 / 7 |

The freeze dropped by half and the small 20 ms+ stumbles during the race also decreased. The average remains 60 FPS. The frame 15600 capture shows race 2 starting normally.

**Still remaining:** ~190 ms of game work and the first frame of the new screen, ~300 ms, of which ~250 ms is translation of the lists and prefetch.

**Full GP with everything on** (preemption, native Yaz0 and translation cache), `race-grand-prix-2avu_1go`, against the previous GP `race-grand-prix-xh0dhyxh`:
- **Stability:** exit 0 in 1,086 s, no `FATAL`/exception and no core wait recorded.
- **Yaz0:** 142 files decompressed natively, 579 MB in 1.3 s.
- **Races:** 59.95–60.00 FPS and p99 17.56–17.59 ms in the four.
- **Transitions:** before, each had three frames of 294–614 ms, with 455–613 ms stalled in `other`. Now they are one or two frames of 202–375 ms, with at most 219 ms in `other`. Frames 15999/31999/47999 are captures of the test itself and are left out of the comparison.

Final runtime `--runtime-only`, candidate `c9b9aaa4…`. 80 related tests plus `test_native` passed, with no change in Rust. **Not validated:** a weaker machine, multiplayer, audio and manual control during the transitions. `gameplay_verified` remains false.

## Extended investigation: shaders, concurrency and measurement — 2026-11-10

`toolchain/shader_storage.py` applied by the normal preparation, with replacement limits checked. The program tables (4,096 slots) and pipeline tables (8,192 slots) had unbounded probing: a full table did not finish the search for a new key. They now grow before 75% occupancy, preserve the object pointers and check overflow/allocation. This avoids search saturation; **it does not limit the consumption of the shaders/pipelines themselves nor implement their eviction from the GPU**.

Repeated requests for the same pipeline while the program compiles now share one request. When the separate pending table is full, it returns NULL so the caller releases the candidate and leaves the build to the draw, instead of compiling a pipeline that could not be recovered. The race between worker and inline execution now decides who runs under the queue's mutex: no pointer is left that was taken from the queue but could still be taken and completed by another thread. The queue and duplication tests failed on the expected assertions when only this adaptation was disabled in temporary copies; pending saturation also reproduced a failure in the earlier code.

Periodic saving includes pipelines built before the write thread starts. The simulated-clock test confirms writes at 60, 120 and 310 seconds, respecting the minimum interval and the end of bursts. The `scripts/frame-stats.py` analyzer accepts negative residues from asynchronous accounting without losing the complete frame and reports invalid lines rejected; null/non-finite totals do not enter the FPS.

**Correction of the earlier evidence:** the compiler with `-O1` defines `NDEBUG`. Some native tests, including the newly added descriptor ones, did not restore `assert`; the earlier run of the 39 tests did not prove all the checks described below. `-UNDEBUG` was added to the affected commands and the suite repeated. The discard fixture was fixed to accept invalidation of views by pointer even after the image is retired, as the real code does, and now explicitly checks seven unique discards, with no null handle or duplication.

Current validation: extended suite with 46 tests, no ignored tests; includes the 11 descriptor tests with assertions active, 20,000 entries in each shader/pipeline table with collisions, 20,000 repeated requests, a full pending table and a deterministic race between threads. They are native executables with GPU-free fixtures, plus checks of the preparation and the analyzer. Full Windows build: 212 units and link completed. New SHA-256 of `local/performance-validation/host/mk8drecomp.exe`: `4377658d6bcd5919b98e6267af04314759d0ad074e9fa72f5476a3d66a696172`. The executable is a development one, with no game library; it is not an independent playable package.

No match or VRAM/FPS measurement was run in this round. Qualification on a real GPU, pipeline caches on restart and retention of lists during long sessions remain pending. `MK8_RELEASE_POOL_TEXTURES` remains off by default and `gameplay_verified` remains false. Use the script below on the other machine, including one run with a cold cache and another with a warm cache, same resolution and tracks; repeat for at least one hour, recording transitions and checking whether memory stabilizes or grows with each cup.

## Descriptor release and validation without the game — 2026-11-10

The ownership fixes found in the audit below were implemented in the local sources. `toolchain/descriptor_lifetime.py` is applied by the host's normal preparation; it does not require enabling an experiment. Finalizing texture or sampler pools zeroes the guest handle and releases its reference, keeping the object while recorded/copied commands or the executor still use it. Prefetch borrows the references, without duplicating them. Destruction of the entries happens on the translation thread; the texture backends keep using the existing deferred GPU discard. The synchronous mode drains retired pools before running new submissions.

The cubemap history went from 64 static slots to per-pool records, removed when their last reference ends. It still preserves the cubemap when the game reuses the slot with a 2D texture: the lighting fix was not turned off. The reset now waits for translation before touching the renderer, eliminates unfinished recordings, active/retired lists and executor references, and releases pools before invalidating the backends. Command buffers are tracked so that their lists without a memory range also take part in this discard. The 20,000-list deadline is not brought forward during normal gameplay.

The integration review found two additional missing references: the queued presentation and `g_last_presented`, used to re-present the last frame. Both now keep the texture until its last use; re-presenting the same texture retains before releasing. Also fixed was the read of `it->handles` before checking whether the allocation of `it` failed. Invalid sizes and allocation failures of pools/entries stop with a diagnostic, without returning fictitious success. `MK8_TRACE_VRAM` now reports live pools, finalized ones still retained, references, pending discard and bytes of entries in the host; that last counter does not represent VRAM.

**Validation without ROM/save:** suite of the area with 39 tests, including 11 new native descriptor tests. They cover a finalized pool behind a blocked presentation, destruction on the correct thread, copied commands and persistent state, prefetch without an extra reference, 130 simultaneous pools, 200 cycles of creating/finalizing textures and samplers, reuse of the guest address while the previous pool is still recorded, eight threads/80,000 retain/release pairs, reset of the four categories of lists, repeated finalization/reset, queued/repeated presentation, synchronous mode and injected allocation failures. The failure test distinguishes the explicit diagnostic from a null-access exception. The suite also covers image aliases, shader budget, fences, pacing and cache saving that already existed.

Full Windows host build completed: 212 units and link, including the consumers of the modified `NvnDescPool` structure. Local validation artifact: `local/performance-validation/host/mk8drecomp.exe`, SHA-256 `d1203d7b632579098ddd819ebdc8ab95aaa267aaa6eca6c40a38580d3f70db4d`. It uses the development profile and does not contain the recompiled game library; it is neither an installer nor an independent replacement for a prepared installation. Upstream checked by the manifest, with no change to the original sources. Python 3.12, compiler and local dependencies were provisioned for these tests; the tool limitation described in the earlier audit was overcome. No match run and no release published.

### Reproduce and validate on another machine

1. Run `scripts/setup-tools.ps1` to provision Python 3.12 and packages. With `local/python/Scripts/python.exe`, run `scripts/fetch-upstream.py smm2recomp`, `scripts/setup-native.py` and `scripts/setup-runtime-deps.py`, in this order, to obtain pinned sources, compiler and graphics dependencies. The Python setup alone does not install the three.
2. Run `local/python/Scripts/python.exe scripts/verify-graphics.py`. The command verifies upstream hashes and refuses success with missing prerequisites or ignored tests. It does not require commercial data.
3. On the development installation with the game already prepared, recompile through the existing path: `local/python/Scripts/python.exe toolchain/build.py --config <config.json> --local <data-folder> --runtime-only`. Use the real paths of that installation, without replacing saves or copying DLLs/EXE in isolation. Changing structures requires all host consumers to be recompiled, which the pipeline's header cache invalidates automatically.
4. For the diagnostic session, start through the launcher with `LARECOMP_VK_PROF=1`, `MK8_FRAME_TIMES=1` and `MK8_TRACE_VRAM=1` in the environment. Keep `MK8_RELEASE_POOL_TEXTURES` off and the other defaults. Play three consecutive cups in the same process, visit menus between them and test returning to the title/restart. Continuously check the image, lighting/reflections, audio, controller, timer and save. Also test Time Trials and, separately, split screen/multiplayer if they are used.
5. Keep each comparison's `game.log` before rotation. Analyze equivalent windows with `python scripts/frame-stats.py <game.log> --from <first-frame> --to <last-frame>`. Compare the same machine, tracks, resolution and copies of the same initial cache. Separate first visit/repeat and exclude captures. Record p95/p99, maximum, frames above 33.4/50 ms and active/reserved/dedicated/shared memory at each transition. Close the launcher and remove the diagnostic variables before the final measurement without instrumentation.

**Limits:** these tests prove the release paths exercised and the build, not a universal absence of leaks or visual stability. Pools that the game does not finalize and lists still referenced remain alive. The VMA reserve/fragmentation, the cost of first compilation and the draws omitted by the shader budget remain separate investigations; their defaults were not changed without race evidence. The experimental failure of `MK8_RELEASE_POOL_TEXTURES` remains without a demonstrated solution. Resets with a real GPU, prolonged sessions, multiple drivers, clock, audio and saves are still to be validated; `gameplay_verified=false`. There is no new FPS measurement or VRAM reduction in this round.

## VRAM and stutter audit — 2026-11-10

Static review of the checkout, without running the game. This copy does not contain `local/`, build, private logs from earlier sessions or the configured native compiler. The measurements below are historical evidence from this document, not new measurements. The full upstream fetch failed when renaming the temporary folder (WinError 5); permissions were not worked around. The files `objects.c`, `cmdbuf.c` and `vulkan/textures.c` of the pinned commit `9dd1858fe8f4688ae5daa390c5e18d027300ada6` were read remotely, with SHA-256 checked against the manifest after LF/CRLF normalization. No runtime or default was changed.

Findings, in order of investigation:

1. **High — finalization of descriptor pools without release.** In the pinned upstream, `runtime/nvn/objects.c:554–571`, `desc_pool_init` allocates the pool and its entries, but `nvnTexturePoolFinalize` is empty. No adaptation in `toolchain`/`runtime/mk8` replaces this finalization. `toolchain/texture_lifetime.py` adds a strong reference per registered entry; that reference only drops when the slot is overwritten. Finalizing a pool does not release its entries, references or record. This leaves textures and potentially Vulkan images alive after the owner's finalization. It is a concrete lifecycle failure; its contribution to the reported race still needs tracing, since the historical session `ddpqpo1_` did not record finalization of a descriptor pool. Do not confuse this pool with `nvnMemoryPoolFinalize`, already handled by the earlier fixes.
2. **High — cubemap history without discard.** `toolchain/texture_pool.py:30–65` keeps tables for up to 64 pools and one reference per historical cubemap. There is no pool removal, table cleanup or reset hook for that history. Replacing the slot with a 2D texture deliberately preserves the cubemap to avoid the flicker already diagnosed; this also prolongs its life. After 64 distinct pools with history, creating another history fails silently. The current tests cover slot replacement, but not finalization/reset or saturation. The fix needs to preserve the references consumed by asynchronous translation; disabling the history indiscriminately reintroduces the lighting failure.
3. **Medium — command discard by count, not by completion of use.** `cmdbuf.c:63–88` keeps retired lists for more than 20,000 new lists, and `texture_lifetime.py` preserves that mechanism. `runtime/mk8/graphics/command_texture_refs.inc` only releases its textures when the list is discarded. This can keep resources after returning to the menu if list production decreases; the limit is in lists, not bytes. It is potential retention, not proof of unbounded leakage. Before replacing the deadline, track the last use by reusable commands, translation tickets and GPU completion; simply reducing 20,000 does not prove safety.
4. **High for visual fidelity — the shader budget omits draws.** `toolchain/shader_budget.py:43–100` uses 4 ms per frame by default and returns without the draw when compilation was not ready. It may explain objects/effects that momentarily disappear even at 60 FPS. Eligibility uses `TexBackend.scalable` as an approximation of a target redrawn every frame; that property does not prove the content is disposable. Other targets and compute continue waiting completely. Therefore, 4 ms is not a limit on frame duration nor does it eliminate compilation pauses. Separate historical evidence: Water Park had 343 ms waiting for a shader; repetitions with cache reduced those spikes.
5. **Medium — the VMA reserve is not a VRAM limit.** `toolchain/host.py:243` prefers 128 MiB blocks, without establishing a total budget. In the historical full GP `dka1cgd3`, heap 0 ended in the menu with 1,648 MiB reserved and 923 MiB active. There is excess reserve and resources still active; the numbers do not, on their own, demonstrate a leak or GPU exhaustion. `toolchain/vram_trace.py` clarifies that the VMA estimate does not use `VK_EXT_memory_budget`; shared memory also includes the imported guest heap. Data is missing to attribute the late stutters specifically to VRAM pressure/residency.
6. **Risk already demonstrated — aggressive discard did not solve the long session.** `toolchain/pool_release.py` keeps `MK8_RELEASE_POOL_TEXTURES` off by default. The historical comparison raised the reserved peak from 2,272 to 2,528 MiB and, on the fourth track, showed 50.91 against 59.52 FPS, with an increase in `SyncWait` even without new compilations. Do not promote this option as a solution for VRAM. The cause of that regression remains open.

Next validation: instrument creation/finalization and references per pool (descriptors, history, commands and guest owner), bytes of images and pending discard, together with frame times and shader/prefetch/SyncWait times. Repeat the same cup at least three times in the same process, recording track entry/exit and menu; use the same initial cache in the comparisons. Separate first visit from repeat, captures from timed windows, and active memory from reserved/dedicated/shared. Prioritize the pool ownership fix before any age-based eviction. Validate finalization with work still in the queue, multiple aliases, reset and more than 64 pool cycles. There is no validated performance fix nor new gameplay qualification in this audit.

### Parallel compilers on Linux (Steam Deck)

`native.default_workers` used half the threads on Linux (up to 8): 4 compilers on a Steam Deck (4 cores, 8 threads), while Windows uses every thread but two, bounded by free memory (320 MiB per compiler, 1 GiB reserved). Linux now follows the same rule with `/proc/meminfo`'s `MemAvailable`: 6 compilers on the Deck with ~11 GB free; without `/proc/meminfo`, the former half. `MK8_NATIVE_JOBS` still overrides. The time saved has not been measured on a Deck yet.

## Guest compiled at -O2 — 2026-12

Generated guest modules now compile at `-O2` (was `-O1`; still capped by the portable `x86-64-v2` target, no AVX). Short PROF GP runs (race segment, wrapper envs) vs the `-O1` baseline: exec 6.88 → 6.40–7.42 ms/frame across three runs, race-window medians 55.7–56.5 vs 54.7 fps, 0 FATAL — inside run-to-run noise, no harm observed; guest compile time grows ~18%. Kept for the consistent non-negative direction, which matters more under split-screen load.

## Race harness: automated full 200cc cup — 2026-12

`scripts/test-race.py grand-prix --full-cup` drives the user-verified 200cc Grand Prix menu flow (title → 1P → Grand Prix → 4xDOWN through 50/100/150/mirror to 200cc → confirm class/character/kart/cup) and holds A to accelerate and advance results, covering all four races (46,000-frame window, replays rp00–rp03 saved per session). The same change drops the pre-menu DOWN that misselected 2P on fast boots, and adds live-input capture (`toolchain/input_capture.py` + `scripts/input-capture.py`, `LARECOMP_INPUT` replay format) for deriving new recipes from played sessions.

The converter accepts both `0` and `0x0` releases. Use `python scripts/input-capture.py game.log --chunk 119` to split held buttons with a one-frame release. It rejects nonpositive chunks and scripts too long for the runtime. Explicit frame and timeout limits override the full-cup defaults.

| Build | p50 | p10 | min | >33ms | >50ms | FATAL | 30fps-mode |
| --- | --- | --- | --- | --- | --- | --- | --- |
| +full 200cc cup, user-verified menu recipe (388 windows) | 60.0 | 56.6 | 37.4 | — | — (peak within run noise) | 0 | 0 (4 races, replays rp00-rp03 saved in the session; parity by capture) |

## First low-end test PC: Intel UHD 620 laptop — 2026-12-13

The first runs on a 2-core laptop: Core i3-10110U (2 cores, 4 threads), Intel UHD Graphics 620 (Intel driver 31.0.101.2145, Vulkan 1.3.215; the laptop maker's older driver was replaced), 12 GB of RAM, 6051 MB of it shared with the GPU, 1280x720 window. Cold shader cache in every run, `scripts/test-race.py`.

The review of the merged performance changes found and fixed these, each with a test that fails without the fix:
- `shader_budget.py`: a draw skipped for its program is skipped before `begin_pass`, so a new target whose first draws all waited on programs was never cleared, and the driver's leftover memory reached the screen. On this PC the first frame of the course fly-over showed blue and magenta stripes in 2 of 5 Mario Kart Stadium entries. A target now has to have had a pass (`TexBackend.mk8_begun`) before its draws can be skipped. After the fix: 0 of 11 entries corrupted, and the worst entry frame stayed at 0.8–1.3 s.
- `tex_dynamic.py`: the 600-frame backstop never came due. Each sample match reset its reference, so a texture whose sampled bytes stayed put was never hashed in full again. The skip now defers only the next periodic pass.
- `present_barrier.py`: the acquired image's layout transition had a `NONE` source stage, so it was not ordered after the acquire semaphore wait (`COLOR_ATTACHMENT_OUTPUT`). It now uses that stage. The lock-free `dp.pending` check is an acquire load.
- `prog_memo.py`: the memo returned the previous program after `nvnProgramSetShaders` reused a program object. It now compares the stage code addresses.
- `rgba_upload.py`: the movie frame copy ran under `pending_lock`, which the render thread takes. It now runs outside it.

Full 200cc Mushroom Cup (`--full-cup`; its 850 s timeout ran out once on this PC at Sweet Sweet Canyon, and the default is now 1500 s): 4 races in 818 s, all tracks drawn correctly, 0 FATAL.

| Run | p50 | p10 | min | >33 ms | >50 ms | worst | FATAL |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Full cup, dynamic resolution (378 windows) | 59.9 | 50.6 | 10.3 | 46 | 24 | 4,661 ms (course entry, cold cache) | 0 |

Per course (`[mk8:perf]`): Mario Kart Stadium 56.0 fps average (game speed 93%), Water Park 57.3 (96%), Sweet Sweet Canyon 58.1 (97%). First visits with a cold cache stall 4–6 s at the course entry.

Resolution, Mario Kart Stadium, frames 3000–9000:

| Resolution | Average | p10 | Render-thread GPU wait per 2 s |
| --- | --- | --- | --- |
| 100% (720p) | 31.8 | 27.8 | 1,400 ms |
| Dynamic (ends at 50%) | 56.0 | 47.9 | 665 ms |
| 50% | 56.1 | 49.0 | 628 ms |

The GPU limits this PC. Dynamic resolution, the default on integrated GPUs, does the right thing here. It sees frame times only: the Vulkan path passes no GPU time to `output_scale`.

Tried and rejected: importing the guest heap here. The shared heap is 200 MB under the 6.25 GB limit, even though the import is capped to 1 GB. With a 1 GB import, the title screen ran at 22 fps (60 without). The Intel Windows driver handles imported host memory poorly, so integrated Intel GPUs with 16 GB of RAM or more, which do pass the limit, may be slower with the import.

Left for this class of PC:
1. Without the import, a draw that reads vertex data written by a compute dispatch waits for the GPU on the CPU: about 60,000 waits per race, and 550–660 ms of waiting every 2 s. This caps the 50% runs at about 56 fps. A GPU-side buffer for compute output read as vertex data would remove those waits.
2. Check the heap import on another Intel iGPU with 16 GB or more, and leave it off on Intel under Windows if it is as slow there.
3. Cold course entries (4–6 s): warm pipelines ahead (`MK8_PIPELINE_WARM`) or a shipped cache for 2-core CPUs.
4. GPU timestamps for dynamic resolution on Vulkan, so it does not lower the resolution when the CPU is the limit.
5. 0.8–1.3 GB uploaded every 2 s by the per-draw storage-buffer copies.

## Compute results on the GPU without the heap import — 2026-12-13

Integrated GPUs with little shared memory do not import the guest heap (`toolchain/shared_vram.py`). On those PCs a compute dispatch had no path to guest memory: `gfast_prepare` returned before filling the address table, loads and stores went to the 4 KB zero buffer bound in place of the heap, and the results were lost. Every draw whose vertex or index range shared a 64 KB page with the dispatch's storage buffers still waited on the CPU for that dispatch. On the Intel UHD 620 laptop (i3-10110U) that came to one wait per dispatch, about 225,000 waits per 200cc cup.

`toolchain/compute_gpu.py` (on by default without the import, `MK8_CW_GPU=0` restores the old path):
- A dispatch gets the same address table as with the import, over a copy of its storage buffers in transient memory. Ranges that earlier dispatches still hold are copied on the GPU, so a chain of dispatches sees each other's results. After a storing dispatch, each range becomes a live result (guest range, buffer and offset, submission).
- A vertex stream or 16/32-bit index range inside the newest live result that overlaps it binds that buffer directly. A read that overlaps no live result needs no wait (byte ranges instead of 64 KB pages). A partial overlap waits as before.
- A result goes back to guest memory once its submission is done: after each GPU wait (SyncWait, flushes and report values use `vk_wait_seq`), after each submit, and before the transient ring reuses its chunk. A bound result keeps its chunk until the draws that read it are done.
- Storage buffers outside the heap or over 8 MB, or more than 16 ranges, keep the old path and make every read wait until the next flush. With the heap imported nothing changes.

Image: fly-over and countdown captures (frames 1500–3000) match the old path pixel for pixel up to frame 2100; later frames differ only where the race itself diverges between runs (positions, items), as it does between two runs of the old path. The white flash at the start line appears in both modes, at frame 2400 or 2430 depending on the run. All four tracks of the cup render correctly.

Measured on the same laptop **on battery** (CPU at 2.1 of 2.6 GHz), so slower than the plugged-in runs in the low-end section. Only rows from the same session are comparable. The old-path cup ran second, at a lower battery level.

| Run | Average | p10 | Render-thread GPU wait per 2 s | Compute waits |
| --- | --- | --- | --- | --- |
| Mario Kart Stadium, 50%, frames 3000–9000, `MK8_CW_GPU=1` | 36.9 | 28.7 | 420 ms | 182 |
| Same, `MK8_CW_GPU=0` | 31.3 | 24.3 | 623 ms | 29,999 |
| Full cup, dynamic resolution, `MK8_CW_GPU=1` (653 windows) | 32.7 | 25.2 | 572 ms | 1,876 |
| Full cup, dynamic resolution, `MK8_CW_GPU=0` (685 windows) | 31.1 | 22.9 | 654 ms | 224,999 |

Waits on compute results drop by 99%. In the profiler, compute checks before draws take 25–56 ms per 2 s instead of 300–450 ms. Both cups had 0 FATAL. The 0.1% low was 8 fps with the new path and 11 with the old, and the over-50-ms count was 1,076 against 1,026. The GPU still limits this PC. Repeat the cup plugged in to get the steady-state gain.

Counters (`[mk8] compute results on the GPU:` every 3000 dispatches), full cup: 216,000 dispatches, 1.5 GB copied in, 771,754 GPU copies from earlier results, 657,163 vertex/index binds, 1.4 GB written back, 0 dispatches kept on the old path.

Draw-stage storage buffers are still copied per draw from guest memory (`gfx_gmap`): a live result there is seen only once written back. The counter for those reads stayed at 0 in these runs.

## Course entry on the Intel UHD 620 laptop: cold vs warm pipeline cache — 2026-12-14

Five full 200cc cups (`scripts/test-race.py grand-prix --full-cup`, plugged in, dynamic resolution, with the compute results on the GPU). The race harness starts each run with an empty `data/cache`, so the 4–6 s course entries measured on 2026-12-13 were all first visits. `--cache-from` reused the cache of the cold run for the warm ones. `MK8_PIPELINE_WARM=1` adds the replay of recorded pipelines.

| Run | Cache | Replay | Worst frame per course (Stadium / Water Park / Sweet Sweet Canyon / Thwomp Ruins) | p10 | Skipped draws |
|---|---|---|---|---|---|
| `2zxgcv61` | cold | recording | 1077 / 902 / 597 / 591 ms | 53.5 | 129,123 |
| `zdic6reg` | warm | — | 440 / 208 / 393 / — ms | 43.5 | 5,891 |
| `5bcffl50` | warm | on | 434 / 202 / 240 / 323 ms | 48.3 | 7,180 |
| `dj6flszd` | warm | on, lowest priority | 348 / 447 / 432 / 277 ms | 45.8 | 4,802 |
| `5von3kmv` | warm | — | 520 / 226 / 219 / 330 ms | 46.0 | 6,127 |

`zdic6reg` reached only three courses in its log. All runs had 0 FATAL.

- **The cache on disk already removes most of the entry stall.** The worst frame of each course falls from 600–1080 ms to 200–520 ms, and the first window of Stadium goes from 26 to 42–47 FPS. A player meets the cold case once per course, and again after a driver update.
- **The replay brings no measurable gain on top of a warm cache**, even with its thread at the lowest priority, so it stays opt-in. On Windows that thread ran at normal priority beside the game's threads (only Linux lowered it). `toolchain/pipeline_warm.py` now sets `THREAD_PRIORITY_LOWEST` there.
- **The cold run has the best p10 because it draws less.** While pipelines are missing, the shader budget skips their draws: 129,123 skipped against about 6,000 warm. Every run sits at the dynamic resolution floor (0.50) during races, so this GPU stays the limit with the full scene.
- **What is left at entry with a warm cache** (200–520 ms, 2–3 frames per course during the intro flyover): pipeline creation for non-scalable targets (shadow maps, cube maps), which waits in full by design (`toolchain/prefetch_nowait.py`), plus 175–290 MB of uploads in the same 2 s.

## Where the frame goes on the Intel UHD 620 laptop, and the vertex cache without the import — 2026-12-14

**Resolution is not the main lever here.** The test window is 1280x720, and `output_scale.c` rounds the scale down to a multiple of 0.2 (the finest step that keeps every render target at whole pixels). In that window Match display renders at 0.6 (1152x648), and Dynamic at its 0.50 floor renders at 0.2 (384x216, very blurry). Fullscreen 1920x1080 floors at 0.4. Mario Kart Stadium, warm cache, fixed `LARECOMP_SCALE`, frames 3000–9000:

| Scale | Size | Average | p10 |
|---|---|---|---|
| 0.2 | 384x216 | 57.3 | 51.3 |
| 0.4 | 768x432 | 51.6 | 44.8 |
| 0.6 | 1152x648 | 40.0 | 34.8 |

**The GPU is busy less than half the time.** `LARECOMP_VK_PROF=1` at 0.4, per 2 s: GPU work ~900 ms, render thread ~1100–1200 ms (vertex/index copies ~240 ms of it), `SyncWait` 430–540 ms, 1.1–1.2 GB uploaded. One profiled frame (`LARECOMP_GPUPROF_AT`) took 13.7 ms of GPU, 40% of it in one full-screen draw into a 5-target pass. The CPU and the GPU share a 15 W power limit and the same memory, so CPU copies cost GPU clock and bandwidth too. `MK8_ASYNC_AHEAD=2` and `MK8_OCCL_STALE=1` moved nothing beyond noise (49.7 / 50.5 / 50.4 FPS).

**Vertex cache without the heap import** (`toolchain/vcache_staged.py`, on by default, `MK8_VCACHE_STAGED=0` restores the per-draw copies). Without the import, every draw copied its vertex streams and indices into the upload ring. The device-local vertex cache, which refreshes only the pages the CPU wrote (OS write tracking), needed the import only as its copy source. It now copies the written pages from guest memory through the upload ring. The protections stay the same: GPU-read page marks, pages written by storing shaders never cached, compute results on the GPU checked first.

| Stadium, 0.4, per 2 s | Per-draw copies | Vertex cache |
|---|---|---|
| Average / p10 | 51.0 / 44.1 | 54.7 / 46.8 |
| Uploaded | 1,167 MB | 63 MB |
| Vertex/index CPU time | 240 ms | 68 ms |

The cache keeps 23 MB and refreshes 3–10 MB per 2 s. Full 200cc cup, warm cache, dynamic resolution (`x9wwmvfg` against the warm cups `5von3kmv` and `zdic6reg` of the same day):

| | Before | Vertex cache |
|---|---|---|
| p50 / p10 | 57.7 / 46.0 and 57.1 / 43.5 | 60.0 / 50.4 |
| Uploaded per 2 s | 979–1,059 MB | 84 MB |
| Frames over 50 ms (4 courses) | 134 and 180 | 31 |
| Game speed per course | 88–93% | 92–98% |

0 FATAL, and the captures of all four courses are correct. A native test (`tests/test_vcache_staged.py`) checks that the first use copies the whole range, a rewritten page copies only that page with its new bytes, nothing written copies nothing, and GPU-written pages stay out of the cache.

**Follow-up: the "40% draw" was GPU idle** (`toolchain/gpuprof_idle.py`). The profile rows ran to the next mark, and no mark ended a submission, so the last pass of a submission absorbed the wait for the next one. With a mark at each submission end, frames 6000 and 7500 at 0.4 show 8.3 ms of GPU work each (3.4 ms idle in one of them); the costliest pass is the main geometry pass at 1.4–1.7 ms, and no single draw stands out.

Fixed scales again with the vertex cache (Stadium, frames 3000–9000):

| Scale | Size | Before the cache | With the cache |
|---|---|---|---|
| 0.2 | 384x216 | 57.3 / p10 51.3 | 59.5 / p10 57.9 |
| 0.3 | 576x324 | — | 57.4 / p10 52.2 |
| 0.4 | 768x432 | 51.6 / 44.8 | 56.1 / 51.7 |
| 0.6 | 1152x648 | 40.0 / 34.8 | 45.2 / 41.0 |

0.3 is not a multiple of 0.2 (forced with `LARECOMP_SCALE`); its Stadium captures show no see-through seams around the karts, but only one course was checked.

**Barriers and threads (same day).** Skipping the full barrier at every pass start (a throwaway build, not committed) left the frame rate unchanged at 0.4 (56.1 against 56.0) while the GPU wait fell from 594 to 404 ms per 2 s: the barriers are not the limit. Per-thread CPU during the race (10 s sample): the four busiest threads use 56%, 49%, 30% and 19% of a core (165% in total on 2 cores / 4 threads). No thread is saturated: the frame is bound by latency. The game waits on the previous frame's fence (`SyncWait`), and that frame still has to pass through the translation thread (~8–9 ms of CPU) and then the GPU (~8 ms). The lever left is the render thread's CPU time per draw (`draw` ~900 ms per 2 s, ~300 ms of it outside the profiled categories, likely in the driver's command recording) and earlier submission of each frame's work.

**Render thread CPU per draw (same day).** A throwaway build timed the parts of `draw_()` the profile did not name: viewport and composite checks ~20 ms, descriptor binding ~33 ms and the draw calls themselves ~58 ms per 2 s (out of ~730 ms of `draw`). A sampling profiler on the two busiest threads (20 s mid-race, PDB symbols) found no hotspot. The render thread spends ~52% of its time waiting for work, ~28% in our code spread over many functions (none above 5%: `draw_` 4.7%, `pipe_key_cached` 2.6%, `stage_set` 2.2%) and ~13% in the Intel driver. The game thread runs game code for 28% of its time and waits for 55%: half of that on the GPU fence (`SyncWait`), half on its own worker threads. Speeding up the translation would shorten the chain by a few milliseconds at most, and no single change gets there. The lever left is which fence the game waits on and how early that submission reaches the GPU.

**What the game waits for, and the power budget (same day).** Timing `nvnSyncWait` (a throwaway build) showed the game waiting, once a frame, on the fence queued with the previous present. In the slow stretches that wait comes ~10 ms after the present and lasts ~10 ms: ~3 ms for the translation to reach the fence, then ~6.5 ms for the GPU. Each frame goes out in two large submissions of ~440 draws, plus small ones. Submitting at a pass start once 100 draws were pending (`MK8_SUBMIT_DRAWS`, not committed) cut the wait from ~600 to ~450 ms per 2 s but not the frame rate: 54.4 fps over three runs against 54.3 without it. The CPU explains why. The i3 runs at ~3.1 GHz with the game closed but ~1.75 GHz during the race (83% of its 2.1 GHz base), because its 15 W are shared with the GPU. Work moved off the critical path only moves the power elsewhere, which is also why a smaller resolution helps even where the GPU is not the limit. On this machine the gains left come from doing less total work (CPU and GPU), not from overlapping it better. On a desktop with separate power budgets, the same overlap may pay off.

**Windows power plan (same day).** With the Maximum Performance plan in place of the machine's custom plan, the CPU ran at ~2.2 GHz mid-race instead of ~1.75 GHz, but the frame rate barely moved: 55.2 / p10 49.3 and 55.2 / 49.5, against 54.9 / 47.8 averaged over four runs with the custom plan (53.5–56.7). The GPU takes the power back. The custom plan was restored afterwards.

## Native 1080p on the Intel UHD 620 laptop — 2026-12-14

Full Grand Prix cup with the window and the render at the game's own sizes (`LARECOMP_WINDOW=1920x1080`, `LARECOMP_SCALE=1`; the 3D is drawn at 1440x810, then composed at 1920x1080 as on the console), warm pipeline cache from 0.4-scale runs. Images correct on all four courses, 0 errors.

| Course | fps average (game speed) | 1% low | frames over 50 ms |
|---|---|---|---|
| Menus | 28.6 (48%) | 14 | 129 |
| Mario Kart Stadium | 30.5 (51%) | 15 | 755 |
| Water Park | 36.3 (60%) | 27 | 14 |
| Sweet Sweet Canyon | 34.6 (58%) | 27 | 12 |

The game's logic advances once per frame, so the race itself runs at about half speed. At this size the GPU is the limit: 21.7 ms of GPU work per frame (frame 7000, Stadium). The main geometry pass takes 4.6 ms, the G-buffer pass 2.4 ms and two full-screen post passes at 1440x810 2.1 and 1.4 ms. The final 1080p composition takes 2.6 ms and feedback copies (a target read while it is drawn) 2.0 ms. GPU idle between submissions is 4.1 ms. Stadium's lows came from pipelines missing from the 0.4-scale cache: 5–19 compiles every 2 s, with skipped draws and 80–160 ms frames.

- Removing the full barrier at each pass start (throwaway build) corrupted the image in black tiles on this driver: those barriers are required.
- Submitting at a pass start once 100 draws are pending (`toolchain/early_submit.py`, `MK8_SUBMIT_DRAWS=100`; removed when #314 was merged, whose `chunk_submit` now owns `MK8_SUBMIT_DRAWS`) gave Stadium 32.4 and 32.8 fps against 30.2 and 31.1 in short runs, but the whole cup came out 33.3 against 33.9 fps weighted (Stadium 32.9, Water Park 33.9, Sweet Sweet Canyon 33.2). It is opt-in, for machines whose GPU does not share its power with the CPU.

**Translated shader costs at 1080p (same day).** Throwaway builds, Stadium frames 3000–9000, base runs 30.2–34.1 fps. Turning `robustBufferAccess` off gave 34.7 against 34.1: no measurable cost, so it stays on (`robustImageAccess` was already off by default). Sampling the bound depth in place, instead of copying it, when the draw does not write depth: 38.2 and 39.4 fps against 33.0, with ~35% fewer feedback copies. But one capture showed full-screen bands of wrong colour. Vulkan defines that read only with `VK_EXT_attachment_feedback_loop_layout`, and this laptop's Intel driver (Vulkan 1.3.215) does not offer it. Not kept. The depth copies are worth ~4–5 ms a frame here, so a driver that offers the extension, or a valid way to avoid the copy, is the largest lever found at 1080p.

**Feedback snapshots kept through unrelated clears and dispatches (same day).** A frame trace at 1080p showed the main 1440x810 depth copied again after a compute dispatch, a depth clear of another target and a colour clear: each of those dropped every snapshot. `toolchain/snapshot_precise.py` drops only the cleared texture's snapshot, and keeps depth snapshots through dispatches (depth formats cannot be storage images). Copies and uploads into textures still drop all of them; `MK8_SNAP_PRECISE=0` restores the old behaviour. Stadium frames 3000–9000: 38.7 and 38.0 fps against 35.1 and 34.6 without it, p10 34.5 / 32.8 against 31.4 / 30.9, ~40% fewer feedback copies, identical images. Whole 1080p cup against the earlier run: Stadium 38.3 fps (1% low 31, 12 frames over 50 ms) against 30.5 (15, 755); Water Park 37.7 against 36.3; Sweet Sweet Canyon 37.9 against 34.6. Game speed 63–64% against 51–60%, 0 errors, all captures correct.

**Next 1080p levers measured, no gain (same day).** With the snapshot change one profiled Stadium frame (`local/race-grand-prix-_1v4c20m`, frame 7000) took 17.2 ms of GPU work and 17.3 ms of GPU idle: the GPU is no longer the limit. Per 2 s the render thread spends ~1000 ms and `SyncWait` ~850 ms (about 12 ms a frame), and conditional rendering waits ~270 ms. Reading occlusion counters one submission late (`MK8_OCCL_STALE=1`): 38.8 fps against 37.7, one pair, within noise. `spirv-opt` on fragment shaders only (temporary experiment, cache warmed first): 37.4 / 37.6 against 38.8 / 37.9, no gain. Neither is kept. The remaining cost is the CPU and the GPU taking turns within a frame.

**CPU/GPU overlap at 1080p (same day).** A temporary timeline (`[tl]` marks on the game thread, the translation thread and GPU completion; not committed) showed each frame reaching the translation thread as one item at present. About 12.5 ms of recording passed before the first submission, with the GPU idle, and the game then waited on the fence of the frame it had just presented. Submitting at pass starts (`MK8_SUBMIT_DRAWS`) started the GPU ~5 ms earlier. On battery it gave 20.8 / 20.9 fps against 19.2 / 19.6. Plugged in, interleaved Stadium runs, frames 3000–9000: base 40.5 / 40.0, 100 draws 41.1 / 40.2, 150 draws 41.9 / 39.6, 300 draws 39.8 / 40.0. The GPU wait fell ~10% but the frame rate stayed within noise, so the option stays off. Starting the GPU earlier only moves power within the shared 15 W, so translating the commands while the game records them is not expected to pay off on this laptop either.

**Last depth copy: upper bound (same day).** After `snapshot_precise` one 1440x810 depth copy per frame remains (~0.7 ms of GPU, because the depth is cleared once a frame). Skipping it outright (the earlier in-place experiment, which corrupts and is only an upper bound) gave 41.0 / 41.2 fps against 40.8 / 40.0. At most ~1 fps, within noise, so a correct read-only depth path (depth attachment and sampler both in a read-only layout) is not worth its complexity on this laptop. Render targets keep their guest formats (R11G11B10F, RGBA8, RGB10A2) and ASTC stays native, so no format change saves bandwidth either.

## Pipeline lookup memoization (#354)

The renderer caches program and pipeline lookups, shares descriptor layouts and partitions bindings by set. The program lookup checks the active shader addresses as well as the program pointer and keys. Reusing a program object with changed shaders must miss the cache.

The compiled regression failed before the address check. All 15 targeted tests passed on Windows and Ubuntu, including reopening the pipeline catalog with recording disabled in a fresh process. Both short Windows Grand Prix runs held 60 FPS between captures. The author's reported frame rate gain remains unconfirmed.

## Texture checks (#355)

Retain the eight-frame stagger and 120-frame periodic full check subject to the existing budget. Resetting the deadline on matching samples could hide writes outside the sample indefinitely without OS tracking. After an unchanged full hash, reuse the previous sample. The profiler counts these skips and reports uploaded bytes by path.

## Translation and submission (#356)

Translation cache hits skip the translator lock. Heap bounds are set at renderer startup, and the pack stays locked during reads. The acquire barrier matches the semaphore wait stage. Present flushes still check pending work under the mutex. Compute submission defaults to every dispatch. `MK8_CW_SUBMIT_EVERY=2` submits on the second deferred dispatch.

## Draw and upload costs (#357)

The renderer skips irrelevant shadow scans and rejects non-overlapping ranges before checking marked pages. Video uploads reuse the pending allocation and retain the old frame if growth fails. Above-cap vertex uploads keep using transient copies. The proposed second heap import mixed offsets with absolute addresses and did not check the bind result. The optional pipeline catalog now holds 8192 recipes.

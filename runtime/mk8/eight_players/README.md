# 5–8 player split screen (issue #261): port of mk8dx-8p

**Experimental, opt-in, not for public release yet** (see *Licence* below).

`mk8dx8p.cpp` is the mod [mk8dx-8p](https://github.com/LorenzoMorelli/mk8dx-8p) by LorenzoMorelli, commit
`87856f9b5ce6e8043a61af39b4c78acd628694a1` (2026-12-04), file `src/program/main.cpp`
(SHA-256 `fe3b5c15fee5dcd4a45d350fa8d33b8462564fa633a7c25d91cd5b91b0a07297`). On the Switch it is an exlaunch
`subsdk9` for MK8 Deluxe 4.0.1 (main BID `158C0C7399AABD7BF83795C2EF3484C7`, the MK8-online profile). Every
instruction word it checks matches the 4.0.1 main MK8-online imports.

## How it runs here

| Switch (exlaunch) | MK8-online |
|---|---|
| inline hook at an address | `mk8_8p_inline(c, addr)` compiled into the game code at that address; the callback sees the guest registers (`InlineCtx`) |
| trampoline / replace hook on a function | `if (mk8_8p_entry(c, addr)) return;` at the function's first instruction; arguments and result go through the guest registers, `Orig()` calls the original function |
| instruction word written with `RandomAccessPatcher` | the word is written to guest memory; the game code at that address switches on it and runs the matching translation |
| `mk8dx::Fn<>(off)(...)`, vtable calls | guest calls (`mk8_8p::GuestFn`, `glue.c`) |
| `nn::fs` on the SD card | `mk8dx-8p/p58.bin` in the runtime's data folder (selections of players 5–8) |

- `lib.hpp`, `lib/nx/kernel/svc.h`, `shim.cpp`: the exlaunch and Horizon APIs the mod uses.
- `glue.c`: the site table, guest calls, the `MK8_EIGHT_PLAYERS` switch and the boot call (from main's rtld init, before
  the game's constructors, like the mod's `subsdk9`).
- `sites.json`, `eight_players_sites.inc`: every hook site and patched word, recorded by running the mod's own install
  routine (`exl_main`) against the decompressed main (`tools/eight_players_sites.py`). The generator emits these sites
  (`toolchain/eight_players_gen.py`); `toolchain/eight_players.py` merges them into the units being compiled.

Changes to the mod's source are marked `MK8-online:`:
- `mk8dx::Fn` returns a guest call; the six vtable calls and five function-pointer calls through game memory too;
- `__builtin_return_address(0)` / `__builtin_frame_address(0)` are the guest caller's `x30` / `x29`;
- the NVN viewport/scissor hooks (logging only) leave the game's function slots unchanged (they are host functions here);
- the AArch64 crash report (`ExcDiagHook`) and `exl_exception_entry` are not compiled for this host.

The release options of the mod's `scripts/build.sh` are fixed in `lib.hpp`.

## Use

Set `MK8_EIGHT_PLAYERS=1` before starting the game (off by default). `MK8_TRACE_8P=1` writes the mod's log lines to the
game log. With it off nothing is installed and every site runs the original instruction.

## Licence

mk8dx-8p is distributed under the GNU General Public License **version 2** (`LICENSE-mk8dx-8p`), like exlaunch.
MK8-online is GPL-3.0-or-later. Its README names GPL-2.0 and no "or any later version" notice was found, so this port
must not be included in a public MK8-online release until the author agrees (for example by licensing the mod as
GPL-2.0-or-later, or granting GPL-3.0). Until then it stays on the `feat/eight-player-split` branch for testing.

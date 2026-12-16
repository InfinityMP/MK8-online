"""Generator patches for the 5-8 player port (issue #261): loaded by the pinned gen.py with --patches.

For every site of runtime/mk8/eight_players/sites.json the instruction is emitted as:
- a function hook (entry): `if (mk8_8p_entry(c, addr)) return;` before the first instruction;
- an inline hook: `mk8_8p_inline(c, addr);` before the instruction;
- a patched word: `switch (LD32(addr))` over the words the mod writes there, each translated by the generator's own
  lifter, and the original instruction by default.
With MK8_EIGHT_PLAYERS unset no hook is installed and no word changes, so every site runs the original instruction.

Each patch checks the original word. The pinned gen.py calls a patch from emit_function, whose `jump` and `refs`
render branches exactly as the unpatched code does (tests/test_eight_players.py checks that boundary).
"""
import inspect
import json
from pathlib import Path

MAIN = 0x7000000000
SITES = Path(__file__).resolve().parents[1]/'runtime/mk8/eight_players/sites.json'


def _emit_context():
    frame = inspect.currentframe()
    for _ in range(4):  # (patch [-> _site_any patch] -> gen.emit_function)
        frame = frame.f_back
        if frame is None or frame.f_code.co_name == 'emit_function':
            break
    if frame is None or frame.f_code.co_name != 'emit_function' or 'jump' not in frame.f_locals or 'refs' not in frame.f_locals:
        raise ValueError('eight_players: gen.py emit_function boundary changed')
    return frame.f_locals['jump'], frame.f_locals['refs']


def _site(addr, kinds, orig, values):
    def patch(gen, a):
        if a != addr or gen.word(a) != orig:
            raise ValueError(f'eight_players: unexpected instruction at {a:#x}: {gen.word(a):#010x}, expected {orig:#010x}')
        jump, refs = _emit_context()
        render = lambda word: ' '.join(gen.render_single(gen.lifter.lift(word, a) if word != orig else gen.lift(a), a,
                                                          jump, refs))
        parts = []
        if 'entry' in kinds:
            parts.append(f'{{ extern int mk8_8p_entry(Cpu *, uint64_t); if (mk8_8p_entry(c, {a:#x}ull)) return; }}')
        if 'inline' in kinds:
            parts.append(f'{{ extern void mk8_8p_inline(Cpu *, uint64_t); mk8_8p_inline(c, {a:#x}ull); }}')
        if values:
            cases = ' '.join(f'case {v:#010x}u: {{ {render(v)} }} break;' for v in values)
            parts.append(f'switch (LD32({a:#x}ull)) {{ {cases} default: {{ {render(orig)} }} break; }}')
        else:
            parts.append(render(orig))
        return ' '.join(parts)
    return patch


def _load():
    data = json.loads(SITES.read_text(encoding='utf-8'))
    kinds, words = {}, {}
    for s in data['sites']:
        kinds.setdefault(int(s['addr'], 16), set()).add(s['kind'])
    for w in data['words']:
        words[int(w['addr'], 16)] = (int(w['orig'], 16), [int(v, 16) for v in w['values']])
    patches = {}
    for addr in sorted(set(kinds) | set(words)):
        orig, values = words.get(addr, (None, []))
        patches[addr] = (kinds.get(addr, set()), orig, values)
    return patches


def _bind(table):
    out = {}
    for addr, (kinds, orig, values) in table.items():
        out[addr] = _site(addr, kinds, orig, values) if orig is not None else _site_any(addr, kinds)
    return out


def _site_any(addr, kinds):
    # A hook site whose word the mod doesn't change: its original word is whatever the module holds.
    def patch(gen, a):
        return _site(addr, kinds, gen.word(a), [])(gen, a)
    return patch


PATCHES = _bind(_load())

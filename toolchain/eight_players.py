"""Local split screen with 5-8 players (issue #261): the toolchain side of the mk8dx-8p port.

Host: the pinned runtime gives players 2-4 their own controllers (EXTRA_PADS 3). MK8 4.0.1 already names Npad ids
No.1-No.8 and asks the controller support applet for min = max = N players. Players 2-8 now get a controller each, in
the order they connect; the MK8 seat code (title claim, controller editor, motion, rumble, sensors) is sized by
EXTRA_PADS. The settings page still edits the first four seats. prepare() also starts the port (runtime/mk8/
eight_players) from main's rtld init, before the game's constructors, as the mod's subsdk9 on the Switch.

Guest: the port runs the mod's hooks and instruction-word patches at the sites of runtime/mk8/eight_players/sites.json
(tools/eight_players_sites.py). generate_variant() generates main again with eight_players_gen.py, which emits each
site; patch_unit() then applies, function by function, only the lines that differ to the unit being compiled, after
every other adapter. A site whose lines another adapter changed stops the build.

With MK8_EIGHT_PLAYERS unset nothing is installed: every site runs the original instruction, and with four or fewer
players the game reads Npad ids 0-3 as before.
"""
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

SEATS = 8
UPSTREAM_PADS = '#define EXTRA_PADS 3\n'


RTLD_MAIN = 'static void rtld_init_main(Cpu *c) {\n    static const unsigned order[] = RECOMP_INIT_ORDER;\n'
BOOT = ('void mk8_8p_boot(Cpu *c);  // MK8 (toolchain/eight_players.py: 5-8 players, runtime/mk8/eight_players)\n'
        'static void rtld_init_main(Cpu *c) {\n    mk8_8p_boot(c);  // (before main\'s constructors, as the mod\'s subsdk9)\n'
        '    static const unsigned order[] = RECOMP_INIT_ORDER;\n')

RTLD_MAIN_UPSTREAM = 'static void rtld_init_main(Cpu *c) { module_init(c, &g_modules[0]); }\n'
BOOT_UPSTREAM = ('void mk8_8p_boot(Cpu *c);  // MK8 (toolchain/eight_players.py)\n'
                 'static void rtld_init_main(Cpu *c) { mk8_8p_boot(c); module_init(c, &g_modules[0]); }\n')


def prepare(runtime):
    source = runtime/'hle/input.c'
    text = source.read_text(encoding='utf-8')
    if text.count(UPSTREAM_PADS) != 1:
        raise ValueError('Extra controller count changed upstream: hle/input.c')
    source.write_text(text.replace(UPSTREAM_PADS, f'#define EXTRA_PADS {SEATS - 1}  // MK8 (toolchain/eight_players.py)\n'),
                      encoding='utf-8')
    main = runtime/'main.c'
    text = main.read_text(encoding='utf-8')
    if text.count(RTLD_MAIN) == 1:
        text = text.replace(RTLD_MAIN, BOOT)
    elif text.count(RTLD_MAIN_UPSTREAM) == 1:  # (runtime not adapted by runtime/prepare.py: tests)
        text = text.replace(RTLD_MAIN_UPSTREAM, BOOT_UPSTREAM)
    else:
        raise ValueError('Module initialization boundary changed: main.c')
    main.write_text(text, encoding='utf-8')


ROOT = Path(__file__).resolve().parents[1]
SITES = ROOT/'runtime/mk8/eight_players/sites.json'
GEN_PATCHES = ROOT/'toolchain/eight_players_gen.py'
VARIANT = 'eight_players'
FUNCTION = re.compile(r'^(?:__attribute__\(\([^)]*\)\) )?void (f_[0-9a-f]+)\(Cpu \*c\) \{$', re.M)
EXPORTS = ('mk8_8p_entry', 'mk8_8p_inline')


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def generate_variant(source, exefs, generated, profile, python=sys.executable):
    """generated/eight_players/main: main with every site (cached by its inputs)."""
    target = generated/VARIANT/'main'
    receipt = generated/VARIANT/'main-receipt.json'
    tools = source/'tools'
    identity = {'main': _sha(exefs/'main'), 'sites': _sha(SITES), 'patches': _sha(GEN_PATCHES),
                'generator': hashlib.sha256(b''.join(p.read_bytes() for p in sorted(tools.glob('*.py')))).hexdigest(),
                'base': profile['modules']['main'], 'simd': profile['simd']}
    if receipt.is_file() and target.is_dir():
        try:
            previous = json.loads(receipt.read_text(encoding='utf-8'))
            files = previous.get('files', {})
            if previous.get('input') == identity and files and set(files) == {p.name for p in target.glob('*.c')} \
                    and all(_sha(target/name) == digest for name, digest in files.items()):
                print('main (5-8 jogadores): cache verificado', flush=True)
                return target
        except (OSError, ValueError):
            pass
    stage = generated/VARIANT/f'main-pending-{os.getpid()}'
    if stage.exists():
        shutil.rmtree(stage)
    stage.parent.mkdir(parents=True, exist_ok=True)
    print('Etapa: gerando os pontos de 5-8 jogadores em main.', flush=True)
    subprocess.run([python, tools/'gen.py', 'main', exefs/'main', profile['modules']['main'], stage,
                    '--simd', profile['simd'], '--patches', GEN_PATCHES], cwd=tools, check=True)
    if target.exists():
        shutil.rmtree(target)
    stage.rename(target)
    temp = receipt.with_suffix('.pending')
    temp.write_text(json.dumps({'input': identity, 'files': {p.name: _sha(p) for p in target.glob('*.c')}}, indent=1),
                    encoding='utf-8')
    os.replace(temp, receipt)
    return target


def functions(text):
    """name -> source of each generated function (to its closing brace at column 0), and the text between them."""
    found, rest, at = {}, [], 0
    for m in FUNCTION.finditer(text):
        end = text.index('\n}\n', m.end()) + 3
        rest.append(text[at:m.start()])
        found[m.group(1)] = text[m.start():end]
        at = end
    rest.append(text[at:])
    return found, rest


_VARIANTS = {}


def variant_functions(generated):
    """name -> source of every function of the variant main (its units split differently: longer functions)."""
    key = str(Path(generated).resolve())
    if key not in _VARIANTS:
        found = {}
        for unit in sorted((generated/VARIANT/'main').glob('main_*.c')):
            found.update(functions(unit.read_bytes().decode('utf-8').replace('\r', ''))[0])
        if not found:
            raise ValueError('5-8 players: generated/eight_players/main is missing (toolchain/eight_players.generate_variant)')
        _VARIANTS[key] = found
    return _VARIANTS[key]


def splice(current, original, variant):
    """current with each function's site changes (original -> variant) applied hunk by hunk, inside that function.

    Other adapters may change the same functions elsewhere; a hunk whose lines they changed stops the build."""
    base = functions(original)[0]
    changed = []
    for name, text in base.items():
        if name not in variant:
            raise ValueError(f'5-8 players: {name} is missing from the variant main')
        if variant[name] == text:
            continue
        changed.append(name)
        live = functions(current)[0].get(name)
        if live is None:
            raise ValueError(f'5-8 players: {name} is missing from the unit being compiled')
        old, new, now = text.splitlines(True), variant[name].splitlines(True), live.splitlines(True)
        # Lines of the generated function -> lines of the function being compiled (other adapters may have edited it).
        where = {}
        for i, j, n in difflib.SequenceMatcher(None, old, now, autojunk=False).get_matching_blocks():
            for k in range(n):
                where[i + k] = j + k
        out, at = [], 0
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
            if tag == 'equal':
                continue
            # The site's own lines and the line before it must be untouched in the function being compiled.
            span = range(max(i1 - 1, 0), i2)
            if any(k not in where for k in span) or any(where[k] - where[span[0]] != k - span[0] for k in span):
                raise ValueError(f'5-8 players: a site of {name} overlaps another adapter\'s change')
            start = where[i1] if i2 > i1 else where[i1 - 1] + 1
            out += now[at:start] + new[j1:j2]
            at = start + (i2 - i1)
        patched = ''.join(out + now[at:])
        current = current.replace(live, patched)
        for ref in sorted(set(re.findall(r'\b(f_[0-9a-f]+)\(c\)', variant[name])) - set(re.findall(r'\b(f_[0-9a-f]+)\(c\)', text))):
            if f'void {ref}(Cpu *c);' not in current:  # (a definition further down is not enough)
                first = FUNCTION.search(current)
                current = current[:first.start()] + f'void {ref}(Cpu *c);\n' + current[first.start():]
    return current, changed


def patch_unit(src, original, output, generated):
    """The unit to compile, with the 5-8 player sites of its functions (main units only)."""
    if original.parent.name != 'main' or not re.fullmatch(r'main_\d+\.c', original.name):
        return src
    if not (generated/VARIANT/'main').is_dir():  # (build.py always generates it; test trees have none)
        return src
    raw = lambda p: p.read_bytes().decode('utf-8').replace('\r', '')  # (some adapters write CR CR LF)
    text, changed = splice(raw(src), raw(original), variant_functions(generated))
    if not changed:
        return src
    target = output/VARIANT/original.name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding='utf-8', newline='\r\n')
    return target

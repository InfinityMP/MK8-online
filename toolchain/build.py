"""AArch64 AOT pipeline: validate, generate, compile and publish an experimental candidate."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import itertools
import json
import os
import shutil
import struct
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from repair import cleanup_stale, remove_owned, unlink_link, unlink_links_on_the_way, is_link
from build_lock import exclusive_build
from storage import require_space, describe_io_error

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def file_record(path):
    return {'path': str(path.resolve()), 'sha256': sha(path), 'bytes': path.stat().st_size}


def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(".json.pending")
    pending.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(pending, path)


def python_tool():
    path = ROOT / ("local/python/Scripts/python.exe" if os.name == "nt" else "local/python/bin/python")
    return str(path) if path.is_file() else sys.executable


def select_profile(config):
    main = Path(config.get("exefs") or ".") / "main"
    if config.get("exefs") and main.is_file():
        identity = sha(main)
        for path in sorted((ROOT / "games/mk8d/profiles").glob("*.json")):
            profile = json.loads(path.read_text(encoding="utf-8"))
            if profile.get("input_sha256", {}).get("main") == identity:
                return path
    return ROOT / "games/mk8d/profiles/development.json"


def preflight(config):
    errors = []
    upstream = Path(config.get("upstream") or ROOT / "upstream/smm2recomp")
    if not (upstream / "recomp/tools/gen.py").is_file():
        errors.append("Fontes do runtime ausentes; selecione a raiz que contém recomp/tools/gen.py")
    profile = json.loads(select_profile(config).read_text(encoding="utf-8"))
    for name in (*profile["modules"], "main.npdm"):
        if not config.get("exefs") or not (Path(config["exefs"]) / name).is_file():
            errors.append(f"ExeFS do MK8 ausente: {name}")
    npdm = Path(config.get("exefs") or ".") / "main.npdm"
    if config.get("exefs") and npdm.is_file():
        try:
            validate_game_identity(npdm)
        except ValueError as error:
            errors.append(str(error))
        unexpected = sorted(p.name for p in npdm.parent.glob("subsdk*")
                            if p.is_file() and p.name not in profile["modules"])
        if unexpected:
            errors.append("Runtime ainda não contempla estes módulos do jogo: " + ", ".join(unexpected))
        for name, expected in profile.get("input_sha256", {}).items():
            path = npdm.parent / name
            if path.is_file() and sha(path) != expected:
                errors.append(f"Módulo {name} não corresponde ao perfil selecionado; não misture versões.")
    result = subprocess.run([python_tool(), "-c", "import capstone, lz4.block, unicorn"], capture_output=True)
    if result.returncode:
        errors.append("Dependências de geração ausentes. Execute a etapa Ferramentas no launcher")
    return errors


def validate_game_identity(path):
    raw = Path(path).read_bytes()
    if len(raw) < 0x80 or raw[:4] != b"META":
        raise ValueError("main.npdm inválido: cabeçalho META ausente ou truncado")
    offset, size = struct.unpack_from("<II", raw, 0x70)
    if offset < 0x80 or size < 0x38 or offset + size > len(raw) or raw[offset:offset+4] != b"ACI0":
        raise ValueError("main.npdm inválido: seção ACI0 fora dos limites ou ausente")
    title_id = struct.unpack_from("<Q", raw, offset + 0x10)[0]
    if title_id != 0x0100152000022000:
        raise ValueError(f"Jogo incorreto: Title ID {title_id:016X}; esperado MK8 Deluxe 0100152000022000")
    if not raw[0x0c] & 1:
        raise ValueError("ExeFS AArch32 (32 bits): este tradutor requer AArch64 (64 bits). Importe uma atualização AArch64 do MK8; renomear módulos não converte a arquitetura.")
    return f"{title_id:016X}"


def walk_error(error):
    raise error


def runtime_matches(prepared, receipt):
    try:
        expected = json.loads(receipt.read_text(encoding='utf-8'))
        if is_link(prepared) or not isinstance(expected, dict) or not expected or not (prepared/'MK8-ADOPTION.json').is_file():
            return False
        actual = {}
        for folder, dirs, files in os.walk(prepared, onerror=walk_error, followlinks=False):
            for name in [*dirs, *files]:
                if is_link(Path(folder)/name):
                    return False
            for name in files:
                path = Path(folder)/name
                if '__pycache__' not in path.parts:
                    actual[str(path.relative_to(prepared))] = sha(path)
        return actual == expected
    except (FileNotFoundError, ValueError):
        return False


def prepare_runtime(job, upstream, profile_path):
    require_space(job)
    prepared = job / "runtime"
    print("Etapa: validar e adaptar runtime", flush=True)
    cleanup_stale(job, "runtime-pending-*")  # (a preparation cut off before it finished)
    if prepared.exists() and not runtime_matches(prepared, job / "runtime-hashes.json"):
        print("Runtime sem recibo válido ou alterado; preparando novamente a partir das fontes verificadas.", flush=True)
        remove_owned(prepared, job)
    if not (prepared / "MK8-ADOPTION.json").is_file():
        stage = job / f"runtime-pending-{time.time_ns()}"
        subprocess.run([sys.executable, ROOT / "runtime/prepare.py", "--upstream", upstream, "--output", stage, "--profile", profile_path], check=True)
        stage.rename(prepared)
    else:
        print("Runtime preparado anteriormente; verificado.", flush=True)
    runtime_hashes = {str(p.relative_to(prepared)): sha(p) for p in prepared.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    atomic_json(job / "runtime-hashes.json", runtime_hashes)
    return prepared


def game_data_root(config, local, identity):
    imported = local / 'imports/mk8-4.0.1'
    extracted = imported / 'extracted'
    if Path(config.get('romfs') or '') == extracted / 'romfs' and Path(config.get('exefs') or '') == extracted / 'exefs':
        return imported
    return local / 'game-data' / identity[:16]


def guest_input_files():
    """Files besides the game's own whose change makes the game library different (its key: build()).

    The guest compiler invokes patch helpers throughout the toolchain: fingerprint them conservatively,
    along with the shared runtime headers, the guest diagnostics unit and the 5-8 player site list that
    toolchain/eight_players.py generates main's sites from (the runtime installs its hooks from the same
    list, so a launcher runtime-only update must not keep a game library built from another one)."""
    return [*(ROOT / "toolchain").rglob("*.py"),
            *(ROOT / "runtime/mk8").rglob("*.h"),
            ROOT / "runtime/mk8/support/ubsan_report.c",
            ROOT / "runtime/mk8/eight_players/sites.json"]


def build(config, local, prefer_runtime_update=False):
    require_space(local)
    started = time.perf_counter()
    if config.get("base_package") or config.get("update_package"):
        from import_mk8 import prepare
        config = prepare(config, local, validate_game_identity)
    print("MK8: verificando entradas e runtime.", flush=True)
    errors = preflight(config)
    if errors:
        raise ValueError("Preparação bloqueada:\n- " + "\n- ".join(errors))
    profile_path = select_profile(config)
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    upstream = Path(config.get("upstream") or ROOT / "upstream/smm2recomp").resolve()
    inputs = {name: sha(Path(config["exefs"]) / name) for name in (*profile["modules"], "main.npdm")}
    inputs["profile"] = sha(profile_path)
    inputs["adapter"] = sha(ROOT / "runtime/prepare.py")
    inputs["generator"] = sha(ROOT / "toolchain/recompiler/generate.py")
    inputs["upstream"] = sha(ROOT / "upstream/manifests/smm2recomp.json")
    for p in sorted((ROOT / "games/mk8d").rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            inputs[str(p.relative_to(ROOT))] = sha(p)
    from native import TARGET
    inputs["target"] = TARGET
    inputs.update({p.relative_to(ROOT).as_posix(): sha(p) for p in guest_input_files()})
    identity = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    if prefer_runtime_update and try_runtime_update(config, local, identity, profile_path, upstream, profile["modules"]):
        return
    if os.name == 'nt':
        validate_romfs_paths(config.get('romfs'), game_data_root(config, local, identity)/'extracted/romfs')
    job = local / "builds" / identity
    job.mkdir(parents=True, exist_ok=True)
    # Keep imported code inputs separate from the user's original files.
    imported = job / "inputs/exefs"
    imported.mkdir(parents=True, exist_ok=True)
    for name in (*profile["modules"], "main.npdm"):
        dest = imported / name
        if not dest.is_file() or sha(dest) != inputs[name]:
            pending = imported / (name + ".pending")
            shutil.copyfile(Path(config["exefs"]) / name, pending)
            if sha(pending) != inputs[name]:
                raise ValueError(f"Arquivo de origem alterado durante importação: {name}")
            os.replace(pending, dest)
    validate_game_identity(imported / "main.npdm")
    prepared = prepare_runtime(job, upstream, profile_path)
    from host import build_host, prepare_dll_link
    from native import compile_modules, default_workers
    # An update can fall back to the same generation. Keep the previous linked artifacts
    # until the new candidate is published, even if the existing object cache is reusable.
    output = Path(tempfile.mkdtemp(prefix="host-update-", dir=job)) if prefer_runtime_update else job / "host-optimized"

    # The host only needs the prepared runtime. Start its cold C++/CRT link while guest code is compiling.
    with ThreadPoolExecutor(max_workers=2) as pool:
        host_workers = min(4, max(1, default_workers() // 3))
        host = pool.submit(build_host, prepared, output, workers=host_workers)
        dll_link = pool.submit(prepare_dll_link, job / "linker-check")
        print("Etapa: traduzir AArch64 para C e preparar runtime em paralelo.", flush=True)
        subprocess.run([python_tool(), ROOT / "toolchain/recompiler/generate.py", "--source", prepared, "--exefs", imported, "--output", job / "generated", "--profile", profile_path], check=True)
        from eight_players import generate_variant  # (5-8 player sites; toolchain/eight_players.py)
        generate_variant(prepared, imported, job / "generated", profile, python_tool())
        receipt = {"identity": identity, "guest_key": identity, "inputs": inputs, "source": str(prepared), "generated": str(job / "generated"), "state": "generated", "gameplay_verified": False,
                   "remaining": ["link native graphics and game code", "boot and complete a race"]}
        atomic_json(job / "generation-receipt.json", receipt)
        atomic_json(local / "generation.json", receipt)
        generated_at = time.perf_counter()
        print(f"Geração C concluída em {generated_at-started:.1f} s. Compilando código nativo.", flush=True)
        if host.done():
            host.result()
        result = compile_modules(prepared, job / "generated", job / "native-optimized", profile["modules"],
                                 optimization='-O2', cache=local / "native-tools/objects")
        result["identity"] = identity
        atomic_json(local / "native.json", result)
        native_at = time.perf_counter()
        print(f"Compilação nativa concluída em {native_at-generated_at:.1f} s.", flush=True)
        dll_link.result()
        finish(config, local, executable=host.result())
    finished = time.perf_counter()
    print(f"Runtime e ligação: {finished-native_at:.1f} s. Preparação total: {finished-started:.1f} s.", flush=True)


def filesystem_path(path):
    """Verbatim absolute path for Windows file I/O only. Manifests keep portable paths."""
    path = Path(os.path.abspath(path))
    if os.name != 'nt' or str(path).startswith('\\\\?\\'):
        return path
    name = str(path)
    return Path('\\\\?\\UNC\\' + name[2:] if name.startswith('\\\\') else '\\\\?\\' + name)


def validate_romfs_paths(source, destination):
    if not source or not (filesystem_path(source)/'Course').is_dir():
        raise ValueError('RomFS do MK8 ausente ou incompleto')
    source, destination = filesystem_path(source), filesystem_path(destination)
    for folder, dirs, files in os.walk(source, onerror=walk_error, followlinks=False):
        parent = destination/Path(folder).relative_to(source)
        for name in dirs:
            if is_link(Path(folder)/name):
                raise ValueError(f'Pasta de origem contém link: {Path(folder)/name}')
        # Windows counts UTF-16 code units and the terminating NUL. The mirror
        # also creates a temporary sibling before publishing each hard link.
        longest = max((len(name.encode('utf-16-le')) // 2 for name in dirs + files), default=0)
        if files:
            longest = max(longest, len(pending_name()))
        if len(str(parent).encode('utf-16-le')) // 2 + 1 + longest >= 32767:
            raise ValueError(f'Caminho do RomFS excede o limite de caminho estendido do Windows em {parent}. '
                             'Escolha uma pasta de dados mais curta.')


_pending_ids = itertools.count()


def pending_name():
    """A temporary sibling name, unique within this process even when the clock has not moved since the last one."""
    return f'.mk8-{os.getpid()}-{time.time_ns()}-{next(_pending_ids)}.pending'


def mirror(path, target, copy_ok=False):
    """Expose `target` at `path` as real folders with hard-linked files, never a junction.

    The launcher runs with Windows' RedirectionTrust mitigation (GetProcessMitigationPolicy reports
    EnforceRedirectionTrust=1): it and the processes it starts refuse junctions created without
    administrator rights (WinError 448). A junction to the RomFS made the launcher report
    "Instalação incompleta: RomFS ausente" right after a successful build. Hard links are not
    reparse points and take no extra space, but need the same volume: a small tree (`copy_ok`) is
    copied instead; a large one fails with the reason rather than copying gigabytes.
    """
    path, target = filesystem_path(path), filesystem_path(target).resolve(strict=True)
    # Enumerate successfully before replacing or pruning anything. pathlib.rglob can
    # silently skip inaccessible directories, which must not be interpreted as deletion.
    sources = []
    for folder, dirs, files in os.walk(target, onerror=walk_error, followlinks=False):
        for name in dirs:
            if is_link(Path(folder)/name):
                raise ValueError(f'Pasta de origem contém link: {Path(folder)/name}')
        for name in files:
            src = Path(folder)/name
            src.stat()
            sources.append(src)
    if not target.is_dir():
        raise ValueError(f'Pasta de origem indisponível: {target}')
    unlink_link(path)  # only the link left by older builds; its target is untouched
    wanted = set()
    for src in sources:
        rel = src.relative_to(target)
        dst = path/rel
        wanted.add(rel)
        if dst.is_file():
            if os.path.samefile(src, dst):
                continue
            a, b = src.stat(), dst.stat()
            if copy_ok and (a.st_size, a.st_mtime_ns) == (b.st_size, b.st_mtime_ns):
                continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        # Appending to a valid game filename can exceed Windows' component limit.
        pending = dst.with_name(pending_name())
        try:
            os.link(src, pending)
        except OSError as error:
            import errno
            unsupported = error.errno in (errno.EXDEV, errno.ENOTSUP) or getattr(error, 'winerror', None) in (1, 17, 50)
            if not unsupported:
                raise
            if not copy_ok:
                if Path(target.anchor).resolve() == Path(path.absolute().anchor).resolve():
                    # Same drive: the file system has no hard links (FAT32/exFAT).
                    raise ValueError(f'O disco {path.anchor} não aceita hard links (FAT32/exFAT). A pasta de dados '
                                     f'precisa estar num disco NTFS: {error}') from error
                raise ValueError(f'{target} precisa estar no mesmo disco da pasta de dados ({path.anchor}): {error}') from error
            shutil.copy2(src, pending)
        try:
            os.replace(pending, dst)
        except OSError:
            pending.unlink(missing_ok=True)  # (a locked destination keeps its file; no stray sibling either)
            raise
    target.stat()  # A disconnected source is not evidence that old destination files are stale.
    # Files from an older import are links/copies owned by this folder only.
    for dst in path.rglob('*') if path.is_dir() else ():
        if dst.is_file() and dst.relative_to(path) not in wanted:
            dst.unlink()


def prepare_system_data(config, local):
    if config.get('fonts'):
        mirror(local/'user-no-mii/fonts', config['fonts'], copy_ok=True)


def elf_undefined_symbols(path):
    """Names of the undefined dynamic symbols of an ELF64 little-endian shared object (what it takes from the host)."""
    import struct
    data = Path(path).read_bytes()
    if data[:6] != b'\x7fELF\x02\x01':
        raise ValueError(f'{path} is not an ELF64 little-endian object')
    shoff, = struct.unpack_from('<Q', data, 0x28)
    shentsize, shnum = struct.unpack_from('<HH', data, 0x3a)
    sections = [struct.unpack_from('<IIQQQQIIQQ', data, shoff + i * shentsize) for i in range(shnum)]
    names = set()
    for _, kind, _, _, offset, size, link, _, _, entsize in sections:
        if kind != 11 or not entsize:  # SHT_DYNSYM
            continue
        strtab = sections[link][4]
        for at in range(offset, offset + size, entsize):
            name, _, _, shndx = struct.unpack_from('<IBBH', data, at)
            if name and shndx == 0:  # SHN_UNDEF
                names.add(data[strtab + name:data.index(b'\0', strtab + name)])
    return names


def guest_host_imports(files):
    """Host functions the linked main module calls: the PE imports of mk8d-code-main.dll from mk8drecomp.exe on Windows,
    the undefined dynamic symbols of mk8dgame.so on Linux (all modules in one object; #128). None without a module."""
    record = files.get('mk8d-code-main.dll')
    if record:
        import pefile
        with pefile.PE(record['path'], fast_load=True) as pe:
            pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_IMPORT']])
            return {symbol.name for module in getattr(pe, 'DIRECTORY_ENTRY_IMPORT', ())
                    if module.dll.lower() == b'mk8drecomp.exe' for symbol in module.imports}
    game = files.get('gamelib')
    if game and game['path'].endswith('.so'):
        try:
            return elf_undefined_symbols(game['path'])
        except (OSError, ValueError, struct.error, IndexError):
            return None  # (not an ELF64 object: no capability is claimed)
    return None


def guest_has_split_screen_hook(files):
    # --runtime-only and --finish can reuse guest objects from an earlier build.
    imports = guest_host_imports(files)
    return bool(imports) and b'mk8_split_race_full_speed' in imports


def guest_has_direct_lan(files):
    # A runtime-only build can reuse a main module without one or both boot callbacks.
    imports = guest_host_imports(files)
    required = {b'mk8_guest_lan_start', b'mk8_guest_lan_hide_boot_logo', b'mk8_guest_lan_hold_boot'}
    return bool(imports) and required <= imports


def guest_has_infinity_friends(files):
    # The friend list keeps friends without a Mii only in a main module built with toolchain/infinity.py's patch; a
    # runtime-only build can reuse one from before it, and Infinity's friends would then be empty.
    imports = guest_host_imports(files)
    return bool(imports) and b'mk8_infinity_friend_mii' in imports


def finish(config, local, executable=None):
    # A candidate enables only the explicit diagnostic launch, never normal/online play.
    from host import GAME_NAME, build_host, link_game
    from music_voices import prepare as prepare_star_music
    from native import TARGET, WINDOWS, compiler_path
    generated = json.loads((local/'generation.json').read_text(encoding='utf-8'))
    native = json.loads((local/'native.json').read_text(encoding='utf-8'))
    if native.get('target', 'x86_64-windows-gnu') != TARGET:
        raise ValueError('Objetos nativos pertencem a outra plataforma; execute Build.')
    if native['identity'] != generated['identity'] or sha(native['archive']) != native['sha256']:
        raise ValueError('Objetos nativos não correspondem à geração atual')
    for obj in native.get('object_files', []):
        if sha(obj['path']) != obj['sha256']:
            raise ValueError('Objeto nativo alterado: '+obj['path'])
    source = compiler_path(generated['source']); job = source.parent
    for name in ('main', 'sdk', 'subsdk0', 'main.npdm'):
        if sha(job/'inputs/exefs'/name) != generated['inputs'][name]:
            raise ValueError('Entrada alterada: '+name)
    romfs = Path(config.get('romfs') or '')
    nacp = Path(config.get('nacp') or '')
    if not config.get('romfs') or not (filesystem_path(romfs)/'Course').is_dir():
        raise ValueError('RomFS do MK8 ausente ou incompleto')
    if not nacp.is_file() or nacp.read_bytes()[0x3060:0x3070].split(b'\0')[0] != b'4.0.1':
        raise ValueError('Esta build experimental exige NACP do MK8 4.0.1')
    output = executable.parent if executable is not None else job/('host-debug' if native['optimization'] == '-O0' else 'host-optimized')
    # Old thin archives can still name objects at the portable tree's previous absolute location.
    if native.get('object_files'):
        from native import write_archive, DEFAULT_COMPILER
        write_archive(DEFAULT_COMPILER, native['archive'], [obj['path'] for obj in native['object_files']])
        native['sha256'] = sha(native['archive'])
        atomic_json(local/'native.json', native)
    from settings_layout import CONTROLLER_RELATIVE, prepare as prepare_settings_layout
    settings_layout = prepare_settings_layout(romfs, output)
    exe = executable if executable is not None else build_host(source, output)
    dll = link_game(native['archive'], output, source, native['modules'])
    if not WINDOWS:
        subprocess.run([exe, "--check-game-library", dll], check=True)
    if WINDOWS:
        subprocess.run([python_tool(), ROOT/'scripts/runtime-dlls.py', output], check=True)
    # Deep build hashes made Win32 stat silently omit 192 RomFS files at MAX_PATH.
    data = game_data_root(config, local, generated['identity'])
    print('Etapa: preparar os dados do jogo.', flush=True)
    extracted = data/'extracted'
    exefs = extracted/'exefs'
    if data != local/'imports/mk8-4.0.1':
        exefs = job/'inputs/exefs'
        for name in ('exefs', 'romfs'):
            for removed in unlink_links_on_the_way(extracted/name, local):
                print(f'Link antigo removido (só o link): {removed}', flush=True)
        mirror(extracted/'exefs', exefs)
        mirror(extracted/'romfs', romfs)
    prepare_system_data(config, local)
    files = {p.name: file_record(p) for p in output.glob('*.dll' if WINDOWS else '*.so')}
    files['gamelib'] = files.pop(dll.name)
    files['gamelib-id'] = file_record(output/(GAME_NAME+'.id'))
    files['nacp'] = file_record(nacp)
    files['settings-layout'] = file_record(settings_layout)
    files['settings-common-layout'] = file_record(settings_layout.with_name('common.sarc'))
    race_layout = settings_layout.with_name('race.sarc')
    if race_layout.is_file():
        files['camera-pause-layout'] = file_record(race_layout)
    files['controller-layout'] = file_record(output/CONTROLLER_RELATIVE)
    files['star-music-voices'] = file_record(prepare_star_music(romfs, output))
    for name in ('main', 'sdk', 'subsdk0', 'main.npdm'):
        record = file_record(exefs/name)
        if record['sha256'] != generated['inputs'][name]:
            raise ValueError('Entrada alterada: '+name)
        files['npdm' if name == 'main.npdm' else name] = record
    executable = file_record(exe)
    identity = hashlib.sha256(json.dumps({'generation': generated['identity'], 'files': files, 'exe': executable}, sort_keys=True).encode()).hexdigest()
    candidate = {'schema': 2, 'identity': identity, 'profile': 'mk8d-smm2-experimental', 'executable': executable,
                 'files': files, 'data_root': str(data), 'shader_root': str(local/'user/shaders'), 'gameplay_verified': False, 'dlc_supported': True,
                 'split_screen_60fps_supported': guest_has_split_screen_hook(files),
                 'pack_supported': True,  # runtime/mk8/support/romfs_overlay.c: MK8_ROMFS_OVERLAY
                 'nextendo_supported': True, 'cups_supported': True, 'temporal_upscaling_supported': True,
                 'nextendo_romfs_mods_supported': True,
                 'romfs_long_paths_supported': True, 'nextendo_session_supported': True, 'infinity_supported': guest_has_infinity_friends(files), 'nextendo_launcher_supported': True, 'live_settings_supported': True,
                 'direct_lan_guest_supported': guest_has_direct_lan(files), 'bloom_supported': True,
                 'controller_vibration_supported': True, 'dualsense_hd_supported': WINDOWS, 'rumble_intensity_supported': True, 'stick_deadzone_supported': True, 'course_music_supported': True,
                 'menu_themes_supported': True, 'menu_light_themes_supported': False, 'native_menu_palettes': True}
    if generated.get('guest_key') == generated['identity']:
        candidate['guest_build'] = {'key': generated['guest_key'], 'romfs': str(romfs.resolve())}
    from import_dlc import attach
    attach(candidate, local)
    candidate['identity'] = hashlib.sha256(json.dumps({'generation': generated['identity'], 'files': files, 'exe': executable}, sort_keys=True).encode()).hexdigest()
    atomic_json(local/'candidate.json', candidate)
    print('Build experimental integrada. Use Testar solo experimental; nenhuma corrida está qualificada.', flush=True)


class GameLibraryMismatch(ValueError):
    pass


def update_runtime(local, candidate, source, output, identity, *, check_library=False):
    from host import build_host
    from music_voices import prepare as prepare_star_music
    from native import WINDOWS
    from settings_layout import CONTROLLER_RELATIVE, prepare as prepare_settings_layout
    romfs = Path(candidate['data_root'])/'extracted/romfs'
    settings_layout = prepare_settings_layout(romfs, output)
    library = candidate["files"]["gamelib"]["path"]
    exe = build_host(source, output, game_library=None if WINDOWS or check_library else library)
    if WINDOWS:
        subprocess.run([python_tool(), ROOT/'scripts/runtime-dlls.py', output], check=True)
        candidate['files'] = {name: record for name, record in candidate['files'].items()
                              if not name.lower().endswith('.dll')}
        for dll in output.glob('*.dll'):
            if dll.resolve() != Path(candidate['files']['gamelib']['path']).resolve():
                candidate['files'][dll.name] = file_record(dll)
    if check_library:
        try:
            subprocess.run([exe, "--check-game-library", library], check=True, timeout=60)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
            raise GameLibraryMismatch("O novo runtime não aceitou a biblioteca do jogo.") from error
    candidate['executable'] = {'path': str(exe), 'sha256': sha(exe), 'bytes': exe.stat().st_size}
    candidate['files']['settings-layout'] = file_record(settings_layout)
    candidate['files']['settings-common-layout'] = file_record(settings_layout.with_name('common.sarc'))
    race_layout = settings_layout.with_name('race.sarc')
    if race_layout.is_file():
        candidate['files']['camera-pause-layout'] = file_record(race_layout)
    candidate['files']['controller-layout'] = file_record(output/CONTROLLER_RELATIVE)
    candidate['files']['star-music-voices'] = file_record(prepare_star_music(romfs, output))
    from import_dlc import attach
    attach(candidate, local)
    candidate['identity'] = hashlib.sha256(json.dumps({'generation': identity, 'files': candidate['files'], 'exe': candidate['executable']}, sort_keys=True).encode()).hexdigest()
    candidate['dlc_supported'] = True
    candidate['pack_supported'] = True
    candidate['nextendo_supported'] = True
    candidate['temporal_upscaling_supported'] = True
    candidate['romfs_long_paths_supported'] = True
    candidate['nextendo_session_supported'] = True
    candidate['infinity_supported'] = guest_has_infinity_friends(candidate['files'])
    candidate['nextendo_launcher_supported'] = True
    candidate['nextendo_romfs_mods_supported'] = True
    candidate['live_settings_supported'] = True
    candidate['menu_themes_supported'] = True
    candidate['menu_light_themes_supported'] = False
    candidate['native_menu_palettes'] = True
    candidate['split_screen_60fps_supported'] = guest_has_split_screen_hook(candidate['files'])
    candidate['bloom_supported'] = True
    candidate['controller_vibration_supported'] = True
    candidate['dualsense_hd_supported'] = WINDOWS
    candidate['rumble_intensity_supported'] = True
    candidate['stick_deadzone_supported'] = True
    candidate['course_music_supported'] = True  # runtime/mk8/support/course_music.c (#236)
    candidate['direct_lan_guest_supported'] = guest_has_direct_lan(candidate['files'])
    candidate['cups_supported'] = candidate.get('cups_supported', False)  # (the game library's, kept as it was)
    atomic_json(local/'candidate.json', candidate)


def refresh_runtime(local):
    """Developer override using the prepared sources selected by the caller."""
    from host import GAME_NAME
    from native import compiler_path
    generated = json.loads((local/'generation.json').read_text(encoding='utf-8'))
    candidate = json.loads((local/'candidate.json').read_text(encoding='utf-8'))
    source = compiler_path(generated['source'])
    for rel, expected in json.loads((source.parent/'runtime-hashes.json').read_text(encoding='utf-8')).items():
        if sha(source/rel) != expected:
            raise ValueError('Runtime preparado alterado; use uma preparação completa: '+rel)
    if Path(candidate['files']['gamelib']['path']).name != GAME_NAME:
        raise ValueError('Biblioteca de outra plataforma; execute Build.')
    for name in ('settings-layout', 'settings-common-layout', 'camera-pause-layout', 'controller-layout', 'star-music-voices'):
        candidate['files'].pop(name, None)
    for file in candidate['files'].values():
        if sha(file['path']) != file['sha256']:
            raise ValueError('Biblioteca/dado alterado; use --finish: '+file['path'])
    # As the launcher's runtime update: the new runtime must still load the kept game library. A guest library
    # built against exports the runtime no longer has (5-8 players, 2686bea) otherwise fails only at startup
    # (Windows error 127), after this said it was preserved.
    try:
        update_runtime(local, candidate, source, Path(candidate['executable']['path']).parent, generated['identity'],
                       check_library=True)
    except GameLibraryMismatch as error:
        raise ValueError(f'{error} Execute uma preparação completa (sem --runtime-only).') from error
    print('Runtime atualizado; biblioteca do jogo preservada. Gameplay não qualificado.', flush=True)


def same_romfs(source, prepared):
    source, prepared = map(filesystem_path, (source, prepared))
    if source.samefile(prepared):
        return True

    def files(root):
        for folder, dirs, names in os.walk(root, onerror=walk_error, followlinks=False):
            for name in (*dirs, *names):
                if is_link(Path(folder) / name):
                    raise ValueError("RomFS contém um link.")
            for name in names:
                yield (Path(folder) / name).relative_to(root)
    original = set(files(source))
    return original == set(files(prepared)) and all((source / p).samefile(prepared / p) for p in original)


def try_runtime_update(config, local, identity, profile, upstream, modules):
    from host import GAME_NAME
    from native import WINDOWS
    print("Etapa: verificar compatibilidade da biblioteca do jogo.", flush=True)
    stage = None
    try:
        candidate = json.loads((local / "candidate.json").read_text(encoding="utf-8"))
        romfs = Path(config["romfs"]).resolve()
        if (candidate.get("profile") != "mk8d-smm2-experimental" or candidate.get("schema") != 2
                or candidate.get("gameplay_verified") is not False
                or candidate.get("guest_build") != {"key": identity, "romfs": str(romfs)}):
            raise ValueError("Recibo da biblioteca ausente ou incompatível.")
        data = Path(candidate["data_root"]).resolve()
        if not data.is_relative_to(local) or not same_romfs(romfs, data / "extracted/romfs"):
            raise ValueError("Os arquivos do jogo foram alterados.")
        files = candidate["files"]
        if sha(config["nacp"]) != files["nacp"]["sha256"]:
            raise ValueError("Os metadados do jogo foram alterados.")
        guest = {"gamelib": GAME_NAME, "gamelib-id": GAME_NAME + ".id"}
        if WINDOWS:
            guest.update({name: name for name in files
                          if any(name == f"mk8d-code-{module}.dll" or
                                 name in (f"mk8d-code-{module}-part0.dll", f"mk8d-code-{module}-part1.dll")
                                 for module in modules)})
            if not all(f"mk8d-code-{module}.dll" in guest for module in modules):
                raise ValueError("Faltam módulos da biblioteca do jogo.")
        retained = {name: files[name] for name in ("nacp", "main", "sdk", "subsdk0", "npdm", *guest)}
        for name, record in retained.items():
            path = Path(record["path"]).resolve()
            if (not path.is_relative_to(local) and name != "nacp"
                    or (name in guest and path.name != guest[name])
                    or path.stat().st_size != record["bytes"] or sha(path) != record["sha256"]):
                raise ValueError("Biblioteca ou arquivo do jogo alterado.")
        jobs = local / "builds"
        jobs.mkdir(exist_ok=True)
        if jobs.resolve() != jobs or is_link(jobs):
            raise ValueError("Pasta de builds redirecionada.")
        stage = Path(tempfile.mkdtemp(prefix="runtime-update-", dir=jobs))
        output = stage / "host"
        output.mkdir()
        for name, filename in guest.items():
            path = output / filename
            os.link(retained[name]["path"], path)
            retained[name] = {**retained[name], "path": str(path)}
    except (AttributeError, KeyError, OSError, TypeError, ValueError) as error:
        if stage is not None:
            remove_owned(stage, stage.parent)
        print(f"Preparação completa: {error}", flush=True)
        return False

    print("Etapa: atualizar apenas o runtime.", flush=True)
    try:
        source = prepare_runtime(stage, upstream, profile)
        prepare_system_data(config, local)
        candidate["files"] = retained
        update_runtime(local, candidate, source, output, identity, check_library=True)
    except GameLibraryMismatch as error:
        remove_owned(stage, stage.parent)
        print(f"Preparação completa: {error}", flush=True)
        return False
    except Exception:
        remove_owned(stage, stage.parent)
        raise
    print('Runtime atualizado; biblioteca do jogo preservada. Gameplay não qualificado.', flush=True)
    return True


if __name__ == "__main__":
    from messages import configure, translate
    language = configure()
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--local", required=True, type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--finish", action="store_true")
    parser.add_argument("--runtime-only", action="store_true")
    parser.add_argument("--prefer-runtime-update", action="store_true")
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8-sig"))
        if args.check:
            errors = [translate(error, language) for error in preflight(config)]
            print(json.dumps({"ok": not errors, "errors": errors}, ensure_ascii=False))
            sys.exit(bool(errors))
        with exclusive_build(args.local.resolve()):
            if args.runtime_only:
                prepare_system_data(config, args.local.resolve())
                refresh_runtime(args.local.resolve())
            elif args.finish:
                finish(config, args.local.resolve())
            else:
                build(config, args.local.resolve(), prefer_runtime_update=args.prefer_runtime_update)
    except OSError as error:
        print(describe_io_error(error), file=sys.stderr, flush=True)
        sys.exit(1)
    except Exception as error:
        print(str(error), file=sys.stderr, flush=True)
        sys.exit(1)

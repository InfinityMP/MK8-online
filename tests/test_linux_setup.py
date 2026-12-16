"""Regression tests for tool setup without downloads or an installed game."""
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    with patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
        spec.loader.exec_module(module)
    return module


SETUP = load_script("setup-linux")


@unittest.skipUnless(sys.platform == "linux", "Requires Linux package entry point")
class LinuxPackageLaunchTests(unittest.TestCase):
    def test_missing_webkit_explains_the_dependency_before_running_the_launcher(self):
        with tempfile.TemporaryDirectory(prefix="mk8 package ") as folder:
            root = Path(folder)
            entry = root / "AppRun"
            launcher = root / "usr/bin/Launcher"
            launcher.parent.mkdir(parents=True)
            loader = root / "ldd"
            loader.write_text('#!/bin/sh\n[ "${1##*/}" = Launcher ] || exit 2\n'
                              'printf "%s\\n" "libwebkit2gtk-4.1.so.0 => not found"\nexit 1\n')
            launcher.write_text('#!/bin/sh\nprintf "%s\\n" "$MK8_PACKAGE_ROOT" "$@"\n')
            metadata = json.dumps({"target_directory": str(root / "target")})
            with patch.dict(sys.modules), patch.object(subprocess, "check_output", return_value=metadata):
                entry.write_text(load_script("release-linux").APP_RUN)
            for path in (entry, launcher, loader):
                path.chmod(0o755)
            env = dict(os.environ, PATH=f'{root}{os.pathsep}{os.environ["PATH"]}')
            args = [entry, "--data-dir", "existing data"]
            missing = subprocess.run(args, env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(missing.returncode, 127)
            self.assertIn("sudo dnf install webkit2gtk4.1", missing.stderr)
            self.assertIn("Distrobox", missing.stderr)
            self.assertEqual(missing.stdout, "")
            loader.write_text("#!/bin/sh\nexit 0\n")
            present = subprocess.run(args, env=env, capture_output=True, text=True, timeout=10, check=True)
            self.assertEqual(present.stdout.splitlines(), [str(root), "--data-dir", "existing data"])

    def test_immutable_system_prepares_and_enters_its_distrobox(self):
        # SteamOS: no WebKitGTK on the host, Distrobox built in. The first open asks once, prepares the Ubuntu
        # box in a terminal window and enters it; later opens (the menu or Steam shortcut) enter it directly.
        with tempfile.TemporaryDirectory(prefix="mk8 deck ") as folder:
            root = Path(folder)
            entry, launcher = root / "AppRun", root / "usr/bin/Launcher"
            launcher.parent.mkdir(parents=True)
            launcher.write_text("#!/bin/sh\nexit 0\n")
            log = root / "calls.txt"
            fakes = {
                "ldd": 'printf "%s\\n" "libwebkit2gtk-4.1.so.0 => not found"\n',
                "distrobox": f'''echo "distrobox $*" >> "{log}"
case "$1" in
  list) echo "ID | NAME | STATUS | IMAGE"; [ -e "{root}/box" ] && echo "abc | mk8-ubuntu | Up | ubuntu:24.04" ;;
  create) touch "{root}/box" ;;
esac
exit 0
''',
                "kdialog": f'echo "kdialog $*" >> "{log}"\nexit "$(cat "{root}/answer")"\n',
                "konsole": f'echo "konsole $1 $2" >> "{log}"\nshift 2\n"$@"\n',
            }
            for name, body in fakes.items():
                (root / name).write_text("#!/bin/sh\n" + body)
            metadata = json.dumps({"target_directory": str(root / "target")})
            with patch.dict(sys.modules), patch.object(subprocess, "check_output", return_value=metadata):
                entry.write_text(load_script("release-linux").APP_RUN)
            for path in (entry, launcher, *(root / name for name in fakes)):
                path.chmod(0o755)
            env = {k: v for k, v in os.environ.items() if k not in ("CONTAINER_ID", "APPIMAGE", "WAYLAND_DISPLAY")}
            env.update(PATH=f'{root}{os.pathsep}{os.environ["PATH"]}', DISPLAY=":0")
            run = lambda *args, **extra: subprocess.run([entry, *args], env=dict(env, **extra), stdin=subprocess.DEVNULL,
                                                         capture_output=True, text=True, timeout=30)
            (root / "answer").write_text("1")
            # Bazzite can load the launcher on the host but needs the box to build the game (#330).
            marker = root / "ostree-booted"
            entry.write_text(entry.read_text().replace("/run/ostree-booted", str(marker)))
            (root / "ldd").write_text("#!/bin/sh\nexit 0\n")
            self.assertEqual(run("--play").returncode, 0)
            marker.touch()
            self.assertEqual(run("--play", MK8_NO_DISTROBOX="1").returncode, 0)
            self.assertEqual(run("--play", CONTAINER_ID="mk8-ubuntu").returncode, 0)
            self.assertNotIn("kdialog", log.read_text())
            self.assertEqual(run("--play").returncode, 1)
            self.assertIn("kdialog --title MK8-online --yesno", log.read_text())
            self.assertNotIn("distrobox create", log.read_text())
            marker.unlink()
            (root / "ldd").write_text("#!/bin/sh\n" + fakes["ldd"])
            log.write_text("")
            declined = run("--play")
            self.assertEqual(declined.returncode, 1)
            self.assertNotIn("distrobox create", log.read_text())
            (root / "answer").write_text("0")
            first = run("--play")
            self.assertEqual(first.returncode, 0, first.stderr)
            calls = log.read_text()
            self.assertIn("kdialog --title MK8-online --yesno", calls)
            self.assertIn("konsole --separate -e", calls)
            create = next(line for line in calls.splitlines() if line.startswith("distrobox create"))
            self.assertIn("--image docker.io/library/ubuntu:24.04", create)
            self.assertIn("libwebkit2gtk-4.1-dev", create)
            self.assertIn("mesa-vulkan-drivers", create)
            self.assertTrue(calls.rstrip().endswith(f"distrobox enter --name mk8-ubuntu -- {entry} --play"), calls)
            log.write_text("")
            image = root / "MK8-online.AppImage"
            again = run("--play", APPIMAGE=str(image))
            self.assertEqual(again.returncode, 0, again.stderr)
            calls = log.read_text()
            self.assertNotIn("kdialog", calls)
            self.assertIn(f"distrobox enter --name mk8-ubuntu -- {image} --appimage-extract-and-run --play", calls)
            # Inside the box itself, nothing is redirected again.
            log.write_text("")
            inside = run(CONTAINER_ID="mk8-ubuntu")
            self.assertEqual(inside.returncode, 127)
            self.assertNotIn("enter", log.read_text())

    def test_old_glibc_is_explained_in_a_dialog_when_opened_from_the_desktop(self):
        # Ubuntu 22.04, Debian 12, Mint 21: the build needs glibc 2.39, and the loader alone only prints
        # "version `GLIBC_2.39' not found" to a terminal the user does not see.
        with tempfile.TemporaryDirectory(prefix="mk8 package ") as folder:
            root = Path(folder)
            entry, launcher = root / "AppRun", root / "usr/bin/Launcher"
            launcher.parent.mkdir(parents=True)
            launcher.write_text("#!/bin/sh\nexit 0\n")
            loader = root / "ldd"
            loader.write_text("#!/bin/sh\nprintf '%s\\n' \"$1: /lib/x86_64-linux-gnu/libc.so.6: version "
                              "\\`GLIBC_2.39' not found (required by $1)\" >&2\nexit 1\n")
            dialog = root / "kdialog"
            dialog.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{root}/dialog.txt"\n')
            metadata = json.dumps({"target_directory": str(root / "target")})
            with patch.dict(sys.modules), patch.object(subprocess, "check_output", return_value=metadata):
                entry.write_text(load_script("release-linux").APP_RUN)
            for path in (entry, launcher, loader, dialog):
                path.chmod(0o755)
            env = dict(os.environ, PATH=f'{root}{os.pathsep}{os.environ["PATH"]}')
            env.pop("WAYLAND_DISPLAY", None)
            headless = subprocess.run([entry], env=dict(env, DISPLAY=""), capture_output=True, text=True, timeout=10)
            self.assertEqual(headless.returncode, 127)
            self.assertIn("glibc 2.39", headless.stderr)
            self.assertFalse((root / "dialog.txt").exists())  # (no session: no dialog)
            desktop = subprocess.run([entry], env=dict(env, DISPLAY=":0"), capture_output=True, text=True, timeout=10)
            self.assertEqual(desktop.returncode, 127)
            shown = (root / "dialog.txt").read_text()
            self.assertIn("--error", shown)
            self.assertIn("Ubuntu 24.04 environment", shown)


class LinuxPackagesTests(unittest.TestCase):
    def test_missing_ensurepip_only_blocks_a_new_environment(self):
        with (patch.object(SETUP.shutil, "which", return_value="/usr/bin/tool"),
              patch.object(SETUP, "pkg_config_env", return_value={}),
              patch.object(subprocess, "run", return_value=SimpleNamespace(returncode=0)),
              patch.object(importlib.util, "find_spec", return_value=None),
              patch.object(SETUP, "venv_works", side_effect=[False, True])):
            self.assertIn("ensurepip", SETUP.dependency_problem())
            self.assertIsNone(SETUP.dependency_problem())

    def test_tools_install_only_the_missing_packages_where_sudo_needs_no_password(self):
        packages = SETUP.linux_packages
        problems = iter(["Bibliotecas de desenvolvimento ausentes (pkg-config).", None])
        install = Mock()
        with (patch.object(SETUP, "dependency_problem", side_effect=lambda: next(problems)),
              patch.multiple(packages, ubuntu_like=Mock(return_value=True),
                             missing=Mock(return_value=["libdecor-0-dev"]),
                             passwordless_sudo=Mock(return_value=True), install=install)):
            SETUP.check_dependencies(install=True)
        install.assert_called_once_with(["libdecor-0-dev"])
        # Headless sessions retain the manual command.
        install = Mock()
        with (patch.dict(os.environ, DISPLAY="", WAYLAND_DISPLAY=""),
              patch.object(SETUP, "dependency_problem", return_value="Ferramentas Linux ausentes: clang"),
              patch.multiple(packages, ubuntu_like=Mock(return_value=True),
                             missing=Mock(return_value=["clang", "lld"]),
                             passwordless_sudo=Mock(return_value=False), install=install)):
            with self.assertRaises(ValueError) as raised:
                SETUP.check_dependencies(install=True)
        self.assertIn("sudo apt install clang lld", str(raised.exception))
        install.assert_not_called()

    def test_desktop_authorization_and_recheck(self):
        packages = SETUP.linux_packages
        with (patch.dict(os.environ, WAYLAND_DISPLAY="wayland-0"),
              patch.multiple(packages, ubuntu_like=Mock(return_value=True),
                             missing=Mock(return_value=["clang", "lld"]),
                             passwordless_sudo=Mock(return_value=False)),
              patch.object(SETUP, "dependency_problem", return_value="missing clang") as probe,
              patch.object(subprocess, "run") as run):
            with self.assertRaisesRegex(ValueError, "sudo apt install clang lld"):
                SETUP.check_dependencies()
            run.assert_not_called()
            run.return_value.returncode = 126
            with self.assertRaisesRegex(ValueError, "cancelada"):
                SETUP.check_dependencies(install=True)
            run.assert_called_once_with(
                ["/usr/bin/pkexec", "--disable-internal-agent", "/usr/bin/apt-get",
                 "install", "-y", "--no-remove", "clang", "lld"], stdin=subprocess.DEVNULL)
            for code in (127, 100):
                run.return_value.returncode = code
                with self.assertRaisesRegex(ValueError, "sudo apt update && sudo apt install clang lld"):
                    SETUP.check_dependencies(install=True)
            run.side_effect = FileNotFoundError
            with self.assertRaisesRegex(ValueError, "sudo apt install clang lld"):
                SETUP.check_dependencies(install=True)
            run.side_effect = None
            run.return_value.returncode = 0
            probe.side_effect = ["missing clang", "still missing", "missing clang", None]
            with self.assertRaisesRegex(ValueError, "still missing"):
                SETUP.check_dependencies(install=True)
            SETUP.check_dependencies(install=True)
            self.assertEqual(run.call_count, 6)

    def test_the_guides_list_is_the_package_list(self):
        for guide in ("docs/en/LINUX.md", "docs/pt-BR/LINUX.md"):
            text = (SCRIPTS.parent / guide).read_text(encoding="utf-8")
            block = text[text.index("sudo apt install build-essential"):]
            block = block[:block.index("```")].replace("\\\n", " ")
            listed = block.split()[3:]
            self.assertEqual(sorted(listed), sorted(SETUP.linux_packages.UBUNTU), guide)


@unittest.skipUnless(sys.platform == "linux", "Requires an ordinary Linux Rust build")
class LinuxPayloadPublicationTests(unittest.TestCase):
    def test_publish_payload_without_portable_or_test_cfg(self):
        rustc = shutil.which("rustc")
        if rustc is None:
            self.skipTest("rustc is unavailable")
        launcher = (SCRIPTS.parent / "apps/launcher/src/main.rs").read_text(encoding="utf-8")
        # Keep the real cfg: a Rust test harness would mask a missing Linux target.
        helper = re.search(
            r"^#\[cfg\([^\n]+\)\]\nfn publish_payload\([\s\S]*?^\}",
            launcher, re.MULTILINE,
        )
        self.assertIsNotNone(helper, "publish_payload and its preceding cfg were not found")
        fixture = """
use std::{fs, path::Path};
type Error = Box<dyn std::error::Error + Send + Sync>;
""" + helper.group(0) + """
fn main() -> Result<(), Error> {
    assert!(cfg!(target_os = "linux"));
    assert!(!cfg!(any(test, mk8_portable)));
    let mut args = std::env::args_os().skip(1);
    let stage = args.next().expect("staging directory");
    let root = args.next().expect("destination directory");
    crate::publish_payload(Path::new(&stage), Path::new(&root), std::time::Duration::ZERO)
}
"""
        with tempfile.TemporaryDirectory(prefix="mk8-linux-payload-") as folder:
            base = Path(folder)
            source = base / "fixture.rs"
            binary = base / "fixture"
            source.write_text(fixture, encoding="utf-8")
            compiled = subprocess.run(
                [rustc, "--edition=2021", str(source), "-o", str(binary)],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(compiled.returncode, 0, compiled.stdout + compiled.stderr)
            for existing in (False, True):
                with self.subTest(existing_destination=existing):
                    stage = base / f"stage-{existing}"
                    root = base / f"destination-{existing}"
                    stage.mkdir()
                    (stage / "payload.txt").write_bytes(b"prepared payload")
                    if existing:
                        root.mkdir()
                        (root / "payload.txt").write_bytes(b"existing payload")
                    published = subprocess.run(
                        [str(binary), str(stage), str(root)],
                        capture_output=True, text=True, timeout=10,
                    )
                    self.assertEqual(published.returncode, 0, published.stdout + published.stderr)
                    self.assertEqual(
                        (root / "payload.txt").read_bytes(),
                        b"existing payload" if existing else b"prepared payload",
                    )
                    self.assertFalse(stage.exists())


class LinuxSetupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.python = self.root / "local/python/bin/python"

    def prepare(self, run):
        with (
            patch.multiple(SETUP, ROOT=self.root, check_dependencies=Mock(), setup_vma=Mock(),
                           sdk_ready=Mock(return_value=True)),
            patch.object(SETUP, "sys", SimpleNamespace(argv=[], executable=sys.executable, version_info=(3, 12))),
            patch.object(SETUP.shutil, "disk_usage", return_value=SimpleNamespace(free=8 * 1024**3)),
            patch.object(SETUP.subprocess, "run", side_effect=run),
        ):
            SETUP.main()

    def test_retry_rebuilds_a_partial_venv_with_symlinks(self):
        creations = []

        def run(command, **kwargs):
            if "venv" in command:
                creations.append(command)
                self.python.parent.mkdir(parents=True)
                if len(creations) == 1:
                    self.python.write_text("incomplete", encoding="ascii")
                    raise subprocess.CalledProcessError(1, command)
                self.python.write_text("working", encoding="ascii")
            elif "-c" in command:
                return subprocess.CompletedProcess(command, int(self.python.read_text(encoding="ascii") != "working"))
            elif "pip" in command:
                self.assertEqual(len(creations), 2, "retry tried pip in the incomplete environment")
            return subprocess.CompletedProcess(command, 0)

        with self.assertRaises(subprocess.CalledProcessError):
            self.prepare(run)
        self.prepare(run)
        self.assertEqual(self.python.read_text(encoding="ascii"), "working")
        backups = list((self.root / "local").glob("python-incomplete-*/python/bin/python"))
        self.assertEqual([path.read_text(encoding="ascii") for path in backups], ["incomplete"])
        self.assertEqual(len(creations), 2)
        for command in creations:
            self.assertIn("--symlinks", command)

    def test_existing_working_venv_is_probed_and_reused(self):
        self.python.parent.mkdir(parents=True)
        self.python.touch()
        commands = []

        def run(command, **kwargs):
            commands.append(command)
            return subprocess.CompletedProcess(command, 0)

        self.prepare(run)
        self.assertEqual(commands[0][:3], [self.python, "-I", "-c"])
        self.assertTrue(any("pip" in command for command in commands))
        self.assertFalse(any("venv" in command for command in commands))

    @unittest.skipUnless(sys.platform == "linux" and sys.version_info[:2] == (3, 12), "Requires Linux Python 3.12")
    def test_repairs_and_reuses_a_real_linux_venv(self):
        self.python.parent.mkdir(parents=True)
        self.python.write_bytes(b"not an executable")
        with patch.object(SETUP, "ROOT", self.root):
            self.assertEqual(SETUP.ensure_venv(self.root / "local/python"), self.python)
            self.assertTrue(self.python.is_symlink())
            original_config = self.python.parent.parent / "pyvenv.cfg"
            created_at = original_config.stat().st_mtime_ns
            self.assertEqual(SETUP.ensure_venv(self.root / "local/python"), self.python)
            self.assertEqual(original_config.stat().st_mtime_ns, created_at)

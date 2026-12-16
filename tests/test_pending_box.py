"""Pending-write scans reject out-of-box ranges without walking bitsets."""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "toolchain"))
from host import prepare_host_sources
import pending_box


class PendingBoxTests(unittest.TestCase):
    def test_boundaries_are_checked(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime = Path(folder) / "runtime"
            target = runtime / "nvn/vulkan/exec.c"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("int x;\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                pending_box.prepare(runtime)

    def test_full_chain_applies_once(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime = prepare_host_sources(
                ROOT / "upstream/smm2recomp/recomp", Path(folder) / "host"
            )
            text = (runtime / "nvn/vulkan/exec.c").read_text(encoding="utf-8")
            self.assertIn("toolchain/pending_box.py", text)
            self.assertIn("mk8_cw_pg_lo = ~0ull", text)  # (compute_flush's own box)
            self.assertIn("gpu_read_lo = ~0ull", text)
            self.assertIn("box reject", text)
            pending_box.prepare(runtime)
            self.assertEqual(
                text,
                (runtime / "nvn/vulkan/exec.c").read_text(encoding="utf-8"),
            )


if __name__ == "__main__":
    unittest.main()

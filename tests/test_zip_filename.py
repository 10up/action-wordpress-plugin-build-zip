"""Run python3 tests/test_zip_filename.py with PyYAML, Bash and unzip installed."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

import yaml


class ZipFilenameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        action = Path(__file__).resolve().parents[1] / "action.yml"
        metadata = yaml.safe_load(action.read_text(encoding="utf-8"))
        steps = metadata["runs"]["steps"]
        cls.step = next(step for step in steps if step.get("id") == "unzip")
        cls.output = metadata["outputs"]["zip-path"]["value"]

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="plugin build ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.original = self.root / "repo.zip"
        self.output_file = self.root / "output"
        with zipfile.ZipFile(self.original, "w") as archive:
            archive.writestr("plugin.php", "<?php /* Plugin Name: Example */")
        self.contents = self.original.read_bytes()

    def run_step(self, filename):
        env = dict(os.environ, GITHUB_WORKSPACE=str(self.root),
                   GITHUB_OUTPUT=str(self.output_file), ZIP_FILENAME=filename,
                   ARCHIVE_PATH=str(self.original))
        return subprocess.run(
            ["bash", "-e", "-o", "pipefail", "-c", self.step["run"]],
            env=env, cwd=self.root, capture_output=True, text=True,
        )

    def check_zip(self, filename):
        result = self.run_step(filename)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        expected = self.root / (filename or self.original.name)
        self.assertEqual(expected.read_bytes(), self.contents)
        self.assertEqual(self.output_file.read_text(), f"zip-path={expected}\n")
        self.assertTrue((self.root / "zipfile" / "plugin.php").is_file())

    def test_step_wiring(self):
        self.assertEqual(self.output, "${{ steps.unzip.outputs.zip-path }}")
        self.assertEqual(self.step["env"]["ZIP_FILENAME"], "${{ inputs.zip-filename }}")
        self.assertEqual(self.step["env"]["ARCHIVE_PATH"], "${{ steps.archive.outputs.zip-path }}")

    def test_default(self):
        self.check_zip("")

    def test_explicit_default(self):
        self.check_zip("repo.zip")

    def test_versioned(self):
        self.check_zip("my-plugin-1.2.3.zip")

    def test_prerelease(self):
        self.check_zip("my-plugin-1.0.0-rc.1+build_1.zip")

    def test_rejected_names_leave_files_intact(self):
        existing = self.root / "used.zip"
        existing.write_bytes(b"keep")
        link = self.root / "link.zip"
        link.symlink_to(self.root / "absent")
        for name in ("sub/file.zip", "../file.zip", "bad\nname.zip", "bad name.zip",
                     "used.zip", "link.zip", "file.tar", ".zip", "-option.zip",
                     str(self.root / "absolute.zip"), "bad*.zip"):
            with self.subTest(name=name):
                result = self.run_step(name)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.output_file.exists())
                self.assertFalse((self.root / "zipfile").exists())
                self.assertEqual(self.original.read_bytes(), self.contents)
                self.assertEqual(existing.read_bytes(), b"keep")
                self.assertTrue(link.is_symlink())


if __name__ == "__main__":
    unittest.main()

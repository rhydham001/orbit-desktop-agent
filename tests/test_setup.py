"""Verify first-run downloads without contacting external services."""

import hashlib
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import bootstrap


class SetupTests(unittest.TestCase):
    def test_download_rejects_unverified_content(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "example.zip"
            with zipfile.ZipFile(source, "w") as package:
                package.writestr("deskdive.exe", b"fixture")
            with patch.object(bootstrap, "ROOT", root):
                with self.assertRaisesRegex(ValueError, "checksum"):
                    bootstrap.install("deskdive.exe", source.as_uri(), "invalid")
                self.assertFalse((root / "deskdive.exe").exists())
                digest = hashlib.sha256(source.read_bytes()).hexdigest()
                bootstrap.install("deskdive.exe", source.as_uri(), digest)
                self.assertEqual((root / "deskdive.exe").read_bytes(), b"fixture")
                self.assertFalse(list(root.glob(".orbit-install-*")))

    def test_check_mode_never_downloads(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(bootstrap, "ROOT", Path(folder)),
            patch.object(bootstrap, "install") as install,
        ):
            with self.assertRaises(SystemExit):
                bootstrap.ensure_assets(check_only=True)
            install.assert_not_called()

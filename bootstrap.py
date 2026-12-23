"""Check Orbit's local installation without reading credentials or opening devices."""

import hashlib
import os
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOCK = ROOT / "requirements.txt"


MODEL = "vosk-model-small-en-us-0.15"
MODEL_FILES = ("am/final.mdl", "conf/model.conf", "graph/HCLr.fst", "graph/Gr.fst")
MODEL_URL = f"https://alphacephei.com/vosk/models/{MODEL}.zip"
MODEL_HASH = "30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498"
DRIVER_URL = "https://github.com/lymvista/DeskDive/releases/download/v0.4.2/deskdive-x86_64-pc-windows-msvc.zip"
DRIVER_HASH = "1f327ca41c5c63f5c1246e41d80a4d2813bb3d4949fbf4a8949c67f90bc01003"


def install(name, url, expected):
    """Verify the pinned release before extraction and publish it in one rename."""
    print(f"Downloading {name} for first use...", flush=True)
    with tempfile.TemporaryDirectory(dir=ROOT, prefix=".orbit-install-") as directory:
        stage = Path(directory)
        archive = stage / "download.zip"
        digest = hashlib.sha256()
        with urllib.request.urlopen(url, timeout=60) as response, archive.open("wb") as output:
            while chunk := response.read(1024 * 1024):
                if output.tell() + len(chunk) > 64 * 1024 * 1024:
                    raise ValueError("Unexpected download size")
                digest.update(chunk)
                output.write(chunk)
        if digest.hexdigest() != expected:
            raise ValueError("Download checksum mismatch")
        with zipfile.ZipFile(archive) as package:
            if name == MODEL:
                package.extractall(stage)
            else:
                package.extract("deskdive.exe", stage)
        (stage / name).rename(ROOT / name)


def ensure_assets(check_only=False, model_only=False):
    if not (ROOT / MODEL).exists() and not check_only:
        try:
            install(MODEL, MODEL_URL, MODEL_HASH)
        except (OSError, ValueError, zipfile.BadZipFile) as error:
            raise SystemExit(
                f"Speech model setup failed: {error}. Check your connection and rerun Start.cmd."
            ) from None
    if not all((ROOT / MODEL / f).is_file() for f in MODEL_FILES):
        raise SystemExit(
            f"Missing or incomplete {MODEL}. Move any incomplete folder aside and run Start.cmd."
        )
    if not check_only and not model_only and not (ROOT / "deskdive.exe").exists():
        try:
            install("deskdive.exe", DRIVER_URL, DRIVER_HASH)
        except (OSError, ValueError, zipfile.BadZipFile, KeyError) as error:
            print(f"Optional DeskDive setup failed: {error}. Windows Direct remains available.")


def missing():
    for line in LOCK.read_text(encoding="ascii").splitlines():
        if not line or line.startswith("#"):
            continue
        name, expected = line.split("==")
        try:
            if version(name) != expected:
                yield name
        except PackageNotFoundError:
            yield name


def check():
    if sys.platform != "win32" or sys.maxsize <= 2**32:
        raise SystemExit("Orbit requires 64-bit Windows and 64-bit Python.")
    if sys.prefix == sys.base_prefix:
        raise SystemExit("Use Start.cmd to run Orbit inside its virtual environment.")
    for asset in ("index.html", "styles.css", "app.js"):
        if not (ROOT / asset).is_file():
            raise SystemExit(f"Missing {asset}. Restore it from the project checkout.")
    if list(missing()):
        if "--check" in sys.argv:
            raise SystemExit("Missing or mismatched dependencies. Run Start.cmd.")
        print(
            "Installing the pinned runtime packages into Orbit's virtual environment...", flush=True
        )
        env = os.environ.copy()
        for name in ("OPENROUTER_API_KEY", "TYPESAFE_API_KEY"):
            env.pop(name, None)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "-r",
                str(LOCK),
            ],
            env=env,
            check=True,
        )
        subprocess.run([sys.executable, "-m", "pip", "check"], env=env, check=True)
        if list(missing()):
            raise SystemExit("Dependency verification failed. Check the Python installation.")

    ensure_assets("--check" in sys.argv, "--model-only" in sys.argv)


if __name__ == "__main__":
    check()

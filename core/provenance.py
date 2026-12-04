"""What produced a result: the build, its libraries, and how the image was acquired.

Written into ``analysis_record.json`` and the Method sheet of every export,
so a number can be traced to the exact code and settings that made it.

This module is Qt-free.
"""
from __future__ import annotations

import platform
import re
import subprocess
import sys
from functools import lru_cache
from importlib import metadata
from pathlib import Path
from typing import Any

# Written beside this package by the installer build (see the build workflow);
# absent when the application runs from a source folder.
BUILD_FILE = "build_commit.txt"

# The packages whose arithmetic or file reading a number depends on.
LIBRARIES = ("numpy", "scipy", "Pillow", "pandas", "PySide6", "openpyxl", "python-pptx")

_SCN_SUFFIXES = {".scn", ".sscn", ".mscn", ".smscn"}
# Only the start of the tags is read: an Image Lab document is a few megabytes.
_EXPOSURE = re.compile(rb'<exposure_time\b[^>]*\bvalue="([0-9.eE+-]+)"')
_SCANNER = re.compile(rb"<scanner\b([^>]*)>")
_ATTRIBUTE = re.compile(rb'([A-Za-z_][\w.-]*)="([^"]*)"')


def _project_root() -> Path:
    bundled = getattr(sys, "_MEIPASS", None)
    return Path(bundled) if bundled else Path(__file__).resolve().parent.parent


@lru_cache(maxsize=1)
def build_commit() -> str | None:
    """The commit the running code was built from, or None when it cannot be told.

    An installed build carries it in a small file; a source folder is asked
    through git.  A source folder with changes that are not committed gets a
    "+changes" mark, since its code is not exactly that commit.
    """
    root = _project_root()
    stored = root / "config" / BUILD_FILE
    try:
        text = stored.read_text(encoding="utf-8").strip()
        if text:
            return text
    except OSError:
        pass
    if getattr(sys, "frozen", False):
        return None
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short=10", "HEAD"],
            cwd=root, capture_output=True, text=True, timeout=5, check=True,
        ).stdout.strip()
        if not commit:
            return None
        changed = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=root, capture_output=True, text=True, timeout=5, check=True,
        ).stdout.strip()
        return f"{commit}+changes" if changed else commit
    except (OSError, subprocess.SubprocessError):
        return None


def version_text(version: str) -> str:
    """"0.4.0 (build 97235e8abc)": the version with the build it came from."""
    commit = build_commit()
    return f"{version} (build {commit})" if commit else version


@lru_cache(maxsize=1)
def library_versions() -> dict[str, str]:
    """Python and the libraries the measurement runs on, with their versions."""
    out = {"python": platform.python_version()}
    for name in LIBRARIES:
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            continue
    return out


def system_text() -> str:
    """The operating system the analysis ran on, e.g. "macOS-14.5-arm64"."""
    return platform.platform(terse=True)


def scn_acquisition(path: str | Path) -> dict[str, Any]:
    """How an Image Lab document was acquired, as far as the file says.

    ``{"exposure_time_s": float, "scanner": {attribute: value}}``; a key is
    left out when the file does not carry it, and other files give ``{}``.
    """
    source = Path(path)
    if source.suffix.lower() not in _SCN_SUFFIXES:
        return {}
    try:
        data = source.read_bytes()
    except OSError:
        return {}
    out: dict[str, Any] = {}
    exposure = _EXPOSURE.search(data)
    if exposure:
        try:
            out["exposure_time_s"] = float(exposure.group(1))
        except ValueError:
            pass
    scanner = _SCANNER.search(data)
    if scanner:
        attributes = {
            key.decode("ascii", "replace"): value.decode("utf-8", "replace")
            for key, value in _ATTRIBUTE.findall(scanner.group(1))
        }
        if attributes:
            out["scanner"] = attributes
    return out

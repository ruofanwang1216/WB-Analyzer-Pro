"""An experiment as one file the user keeps with the lab data.

The file is a zip archive (``.wbexp``) holding

* ``experiment.json`` — everything the user did: the boxes on every image,
  the role and protein name of every band row, what each target is divided
  by, lane names, the baseline, the look of the chart; and
* ``images/…`` — the files the user imported (the Image Lab documents and
  TIFFs themselves, byte for byte), so the experiment opens on any computer.

This module is Qt-free: it knows the container, not the meaning of the state.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Any

EXTENSION = ".wbexp"
FORMAT = "wb_analyzer_experiment"
VERSION = 1
MANIFEST_NAME = "experiment.json"
IMAGES_FOLDER = "images"


class ExperimentFileError(Exception):
    """The file is not an experiment this version can read."""


def file_sha256(path: str | Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
        return digest.hexdigest()
    except OSError:
        return None


def archive_name(position: int, filename: str) -> str:
    """Where an imported file sits in the archive ("images/01_blot.scn").

    The number keeps two files with the same name apart; the name itself is
    kept, so a file pulled out of the archive by hand is recognisable.
    """
    safe = re.sub(r"[^\w.\- ()\[\]]+", "_", Path(filename).name, flags=re.UNICODE).strip() or "image"
    return f"{IMAGES_FOLDER}/{int(position):02d}_{safe}"


def with_extension(path: str | Path) -> Path:
    path = Path(path)
    return path if path.suffix.lower() == EXTENSION else path.with_name(path.name + EXTENSION)


def write_experiment(
    path: str | Path,
    manifest: dict[str, Any],
    files: list[tuple[str, str | Path]],
) -> Path:
    """Write the archive; ``files`` are (name in the archive, file on disk).

    The archive is written beside its destination and moved into place, so a
    failed save never leaves half a file where a good one was.
    """
    target = Path(path)
    payload = dict(manifest)
    payload["format"] = FORMAT
    payload["version"] = VERSION
    text = json.dumps(payload, indent=2, ensure_ascii=False)
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, staged_name = tempfile.mkstemp(
        prefix=f".{target.stem}-", suffix=".partial", dir=str(target.parent)
    )
    os.close(handle)
    staged = Path(staged_name)
    try:
        with zipfile.ZipFile(staged, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
            archive.writestr(MANIFEST_NAME, text)
            for name, source in files:
                archive.write(str(source), name)
        os.replace(staged, target)
    finally:
        if staged.exists():
            staged.unlink()
    return target


def read_manifest(path: str | Path) -> dict[str, Any]:
    """The state stored in an experiment file."""
    try:
        with zipfile.ZipFile(path) as archive:
            manifest = json.loads(archive.read(MANIFEST_NAME).decode("utf-8"))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as exc:
        raise ExperimentFileError("This is not a WB Analyzer Pro experiment file.") from exc
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        raise ExperimentFileError("This is not a WB Analyzer Pro experiment file.")
    try:
        version = int(manifest.get("version", 0))
    except (TypeError, ValueError):
        version = 0
    if version > VERSION:
        raise ExperimentFileError(
            "This experiment was saved by a newer version of WB Analyzer Pro."
        )
    return manifest


def extract_images(path: str | Path, folder: str | Path) -> dict[str, Path]:
    """Copy the imported files out of the archive.  Name in the archive → file.

    Each file gets a folder of its own, so it keeps the name it was imported
    with even when two images share one.
    """
    folder = Path(folder)
    out: dict[str, Path] = {}
    try:
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                name = info.filename
                parts = name.split("/")
                if info.is_dir() or len(parts) != 2 or parts[0] != IMAGES_FOLDER or not parts[1]:
                    continue
                number, _, original = parts[1].partition("_")
                target_dir = folder / (number if number.isdigit() else "00")
                target_dir.mkdir(parents=True, exist_ok=True)
                target = target_dir / (Path(original).name or parts[1])
                with archive.open(info) as source, open(target, "wb") as sink:
                    shutil.copyfileobj(source, sink, 1 << 20)
                out[name] = target
    except (OSError, zipfile.BadZipFile) as exc:
        raise ExperimentFileError("The images of this experiment could not be read.") from exc
    return out

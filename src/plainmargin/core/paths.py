"""Where things live on disk, following the XDG base directory spec."""

import os
from pathlib import Path


def _base(variable: str, fallback: str) -> Path:
    value = os.environ.get(variable)
    folder = (Path(value) if value else Path.home() / fallback) / "plainmargin"
    # Drafts and earlier versions are private writing.
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)
    return folder


def drafts() -> Path:
    folder = _base("XDG_DATA_HOME", ".local/share") / "drafts"
    folder.mkdir(exist_ok=True)
    return folder


def versions() -> Path:
    folder = _base("XDG_STATE_HOME", ".local/state") / "versions"
    folder.mkdir(exist_ok=True)
    return folder

"""Diagrams as files in /config/homelab_diagram/<name>.homelab.json (no Home Assistant imports: tested directly).

The file is the project file of Homelab Diagram itself, so the editor's Open and Save file work with it in both
directions. Every write is atomic (temporary file, then rename). The version of a diagram is a hash of its text:
a save that names an older version is refused, so a screen with old content never overwrites a newer save.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import time
from typing import Any

from .const import FILE_SUFFIX, MAX_FILE_BYTES, TRASH_DIR

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


class DiagramError(Exception):
    """A request that can't be done; code is the websocket error code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def slug(text: str) -> str:
    """A safe file name from a title: 'Thuis lab 2' -> 'thuis-lab-2'."""
    s = re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")[:64]
    return s or "diagram"


def check_name(name: str) -> str:
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise DiagramError("invalid_name", "A name has 1 to 64 characters: a-z, 0-9, - and _, and starts with a letter or digit")
    return name


def version_of(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def parse_project(text: str) -> dict[str, Any]:
    """The project as a dict; raises DiagramError when the text is not a Homelab Diagram project."""
    if len(text.encode("utf-8")) > MAX_FILE_BYTES:
        raise DiagramError("too_big", "The diagram is larger than 8 MB")
    try:
        data = json.loads(text)
    except ValueError as err:
        raise DiagramError("invalid_project", f"Not valid JSON: {err}") from err
    if not isinstance(data, dict) or not isinstance(data.get("nodes", []), list) or not (
        "schemaVersion" in data or "nodes" in data
    ):
        raise DiagramError("invalid_project", "Not a Homelab Diagram project (no schemaVersion or nodes)")
    return data


def format_project(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def empty_project(title: str) -> str:
    return format_project({"schemaVersion": 3, "meta": {"title": title}, "nodes": [], "links": []})


@dataclass
class Diagram:
    name: str
    title: str
    modified: float
    size: int
    version: str

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "title": self.title, "modified": self.modified, "size": self.size, "version": self.version}


class DiagramStore:
    """The diagram files in one folder. All methods do blocking file work: call them in an executor."""

    def __init__(self, folder: str | Path) -> None:
        self.folder = Path(folder)

    def _path(self, name: str) -> Path:
        return self.folder / f"{check_name(name)}{FILE_SUFFIX}"

    def ensure(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)

    def list(self) -> list[Diagram]:
        self.ensure()
        out = []
        for p in sorted(self.folder.glob(f"*{FILE_SUFFIX}")):
            name = p.name[: -len(FILE_SUFFIX)]
            if not NAME_RE.match(name):
                continue
            text = p.read_text(encoding="utf-8")
            try:
                title = (parse_project(text).get("meta") or {}).get("title") or name
            except DiagramError:
                title = f"{name} (not a valid project)"
            st = p.stat()
            out.append(Diagram(name, str(title), st.st_mtime, st.st_size, version_of(text)))
        return out

    def load(self, name: str) -> tuple[str, str]:
        p = self._path(name)
        if not p.exists():
            raise DiagramError("not_found", f"No diagram {name}")
        text = p.read_text(encoding="utf-8")
        return text, version_of(text)

    def _write(self, p: Path, text: str) -> None:
        self.ensure()
        tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, p)

    def save(self, name: str, text: str, base_version: str | None = None) -> tuple[str, bool]:
        """Write the diagram; returns (version, changed).

        base_version: the version this text was made from; refused when the file changed since. Text equal to the
        file is never a conflict and writes nothing (an editor saves what it just loaded).
        """
        p = self._path(name)
        if not p.exists():
            raise DiagramError("not_found", f"No diagram {name}")
        new = format_project(parse_project(text))
        current = p.read_text(encoding="utf-8")
        if new == current:
            return version_of(current), False
        if base_version is not None and base_version != version_of(current):
            raise DiagramError("conflict", "The diagram was changed elsewhere; load it again")
        self._write(p, new)
        return version_of(new), True

    def create(self, name: str, text: str | None = None, title: str | None = None) -> str:
        p = self._path(name)
        if p.exists():
            raise DiagramError("exists", f"A diagram {name} already exists")
        new = format_project(parse_project(text)) if text else empty_project(title or name)
        self._write(p, new)
        return version_of(new)

    def rename(self, name: str, new_name: str) -> str:
        src, dst = self._path(name), self._path(new_name)
        if not src.exists():
            raise DiagramError("not_found", f"No diagram {name}")
        if dst.exists():
            raise DiagramError("exists", f"A diagram {new_name} already exists")
        os.replace(src, dst)
        return new_name

    def delete(self, name: str) -> str:
        """Move the file to .trash (with a time stamp), so a delete can be undone by hand."""
        src = self._path(name)
        if not src.exists():
            raise DiagramError("not_found", f"No diagram {name}")
        trash = self.folder / TRASH_DIR
        trash.mkdir(exist_ok=True)
        dst = trash / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}{FILE_SUFFIX}"
        os.replace(src, dst)
        return str(dst.relative_to(self.folder))

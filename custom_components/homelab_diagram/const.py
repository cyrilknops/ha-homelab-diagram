"""Constants of Homelab Diagram."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "homelab_diagram"
STORAGE_DIR: Final = "homelab_diagram"  # in the HA config folder: /config/homelab_diagram/<name>.homelab.json
FILE_SUFFIX: Final = ".homelab.json"
TRASH_DIR: Final = ".trash"  # deleted diagrams go here, not away
MAX_FILE_BYTES: Final = 8 * 1024 * 1024

URL_BASE: Final = "/homelab_diagram"
EDITOR_URL: Final = f"{URL_BASE}/editor/"  # the editor's <base href> (set when it is built)
PANEL_URL_PATH: Final = "homelab-diagram"
PANEL_ELEMENT: Final = "homelab-diagram-panel"
SIGNAL_CHANGED: Final = f"{DOMAIN}_changed"  # dispatcher signal: {action, name, version, client_id, new_name}

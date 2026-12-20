# Homelab Diagram for Home Assistant

The [Homelab Diagram](https://github.com/Goblinmine/homelab-diagram) editor on a sidebar page of Home Assistant, with
your diagrams saved in Home Assistant. Every browser and the Home Assistant app on your phone show the same diagram,
and a change on one screen shows on the others at once.

- **The full editor**: drag cards, connect ports, VLANs, Wi-Fi, export a PNG or SVG. It is the same editor as the
  original, built from the fork [cyrilknops/homelab-diagram](https://github.com/cyrilknops/homelab-diagram), which
  adds one hook: the page around the editor can keep its autosave.
- **The same file format**: each diagram is a normal `.homelab.json` project file in
  `/config/homelab_diagram/`. **Open file** and **Save file** in the editor still work, and the files are in your
  Home Assistant backups.
- **Several diagrams**: pick one in the bar at the top; **New**, **Import** (a `.homelab.json` file), **Rename**,
  **Delete** (the file goes to `/config/homelab_diagram/.trash/`) and **Download**.
- **Live**: when a diagram is saved on one screen, the other screens load it. A screen that has its own change at
  that moment shows a banner with **Load it** instead. A save made from an older version is refused, so it never
  overwrites a newer one.
- **Rights**: admin users change diagrams; other users can view them (their changes are not saved).

Not included: the AI assistant over MCP of the original Docker image (it needs the editor's .NET server).

## Install

1. HACS → three dots → **Custom repositories** → `https://github.com/cyrilknops/ha-homelab-diagram`, type
   **Integration**. Install **Homelab Diagram** and restart Home Assistant.
2. **Settings → Devices & services → Add integration → Homelab Diagram**.
3. Open **Homelab** in the sidebar. The first time it makes an empty diagram `homelab`; use **Import** to add a
   `.homelab.json` you already have.

Manual install: download `homelab_diagram.zip` from the latest release and unzip it into
`/config/custom_components/homelab_diagram/`. The zip holds the built editor; the repository itself does not.

## How it works

| Part | Where |
| --- | --- |
| Editor files (static, no data) | `/homelab_diagram/editor/` |
| Sidebar page | `/homelab-diagram`, `frontend/panel.js` |
| Diagrams | `/config/homelab_diagram/<name>.homelab.json` |
| Websocket API | `homelab_diagram/list`, `load`, `subscribe` (all users); `save`, `create`, `rename`, `delete` (admins) |

The page shows the editor in a frame of the same origin and sets `window.homelabDiagramHost`. The editor's autosave
goes through it, over the websocket API, into the file. See "Embed the editor in another page" in the fork's README.

## Development

```
pip install pytest-homeassistant-custom-component home-assistant-frontend
python -m pytest -q
```

The **Release** workflow builds the editor (.NET 11) from the fork and makes `homelab_diagram.zip`; a tag `v*`
attaches it to a release.

## License

MIT. The editor is Homelab Diagram by Goblinmine (MIT); its license is in the editor folder of the release zip.

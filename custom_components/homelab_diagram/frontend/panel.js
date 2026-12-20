// Homelab Diagram: the sidebar page. It shows the editor in a frame of the same origin and is the editor's storage
// host (window.homelabDiagramHost, see the fork's README "Embed the editor in another page"): the editor's autosave
// goes over the websocket API into /config/homelab_diagram/<name>.homelab.json. Other screens get a change event
// and load the new version (live), unless they have a change of their own at that moment.

const T = {
  en: {
    title: 'Homelab', diagram: 'Diagram', new: 'New', import: 'Import', rename: 'Rename', del: 'Delete', download: 'Download',
    saved: 'Saved in Home Assistant', saving: 'Saving…', loaded: 'Loaded', viewonly: 'View only: changes are not saved',
    conflict: 'Changed on another screen. Your last change is not saved.', changed: 'Changed on another screen.', reload: 'Load it', error: 'Not saved',
    none: 'No diagrams yet.', newTitle: 'Title of the new diagram', newName: 'New name (a-z, 0-9, - and _)',
    confirmDel: 'Delete "{0}"? It goes to /config/homelab_diagram/.trash.', noEditor: 'The editor files are missing.',
    imported: 'Imported', badFile: 'Not a Homelab Diagram project',
  },
  nl: {
    title: 'Homelab', diagram: 'Diagram', new: 'Nieuw', import: 'Importeren', rename: 'Hernoemen', del: 'Verwijderen', download: 'Downloaden',
    saved: 'Opgeslagen in Home Assistant', saving: 'Opslaan…', loaded: 'Geladen', viewonly: 'Alleen bekijken: wijzigingen worden niet opgeslagen',
    conflict: 'Gewijzigd op een ander scherm. Je laatste wijziging is niet opgeslagen.', changed: 'Gewijzigd op een ander scherm.', reload: 'Laden', error: 'Niet opgeslagen',
    none: 'Nog geen diagrammen.', newTitle: 'Titel van het nieuwe diagram', newName: 'Nieuwe naam (a-z, 0-9, - en _)',
    confirmDel: '"{0}" verwijderen? Het gaat naar /config/homelab_diagram/.trash.', noEditor: 'De editorbestanden ontbreken.',
    imported: 'Geïmporteerd', badFile: 'Geen Homelab Diagram-project',
  },
};
const LAST_KEY = 'homelab-diagram:last';
const LOCAL_CHANGE_MS = 4000; // the person used the editor this recently: ask before loading a change from elsewhere

class HomelabDiagramPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._clientId = (crypto.randomUUID && crypto.randomUUID()) || String(Math.random()).slice(2);
    this._diagrams = [];
    this._current = null;
    this._version = null;
    this._lastSent = null;
    this._lastInput = 0; // last click or key in the editor on this screen
    this._admin = false;
  }

  set hass(h) {
    const first = !this._hass;
    this._hass = h;
    if (this._menu) this._menu.hass = h;
    if (first) this._start();
  }

  set narrow(n) {
    this._narrow = n;
    if (this._menu) this._menu.narrow = n;
  }

  set panel(p) { this._panel = p; }

  get _editorUrl() { return (this._panel && this._panel.config && this._panel.config.editor_url) || '/homelab_diagram/editor/'; }

  _t(k, a) {
    const lang = (this._hass && (this._hass.locale?.language || this._hass.language) || 'en').slice(0, 2);
    const s = (T[lang] || T.en)[k] || T.en[k] || k;
    return a === undefined ? s : s.replace('{0}', a);
  }

  async _ws(msg) { return this._hass.callWS(msg); }

  // --- the storage host the editor uses (its autosave) -------------------------------------------------------------
  _host() {
    const self = this;
    return {
      async get(key) {
        if (key !== 'autosave') {
          try { return localStorage.getItem('homelab-diagram:' + key); } catch (e) { return null; }
        }
        if (!self._current) return null;
        const r = await self._ws({ type: 'homelab_diagram/load', name: self._current });
        self._version = r.version;
        self._lastSent = null;
        self._setStatus('loaded');
        return JSON.stringify({ Project: r.content, FileName: self._current + '.homelab.json', Dirty: false });
      },
      async set(key, value) {
        if (key !== 'autosave') {
          try { localStorage.setItem('homelab-diagram:' + key, value); } catch (e) { /* only for this visit */ }
          return;
        }
        if (!self._current) return;
        let project;
        try { project = JSON.parse(value).Project; } catch (e) { return; }
        if (!project || project === self._lastSent) return;
        if (!self._admin) { self._setStatus('viewonly'); return; }
        // One save at a time: a save sent before the last one returned would carry an old version (a conflict).
        // While one runs, keep only the newest text; it goes when that one is done.
        self._pending = { name: self._current, project };
        if (!self._saving) self._saving = self._flush().finally(() => { self._saving = null; });
        await self._saving;
      },
    };
  }

  async _flush() {
    while (this._pending) {
      const { name, project } = this._pending;
      this._pending = null;
      if (name !== this._current || project === this._lastSent) continue;
      this._setStatus('saving');
      try {
        const r = await this._ws({ type: 'homelab_diagram/save', name, content: project, version: this._version, client_id: this._clientId });
        if (name !== this._current) continue;
        this._version = r.version;
        this._lastSent = project;
        this._setStatus('saved');
      } catch (e) {
        // Changed elsewhere meanwhile. Nothing clicked or typed here just now (the editor placed cards on load): load it.
        if (e && e.code === 'conflict') { if (this._editing()) this._banner('conflict'); else this._reload(); }
        else this._setStatus('error', e && e.message);
      }
    }
  }

  // --- start, list, switch --------------------------------------------------------------------------------------
  async _start() {
    this._render();
    window.homelabDiagramHost = this._host();
    await this._refresh();
    let last = null;
    try { last = localStorage.getItem(LAST_KEY); } catch (e) { /* none */ }
    const name = this._diagrams.some((d) => d.name === last) ? last : this._diagrams[0]?.name;
    if (!name && this._admin) {
      const r = await this._ws({ type: 'homelab_diagram/create', title: 'Homelab', name: 'homelab', client_id: this._clientId });
      await this._refresh();
      this._open(r.name);
    } else if (name) this._open(name);
    else this._empty();
    this._unsub = await this._hass.connection.subscribeMessage((ev) => this._onEvent(ev), { type: 'homelab_diagram/subscribe' });
  }

  disconnectedCallback() {
    if (this._unsub) { this._unsub(); this._unsub = null; }
    if (window.homelabDiagramHost && this._frame) delete window.homelabDiagramHost;
    this._hass = null; // a new connect starts again
  }

  connectedCallback() {
    if (this._hass && !this._unsub && this._root) this._start();
  }

  async _refresh() {
    const r = await this._ws({ type: 'homelab_diagram/list' });
    this._diagrams = r.diagrams;
    this._admin = r.admin;
    this._fillSelect();
  }

  _open(name) {
    this._current = name;
    this._version = null;
    this._lastSent = null;
    this._pending = null;
    this._lastInput = 0;
    try { localStorage.setItem(LAST_KEY, name); } catch (e) { /* only for this visit */ }
    this._fillSelect();
    this._hideBanner();
    this._frame.style.display = '';
    this._emptyEl.classList.remove('on');
    this._frame.src = this._editorUrl + '?d=' + encodeURIComponent(name) + '&t=' + Date.now();
    if (!this._admin) this._setStatus('viewonly');
  }

  _reload() { if (this._current) this._open(this._current); }

  _editing() { return Date.now() - this._lastInput < LOCAL_CHANGE_MS; }

  async _onEvent(ev) {
    if (!ev || ev.client_id === this._clientId) return;
    if (ev.action === 'save') {
      if (ev.name !== this._current || ev.version === this._version) return;
      if (this._saving) await this._saving; // our own save may bring us to the same version
      if (ev.name !== this._current || ev.version === this._version) return;
      if (this._editing()) this._banner('changed');
      else this._reload();
      return;
    }
    await this._refresh();
    if (ev.name === this._current && (ev.action === 'delete' || ev.action === 'rename')) {
      const next = ev.action === 'rename' ? ev.new_name : this._diagrams[0]?.name;
      if (next) this._open(next); else this._empty();
    }
  }

  // --- toolbar actions ---------------------------------------------------------------------------------------------
  async _new() {
    const title = prompt(this._t('newTitle'));
    if (!title) return;
    try {
      const r = await this._ws({ type: 'homelab_diagram/create', title, client_id: this._clientId });
      await this._refresh();
      this._open(r.name);
    } catch (e) { this._setStatus('error', e.message); }
  }

  _import() { this._file.value = ''; this._file.click(); }

  async _imported() {
    const f = this._file.files && this._file.files[0];
    if (!f) return;
    const text = await f.text();
    try {
      const r = await this._ws({ type: 'homelab_diagram/create', content: text, client_id: this._clientId,
        name: f.name.replace(/\.homelab\.json$|\.json$/i, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 64) || undefined });
      await this._refresh();
      this._open(r.name);
      this._setStatus('imported');
    } catch (e) {
      this._setStatus('error', e.code === 'invalid_project' ? this._t('badFile') : e.message);
    }
  }

  async _rename() {
    const name = prompt(this._t('newName'), this._current);
    if (!name || name === this._current) return;
    try {
      await this._ws({ type: 'homelab_diagram/rename', name: this._current, new_name: name, client_id: this._clientId });
      await this._refresh();
      this._open(name);
    } catch (e) { this._setStatus('error', e.message); }
  }

  async _delete() {
    if (!confirm(this._t('confirmDel', this._current))) return;
    try {
      await this._ws({ type: 'homelab_diagram/delete', name: this._current, client_id: this._clientId });
      await this._refresh();
      if (this._diagrams[0]) this._open(this._diagrams[0].name); else this._empty();
    } catch (e) { this._setStatus('error', e.message); }
  }

  async _download() {
    const r = await this._ws({ type: 'homelab_diagram/load', name: this._current });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([r.content], { type: 'application/json' }));
    a.download = this._current + '.homelab.json';
    this.shadowRoot.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  }

  // --- view ----------------------------------------------------------------------------------------------------
  _render() {
    this.shadowRoot.innerHTML = `
      <style>
        :host { display: flex; flex-direction: column; height: 100vh; height: 100dvh; background: var(--primary-background-color); }
        header { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; min-height: 56px; padding: 4px 12px;
          background: var(--app-header-background-color, var(--primary-color)); color: var(--app-header-text-color, #fff); box-sizing: border-box; }
        h1 { font-size: 20px; font-weight: 400; margin: 0 8px 0 0; }
        select, button { font: inherit; font-size: 14px; min-height: 36px; border-radius: 8px; border: 1px solid var(--divider-color, rgba(127,127,127,.4));
          background: transparent; color: inherit; padding: 0 10px; cursor: pointer; }
        select { max-width: 40vw; }
        select option { color: var(--primary-text-color); background: var(--card-background-color); }
        button:hover, select:hover { background: var(--secondary-background-color, rgba(127,127,127,.15)); }
        button:focus-visible, select:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 1px; }
        button[hidden] { display: none; }
        .status { margin-left: auto; font-size: 13px; opacity: .9; }
        .banner { display: none; align-items: center; gap: 12px; padding: 8px 12px; background: var(--warning-color, #ff9800); color: #000; font-size: 14px; }
        .banner.on { display: flex; }
        .banner button { border-color: rgba(0,0,0,.4); background: rgba(255,255,255,.5); }
        iframe { flex: 1 1 auto; min-height: 0; width: 100%; border: 0; display: block; background: #0b0f15; }
        .empty { flex: 1; display: none; align-items: center; justify-content: center; color: var(--secondary-text-color); }
        .empty.on { display: flex; }
        @media (max-width: 600px) { .status { width: 100%; margin-left: 0; } h1 { display: none; } }
      </style>
      <header>
        <ha-menu-button></ha-menu-button>
        <h1>${this._t('title')}</h1>
        <select aria-label="${this._t('diagram')}"></select>
        <button data-a="new" hidden>${this._t('new')}</button>
        <button data-a="import" hidden>${this._t('import')}</button>
        <button data-a="rename" hidden>${this._t('rename')}</button>
        <button data-a="delete" hidden>${this._t('del')}</button>
        <button data-a="download">${this._t('download')}</button>
        <span class="status" role="status"></span>
        <input type="file" accept=".json,.homelab.json,application/json" hidden>
      </header>
      <div class="banner" role="alert"><span></span><button data-a="reload">${this._t('reload')}</button></div>
      <div class="empty">${this._t('none')}</div>
      <iframe title="Homelab Diagram" allow="clipboard-read; clipboard-write; fullscreen"></iframe>`;
    const $ = (s) => this.shadowRoot.querySelector(s);
    this._root = true;
    this._menu = $('ha-menu-button');
    this._menu.hass = this._hass;
    this._menu.narrow = this._narrow;
    this._select = $('select');
    this._statusEl = $('.status');
    this._bannerEl = $('.banner');
    this._emptyEl = $('.empty');
    this._frame = $('iframe');
    // Only clicks and keys in the editor count as editing; a save the editor makes by itself (placing cards on load)
    // never holds back a change from another screen.
    this._frame.addEventListener('load', () => {
      try {
        const w = this._frame.contentWindow;
        const mark = () => { this._lastInput = Date.now(); };
        w.addEventListener('pointerdown', mark, true);
        w.addEventListener('keydown', mark, true);
      } catch (e) { /* not the same origin: count nothing */ }
    });
    this._file = $('input[type=file]');
    this._select.addEventListener('change', () => this._open(this._select.value));
    this._file.addEventListener('change', () => this._imported());
    this.shadowRoot.addEventListener('click', (e) => {
      const b = e.target.closest('button[data-a]');
      if (!b) return;
      ({ new: () => this._new(), import: () => this._import(), rename: () => this._rename(), delete: () => this._delete(),
        download: () => this._download(), reload: () => this._reload() })[b.dataset.a]();
    });
  }

  _fillSelect() {
    if (!this._select) return;
    this._select.innerHTML = '';
    for (const d of this._diagrams) {
      const o = document.createElement('option');
      o.value = d.name;
      o.textContent = d.title && d.title !== d.name ? `${d.title} (${d.name})` : d.name;
      o.selected = d.name === this._current;
      this._select.appendChild(o);
    }
    for (const a of ['new', 'import', 'rename', 'delete']) this.shadowRoot.querySelector(`[data-a=${a}]`).hidden = !this._admin;
    this.shadowRoot.querySelector('[data-a=rename]').hidden = !this._admin || !this._current;
    this.shadowRoot.querySelector('[data-a=delete]').hidden = !this._admin || !this._current;
  }

  _empty() {
    this._current = null;
    this._frame.style.display = 'none';
    this._emptyEl.classList.add('on');
  }

  _setStatus(k, extra) {
    if (!this._statusEl) return;
    if (k !== 'viewonly' && !this._admin) k = 'viewonly';
    const time = k === 'saved' ? ' · ' + new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';
    this._statusEl.textContent = this._t(k) + time + (extra ? ': ' + extra : '');
    this._frame.style.display = '';
    this._emptyEl.classList.remove('on');
  }

  _banner(k) {
    this._bannerEl.querySelector('span').textContent = this._t(k);
    this._bannerEl.classList.add('on');
  }

  _hideBanner() { this._bannerEl && this._bannerEl.classList.remove('on'); }
}

if (!customElements.get('homelab-diagram-panel')) customElements.define('homelab-diagram-panel', HomelabDiagramPanel);

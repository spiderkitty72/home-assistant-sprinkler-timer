/*
 * Sprinkler Timer dashboard cards.
 *
 *   type: custom:sprinkler-timer-zones-card
 *   controller: Front Yard   # optional: name or entry id; all if left out
 *   expanded: false          # optional: start expanded
 *
 *   type: custom:sprinkler-timer-schedule-card
 *   controller: Front Yard   # optional
 */

const DAY_ORDER = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"];
const DAY_NAMES = {
  sun: "Sun", mon: "Mon", tue: "Tue", wed: "Wed", thu: "Thu", fri: "Fri", sat: "Sat",
};

const escapeHtml = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);

const formatSeconds = (seconds) => {
  const s = Math.max(0, Math.round(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
};

const formatClock = (hass, hhmm) => {
  if (!hhmm) return "";
  const [h, m] = hhmm.split(":").map(Number);
  const date = new Date(2000, 0, 1, h, m);
  return date.toLocaleTimeString(hass?.locale?.language || undefined, {
    hour: "numeric", minute: "2-digit",
  });
};

const formatNextRun = (hass, iso) => {
  if (!iso) return "Not scheduled";
  const date = new Date(iso);
  return date.toLocaleString(hass?.locale?.language || undefined, {
    weekday: "short", hour: "numeric", minute: "2-digit",
  });
};

const STYLES = `
  :host { display: block; }
  ha-card { padding: 0 0 8px; }
  .controller + .controller { border-top: 1px solid var(--divider-color); }
  .header {
    display: flex; align-items: center; gap: 12px;
    padding: 12px 16px; cursor: pointer; user-select: none;
  }
  .header .title { flex: 1; min-width: 0; }
  .name { font-size: 1.1em; font-weight: 500; }
  .sub { color: var(--secondary-text-color); font-size: 0.9em; }
  .chevron { transition: transform 0.2s; color: var(--secondary-text-color); }
  .chevron.open { transform: rotate(90deg); }
  .row {
    display: flex; align-items: center; gap: 8px;
    padding: 6px 16px; min-height: 40px;
  }
  .row .zone { flex: 1; min-width: 0; }
  .row.running { background: rgba(var(--rgb-primary-color, 3,169,244), 0.12); }
  .badge {
    display: inline-block; font-size: 0.75em; padding: 1px 6px; margin-left: 6px;
    border-radius: 8px; background: var(--secondary-background-color);
    color: var(--secondary-text-color); vertical-align: middle;
  }
  input[type=number] {
    width: 56px; padding: 4px; font: inherit; color: var(--primary-text-color);
    background: var(--card-background-color); border: 1px solid var(--divider-color);
    border-radius: 4px; text-align: right;
  }
  .unit { color: var(--secondary-text-color); font-size: 0.9em; }
  button {
    font: inherit; font-size: 0.9em; padding: 6px 12px; border-radius: 16px;
    border: none; cursor: pointer; background: var(--primary-color);
    color: var(--text-primary-color, #fff);
  }
  button.stop { background: var(--error-color, #db4437); }
  button.flat {
    background: none; color: var(--primary-color); padding: 6px 8px;
  }
  button:disabled { opacity: 0.5; cursor: default; }
  .program { padding: 4px 16px 12px; }
  .program + .program { border-top: 1px dashed var(--divider-color); padding-top: 12px; }
  .program-head { display: flex; align-items: center; gap: 8px; }
  .program-head .title { flex: 1; min-width: 0; }
  .days { display: flex; gap: 4px; margin: 6px 0; flex-wrap: wrap; }
  .day {
    font-size: 0.8em; padding: 2px 6px; border-radius: 8px;
    background: var(--secondary-background-color); color: var(--disabled-text-color);
  }
  .day.on { background: var(--primary-color); color: var(--text-primary-color, #fff); }
  table { width: 100%; border-collapse: collapse; font-size: 0.95em; }
  th { text-align: left; font-weight: 500; color: var(--secondary-text-color); }
  th, td { padding: 4px 4px; }
  td.num, th.num { text-align: right; }
  tr.active td { color: var(--primary-color); font-weight: 500; }
  .off { opacity: 0.55; }
  .empty { padding: 12px 16px; color: var(--secondary-text-color); }
  .error { padding: 12px 16px; color: var(--error-color, #db4437); }
`;

class SprinklerTimerBase extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._controllers = {};
    this._order = [];
    this._unsubs = [];
    this._connected = false;
    this._error = null;
    this._ticker = null;
  }

  setConfig(config) {
    this._config = config || {};
    this._resubscribe();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._resubscribe();
  }

  connectedCallback() {
    this._connected = true;
    this._resubscribe();
    this._ticker = setInterval(() => this._tick(), 1000);
  }

  disconnectedCallback() {
    this._connected = false;
    this._unsubscribe();
    clearInterval(this._ticker);
  }

  getCardSize() {
    return 3;
  }

  _unsubscribe() {
    this._unsubs.forEach((p) => p.then((unsub) => unsub()).catch(() => {}));
    this._unsubs = [];
  }

  async _resubscribe() {
    if (!this._hass || !this._config || !this._connected) return;
    this._unsubscribe();
    this._controllers = {};
    try {
      const { controllers } = await this._hass.callWS({
        type: "sprinkler_timer/controllers",
      });
      const wanted = this._config.controller;
      const matches = controllers.filter(
        (c) =>
          !wanted ||
          c.entry_id === wanted ||
          c.name.toLowerCase() === String(wanted).toLowerCase(),
      );
      this._order = matches.map((c) => c.entry_id);
      this._error =
        matches.length || !wanted ? null : `No controller named "${wanted}".`;
      for (const c of matches) {
        this._controllers[c.entry_id] = { ...c, _received: Date.now() };
        this._unsubs.push(
          this._hass.connection.subscribeMessage(
            (data) => {
              this._controllers[data.entry_id] = { ...data, _received: Date.now() };
              this._render();
            },
            { type: "sprinkler_timer/subscribe", entry_id: c.entry_id },
          ),
        );
      }
    } catch (err) {
      this._error = err.message || String(err);
    }
    this._render();
  }

  async _call(message) {
    try {
      await this._hass.callWS(message);
    } catch (err) {
      this._error = err.message || String(err);
      this._render();
    }
  }

  _remaining(controller, seconds) {
    if (seconds == null) return null;
    return seconds - (Date.now() - controller._received) / 1000;
  }

  _tick() {
    this.shadowRoot.querySelectorAll("[data-countdown]").forEach((el) => {
      const c = this._controllers[el.dataset.entry];
      if (!c) return;
      const left = this._remaining(c, Number(el.dataset.countdown));
      el.textContent = formatSeconds(left);
    });
  }

  _render() {
    // Don't redraw while someone is typing a run time.
    const focused = this.shadowRoot.activeElement;
    if (focused && focused.tagName === "INPUT") {
      this._pendingRender = true;
      return;
    }
    this._pendingRender = false;
    const controllers = this._order
      .map((id) => this._controllers[id])
      .filter(Boolean);
    let body;
    if (this._error) {
      body = `<div class="error">${escapeHtml(this._error)}</div>`;
    } else if (!controllers.length) {
      body = `<div class="empty">No sprinkler controllers found.</div>`;
    } else {
      body = controllers.map((c) => this._renderController(c)).join("");
    }
    const title = this._config?.title;
    this.shadowRoot.innerHTML = `
      <style>${STYLES}</style>
      <ha-card ${title ? `header="${escapeHtml(title)}"` : ""}>${body}</ha-card>`;
    this._bind();
  }

  _bind() {
    this.shadowRoot.querySelectorAll("input").forEach((input) =>
      input.addEventListener("blur", () => {
        if (this._pendingRender) setTimeout(() => this._render(), 0);
      }),
    );
  }

  _statusText(c) {
    if (c.status === "running" && c.current_zone) {
      const left = this._remaining(c, c.remaining_seconds);
      return `Running ${escapeHtml(c.current_zone)}${
        left != null
          ? ` · <span data-entry="${c.entry_id}" data-countdown="${c.remaining_seconds}">${formatSeconds(left)}</span> left`
          : ""
      }`;
    }
    if (c.status === "running") return "Running";
    if (c.status === "paused") return "Paused while a zone is on by hand";
    return c.enabled
      ? `Idle · next ${escapeHtml(formatNextRun(this._hass, c.next_run))}`
      : "Idle · schedules off";
  }
}

class SprinklerTimerZonesCard extends SprinklerTimerBase {
  constructor() {
    super();
    this._open = {};
    this._minutes = {};
  }

  static getStubConfig() {
    return { expanded: false };
  }

  _isOpen(c) {
    return this._open[c.entry_id] ?? Boolean(this._config?.expanded);
  }

  _renderController(c) {
    const open = this._isOpen(c);
    const busy = c.status !== "idle";
    const zones = open
      ? c.zones.map((z) => this._renderZone(c, z)).join("") ||
        `<div class="empty">No zones yet. Add them from the controller's Configure menu.</div>`
      : "";
    return `
      <div class="controller">
        <div class="header" data-toggle="${c.entry_id}">
          <ha-icon class="chevron ${open ? "open" : ""}" icon="mdi:chevron-right"></ha-icon>
          <ha-icon icon="mdi:sprinkler-variant"></ha-icon>
          <div class="title">
            <div class="name">${escapeHtml(c.name)}</div>
            <div class="sub">${this._statusText(c)}</div>
          </div>
          ${busy ? `<button class="stop" data-stop-all="${c.entry_id}">Stop all</button>` : ""}
        </div>
        ${zones}
      </div>`;
  }

  _renderZone(c, z) {
    const key = `${c.entry_id}:${z.id}`;
    const minutes = this._minutes[key] ?? z.manual_minutes;
    let status = "Off";
    if (z.running) {
      const left = this._remaining(c, z.remaining_seconds);
      status = `Running · <span data-entry="${c.entry_id}" data-countdown="${z.remaining_seconds ?? 0}">${formatSeconds(left ?? 0)}</span> left`;
    } else if (z.queued) status = "Waiting";
    else if (z.state === "unavailable" || z.state == null) status = "Unavailable";
    else if (z.state === "on" || z.state === "open") status = "On by hand";
    else if (!z.enabled) status = "Disabled";
    const action =
      z.running || z.queued
        ? `<button class="stop" data-stop-zone="${z.id}" data-entry="${c.entry_id}">Stop</button>`
        : `<button data-run-zone="${z.id}" data-entry="${c.entry_id}" ${z.enabled ? "" : "disabled"}>Run</button>`;
    return `
      <div class="row ${z.running ? "running" : ""} ${z.enabled ? "" : "off"}">
        <div class="zone">
          <div>${escapeHtml(z.name)}${z.depth ? `<span class="badge">depth goal</span>` : ""}</div>
          <div class="sub">${status}</div>
        </div>
        <input type="number" min="1" max="${z.max_minutes}" step="1"
          value="${escapeHtml(minutes)}" data-minutes="${key}"
          title="Run time in minutes (standard ${z.manual_minutes}, max ${z.max_minutes})">
        <span class="unit">min</span>
        ${action}
      </div>`;
  }

  _bind() {
    super._bind();
    const root = this.shadowRoot;
    root.querySelectorAll("[data-toggle]").forEach((el) =>
      el.addEventListener("click", (ev) => {
        if (ev.target.closest("button")) return;
        const id = el.dataset.toggle;
        this._open[id] = !this._isOpen(this._controllers[id]);
        this._render();
      }),
    );
    root.querySelectorAll("[data-minutes]").forEach((el) =>
      el.addEventListener("input", () => {
        this._minutes[el.dataset.minutes] = el.value;
      }),
    );
    root.querySelectorAll("[data-run-zone]").forEach((el) =>
      el.addEventListener("click", () => {
        const entry = el.dataset.entry;
        const zone = el.dataset.runZone;
        const c = this._controllers[entry];
        const z = c.zones.find((item) => item.id === zone);
        const value = Number(this._minutes[`${entry}:${zone}`] ?? z.manual_minutes);
        const message = { type: "sprinkler_timer/run_zone", entry_id: entry, zone_id: zone };
        if (value > 0 && value !== z.manual_minutes) message.minutes = value;
        this._call(message);
      }),
    );
    root.querySelectorAll("[data-stop-zone]").forEach((el) =>
      el.addEventListener("click", () =>
        this._call({
          type: "sprinkler_timer/stop_zone",
          entry_id: el.dataset.entry,
          zone_id: el.dataset.stopZone,
        }),
      ),
    );
    root.querySelectorAll("[data-stop-all]").forEach((el) =>
      el.addEventListener("click", () =>
        this._call({ type: "sprinkler_timer/stop_all", entry_id: el.dataset.stopAll }),
      ),
    );
  }
}

class SprinklerTimerScheduleCard extends SprinklerTimerBase {
  static getStubConfig() {
    return {};
  }

  getCardSize() {
    return 5;
  }

  _renderController(c) {
    const programs =
      c.programs.map((p) => this._renderProgram(c, p)).join("") ||
      `<div class="empty">No programs yet. Add them from the controller's Configure menu.</div>`;
    return `
      <div class="controller">
        <div class="header">
          <ha-icon icon="mdi:calendar-clock"></ha-icon>
          <div class="title">
            <div class="name">${escapeHtml(c.name)}</div>
            <div class="sub">${this._statusText(c)}</div>
          </div>
        </div>
        ${programs}
      </div>`;
  }

  _renderProgram(c, p) {
    const days = DAY_ORDER.map(
      (d) => `<span class="day ${p.days.includes(d) ? "on" : ""}">${DAY_NAMES[d]}</span>`,
    ).join("");
    const running = c.status !== "idle" && p.running;
    const currentZone = running ? c.current_zone : null;
    const rows = p.steps
      .map((s) => {
        const active = currentZone && s.zone === currentZone;
        const minutes = s.start
          ? `${s.minutes}${s.depth ? `<span class="badge">auto</span>` : ""}`
          : s.depth
            ? `<span class="badge">goal met</span>`
            : "0";
        return `
          <tr class="${active ? "active" : ""}">
            <td>${escapeHtml(s.zone)}</td>
            <td>${s.start ? formatClock(this._hass, s.start) : "–"}</td>
            <td>${s.end ? formatClock(this._hass, s.end) : "–"}</td>
            <td class="num">${minutes}</td>
          </tr>`;
      })
      .join("");
    const multiplier =
      Math.abs(p.multiplier - 1) > 0.001 ? ` · ${p.multiplier}x basic zones` : "";
    return `
      <div class="program ${p.enabled ? "" : "off"}">
        <div class="program-head">
          <div class="title">
            <div class="name">${escapeHtml(p.name)}</div>
            <div class="sub">${p.enabled ? `Next ${escapeHtml(formatNextRun(this._hass, p.next_start))}` : "Off"}${multiplier}</div>
          </div>
          ${p.switch_entity ? `<ha-switch data-program-switch="${p.switch_entity}" ${p.enabled ? "checked" : ""}></ha-switch>` : ""}
          <button class="flat" data-run-program="${p.id}" data-entry="${c.entry_id}">Run now</button>
        </div>
        <div class="days">${days}</div>
        <table>
          <thead><tr><th>Zone</th><th>Start</th><th>Stop</th><th class="num">Min</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>`;
  }

  _bind() {
    super._bind();
    const root = this.shadowRoot;
    root.querySelectorAll("[data-program-switch]").forEach((el) =>
      el.addEventListener("change", () =>
        this._hass.callService("switch", el.checked ? "turn_on" : "turn_off", {
          entity_id: el.dataset.programSwitch,
        }),
      ),
    );
    root.querySelectorAll("[data-run-program]").forEach((el) =>
      el.addEventListener("click", () =>
        this._call({
          type: "sprinkler_timer/run_program",
          entry_id: el.dataset.entry,
          program_id: el.dataset.runProgram,
        }),
      ),
    );
  }
}

if (!customElements.get("sprinkler-timer-zones-card")) {
  customElements.define("sprinkler-timer-zones-card", SprinklerTimerZonesCard);
}
if (!customElements.get("sprinkler-timer-schedule-card")) {
  customElements.define("sprinkler-timer-schedule-card", SprinklerTimerScheduleCard);
}

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "sprinkler-timer-zones-card")) {
  window.customCards.push(
    {
      type: "sprinkler-timer-zones-card",
      name: "Sprinkler zones",
      description: "Expandable list of a controller's zones with run and stop buttons.",
    },
    {
      type: "sprinkler-timer-schedule-card",
      name: "Sprinkler schedule",
      description: "Programs with the start and stop time of every zone.",
    },
  );
}

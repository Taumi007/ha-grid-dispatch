import { texts } from "./i18n.js";
import { STYLE } from "./style.js";
import { clock, esc, hours, move, power, usage } from "./util.js";

const MODES = ["shadow", "auto", "on", "off"];
const SETTINGS = "/config/integrations/integration/griddispatch";
const RETRY_MS = 5000;

class GridDispatchPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `<style>${STYLE}</style><div id="root"></div>`;
    this.shadowRoot.addEventListener("click", (event) => this._click(event));
  }

  set hass(hass) {
    const first = !this._hass;
    const changed = first || this._hass.language !== hass.language;
    const reconnected = !first && this._hass.connection !== hass.connection;
    this._hass = hass;
    this._t = texts(hass.language);
    if (changed) this._render();
    if (reconnected) this._unsubscribe();
    if (first || reconnected) this._subscribe();
  }

  connectedCallback() {
    if (this._hass) this._subscribe();
  }

  disconnectedCallback() {
    this._unsubscribe();
  }

  _unsubscribe() {
    clearTimeout(this._retry);
    clearTimeout(this._watchdog);
    this._subscription?.then((stop) => stop?.()).catch(() => {});
    this._subscription = null;
  }

  _subscribe() {
    if (this._subscription || !this.isConnected) return;
    const subscription = this._hass.connection.subscribeMessage(
      (data) => {
        if (this._subscription !== subscription) return;
        this._data = data;
        this._error = null;
        this._watch();
        this._render();
      },
      { type: "griddispatch/subscribe" }
    );
    this._subscription = subscription;
    subscription.catch(() => {
      if (this._subscription !== subscription) return;
      this._subscription = null;
      this._data = null;
      this._error = this._t.failed;
      this._render();
      clearTimeout(this._retry);
      this._retry = setTimeout(() => this._subscribe(), RETRY_MS);
    });
  }

  /** After a reload of the integration the old subscription stays silent: subscribe again. */
  _watch() {
    clearTimeout(this._watchdog);
    this._watchdog = setTimeout(() => {
      this._unsubscribe();
      this._subscribe();
    }, 35000);
  }

  async _call(domain, service, entityId, data = {}) {
    if (!entityId) return;
    try {
      await this._hass.callService(domain, service, { entity_id: entityId, ...data });
    } catch {
      this._error = this._t.callFailed;
      this._render();
    }
  }

  _click(event) {
    const button = event.target.closest("[data-do]");
    if (!button || button.disabled) return;
    const { do: action, id, value } = button.dataset;
    const load = this._data?.loads.find((item) => item.id === id);
    const toggle = (on) => (on ? "turn_off" : "turn_on");
    if (action === "menu") {
      this.dispatchEvent(new Event("hass-toggle-menu", { bubbles: true, composed: true }));
    } else if (action === "settings") {
      history.pushState(null, "", SETTINGS);
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
    } else if (action === "master") {
      this._call("switch", toggle(this._data.master), this._data.master_entity);
    } else if (action === "mode") {
      this._call("select", "select_option", load.entities.mode, { option: value });
    } else if (action === "arm") {
      this._call("switch", toggle(load.armed), load.entities.armed);
    } else if (action === "move") {
      for (const { load: item, priority } of move(this._data.loads, id, Number(value))) {
        this._call("number", "set_value", item.entities.priority, { value: priority });
      }
    }
  }

  _power(watts) {
    return power(watts, this._hass.language);
  }

  _clock(seconds) {
    return clock(seconds, this._hass.language, this._hass.config?.time_zone);
  }

  _render() {
    const t = this._t;
    const focused = this.shadowRoot.activeElement?.dataset.key;
    const admin = this._hass.user?.is_admin;
    this.shadowRoot.getElementById("root").innerHTML = `
      <header>
        <button data-do="menu" data-key="menu" aria-label="${t.menu}"><ha-icon icon="mdi:menu"></ha-icon></button>
        <h1>${t.title}</h1>
        ${admin ? `<button data-do="settings" data-key="settings" aria-label="${t.settings}"><ha-icon icon="mdi:cog"></ha-icon></button>` : ""}
      </header>
      <main>
        ${this._error ? `<div class="card notice error" role="alert">${esc(this._error)}</div>` : ""}
        ${this._data ? this._body(this._data) : this._error ? "" : `<p class="muted">${t.loading}</p>`}
      </main>`;
    if (focused) this.shadowRoot.querySelector(`[data-key="${CSS.escape(focused)}"]`)?.focus();
  }

  _body(data) {
    const t = this._t;
    const shadow = data.master && data.loads.length && data.loads.every((l) => l.mode === "shadow");
    return `
      <div class="card tiles">
        ${this._tile(t.surplus, data.surplus)}
        ${this._tile(t.managed, data.managed)}
        ${this._tile(t.remaining, data.remaining)}
        ${this._tile(t.grid, data.grid === null ? null : Math.abs(data.grid), data.grid ? (data.grid > 0 ? t.import : t.export) : "")}
        ${data.pv === null ? "" : this._tile(t.pv, data.pv)}
      </div>
      <div class="card">
        <button class="switch" role="switch" aria-checked="${data.master}" data-do="master" data-key="master">
          <span class="grow">${t.automatic}</span><span class="track"></span>
        </button>
        ${data.master ? "" : `<div class="muted">${t.masterOff}</div>`}
      </div>
      <h2>${t.loads}</h2>
      ${shadow ? `<p class="muted">${t.shadowHint}</p>` : ""}
      ${data.loads.length ? data.loads.map((load, i) => this._load(load, i, data)).join("") : `<div class="card muted">${t.noLoads}</div>`}
      ${data.limits.length ? `<h2>${t.limits}</h2><div class="card">${data.limits.map((l) => this._limit(l)).join('<div style="height:16px"></div>')}</div>` : ""}
      <h2>${t.log}</h2>
      <div class="card">${data.log.length ? `<ul>${data.log.map((e) => this._entry(e, data)).join("")}</ul>` : `<span class="muted">${t.noLog}</span>`}</div>`;
  }

  _tile(label, watts, note = "") {
    return `<div class="tile"><div class="muted">${label}${note ? `, ${note}` : ""}</div>
      <div class="value">${this._power(watts) ?? `<span class="muted">${this._t.noValue}</span>`}</div></div>`;
  }

  _load(load, index, data) {
    const t = this._t;
    const imagined = !load.active && !["manual", "unavailable"].includes(load.reason);
    const state = imagined ? (load.run ? t.wouldRun : t.wouldRest) : load.run ? t.runs : t.rests;
    const reason = load.reason ? t.reasons[load.reason] : "";
    const details = [];
    if (load.kind === "variable" && load.run) details.push(`${t.target} ${this._power(load.target)}`);
    if (load.override_until) details.push(`${t.until} ${this._clock(load.override_until)}`);
    if (load.kind !== "job") {
      const done = hours(load.runtime, this._hass.language);
      const goal = load.min_runtime ? ` ${t.of} ${hours(load.min_runtime, this._hass.language)}` : "";
      details.push(`${t.today} ${done}${goal}`);
    }
    if (load.deadline) details.push(`${t.by} ${load.deadline}`);
    if (!load.run && load.next_start) details.push(`${t.from} ${this._clock(load.next_start)}`);
    const button = (step, label, icon, disabled) =>
      `<button data-do="move" data-id="${load.id}" data-value="${step}" data-key="move${step}${load.id}" aria-label="${label}: ${esc(load.name)}" ${disabled ? "disabled" : ""}><ha-icon icon="${icon}"></ha-icon></button>`;
    return `<div class="card">
      <div class="row">
        <div class="grow">
          <div class="name">${esc(load.name)}</div>
          <div class="state"><span class="dot ${load.run ? "on" : ""} ${imagined ? "shadow" : ""}"></span>
            <span>${state}${reason ? `<span class="muted"> · ${reason}</span>` : ""}</span></div>
        </div>
        <div class="num">${load.power === null ? "" : this._power(load.power)}</div>
        <div class="row" style="gap:0">
          ${button(-1, t.up, "mdi:chevron-up", index === 0)}
          ${button(1, t.down, "mdi:chevron-down", index === data.loads.length - 1)}
        </div>
      </div>
      ${details.length ? `<div class="muted" style="margin-top:4px">${details.join(" · ")}</div>` : ""}
      ${load.armed === null ? "" : `<button class="arm" data-do="arm" data-id="${load.id}" data-key="arm${load.id}" aria-pressed="${load.armed}">${load.armed ? t.armed : t.arm}</button>`}
      <div class="modes" role="group" aria-label="${esc(load.name)}">
        ${MODES.map((mode) => `<button data-do="mode" data-id="${load.id}" data-value="${mode}" data-key="${mode}${load.id}" aria-pressed="${load.mode === mode}">${t.modes[mode]}</button>`).join("")}
      </div>
    </div>`;
  }

  _limit(limit) {
    const t = this._t;
    const bar = usage(limit);
    const text = bar ? `${this._power(Math.max(limit.used, 0))} ${t.of} ${this._power(limit.max)}` : t.noValue;
    return `<div class="row"><div class="grow name">${esc(limit.name ?? t.mainLimit)}</div>
      <div class="num ${bar?.over ? "over-text" : ""}">${bar?.over ? "⚠ " : ""}${text}</div></div>
      ${bar ? `<div class="meter ${bar.over ? "over" : ""}"><div style="width:${bar.width}%"></div></div>` : ""}`;
  }

  _entry(entry, data) {
    const t = this._t;
    const name = data.loads.find((load) => load.id === entry.load)?.name ?? "";
    const what = { on: t.evOn, off: t.evOff, manual: t.evManual, start_failed: t.start_failed }[entry.event];
    const why = ["manual", "start_failed"].includes(entry.event) ? "" : ` · ${t.reasons[entry.reason]}`;
    const tag = entry.active || why === "" ? "" : ` (${t.shadowTag})`;
    return `<li><span class="muted num">${this._clock(entry.ts)}</span>
      <span class="grow">${esc(name)}: ${what}${tag}<span class="muted">${why}</span></span></li>`;
  }
}

if (!customElements.get("griddispatch-panel")) {
  customElements.define("griddispatch-panel", GridDispatchPanel);
}

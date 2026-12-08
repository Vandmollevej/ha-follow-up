import { messages } from "./messages.js";

const navigate = (url) => {
  history.pushState(null, "", url);
  window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
};
const node = (tag, text, props = {}) => {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  Object.assign(element, props);
  return element;
};

class FollowUpPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._routeChanged = () => this.load();
    this._leave = (event) => { if (this.dirty) { event.preventDefault(); event.returnValue = ""; } };
  }
  set hass(value) {
    this._hass = value;
    this.lang = value.language?.startsWith("da") ? "da" : "en";
    this.shadowRoot.querySelectorAll("ha-form,ha-selector,ha-automation-action,ha-automation-condition").forEach((el) => { el.hass = value; });
    if (!this.data && !this.loading && this.isConnected) this.load();
  }
  get hass() { return this._hass; }
  set panel(value) { this._panel = value; }
  set narrow(value) { this._narrow = value; }
  set route(value) { this._route = value; }
  t(key) { return messages[this.lang || "en"][key] || messages.en[key] || key; }
  n(value) { return new Intl.NumberFormat(this.hass?.locale?.language || this.hass?.language || "en").format(value); }
  date(value) { return new Intl.DateTimeFormat(this.hass?.locale?.language || this.hass?.language || "en", { dateStyle: "short", timeStyle: "medium", timeZone: this.hass.config.time_zone }).format(new Date(value * 1000)); }
  connectedCallback() {
    window.addEventListener("location-changed", this._routeChanged);
    window.addEventListener("popstate", this._routeChanged);
    window.addEventListener("beforeunload", this._leave);
    this.poll = setInterval(() => this.refreshStatus(), 5000);
    if (this.hass) this.load();
  }
  disconnectedCallback() {
    clearInterval(this.poll);
    window.removeEventListener("location-changed", this._routeChanged);
    window.removeEventListener("popstate", this._routeChanged);
    window.removeEventListener("beforeunload", this._leave);
  }
  async api(type, args = {}) { return this.hass.callWS({ type: `follow_up/${type}`, ...args }); }
  async load(force = false) {
    const id = new URLSearchParams(location.search).get("automation");
    if (!force && this.data && this.entityId === id) return;
    if (this.dirty && !window.confirm(this.t("unsaved"))) return;
    this.loading = true;
    this.entityId = id;
    this.error = "";
    try {
      await this.hass.loadFragmentTranslation?.("config");
      await this.hass.loadBackendTranslation?.("device_automation");
      this.data = await this.api("get");
      this.plan = id ? structuredClone(this.data.plans[id] || await this.api("propose", { entity_id: id })) : null;
      this.dirty = false;
      this.inspection = null;
    } catch (error) { this.error = this.t(error.message) === error.message ? this.t("error") : this.t(error.message); }
    finally { this.loading = false; this.render(); }
  }
  async refreshStatus() {
    if (!this.isConnected || !this.data || this.loading) return;
    try {
      const current = await this.api("get");
      this.data.runs = current.runs;
      this.data.incidents = current.incidents;
      if (this.shadowRoot.querySelector("#run-status")) this.renderStatus();
    } catch { /* The next poll retries; editing remains intact. */ }
  }
  button(label, handler, parent, kind = "") {
    const button = node("button", this.t(label));
    if (kind) button.className = kind;
    button.addEventListener("click", async () => {
      button.disabled = true;
      try { await handler(); } catch (error) {
        this.error = messages[this.lang]?.[error.message] || this.t("invalid");
        this.showMessage(this.error, true);
      } finally { button.disabled = false; }
    });
    parent.append(button);
    return button;
  }
  field(key, object, parent, type = "number", limits = {}) {
    const label = node("label");
    const input = node("input", undefined, { type, ...limits });
    if (type === "checkbox") input.checked = !!object[key];
    else input.value = object[key] ?? "";
    input.addEventListener("input", () => {
      object[key] = type === "checkbox" ? input.checked : type === "number" ? Number(input.value) : input.value;
      this.dirty = true;
    });
    label.className = type === "checkbox" ? "check" : "field";
    if (type === "checkbox") label.append(input, node("span", this.t(key)));
    else label.append(node("span", this.t(key)), input);
    parent.append(label);
  }
  showMessage(text, error = false) {
    const message = this.shadowRoot.querySelector("#message");
    if (message) { message.textContent = text; message.className = error ? "notice error" : "notice"; message.hidden = false; }
  }
  editor(key, checkpoint, parent) {
    const section = node("section");
    section.append(node("h3", this.t(key)));
    const nativeTag = key === "actions" ? "ha-automation-action" : "ha-automation-condition";
    if (customElements.get(nativeTag)) {
      const editor = node(nativeTag);
      editor.hass = this.hass;
      editor.root = true;
      editor.narrow = this._narrow || window.innerWidth < 600;
      editor.pathKey = `follow-up/${checkpoint.id}/${key}`;
      editor[key === "actions" ? "actions" : "conditions"] = checkpoint[key] || [];
      editor.addEventListener("value-changed", (event) => {
        event.stopPropagation();
        if (event.detail?.value !== undefined) { checkpoint[key] = event.detail.value; this.dirty = true; }
      });
      section.append(editor);
    } else if (customElements.get("ha-form")) {
      const form = node("ha-form");
      form.hass = this.hass;
      form.schema = [{ name: key, selector: { [key === "actions" ? "action" : "condition"]: {} } }];
      form.data = { [key]: checkpoint[key] || [] };
      form.computeLabel = () => "";
      form.addEventListener("value-changed", (event) => {
        event.stopPropagation();
        checkpoint[key] = event.detail.value[key] || [];
        this.dirty = true;
      });
      section.append(form);
    } else {
      section.append(node("p", this.t("unavailable")));
    }
    const details = node("details");
    details.append(node("summary", this.t("advanced")));
    const json = node("textarea", undefined, { value: JSON.stringify(checkpoint[key] || [], null, 2), rows: 7, spellcheck: false });
    json.setAttribute("aria-label", `${this.t(key)} JSON`);
    json.addEventListener("change", () => {
      try {
        const value = JSON.parse(json.value);
        if (!Array.isArray(value)) throw new Error("array_required");
        checkpoint[key] = value;
        this.dirty = true;
        json.setCustomValidity("");
        this.render();
      } catch { json.setCustomValidity(this.t("invalid")); json.reportValidity(); }
    });
    details.append(json);
    section.append(details);
    parent.append(section);
  }
  render() {
    this.shadowRoot.innerHTML = `<style>
      :host{display:block;color:var(--primary-text-color);background:var(--primary-background-color);min-height:100vh;font:var(--ha-font-size-m,14px)/1.5 var(--ha-font-family-body,Roboto,Arial,sans-serif)}
      *{box-sizing:border-box}header{position:sticky;top:0;z-index:2;display:flex;align-items:center;gap:16px;padding:12px 20px;background:var(--app-header-background-color,var(--primary-color));color:var(--app-header-text-color,#fff);box-shadow:0 2px 6px #0002}h1{font-size:20px;margin:0;font-weight:500;overflow-wrap:anywhere}h2{font-size:19px;margin:0 0 16px}h3{font-size:16px;margin:0 0 12px}main{max-width:1000px;margin:auto;padding:24px 20px 60px}nav,.toolbar{display:flex;flex-wrap:wrap;gap:10px;margin-bottom:20px}.card{background:var(--card-background-color,#fff);border:1px solid var(--divider-color,#ddd);border-radius:var(--ha-card-border-radius,12px);padding:24px;margin:16px 0}.notice{border-inline-start:4px solid var(--primary-color,#03a9f4);padding:12px 16px;background:var(--secondary-background-color,#f2f4f6);margin:16px 0}.error{border-color:var(--error-color,#db4437)}.muted,summary{color:var(--secondary-text-color,#666)}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:16px}.field{display:flex;flex-direction:column;gap:6px;margin:10px 0}.check{display:flex;align-items:flex-start;gap:10px;margin:16px 0}.check input{width:20px;height:20px;flex-shrink:0;accent-color:var(--primary-color,#03a9f4)}input,select,textarea{font:inherit;color:inherit;background:var(--card-background-color,#fff);border:1px solid var(--divider-color,#bbb);border-radius:6px;padding:10px;max-width:100%}input:not([type=checkbox]),select,textarea{width:100%}textarea{font-family:monospace;font-size:13px}button{font:inherit;min-height:42px;border:1px solid var(--divider-color,#ccc);border-radius:8px;padding:8px 16px;background:var(--card-background-color,#fff);color:var(--primary-color,#0077a8);cursor:pointer}button.primary{background:var(--primary-color,#0077a8);color:var(--text-primary-color,#fff);border-color:transparent}button.danger{color:var(--error-color,#b00020)}button:disabled{opacity:.5;cursor:default}button:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible{outline:2px solid var(--primary-color);outline-offset:3px}section{border-top:1px solid var(--divider-color,#ddd);padding-top:20px;margin-top:24px}details{margin-top:16px}summary{cursor:pointer}a{color:var(--primary-color,#0077a8)}.table{overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:start;padding:12px 8px;border-bottom:1px solid var(--divider-color,#ddd);overflow-wrap:anywhere}header button{background:transparent;color:inherit;border:0;padding:4px}.badge{display:inline-block;padding:3px 8px;border-radius:20px;background:var(--secondary-background-color,#eee)}p{overflow-wrap:anywhere}ha-form,ha-automation-action,ha-automation-condition{display:block;min-width:0}@media(max-width:600px){main{padding:16px 12px 40px}.card{padding:16px}header{padding:10px 12px}.toolbar button{flex:1 1 160px}}
    </style>`;
    const header = node("header");
    const menu = node("ha-menu-button"); menu.hass = this.hass; menu.narrow = this._narrow;
    header.append(menu);
    const automation = this.data?.automations.find((a) => a.entity_id === this.entityId);
    header.append(node("h1", this.entityId ? `Follow up: ${automation?.name || this.entityId}` : "Follow Up"));
    this.shadowRoot.append(header);
    const main = node("main");
    this.shadowRoot.append(main);
    const nav = node("nav");
    this.button("overview", () => { if (!this.dirty || window.confirm(this.t("unsaved"))) { this.dirty = false; navigate("/follow-up"); } }, nav);
    this.button("history", () => this.renderHistory(), nav);
    const configLink = node("a", this.t("configuration"), { href: "/config/integrations/integration/follow_up" });
    configLink.addEventListener("click", (event) => { event.preventDefault(); navigate(configLink.getAttribute("href")); });
    nav.append(configLink);
    main.append(nav);
    const message = node("div", this.error || "", { id: "message", hidden: !this.error });
    message.setAttribute("role", "status"); message.className = "notice error"; main.append(message);
    if (!this.data) { main.append(node("p", this.loading ? this.t("loading") : this.t("error"))); return; }
    if (!this.entityId) {
      main.append(node("h2", this.t("pick")), node("p", this.t("intro")));
      const select = node("select"); select.setAttribute("aria-label", this.t("pick"));
      select.append(node("option", this.t("pick"), { value: "" }));
      for (const automation of this.data.automations) select.append(node("option", automation.name, { value: automation.entity_id }));
      select.addEventListener("change", () => { if (select.value) navigate(`/follow-up?automation=${encodeURIComponent(select.value)}`); });
      main.append(select);
      for (const [id, plan] of Object.entries(this.data.plans)) {
        const card = node("article", undefined, { className: "card" });
        this.button(this.data.automations.find((a) => a.entity_id === id)?.name || id, () => navigate(`/follow-up?automation=${encodeURIComponent(id)}`), card);
        card.append(node("p", this.t(plan.needs_review ? "review" : plan.enabled ? "enabled" : "disabled")));
        main.append(card);
      }
      this.appendNotes(main);
      return;
    }
    if (!this.plan) return;
    if (this.plan.needs_review) main.append(node("p", this.t("review"), { className: "notice error" }));
    if (!this.data.plans[this.entityId] || !this.plan.enabled) main.append(node("p", this.t("draft"), { className: "notice" }));
    const settings = node("article", undefined, { className: "card" });
    this.field("enabled", this.plan, settings, "checkbox");
    const grid = node("div", undefined, { className: "grid" });
    for (const [key, min, max] of [["interval",5,86400],["attempts",1,1000],["settle_seconds",1,300]]) this.field(key, this.plan, grid, "number", { min, max, step: 1 });
    settings.append(grid);
    for (const key of ["watch_triggers", "stop_on_manual", "notify"]) this.field(key, this.plan, settings, "checkbox");
    this.field("notify_action", this.plan, settings, "text");
    main.append(settings, node("h2", `${this.t("followups")} (${this.n(this.plan.checkpoints.length)})`));
    this.plan.checkpoints.forEach((checkpoint, index) => {
      const card = node("article", undefined, { className: "card" });
      card.append(node("h2", `${this.n(index + 1)}. ${checkpoint.name}`));
      this.field("name", checkpoint, card, "text");
      const label = node("label", undefined, { className: "check" });
      const enabled = node("input", undefined, { type: "checkbox", checked: checkpoint.enabled });
      enabled.addEventListener("change", () => { checkpoint.enabled = enabled.checked; this.dirty = true; });
      label.append(enabled, node("span", this.t("enabled_step"))); card.append(label);
      for (const warning of checkpoint.warnings || []) card.append(node("p", this.t(`warning_${warning}`), { className: "notice" }));
      const timing = node("div", undefined, { className: "grid" });
      for (const key of ["delay", "guard_delay"]) this.field(key, checkpoint, timing, "number", { min: 0, max: 604800, step: 1 });
      card.append(timing);
      for (const key of ["guards", "checks", "actions"]) this.editor(key, checkpoint, card);
      if (checkpoint.source) card.append(node("p", `${this.t("source")}: ${checkpoint.source}`, { className: "muted" }));
      if (this.inspection) {
        const checked = this.inspection.find((item) => item.id === checkpoint.id);
        if (checked) card.append(node("p", `${this.t(checked.guards ? "allowed" : "blocked")} · ${this.t(checked.checks ? "matches" : "missing")}`, { className: "notice" }));
      }
      this.button("remove", () => { this.plan.checkpoints.splice(index, 1); this.dirty = true; this.render(); }, card, "danger");
      main.append(card);
    });
    const toolbar = node("div", undefined, { className: "toolbar" });
    this.button("add", () => { this.plan.checkpoints.push({ id: `step-${crypto.randomUUID()}`, name: this.t("title"), enabled: false, delay: 0, guard_delay: 0, guards: [], checks: [], actions: [], warnings: [] }); this.dirty = true; this.render(); }, toolbar);
    this.button("save", async () => { await this.api("save", { entity_id: this.entityId, plan: this.plan }); this.dirty = false; await this.load(true); this.showMessage(this.t("saved")); }, toolbar, "primary");
    this.button("inspect", async () => { this.inspection = await this.api("inspect", { entity_id: this.entityId, plan: this.plan }); this.render(); }, toolbar);
    this.button("generate", async () => { if (!window.confirm(this.t("regenerateConfirm"))) return; this.plan = await this.api("propose", { entity_id: this.entityId }); this.dirty = true; this.render(); }, toolbar);
    this.button("cancel", async () => { await this.api("cancel", { entity_id: this.entityId }); await this.refreshStatus(); }, toolbar);
    this.button("delete", async () => { if (!window.confirm(this.t("deleteConfirm"))) return; await this.api("delete", { entity_id: this.entityId }); this.dirty = false; navigate("/follow-up"); }, toolbar, "danger");
    main.append(toolbar, node("div", undefined, { id: "run-status", className: "card" }));
    this.renderStatus();
    this.appendNotes(main);
  }
  appendNotes(parent) {
    const notes = node("details"); notes.append(node("summary", this.t("localOnly")));
    for (const key of ["timing", "catchup", "manual", "physical"]) notes.append(node("p", this.t(key), { className: "muted" }));
    parent.append(notes);
  }
  renderStatus() {
    const parent = this.shadowRoot.querySelector("#run-status"); if (!parent) return;
    parent.replaceChildren(node("h2", this.t("status")));
    for (const run of Object.values(this.data.runs).filter((run) => run.entity_id === this.entityId)) parent.append(node("p", `${run.checkpoint_id}: ${this.t(run.status)} · ${this.t("count")}: ${this.n(run.attempts)}`));
  }
  renderHistory() {
    const main = this.shadowRoot.querySelector("main");
    main.querySelector("#history")?.remove();
    const section = node("section", undefined, { id: "history", className: "card" });
    section.append(node("h2", this.t("history")));
    const incidents = this.data.incidents.filter((item) => !this.entityId || item.entity_id === this.entityId).slice().reverse();
    if (!incidents.length) section.append(node("p", this.t("empty")));
    const wrapper = node("div", undefined, { className: "table" });
    const table = node("table"), head = node("thead"), row = node("tr");
    for (const key of ["at", "automation", "result", "count", "reason"]) row.append(node("th", this.t(key)));
    head.append(row); table.append(head);
    const body = node("tbody");
    for (const incident of incidents) {
      const row = node("tr");
      const name = this.data.automations.find((item) => item.entity_id === incident.entity_id)?.name || incident.entity_id;
      for (const value of [this.date(incident.time), `${name} / ${incident.checkpoint_id}`, this.t(incident.status), this.n(incident.attempts), this.t(incident.reason)]) row.append(node("td", value));
      body.append(row);
      if (incident.history?.length) {
        const detailRow = node("tr"), cell = node("td", undefined, { colSpan: 5 });
        const details = node("details"); details.append(node("summary", this.t("history")));
        for (const event of incident.history) details.append(node("p", `${this.date(event.time)} · ${this.t(event.result)} · ${this.t("count")}: ${this.n(event.attempt)}${event.error ? ` · ${event.error}` : ""}`));
        cell.append(details); detailRow.append(cell); body.append(detailRow);
      }
    }
    table.append(body); wrapper.append(table); section.append(wrapper); main.append(section); section.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}
if (!customElements.get("follow-up-panel")) customElements.define("follow-up-panel", FollowUpPanel);

// HA has no public automation-menu extension API. Keep this small and bounded;
// the independent sidebar and integration page work if HA changes these menus.
function installMenu(tag, picker = false) {
  customElements.whenDefined(tag).then(() => {
    const prototype = customElements.get(tag).prototype;
    if (prototype.__followUpMenu) return;
    prototype.__followUpMenu = true;
    const original = prototype.updated;
    prototype.updated = function (changed) {
      original?.call(this, changed);
      if (!this.hass?.user?.is_admin) return;
      const menu = this.shadowRoot?.querySelector(picker ? "#overflow-menu" : 'ha-dropdown[slot="toolbar-icon"]');
      if (!menu || menu.querySelector('[data-follow-up="true"]')) return;
      const item = document.createElement("ha-dropdown-item");
      item.value = "follow-up"; item.setAttribute("value", "follow-up"); item.dataset.followUp = "true"; item.textContent = "Follow up";
      const target = () => {
        if (picker) return this._overflowAutomation?.entity_id;
        if (this.entityId) return this.entityId;
        const id = this.automationId || this.config?.id;
        return Object.values(this.hass.states).find((state) => state.entity_id.startsWith("automation.") && state.attributes.id === id)?.entity_id;
      };
      const open = (event) => {
        const selected = event.type === "click" || event.detail?.item?.value === "follow-up";
        if (!selected) return;
        event.stopImmediatePropagation();
        const id = target();
        menu.open = false;
        navigate(id ? `/follow-up?automation=${encodeURIComponent(id)}` : "/follow-up");
      };
      item.addEventListener("click", open);
      menu.addEventListener("wa-select", open, true);
      menu.append(item);
    };
    // Install on an already rendered element without recursively scanning on each state change.
    const visit = (root) => {
      for (const element of root.querySelectorAll("*")) {
        if (element.localName === tag) element.requestUpdate();
        if (element.shadowRoot) visit(element.shadowRoot);
      }
    };
    visit(document);
  });
}
installMenu("ha-automation-editor");
installMenu("ha-automation-picker", true);

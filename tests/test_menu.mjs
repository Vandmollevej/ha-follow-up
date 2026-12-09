// Local DOM regression tests. No real Home Assistant or household devices.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import test from "node:test";

const require = createRequire(process.env.FOLLOW_UP_TEST_PACKAGE || import.meta.url);
const { JSDOM } = require("jsdom");
const source = await readFile(new URL("../custom_components/follow_up/frontend/menu.js", import.meta.url), "utf8");
let index = 0;

test("release and frontend cache versions stay in sync", async () => {
  const manifest = JSON.parse(await readFile(new URL("../custom_components/follow_up/manifest.json", import.meta.url), "utf8"));
  const constants = await readFile(new URL("../custom_components/follow_up/const.py", import.meta.url), "utf8");
  const panel = await readFile(new URL("../custom_components/follow_up/frontend/follow-up.js", import.meta.url), "utf8");
  assert.ok(constants.includes(`VERSION = "${manifest.version}"`));
  assert.ok(source.includes(`MENU_VERSION = "${manifest.version}"`));
  assert.ok(panel.includes(`./menu.js?v=${manifest.version}`));
});

async function fixture({ menuTag = "ha-md-menu", picker = true, admin = true, legacy = false } = {}) {
  const dom = new JSDOM("<!doctype html><body><home-assistant></home-assistant></body>", { url: "http://ha.test/config/automation/dashboard" });
  for (const key of ["window", "document", "customElements", "HTMLElement", "CustomEvent"]) globalThis[key] = dom.window[key];
  class Host extends HTMLElement {
    constructor() { super(); this.attachShadow({ mode: "open" }); this.nativeUpdates = 0; }
    updated() { this.nativeUpdates++; }
    requestUpdate() { this.updated(new Map()); }
  }
  customElements.define("ha-automation-picker", class extends Host {});
  customElements.define("ha-automation-editor", class extends Host {});
  const ha = document.querySelector("home-assistant"); ha.attachShadow({ mode: "open" });
  const host = document.createElement(picker ? "ha-automation-picker" : "ha-automation-editor");
  host.hass = { user: { is_admin: admin }, states: {
    "automation.other": { entity_id: "automation.other", attributes: {} },
    "automation.garden": { entity_id: "automation.garden", attributes: { id: "garden-config" } },
  } };
  if (picker) host._overflowAutomation = host.hass.states["automation.garden"];
  else host.automationId = "garden-config";
  const menu = document.createElement(menuTag);
  if (picker) menu.id = "overflow-menu"; else menu.slot = "toolbar-icon";
  const nativeItem = document.createElement("button"); nativeItem.textContent = "Run actions"; menu.append(nativeItem);
  if (legacy) {
    const old = document.createElement("ha-dropdown-item"); old.dataset.followUp = "true"; old.textContent = "Follow up"; menu.append(old);
    Object.getPrototypeOf(host).__followUpMenu = true;
  }
  host.shadowRoot.append(menu); ha.shadowRoot.append(host);
  let navigations = 0; window.addEventListener("location-changed", () => navigations++);
  const module = await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}#${index++}`);
  await Promise.all(module.installAutomationMenus());
  return { dom, host, menu, module, nativeItem, navigations: () => navigations,
    item: () => menu.querySelector('[data-follow-up="true"]') };
}

for (const [menuTag, itemTag, picker] of [
  ["ha-md-menu", "ha-md-menu-item", true],
  ["ha-dropdown", "ha-dropdown-item", true],
  ["ha-button-menu", "ha-list-item", false],
  ["ha-dropdown", "ha-dropdown-item", false],
]) {
  test(`native ${menuTag} item is visible and opens the selected automation`, async () => {
    const f = await fixture({ menuTag, picker });
    assert.equal(f.item()?.localName, itemTag);
    assert.equal(f.item().textContent, "Follow up");
    if (menuTag === "ha-md-menu") assert.equal(f.item().querySelector('[slot="headline"]').textContent, "Follow up");
    f.item().dispatchEvent(new f.dom.window.MouseEvent("click", { bubbles: true }));
    assert.equal(f.dom.window.location.pathname, "/follow-up");
    assert.equal(new URLSearchParams(f.dom.window.location.search).get("automation"), "automation.garden");
    assert.equal(f.navigations(), 1);
    assert.equal(f.nativeItem.isConnected, true);
    f.dom.window.close();
  });
}

test("MD keyboard selection uses clickAction and does not navigate twice", async () => {
  const f = await fixture();
  assert.equal(typeof f.item().clickAction, "function");
  f.item().clickAction(f.item()); f.item().clickAction(f.item());
  assert.equal(f.navigations(), 1);
  f.dom.window.close();
});

test("dropdown keyboard selection does not reach HA's unrelated action handler", async () => {
  const f = await fixture({ menuTag: "ha-dropdown" });
  let unrelated = 0; f.host.addEventListener("wa-select", () => unrelated++);
  f.item().dispatchEvent(new f.dom.window.CustomEvent("wa-select", { bubbles: true, detail: { item: f.item() } }));
  assert.equal(f.navigations(), 1); assert.equal(unrelated, 0);
  f.dom.window.close();
});

test("late-loaded module finds an existing picker inside HA shadow roots", async () => {
  const f = await fixture();
  assert.ok(f.item()); assert.ok(f.host.nativeUpdates > 0);
  for (let i = 0; i < 20; i++) f.host.requestUpdate();
  await Promise.all(f.module.installAutomationMenus());
  assert.equal(f.menu.querySelectorAll('[data-follow-up="true"]').length, 1);
  assert.ok(f.host.nativeUpdates >= 21);
  f.dom.window.close();
});

test("upgrade replaces the old incompatible item but preserves native entries", async () => {
  const f = await fixture({ legacy: true });
  assert.equal(f.item().localName, "ha-md-menu-item");
  assert.equal(f.item().dataset.followUpVersion, f.module.MENU_VERSION);
  assert.equal(f.menu.children.length, 2);
  assert.equal(f.nativeItem.isConnected, true);
  f.dom.window.close();
});

test("rerendered native menus receive one fresh entry", async () => {
  const f = await fixture();
  const replacement = document.createElement("ha-md-menu"); replacement.id = "overflow-menu";
  f.menu.replaceWith(replacement); f.host.requestUpdate();
  assert.equal(replacement.querySelectorAll("ha-md-menu-item").length, 1);
  f.dom.window.close();
});

test("non-administrators do not receive a management menu entry", async () => {
  const f = await fixture({ admin: false });
  assert.equal(f.item(), null);
  f.dom.window.close();
});

test("an unsaved editor opens the picker and never selects an unrelated automation", async () => {
  const f = await fixture({ menuTag: "ha-button-menu", picker: false });
  f.host.automationId = null;
  f.item().dispatchEvent(new f.dom.window.MouseEvent("click", { bubbles: true }));
  assert.equal(f.dom.window.location.pathname, "/follow-up");
  assert.equal(f.dom.window.location.search, "");
  f.dom.window.close();
});

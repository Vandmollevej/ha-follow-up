import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import test from "node:test";
const require = createRequire(process.env.FOLLOW_UP_TEST_PACKAGE || import.meta.url);
const { JSDOM } = require("jsdom");
const root = new URL("../custom_components/follow_up/frontend/", import.meta.url);
const dataModule = (source) => `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
let counter = 0;
async function fixture(language = "en") {
  const dom = new JSDOM("<!doctype html><body></body>", { url: "http://ha.test/follow-up?automation=automation.hall" });
  for (const key of ["window", "document", "customElements", "HTMLElement", "CustomEvent", "location", "history"]) globalThis[key] = dom.window[key];
  let source = await readFile(new URL("follow-up.js", root), "utf8");
  for (const module of ["messages", "menu", "summary"]) source = source.replace(new RegExp(`"\\./${module}\\.js\\?v=[^"]+"`), JSON.stringify(dataModule(await readFile(new URL(`${module}.js`, root), "utf8"))));
  await import(`${dataModule(source)}#${counter++}`);
  const plan = { enabled: false, interval: 120, attempts: 60, notify: true, checkpoints: [{ id: "step-1", name: "action/0/choose/4/12", enabled: true, source: "action/0/choose/4/12", delay: 28800, guard_delay: 0, guards: [{ condition: "trigger", id: "evening" }], checks: [{ condition: "state", entity_id: "light.hall", state: "off" }], actions: [{ action: "light.turn_off", target: { entity_id: "light.hall" } }] }] };
  const panel = document.createElement("follow-up-panel");
  panel.hass = { language, locale: { language }, config: { time_zone: "Europe/Copenhagen" }, states: { "light.hall": { attributes: { friendly_name: "Hall light" } } } };
  panel.entityId = "automation.hall"; panel.plan = structuredClone(plan);
  panel.data = { automations: [{ entity_id: panel.entityId, name: "Hall", triggers: [{ trigger: "time", at: "22:00:00", id: "evening" }] }], plans: {}, runs: {}, incidents: [] };
  document.body.append(panel); panel.render();
  return { dom, panel, plan, close() { panel.remove(); dom.window.close(); } };
}
test("default screen hides technical paths and native editors but explains the device outcome", async () => {
  const f = await fixture(); const root = f.panel.shadowRoot;
  assert.match(root.textContent, /Turn off: Hall light/);
  assert.match(root.textContent, /Hall light: Off/);
  assert.doesNotMatch(root.textContent, /action\/0\/choose|28800|Missing trigger/);
  assert.equal(root.querySelectorAll("ha-automation-condition,ha-automation-action,textarea").length, 0);
  assert.deepEqual(f.panel.plan.checkpoints, f.plan.checkpoints, "presentation must not rewrite saved rules");
  f.close();
});
test("opening details supplies actual source trigger IDs to native editors", async () => {
  const f = await fixture();
  const details = [...f.panel.shadowRoot.querySelectorAll("details")].find((item) => item.querySelector("summary")?.textContent === "Adjust this follow-up");
  details.open = true; details.dispatchEvent(new f.dom.window.Event("toggle"));
  assert.match(details.textContent, /Started by Time 22:00/);
  let context;
  const request = new f.dom.window.Event("context-request", { bubbles: true, composed: true });
  request.context = "automationTriggers"; request.callback = (value) => { context = value; };
  details.dispatchEvent(request);
  assert.equal(context.options[0].id, "evening");
  assert.equal(context.select({}, ["evening"]), false, "source automation is never mutated");
  const wait = [...details.querySelectorAll("input")].find((input) => input.getAttribute("aria-label") === "Wait after the automation starts");
  assert.equal(wait.value, "8"); wait.value = "9"; wait.dispatchEvent(new f.dom.window.Event("input"));
  assert.equal(f.panel.plan.checkpoints[0].delay, 32400);
  f.close();
});
test("failure mode is explicit, defaults to repeat and preserves checkpoints when changed", async () => {
  const f = await fixture("da");
  const mode = f.panel.shadowRoot.querySelector('select[aria-label="Hvis resultatet mangler"]');
  assert.equal(mode.value, "repeat"); mode.value = "restore"; mode.dispatchEvent(new f.dom.window.Event("change"));
  assert.equal(f.panel.plan.on_failure, "restore");
  assert.match(f.panel.shadowRoot.textContent, /Gendan de berørte enheders gemte tilstand/);
  assert.deepEqual(f.panel.plan.checkpoints, f.plan.checkpoints);
  f.close();
});

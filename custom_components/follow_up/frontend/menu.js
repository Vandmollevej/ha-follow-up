// HA's automation menus do not have a public extension API. Keep the compatibility
// layer separate from the panel, and use each menu's own native item contract.
export const MENU_VERSION = "0.1.1";

const ITEM_TAGS = {
  "ha-dropdown": "ha-dropdown-item",
  "ha-md-menu": "ha-md-menu-item",
  "ha-button-menu": "ha-list-item",
};

function automationTarget(host, picker) {
  if (picker) return host._overflowAutomation?.entity_id || host._overflowMenu?.anchorElement?.automation?.entity_id;
  if (host.entityId || host.currentEntityId) return host.entityId || host.currentEntityId;
  const id = host.automationId || host.config?.id || host._config?.id;
  if (!id) return undefined;
  return Object.values(host.hass?.states || {}).find((state) =>
    state.entity_id.startsWith("automation.") && state.attributes.id === id
  )?.entity_id;
}

function addMenuItem(host, picker) {
  const menu = host.shadowRoot?.querySelector(picker ? "#overflow-menu" : [
    'ha-dropdown[slot="toolbar-icon"]',
    'ha-button-menu[slot="toolbar-icon"]',
    'ha-md-menu[slot="toolbar-icon"]',
  ].join(","));
  if (!menu) return;
  const existing = menu.querySelector('[data-follow-up="true"]');
  if (!host.hass?.user?.is_admin) {
    existing?.remove();
    return;
  }
  const itemTag = ITEM_TAGS[menu.localName];
  if (!itemTag) return;
  if (existing?.localName === itemTag && existing.dataset.followUpVersion === MENU_VERSION) return;
  // An old module may already have injected an incompatible item. Only replace
  // our own marked item; never remove Home Assistant's menu entries.
  existing?.remove();
  const item = document.createElement(itemTag);
  item.value = "follow-up";
  item.setAttribute("value", "follow-up");
  item.dataset.followUp = "true";
  item.dataset.followUpVersion = MENU_VERSION;
  if (menu.localName === "ha-md-menu") {
    const headline = document.createElement("div");
    headline.slot = "headline";
    headline.textContent = "Follow up";
    item.append(headline);
  } else {
    item.textContent = "Follow up";
  }

  const open = (event) => {
    event?.stopImmediatePropagation?.();
    event?.preventDefault?.();
    const id = automationTarget(host, picker);
    const url = id ? `/follow-up?automation=${encodeURIComponent(id)}` : "/follow-up";
    // MD menus invoke clickAction on selection/close. Pointer and keyboard
    // events must not navigate twice, including when an older module is loaded.
    if (`${window.location.pathname}${window.location.search}` === url) return;
    menu.open = false;
    window.history.pushState(null, "", url);
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
  };
  item.addEventListener("click", open);
  if (menu.localName === "ha-md-menu") item.clickAction = () => open();
  if (menu.localName === "ha-dropdown") {
    menu.addEventListener("wa-select", (event) => {
      if (event.detail?.item === item) open(event);
    }, true);
  }
  menu.append(item);
}

function installMenu(tag, picker) {
  return customElements.whenDefined(tag).then(() => {
    const prototype = customElements.get(tag).prototype;
    if (prototype.__followUpMenuVersion === MENU_VERSION) return;
    prototype.__followUpMenu = true;
    prototype.__followUpMenuVersion = MENU_VERSION;
    const original = prototype.updated;
    prototype.updated = function (changed) {
      original?.call(this, changed);
      addMenuItem(this, picker);
    };
    const visit = (root) => {
      for (const element of root.querySelectorAll("*")) {
        if (element.localName === tag) element.requestUpdate?.();
        if (element.shadowRoot) visit(element.shadowRoot);
      }
    };
    visit(document);
  });
}

export function installAutomationMenus() {
  // Do not wait for both classes: a phone may only ever load the picker or editor.
  return [installMenu("ha-automation-editor", false), installMenu("ha-automation-picker", true)];
}

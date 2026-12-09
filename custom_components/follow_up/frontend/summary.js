// Presentation only: never rewrite the saved conditions or recovery actions.
const list = (value) => value == null ? [] : Array.isArray(value) ? value : [value];
export const isGeneratedName = (name) => !name || /^action\/\d+(?:\/.*)?$/.test(name);

export function describePlan(hass, t, locale, triggers = []) {
  const join = (items, type = "conjunction") => new Intl.ListFormat(locale, { style: "long", type }).format(items);
  const entity = (id) => hass.states?.[id]?.attributes?.friendly_name || id;
  const number = (value) => typeof value === "number" ? new Intl.NumberFormat(locale).format(value) : entity(value);
  const value = (state) => t(`state_${state}`) === `state_${state}` ? String(state) : t(`state_${state}`);
  const duration = (seconds) => {
    const unit = seconds && seconds % 3600 === 0 ? "hour" : seconds && seconds % 60 === 0 ? "minute" : "second";
    return new Intl.NumberFormat(locale, { style: "unit", unit, unitDisplay: "long", maximumFractionDigits: 3 }).format(seconds / ({ hour: 3600, minute: 60, second: 1 }[unit]));
  };
  const triggerList = [];
  const flatten = (items) => list(items).forEach((item) => item?.triggers ? flatten(item.triggers) : item && triggerList.push(item));
  flatten(triggers);
  const triggerName = (trigger, index) => {
    if (trigger.alias) return trigger.alias;
    const kind = trigger.trigger || trigger.platform;
    if (kind === "time" && typeof trigger.at === "string" && /^\d{2}:\d{2}/.test(trigger.at)) return `${t("at")} ${trigger.at.slice(0, 5)}`;
    if (kind === "sun") return `${t(`sun_${trigger.event}`)}${trigger.offset ? ` (${trigger.offset})` : ""}`;
    if (kind === "state" && trigger.entity_id) return `${join(list(trigger.entity_id).map(entity))}${trigger.to !== undefined ? `: ${value(trigger.to)}` : ` — ${t("state_changed")}`}`;
    return `${t("trigger")} ${new Intl.NumberFormat(locale).format(index + 1)}`;
  };
  const options = triggerList.map((trigger, index) => ({ id: String(trigger.id ?? index), trigger, index, draft: false, duplicate: false }));
  const condition = (item) => {
    if (typeof item === "string") return t("template_condition");
    if (!item) return t("condition_details");
    if (item.alias) return item.alias;
    if (["and", "or", "not"].includes(item.condition)) {
      const description = join(list(item.conditions).map(condition), item.condition === "or" ? "disjunction" : "conjunction");
      return item.condition === "not" ? `${t("not")}: (${description})` : `(${description})`;
    }
    if (item.condition === "trigger") return `${t("started_by")} ${join(list(item.id).map((id) => {
      const matches = options.filter((option) => option.id === String(id));
      return matches.length ? join(matches.map((option) => triggerName(option.trigger, option.index)), "disjunction") : `${t("unknown_trigger")} (${id})`;
    }), "disjunction")}`;
    const targets = join(list(item.entity_id).map(entity));
    if (item.condition === "state") return `${targets}: ${value(item.state)}${item.for ? ` (${t("for_duration")} ${duration(durationSeconds(item.for))})` : ""}`;
    if (item.condition === "numeric_state") return `${targets}${item.attribute ? ` (${item.attribute})` : ""}${item.above !== undefined ? ` > ${number(item.above)}` : ""}${item.below !== undefined ? ` < ${number(item.below)}` : ""}`;
    return t("condition_details");
  };
  const action = (item) => {
    if (item?.alias) return item.alias;
    const service = item?.action || item?.service || `${item?.domain}.${item?.type}`;
    const [domain, verb] = service.split(".");
    const translated = t(`verb_${verb}`);
    const label = translated === `verb_${verb}` ? (hass.services?.[domain]?.[verb]?.name || t("repeat_action")) : translated;
    const targets = list(item?.target?.entity_id || item?.data?.entity_id || item?.entity_id).map(entity);
    return targets.length ? `${label}: ${join(targets)}` : label;
  };
  const title = (checkpoint) => !isGeneratedName(checkpoint.name) ? checkpoint.name : join(list(checkpoint.actions).map(action)) || t("title");
  return { condition, action, title, duration, options, triggerName, join };
}

export function durationSeconds(value) {
  if (typeof value === "number") return value;
  if (typeof value === "string" && /^\d+:\d+:\d+(\.\d+)?$/.test(value)) {
    const [h, m, s] = value.split(":").map(Number); return h * 3600 + m * 60 + s;
  }
  if (value && typeof value === "object") return Object.entries(value).reduce((sum, [unit, amount]) => sum + Number(amount) * ({ days: 86400, hours: 3600, minutes: 60, seconds: 1, milliseconds: 0.001 }[unit] || 0), 0);
  return 0;
}

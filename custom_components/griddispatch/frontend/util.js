// Helpers without DOM access, tested in tests/js.

export const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

export function power(watts, language) {
  if (watts === null || watts === undefined) return null;
  const kilo = Math.abs(watts) >= 1000;
  const digits = kilo ? 1 : 0;
  const text = (kilo ? watts / 1000 : watts).toLocaleString(language, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  return `${text.replace(/^-0$/, "0")} ${kilo ? "kW" : "W"}`;
}

export function hours(seconds, language) {
  return `${(seconds / 3600).toLocaleString(language, { maximumFractionDigits: 1 })} h`;
}

export function clock(seconds, language, timeZone) {
  return new Date(seconds * 1000).toLocaleTimeString(language, {
    hour: "2-digit",
    minute: "2-digit",
    timeZone,
  });
}

/** Share of a limit that is used, as percent of the bar, and whether it is exceeded. */
export function usage(limit) {
  if (limit.used === null || limit.used === undefined || !limit.max) return null;
  const share = (limit.used / limit.max) * 100;
  return { width: Math.min(Math.max(share, 0), 100), over: share > 100 };
}

/** New priorities after moving one load; only the ones that change. */
export function move(loads, id, step) {
  const from = loads.findIndex((load) => load.id === id);
  const to = from + step;
  if (from < 0 || to < 0 || to >= loads.length) return [];
  const order = [...loads];
  order.splice(to, 0, order.splice(from, 1)[0]);
  let values = loads.map((load) => load.priority);
  if (new Set(values).size < values.length) {
    const gap = Math.max(1, Math.floor(100 / (loads.length + 1)));
    values = loads.map((_, index) => Math.min(100, (index + 1) * gap));
  }
  return order
    .map((load, index) => ({ load, priority: values[index] }))
    .filter(({ load, priority }) => load.priority !== priority);
}

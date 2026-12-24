// Texts of the panel. Reasons and modes match translations/*.json.
const EN = {
  title: "GridDispatch", surplus: "Surplus", managed: "Controlled loads", remaining: "Unused",
  grid: "Grid", import: "import", export: "export", pv: "PV", noValue: "no value", loads: "Loads", limits: "Limits",
  log: "Latest decisions", automatic: "Automatic control", masterOff: "Automatic control is off. Nothing is switched.",
  settings: "Settings", menu: "Menu", up: "Higher priority", down: "Lower priority",
  noLoads: "No loads yet. Add the first one in the settings of the integration.", noLog: "Nothing decided yet.",
  wouldRun: "Would run", wouldRest: "Would be off", runs: "On", rests: "Off", target: "target", today: "Runtime",
  of: "of", by: "done by", from: "from", until: "until", arm: "Arm", armed: "Armed", mainLimit: "Grid connection",
  shadowHint: "In shadow mode nothing is switched. Choose Automatic once the decisions look right.",
  start_failed: "did not start", evOn: "on", evOff: "off", evManual: "switched by hand", shadowTag: "shadow",
  loading: "Loading …", failed: "The integration is not loaded.", callFailed: "Could not save.",
  "reasons": {"forced_on": "Set to on", "surplus": "Running on surplus", "price": "Price is low", "catch_up": "Has to finish in time", "planned_slot": "Cheapest time", "job_running": "Program running", "min_on": "Minimum time on", "stopping": "Surplus missing, about to stop", "forced_off": "Set to off", "waiting_surplus": "Waiting for surplus", "confirming": "Surplus there, about to start", "waiting_slot": "Waiting for the cheapest time", "min_off": "Minimum time off", "limit": "Limit reached", "not_ready": "Not ready", "no_data": "Measurement missing", "manual": "Switched by hand", "unavailable": "Device unavailable"}, "modes": {"shadow": "Shadow", "auto": "Automatic", "on": "On", "off": "Off"},
};
const DE = {
  title: "GridDispatch", surplus: "Überschuss", managed: "Gesteuerte Geräte", remaining: "Ungenutzt",
  grid: "Netz", import: "Bezug", export: "Einspeisung", pv: "PV", noValue: "kein Wert", loads: "Geräte", limits: "Limits",
  log: "Letzte Entscheidungen", automatic: "Automatische Steuerung", masterOff: "Die automatische Steuerung ist aus. Es wird nichts geschaltet.",
  settings: "Einstellungen", menu: "Menü", up: "Höhere Priorität", down: "Niedrigere Priorität",
  noLoads: "Noch keine Geräte. Das erste fügst du in den Einstellungen der Integration hinzu.", noLog: "Noch keine Entscheidung.",
  wouldRun: "Würde laufen", wouldRest: "Wäre aus", runs: "Ein", rests: "Aus", target: "Soll", today: "Laufzeit",
  of: "von", by: "fertig bis", from: "ab", until: "bis", arm: "Vormerken", armed: "Vorgemerkt", mainLimit: "Hausanschluss",
  shadowHint: "Im Schattenmodus wird nichts geschaltet. Wähle Automatik, sobald die Entscheidungen passen.",
  start_failed: "ist nicht gestartet", evOn: "ein", evOff: "aus", evManual: "von Hand geschaltet", shadowTag: "Schatten",
  loading: "Lädt …", failed: "Die Integration ist nicht geladen.", callFailed: "Konnte nicht gespeichert werden.",
  "reasons": {"forced_on": "Fest eingeschaltet", "surplus": "Läuft mit Überschuss", "price": "Strom ist günstig", "catch_up": "Muss rechtzeitig fertig werden", "planned_slot": "Günstigste Zeit", "job_running": "Programm läuft", "min_on": "Mindestlaufzeit", "stopping": "Überschuss fehlt, stoppt bald", "forced_off": "Fest ausgeschaltet", "waiting_surplus": "Wartet auf Überschuss", "confirming": "Überschuss da, startet gleich", "waiting_slot": "Wartet auf die günstigste Zeit", "min_off": "Mindestpause", "limit": "Limit erreicht", "not_ready": "Nicht bereit", "no_data": "Messwert fehlt", "manual": "Von Hand geschaltet", "unavailable": "Gerät nicht erreichbar"}, "modes": {"shadow": "Schatten", "auto": "Automatik", "on": "Ein", "off": "Aus"},
};

export const texts = (language) => (String(language || "").startsWith("de") ? DE : EN);

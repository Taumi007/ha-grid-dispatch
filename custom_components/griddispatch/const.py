"""Constants."""

DOMAIN = "griddispatch"
NAME = "GridDispatch"

SUBENTRY_LOAD = "load"
SUBENTRY_LIMIT = "limit"
SUBENTRY_BATTERY = "battery"

# House
CONF_GRID_POWER = "grid_power"
CONF_GRID_INVERT = "grid_invert"
CONF_GRID_IMPORT = "grid_import"
CONF_GRID_EXPORT = "grid_export"
CONF_PV_POWER = "pv_power"
CONF_PRICE = "price"
CONF_MAX_IMPORT = "max_import"
CONF_VOLTAGE = "voltage"
CONF_ON_DELAY = "on_delay"
CONF_OFF_DELAY = "off_delay"
CONF_START_MARGIN = "start_margin"
CONF_TOLERANCE = "import_tolerance"
CONF_OVERRIDE = "override_minutes"

HOUSE_DEFAULTS = {
    CONF_GRID_INVERT: False,
    CONF_VOLTAGE: 230,
    CONF_ON_DELAY: 60,
    CONF_OFF_DELAY: 180,
    CONF_START_MARGIN: 100,
    CONF_TOLERANCE: 100,
    CONF_OVERRIDE: 120,
}

# Loads
CONF_KIND = "kind"
CONF_CONTROL = "control"
CONF_ENABLE = "enable"
CONF_READY = "ready"
CONF_RUNNING = "running"
CONF_POWER = "power"
CONF_NOMINAL = "nominal_power"
CONF_MIN = "minimum"
CONF_MAX = "maximum"
CONF_STEP = "step"
CONF_PHASES = "phases"
CONF_PRIORITY = "priority"
CONF_SHARE = "surplus_share"
CONF_MAX_PRICE = "max_price"
CONF_MIN_ON = "min_on"
CONF_MIN_OFF = "min_off"
CONF_MIN_RUNTIME = "min_runtime"
CONF_DURATION = "duration"
CONF_DEADLINE = "deadline"
CONF_BY_PRICE = "plan_by_price"
CONF_LIMITS = "limits"

# Limits
CONF_SENSOR = "sensor"
CONF_CURRENT = "max_current"
CONF_MARGIN = "margin"

# Batteries
CONF_BATTERY_POWER = "battery_power"
CONF_BATTERY_INVERT = "battery_invert"
CONF_SOC = "soc"
CONF_PRIORITY_SOC = "priority_soc"
CONF_MAX_CHARGE = "max_charge"

GRID_LIMIT = "grid"
INTERVAL_SECONDS = 10

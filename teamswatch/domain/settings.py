"""Settings: defaults, cleaning of whatever is in config.json, and validation of user input."""
import math
import re

DEFAULTS = {
    "alert_direct": True,
    "alert_mention": True,
    "alert_group": False,
    "alert_meeting": False,
    "alert_other": False,
    "alert_chat": True,            # macOS / Linux: Teams messages whose chat type is unknown
    # Linux: a notification is from Teams when its app name or text contains one of these (comma separated)
    "teams_app_words": "teams-for-linux, microsoft teams, teams.microsoft.com, teams.cloud.microsoft",
    "mention_words": "mentioned you, mentioned everyone, hat Sie erwähnt, hat dich erwähnt",
    "ignore_senders": "",
    "poll_seconds": 5,
    "color": "#005AFF",
    "headline": "NEW TEAMS MESSAGE",
    "show_text": True,
    "beep": True,
    "darken_minutes": 3.0,
    "quiet_enabled": False,
    "quiet_from": "18:00",
    "quiet_to": "08:00",
    "log_payloads": True,
    "grace_seconds": 30,           # wait this long first; no alert if the user reacted meanwhile
    "skip_if_teams_front": True,   # Teams window in front counts as "reacted"
    "wa_enabled": False,           # WhatsApp via CallMeBot
    "wa_phone": "",
    "wa_apikey": "",
    "wa_delay_minutes": 2.0,       # 0 = at once; else only if the alert is still open
    "wa_include_text": False,      # False: no sender or text leaves the PC
}

# numbers outside are clamped when read; the settings window rejects values above the maximum
LIMITS = {"poll_seconds": (1, 300), "grace_seconds": (0, 3600), "darken_minutes": (0.5, 120),
          "wa_delay_minutes": (0, 1440)}
TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")
STRICT_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
PHONE_RE = re.compile(r"^\+\d{8,15}$")
_TRUE, _FALSE = ("true", "yes", "on", "1"), ("false", "no", "off", "0", "")


class SettingsError(ValueError):
    """User input that cannot be saved; the message is shown to the user."""


def as_bool(value, default):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str) and value.strip().lower() in _TRUE + _FALSE:
        return value.strip().lower() in _TRUE
    return default


def as_time(value, default):
    """'7:00' -> '07:00'; anything else that is no valid time -> default."""
    match = TIME_RE.match(value.strip()) if isinstance(value, str) else None
    if match and int(match.group(1)) < 24 and int(match.group(2)) < 60:
        return f"{int(match.group(1)):02d}:{match.group(2)}"
    return default


def as_number(value, default, limits):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number:  # NaN
        return default
    low, high = limits
    number = min(max(number, low), high)
    return int(number) if isinstance(default, int) else number


def _clean_value(key, value, default):
    if isinstance(default, bool):
        return as_bool(value, default)
    if isinstance(default, (int, float)):
        return as_number(value, default, LIMITS.get(key, (float("-inf"), float("inf"))))
    if key in ("quiet_from", "quiet_to"):
        return as_time(value, default)
    if key == "color":
        return value.upper() if isinstance(value, str) and COLOR_RE.match(value) else default
    return value if isinstance(value, str) else default


def clean(raw):
    """DEFAULTS overlaid with `raw`, every value forced to the default's type and limits.
    Unknown keys are dropped; anything that is not a dict gives the defaults."""
    if not isinstance(raw, dict):
        return dict(DEFAULTS)
    return {k: (_clean_value(k, raw[k], d) if k in raw else d) for k, d in DEFAULTS.items()}


def validate(raw):
    """Check user input from the settings window. Returns the settings to save or raises SettingsError."""
    cfg = dict(DEFAULTS, **raw)
    for key in ("quiet_from", "quiet_to"):
        if not STRICT_TIME_RE.match(str(cfg[key])):
            raise SettingsError(f"{key.replace('_', ' ')} must be HH:MM, e.g. 08:00")
    for key, (low, high) in LIMITS.items():
        number = float(cfg[key])
        if not math.isfinite(number):
            raise SettingsError(f"{key.replace('_', ' ')} must be a number")
        if number > high:
            raise SettingsError(f"{key.replace('_', ' ')} must be at most {high:g}")
        cfg[key] = max(number, low)
    cfg["poll_seconds"], cfg["grace_seconds"] = int(cfg["poll_seconds"]), int(cfg["grace_seconds"])
    if cfg["quiet_enabled"] and cfg["quiet_from"] == cfg["quiet_to"]:
        raise SettingsError("quiet hours: 'from' and 'to' must differ")
    if not COLOR_RE.match(str(cfg["color"])):
        raise SettingsError("colour must look like #005AFF")
    cfg["wa_phone"] = str(cfg["wa_phone"]).replace(" ", "")
    if cfg["wa_enabled"] and not (PHONE_RE.match(cfg["wa_phone"]) and str(cfg["wa_apikey"]).strip()):
        raise SettingsError("WhatsApp: phone must look like +493023125000 and the API key is needed")
    return cfg

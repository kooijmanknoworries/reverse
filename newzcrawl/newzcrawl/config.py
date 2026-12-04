"""Configuration store.

NewzCrawl persists user settings in a single ``settings.json`` inside the
portable folder. The schema is a flat ``key -> value`` table whose keys
mirror the original NewsLeecher snake_case setting names where a
meaningful equivalent exists (see docs/REVERSE_ENGINEERING.md §3), so a
user's existing habits and any third-party notes remain applicable.

Only stdlib is used so the module works in the embedded-portable build
with no install step.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass, field
from typing import Any

#: Keys and their (type, default, description). Type is one of "bool",
#: "int", "str". This is the single source of truth for valid settings.
DEFAULTS: dict[str, tuple[str, Any, str]] = {
    # --- connection ---
    "host": ("str", "news.example.org", "NNTP server host"),
    "port": ("int", 563, "NNTP server port (563 = SSL, 119 = plain)"),
    "username": ("str", "", "NNTP username"),
    "password": ("str", "", "NNTP password (stored in portable settings.json)"),
    "use_ssl": ("bool", True, "Use an encrypted (SSL) NNTP connection"),
    "connection_retry_delay": ("int", 5, "Reconnect retry delay (minutes)"),
    "connection_reset_hanging": ("int", 60, "Reset a hanging connection after (s)"),
    # --- downloads ---
    "threads_article_decoder": ("int", 2, "Parallel download threads (1-16)"),
    "download_crc_checking_yenc": ("bool", True, "Verify yEnc part CRC on download"),
    "download_skip_existing_files": ("bool", True, "Skip parts whose file is already complete"),
    "download_auto_repair": ("bool", False, "Watch downloads and PAR2-repair incomplete binaries"),
    "download_repair_scan_interval": ("int", 60, "Auto-repair scan interval (seconds)"),
    "download_tracking_days": ("int", 90, "Keep article records for (days)"),
    # --- groups ---
    "group_browsing_max_simultaneous_updates": ("int", 4, "Parallel group header updates"),
    # --- extraction / unpacking ---
    "extract_auto_monitor": ("bool", True, "Watch downloads/ and extract archives when complete"),
    "extract_on_complete": ("bool", True, "Extract a file as soon as its download finishes"),
    "extract_scan_interval": ("int", 30, "Extraction monitor scan interval (seconds)"),
    "extract_wait_for_repair": ("bool", True,
                                "Verify/repair a download's PAR 2 set before extracting (wait while it still needs data)"),
    "password_list_path": ("str", "passwords.txt",
                           "Password list for encrypted archives (one per line, # comments)"),
    "password_file_path": ("str", "",
                           "Single password (for known-password archives); blank = use list"),
    # --- UI / behaviour ---
    "always_minimize_to_system_tray": ("bool", False, "Start minimized to tray"),
    "launch_minimized": ("bool", False, "Start minimized"),
    "ui_port": ("int", 8765, "Local web UI port (127.0.0.1 only)"),
    "ui_host": ("str", "127.0.0.1", "Bind address for the local web UI"),
    # --- external tools (bundled; override with absolute paths if needed) ---
    "par2_path": ("str", "tools/par2/par2.exe",
                  "Path to the ParPar PAR 2.0 tool (relative to app or absolute)"),
    "sevenzip_path": ("str", "tools/7z/7z.exe",
                      "Path to the 7-Zip binary (relative to app or absolute)"),
    "unpack_path": ("str", "tools/unpack/unpack.exe",
                    "Path to the Unpack extractor (relative to app or absolute)"),
}


@dataclass
class Config:
    """In-memory settings with load/save to a JSON file.

    Unknown keys read from disk are preserved (forward compatibility),
    but only ``DEFAULTS`` keys are exposed/validated through the API.
    """

    path: str
    data: dict[str, Any] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self):
        # seed with defaults, then overlay any previously stored values
        merged: dict[str, Any] = {}
        for key, (typ, default, _desc) in DEFAULTS.items():
            merged[key] = default
        if os.path.exists(self.path):
            try:
                # utf-8-sig: tolerate a BOM (PowerShell 5.1 / older Notepad
                # save UTF-8 *with* a BOM; plain utf-8 would reject the
                # whole file and silently reset all settings).
                with open(self.path, "r", encoding="utf-8-sig") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    # keep unknown keys too (forward compat)
                    for k, v in loaded.items():
                        merged[k] = v
                    for key, (typ, _d, _desc) in DEFAULTS.items():
                        if key in loaded:
                            merged[key] = _coerce(loaded[key], typ)
            except (OSError, ValueError):
                # corrupt or unreadable file: start from defaults
                pass
        self.data = merged
        # Migrate the old par2cmdline tool setting to the ParPar setting so an
        # existing install keeps whatever path the user had configured.
        old = self.data.pop("par2cmdline_path", None)
        if old and self.data.get("par2_path") == DEFAULTS["par2_path"][1]:
            self.data["par2_path"] = _coerce(old, "str")

    # -- accessors -----------------------------------------------------
    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            if key in self.data:
                return self.data[key]
            if key in DEFAULTS:
                return DEFAULTS[key][1]
            return default

    def set(self, key: str, value: Any) -> bool:
        """Set a value, coercing to the declared type. Returns False for
        unknown keys or values that cannot be coerced."""
        with self._lock:
            if key not in DEFAULTS:
                return False
            typ = DEFAULTS[key][0]
            try:
                coerced = _coerce(value, typ)
            except (TypeError, ValueError):
                return False
            self.data[key] = coerced
            return True

    def as_dict(self) -> dict[str, Any]:
        with self._lock:
            return dict(self.data)

    def schema(self) -> list[dict[str, Any]]:
        """Machine-readable schema for the settings UI."""
        out = []
        for key, (typ, default, desc) in DEFAULTS.items():
            out.append({"key": key, "type": typ, "default": default,
                        "description": desc, "value": self.get(key)})
        return out

    def save(self) -> None:
        with self._lock:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, sort_keys=True)
                f.write("\n")


def _coerce(value: Any, typ: str) -> Any:
    if typ == "bool":
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)
    if typ == "int":
        return int(value)
    if typ == "str":
        return str(value)
    return value


# ---------------------------------------------------------------------------
# data location
# ---------------------------------------------------------------------------
# NewzCrawl runs in two flavours that differ in *where user data lives*:
#
#   * **Portable** — settings.json, downloads/ and passwords.txt sit right
#     next to the program (the folder you unzipped). Copy it anywhere.
#   * **Installed** — the program lives in a protected folder (Program
#     Files, from the installer) but user data goes to the per-user
#     %APPDATA%\NewzCrawl, which is always writable and survives upgrades.
#
# Both flavours keep the bundled tools (tools/7z, tools/par2, tools/unpack)
# next to the program; only the *writable* data moves. (The tools/par2 binary
# is the ParPar PAR 2.0 tool.)


def _frozen() -> bool:
    import sys
    return bool(getattr(sys, "frozen", False))


def app_root() -> str:
    """Where the program files live (bundled ``tools/`` resolves from here).

    In a frozen build this is the executable's folder; in development it is
    the project folder that contains the ``newzcrawl`` package.
    """
    import sys
    if _frozen():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def is_portable() -> bool:
    """True when user data should live next to the program (portable).

    A program that sits in a *system* location is treated as an installed
    build (data goes to %APPDATA%); anywhere else it is portable (data
    sits alongside the program). This covers per-machine installs
    (Program Files), per-user installs (LocalAppData\\Programs) and the
    portable zip (any folder, e.g. the Desktop).
    """
    if not _frozen():
        # Development: data next to the source tree (existing behaviour).
        return True
    exe_dir = os.path.abspath(app_root()).lower()
    # Per-machine install under a protected system folder.
    for pf in ("ProgramFiles", "ProgramFiles(x86)", "ProgramFiles(arm)"):
        base = os.environ.get(pf)
        if base and exe_dir.startswith(base.lower()):
            return False
    # Per-user install in the modern LocalAppData\Programs layout.
    la = os.environ.get("LOCALAPPDATA")
    if la and exe_dir.startswith(os.path.join(la, "Programs").lower()):
        return False
    return True


def data_dir() -> str:
    """Directory that holds settings.json, downloads/ and passwords.txt."""
    if is_portable():
        return app_root()
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "NewzCrawl")


def default_settings_path() -> str:
    """settings.json in the data directory (portable or %APPDATA%)."""
    return os.path.join(data_dir(), "settings.json")

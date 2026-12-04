"""PAR2 verification and repair.

Wraps the external **ParPar** PAR 2.0 tool (bundled under ``tools/par2`` in
the portable build; https://github.com/kooijmanknoworries/parpar) to verify
and repair incomplete or corrupt binaries after a Usenet download.

ParPar's CLI speaks the same ``create`` / ``verify`` / ``repair`` verbs as
``par2cmdline`` but adds the piece this module leans on most: the
**monitored-directory auto-repair engine** (``par2 monitor``). That engine
processes sets one at a time, only re-checks a set when something relevant
changed (more recovery data arrived, a source file appeared or was
re-damaged), *never blocks on one incomplete set*, and removes a set's
``.par2`` files once the set is verified or repaired.

Two entry points:

* :func:`Par2.repair` — a one-shot ``par2 repair`` on a single ``.par2``
  set (used by the manual "Verify & Repair" button).
* :class:`RepairWatcher` — a background thread that runs ``par2 monitor``
  over a downloads directory. This is the "auto-repair incomplete
  downloads" behaviour the original NewsLeecher provides (it shells out to
  its PAR2 API; here we drive the ParPar monitor). The monitor is a real
  long-lived process; this thread tails its stdout and turns each set's
  outcome into a :class:`RepairResult` for the UI.

All commands run with a hard timeout and their stdout/stderr is captured so
the GUI can surface diagnostic text. The engine degrades gracefully when the
binary is absent (returns a clear ``not found`` status) rather than raising,
so the rest of the app keeps running.
"""

from __future__ import annotations

import os
import re
import subprocess
import threading
from dataclasses import dataclass, field

# ParPar repair CLI exit code: 0 when the set is verified or repaired,
# non-zero otherwise. The *kind* of failure is read from the report text.
EXIT_OK = 0
EXIT_ERROR = 255

# Actions surfaced to the UI. "waiting" is an *informational* outcome
# (the set is not ready yet — more recovery or source data is still being
# downloaded), not an error.
ACTION_VERIFIED = "verified"
ACTION_REPAIRED = "repaired"
ACTION_WAITING = "waiting"
ACTION_ERROR = "error"

# The monitor prefixes every per-set line with ``set <8-hex>`` (the short
# form of the set id). We key deduplication and results on that id.
_SET_LINE = re.compile(r"^set\s+([0-9a-fA-F]+):\s+(.*)$")

# QuickPar recovery-volume naming: "<base>.vol<exp>.par2" or
# "<base>.vol<low>+<high>.par2" (the main file is just "<base>.par2").
_VOL_RE = re.compile(r"^(?P<base>.+)\.vol\d+(?:\+\d+)?$")


def _sets_in(directory: str) -> list[tuple[str, str]]:
    """Yield ``(path, set_name)`` for each PAR 2 set in *directory*.

    A set's files share a base name: the main file is ``<base>.par2`` and
    its recovery volumes are ``<base>.vol<N>.par2``. The *main* file
    identifies the set to the tool, so it is what ``par2 repair`` runs on;
    a set whose main file has not arrived yet falls back to any of its
    volumes.
    """
    sets: dict[str, str] = {}
    for name in sorted(os.listdir(directory)):
        if not name.lower().endswith(".par2"):
            continue
        stem = name[:-len(".par2")]
        m = _VOL_RE.match(stem)
        base = m.group("base") if m else stem
        # The main file (stem == base) wins over any volume.
        if base not in sets or stem == base:
            sets[base] = os.path.join(directory, name)
    return [(path, base) for base, path in sorted(sets.items())]


@dataclass
class RepairResult:
    par2: str            # set id (short) or .par2 file name
    action: str          # verified | repaired | waiting | error
    code: int = EXIT_OK  # exit code for one-shot runs; 0 for monitor events
    stdout: str = ""
    stderr: str = ""
    note: str = ""


class Par2:
    """Thin, defensive wrapper around a ParPar (``par2``) binary."""

    def __init__(self, binary: str):
        self.binary = binary

    @property
    def available(self) -> bool:
        return bool(self.binary) and os.path.exists(self.binary)

    def _run(self, *args, timeout: int = 120) -> tuple[int, str, str]:
        if not self.available:
            return EXIT_ERROR, "", "parpar binary not found"
        cmd = [self.binary, *args]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True,
                               timeout=timeout)
            return p.returncode, p.stdout or "", p.stderr or ""
        except FileNotFoundError:
            return EXIT_ERROR, "", "parpar binary not found"
        except subprocess.TimeoutExpired:
            return EXIT_ERROR, "", "parpar timed out"
        except OSError as e:
            return EXIT_ERROR, "", f"failed to run parpar: {e}"

    # -- one-shot, per-set ------------------------------------------------
    def verify(self, par2_file: str, timeout: int = 300) -> RepairResult:
        """Run ``par2 verify`` on a set without repairing."""
        code, out, err = self._run("verify", par2_file, timeout=timeout)
        action, note = classify(code, out, err)
        return RepairResult(par2=os.path.basename(par2_file), action=action,
                            code=code, stdout=out, stderr=err, note=note)

    def repair(self, par2_file: str, timeout: int = 900) -> RepairResult | None:
        """Run ``par2 repair`` on a set.

        Returns ``None`` when the set is already intact (nothing to do), so
        callers can avoid a follow-up verify; otherwise returns the repair
        outcome.
        """
        code, out, err = self._run("repair", par2_file, timeout=timeout)
        action, note = classify(code, out, err)
        if action == ACTION_VERIFIED:
            return None  # intact; caller records the verify result instead
        return RepairResult(par2=os.path.basename(par2_file), action=action,
                            code=code, stdout=out, stderr=err, note=note)


def classify(code: int, out: str, err: str) -> tuple[str, str]:
    """Map a ParPar one-shot run to ``(action, note)``.

    The action vocabulary matches what the monitor emits so the UI can treat
    both paths identically.
    """
    text = (out + "\n" + err)
    low = text.lower()
    if not (out or err):
        return ACTION_ERROR, "no output from parpar"
    if code != EXIT_OK:
        if "not enough recovery" in low or "more recovery block" in low:
            return ACTION_WAITING, "not enough recovery blocks yet; waiting for more .par2 files"
        if ("no source" in low or "waiting for the download" in low
                or ("missing" in low and "source block" in low)):
            return ACTION_WAITING, "source files not all present yet; waiting for the download to settle"
        if "damaged; run repair" in low:
            return ACTION_ERROR, "damaged but not repaired (verify-only run)"
        if "cannot find" in low or "no valid par2" in low:
            return ACTION_ERROR, "par2 set not found or unreadable"
        return ACTION_ERROR, (err.strip() or out.strip() or f"exit code {code}")[-400:]
    # code == 0
    if "all source files verified ok" in low:
        return ACTION_VERIFIED, "all source files verified ok"
    m = re.search(r"repaired (\d+) block\(s\)", low)
    if m:
        return ACTION_REPAIRED, f"repaired {m.group(1)} block(s)"
    return ACTION_VERIFIED, "ok"


@dataclass
class RepairWatcher:
    """Background auto-repair of incomplete downloads via ``par2 monitor``.

    Runs the ParPar monitor as a long-lived child process over
    ``watch_dir``. The monitor does all the set tracking (fingerprints,
    revisiting incomplete sets, deleting a set's ``.par2`` files once
    verified/repaired); this class tails its stdout and records one
    :class:`RepairResult` per set *when its reported state changes*, so the
    bounded ``results`` list shows meaningful, de-duplicated events.

    The watcher is a daemon thread; call :meth:`stop` to terminate it.
    """
    par2: Par2
    watch_dir: str
    interval: int = 5
    max_results: int = 200
    on_action: object | None = None

    results: list[RepairResult] = field(default_factory=list)
    _stop: threading.Event = field(default_factory=threading.Event, repr=False)
    _thread: threading.Thread | None = field(default=None, repr=False)
    _proc: subprocess.Popen | None = field(default=None, repr=False)
    _last: dict[str, str] = field(default_factory=dict, repr=False)

    def start(self) -> None:
        if self._thread is not None:
            return
        if not self.par2.available:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="par2-repair-monitor")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        proc, self._proc = self._proc, None
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    # -- recording --------------------------------------------------------
    def _record(self, res: RepairResult) -> None:
        self.results.append(res)
        if len(self.results) > self.max_results:
            self.results = self.results[-self.max_results:]
        if self.on_action is not None:
            try:
                self.on_action(res)
            except Exception:
                pass

    def _note(self, sid: str, action: str, note: str) -> None:
        if self._last.get(sid) == action:
            return  # state unchanged since the last event for this set
        self._last[sid] = action
        self._record(RepairResult(par2=sid, action=action,
                                  code=EXIT_OK, note=note))

    # -- one-shot scan (manual "Verify & Repair") -------------------------
    def scan_once(self) -> list[RepairResult]:
        """Repair every ``.par2`` set in ``watch_dir`` once, per set.

        This is the manual action: for each set it runs ``par2 repair`` on
        the set's *main* file and records the outcome. (Continuous
        auto-repair is handled by the monitor via :meth:`start`.)
        """
        actions: list[RepairResult] = []
        if not os.path.isdir(self.watch_dir):
            return actions
        for path, base in _sets_in(self.watch_dir):
            res = self.par2.repair(path)
            if res is None:  # intact
                res = self.par2.verify(path)
            res.par2 = base  # show the set name, not the file name
            self._record(res)
            actions.append(res)
        return actions

    # -- the monitor loop -------------------------------------------------
    def _run(self) -> None:
        # ParPar's CLI takes the interval as ONE token: "-t<seconds>"
        # (e.g. "-t5"); "-t 5" is rejected as an invalid option.
        cmd = [self.par2.binary, "monitor", f"-t{self.interval}",
               self.watch_dir]
        kwargs = dict(stdin=subprocess.DEVNULL,
                      stdout=subprocess.PIPE,
                      stderr=subprocess.STDOUT,
                      text=True, bufsize=1,
                      cwd=os.path.dirname(self.watch_dir) or None)
        if os.name == "nt":
            # Detach into its own process group so we can signal the whole
            # tree on stop without touching the parent console.
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        try:
            proc = subprocess.Popen(cmd, **kwargs)
        except FileNotFoundError:
            self._record(RepairResult(par2="", action=ACTION_ERROR,
                                      code=EXIT_ERROR,
                                      note="parpar binary not found"))
            return
        except OSError as e:
            self._record(RepairResult(par2="", action=ACTION_ERROR,
                                      code=EXIT_ERROR, note=repr(e)))
            return
        self._proc = proc
        try:
            for line in proc.stdout:
                if self._stop.is_set():
                    break
                self._handle_line(line.rstrip("\n"))
        finally:
            self._proc = None
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _handle_line(self, line: str) -> None:
        m = _SET_LINE.match(line)
        if not m:
            return
        sid, rest = m.group(1), m.group(2)
        low = rest.lower()
        if "not enough recovery" in low or "no main packet" in low \
                or "no recovery data" in low or "waiting for" in low:
            self._note(sid, ACTION_WAITING, rest)
        elif "all " in low and "verified ok" in low:
            self._note(sid, ACTION_VERIFIED, rest)
        elif "repaired" in low:
            self._note(sid, ACTION_REPAIRED, rest)
        elif "repair error" in low:
            self._note(sid, ACTION_ERROR, rest)


def find_par2_for(binary_path: str, search_dirs: list[str] | None = None
                  ) -> str | None:
    """Locate a ``.par2`` set that could repair ``binary_path``.

    Looks for ``<name>.par2`` / ``<name>.<ext>.par2`` in the binary's
    directory and any extra dirs. Returns the first match or ``None``.
    """
    d = os.path.dirname(binary_path) or "."
    base = os.path.basename(binary_path)
    candidates = [f"{base}.par2", f"{os.path.splitext(base)[0]}.par2"]
    for extra in search_dirs or []:
        if extra:
            for c in candidates:
                p = os.path.join(extra, c)
                if os.path.exists(p):
                    return p
    for c in candidates:
        p = os.path.join(d, c)
        if os.path.exists(p):
            return p
    return None

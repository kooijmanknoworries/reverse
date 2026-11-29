"""Tests for newzcrawl.repair (the ParPar PAR 2.0 tool wrapper).

The real ParPar is a Windows binary, so a small fake binary (a python
script) is generated in a temp dir that speaks the same command-line /
stdout / exit-code contract the real tool uses (the same strings the real
CLI prints). This exercises the real Par2 wrapper, classification logic,
the one-shot scan, the monitor-line parser, and the live monitor
subprocess (start/stop) without needing Windows.
"""

import os
import time

import pytest

from newzcrawl import repair as rep
from newzcrawl.repair import Par2, RepairWatcher, find_par2_for

# A fake `par2` (ParPar CLI) honouring the real tool's contract.
#   v/verify, r/repair: read the .par2 path arg; classify by name keywords.
#   m/monitor: emit the real monitor log lines for one set, repeatedly, so it
#   behaves like the real long-lived monitor (but bounded to ~12s).
FAKE_BODY = """import sys, os, time
args = [a for a in sys.argv[1:]]
cmd = args[0] if args else ""
targets = [a for a in args if a.endswith(".par2") or os.path.exists(a)]
key = targets[0] if targets else ""
if cmd in ("v", "verify"):
    if "notenough" in key:
        print("You need 2 more recovery block(s) to repair this set.")
        sys.exit(1)
    if "corrupt" in key or "missing" in key:
        print("You have 1 out of 2 source blocks.")
        print("1 source block(s) need repair. Run repair to reconstruct them.")
        print("1 block(s) damaged; run repair to fix.")
        sys.exit(1)
    print("You have 2 out of 2 source blocks.")
    print("All source files verified OK.")
    sys.exit(0)
if cmd in ("r", "repair"):
    if "notenough" in key:
        print("You need 2 more recovery block(s) to repair this set.")
        sys.exit(1)
    if "corrupt" in key or "missing" in key:
        print("Repaired 1 block(s).")
        sys.exit(0)
    print("All source files verified OK.")
    sys.exit(0)
if cmd in ("m", "monitor"):
    print("Watching '<dir>' every 1s; repairing sets as soon as enough recovery blocks are present ...", flush=True)
    for _ in range(40):  # ~12s, long enough for the watcher to observe events
        print("set abcdef12: all 2 file(s) verified OK", flush=True)
        print("set abcdef12: not enough recovery blocks yet (1 available, 3 missing); moving on and waiting for more .par2 files", flush=True)
        print("set abcdef12: repaired 'f1.bin' (damaged (1 block(s)))", flush=True)
        time.sleep(0.3)
    sys.exit(0)
sys.exit(255)
"""


@pytest.fixture
def fake_par2(tmp_path):
    """A runnable fake ParPar binary: a python script, launched by a small
    platform-appropriate wrapper (shebang on POSIX, .cmd on Windows)."""
    body = tmp_path / "fake_body.py"
    body.write_text(FAKE_BODY)
    if os.name == "nt":
        exe = tmp_path / "par2.cmd"
        exe.write_text('@echo off\npython "%s" %%*\n' % body)
    else:
        exe = tmp_path / "par2"
        exe.write_text("#!/usr/bin/env python3\n" + FAKE_BODY)
        os.chmod(exe, 0o755)
    return str(exe)


# -- availability -------------------------------------------------------
def test_available_detection(tmp_path):
    assert Par2(str(tmp_path / "nope")).available is False
    assert Par2("some/real/path/that/does/not/exist").available is False


# -- one-shot verification ---------------------------------------------
def test_verify_ok(fake_par2, tmp_path):
    p = tmp_path / "clean.par2"; p.write_text("")
    r = Par2(fake_par2).verify(str(p))
    assert r.action == "verified"
    assert r.note == "all source files verified ok"


def test_verify_damaged_is_error(fake_par2, tmp_path):
    p = tmp_path / "movie-corrupt.par2"; p.write_text("")
    r = Par2(fake_par2).verify(str(p))
    assert r.action == "error"
    assert r.code != 0
    assert "repair" in r.note.lower()


def test_verify_not_enough_is_waiting(fake_par2, tmp_path):
    p = tmp_path / "set-notenough.par2"; p.write_text("")
    r = Par2(fake_par2).verify(str(p))
    assert r.action == "waiting"
    assert "recovery" in r.note.lower()


# -- one-shot repair ----------------------------------------------------
def test_repair_reconstructs(fake_par2, tmp_path):
    p = tmp_path / "movie-missing.par2"; p.write_text("")
    r = Par2(fake_par2).repair(str(p))
    assert r is not None
    assert r.action == "repaired"
    assert "1" in r.note  # "repaired 1 block(s)"


def test_repair_intact_returns_none(fake_par2, tmp_path):
    p = tmp_path / "clean.par2"; p.write_text("")
    assert Par2(fake_par2).repair(str(p)) is None


def test_repair_not_enough_is_waiting(fake_par2, tmp_path):
    p = tmp_path / "set-notenough.par2"; p.write_text("")
    r = Par2(fake_par2).repair(str(p))
    assert r is not None
    assert r.action == "waiting"


def test_binary_not_found_is_graceful(tmp_path):
    p = tmp_path / "x.par2"; p.write_text("")
    par2 = Par2(str(tmp_path / "absent/par2"))
    r = par2.verify(str(p))
    assert r.action == "error"
    assert "not found" in r.stderr.lower()
    assert r.code == rep.EXIT_ERROR
    rr = par2.repair(str(p))  # also graceful: an error result, not an exception
    assert rr is not None and rr.action == "error"


# -- monitor line parsing ----------------------------------------------
def test_monitor_line_parsing():
    w = RepairWatcher(par2=Par2("x"), watch_dir="/tmp")
    w._handle_line("set abcdef12: all 2 file(s) verified OK")
    w._handle_line("set abcdef12: all 2 file(s) verified OK")      # dedup
    w._handle_line("set abcdef12: not enough recovery blocks yet (1 available, 3 missing); moving on and waiting for more .par2 files")
    w._handle_line("set abcdef12: repaired 'f1.bin' (damaged (1 block(s)))")
    w._handle_line("set abcdef12: Repaired 1 block(s).")          # dedup
    w._handle_line("set abcdef12: repaired, removed 4 .par2 file(s)")  # dedup
    w._handle_line("Scan: 4 .par2 file(s) found; ...")            # not a set line
    w._handle_line("set abcdef12: has 3 recovery block(s) but no main packet yet; waiting for the set's main .par2 file")
    seq = [r.action for r in w.results]
    assert seq == ["verified", "waiting", "repaired", "waiting"]
    assert [r.par2 for r in w.results] == ["abcdef12"] * 4


# -- live monitor subprocess (start/stop) ------------------------------
def test_monitor_watcher_start_stop(fake_par2, tmp_path):
    d = tmp_path / "downloads"; d.mkdir()
    w = RepairWatcher(par2=Par2(fake_par2), watch_dir=str(d), interval=1)
    w.start()
    time.sleep(2.0)  # let it emit a few lines
    assert w._thread is not None
    assert w._proc is not None
    assert w.results, "monitor should have recorded set events"
    actions = {r.action for r in w.results}
    assert "repaired" in actions and "waiting" in actions
    w.stop()
    assert w._thread is None
    assert w._proc is None
    time.sleep(0.5)


def test_monitor_watcher_does_not_start_when_unavailable(tmp_path):
    w = RepairWatcher(par2=Par2(str(tmp_path / "nope/par2")),
                      watch_dir=str(tmp_path), interval=1)
    w.start()
    assert w._thread is None  # no binary -> never started
    w.stop()


# -- set grouping for the one-shot scan --------------------------------
def test_sets_in_groups_main_and_volumes(tmp_path):
    d = tmp_path
    (d / "movie.par2").write_text("")
    (d / "movie.vol0+1.par2").write_text("")
    (d / "movie.vol1+2.par2").write_text("")
    (d / "other.vol3.par2").write_text("")   # set whose main has not arrived
    (d / "readme.txt").write_text("")
    sets = rep._sets_in(str(d))
    by = {base: os.path.basename(path) for path, base in sets}
    assert by == {
        "movie": "movie.par2",          # the MAIN file represents the set
        "other": "other.vol3.par2",     # fall back to a volume
    }


def test_scan_once_repairs_incomplete_sets(fake_par2, tmp_path):
    d = tmp_path / "downloads"; d.mkdir()
    (d / "a-missing.par2").write_text("")
    (d / "b-clean.par2").write_text("")
    (d / "a-missing.vol0.par2").write_text("")  # volume of the same set
    w = RepairWatcher(par2=Par2(fake_par2), watch_dir=str(d), interval=999)
    actions = w.scan_once()
    by = {a.par2: a for a in actions}
    assert by["a-missing"].action == "repaired"
    assert by["b-clean"].action == "verified"
    assert len(actions) == 2  # one entry per SET, not per file
    w.stop()


# -- find_par2_for -----------------------------------------------------
def test_find_par2_for(tmp_path):
    d = tmp_path / "dl"; d.mkdir()
    (d / "movie.rar").write_text("x")
    (d / "movie.rar.par2").write_text("y")
    found = find_par2_for(str(d / "movie.rar"))
    assert found and found.endswith("movie.rar.par2")
    assert find_par2_for(str(d / "other.rar")) is None

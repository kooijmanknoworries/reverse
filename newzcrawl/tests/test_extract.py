"""Tests for the extraction / Unpack-monitor module.

The real ``unpack.exe`` is a Windows binary, so these tests drive the
:class:`Extractor` with a small *fake* unpack script (shell) that mimics
the documented behaviour: given ``<archive> <password-list>`` it creates an
``unpack_<name>/`` directory next to the archive and exits 0. This exercises
the directory-diff success detection, password-list materialisation and the
watcher's readiness/stability logic.
"""

import os
import stat
import sys
import textwrap

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from newzcrawl.extract import (  # noqa: E402
    ARCHIVE_EXTS,
    ExtractWatcher,
    Extractor,
    is_archive,
    _split_key,
)


def make_fake_unpack(tmp_path, name="fake_unpack.sh"):
    """Create an executable script that mimics Unpack: makes
    unpack_<archive-name>/ next to the archive."""
    p = tmp_path / name
    p.write_text(textwrap.dedent(f"""\
        #!/bin/sh
        ARCH="$1"
        PW="$2"
        base=$(basename "$ARCH")
        dir=$(dirname "$ARCH")
        out="$dir/unpack_$base"
        mkdir -p "$out"
        echo extracted > "$out/marker.txt"
        # record the password list we were given, for assertions
        if [ -n "$PW" ]; then cat "$PW" > "$dir/.pw_given"; fi
        exit 0
    """))
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return str(p)


# -- unit: archive detection -------------------------------------------
def test_is_archive():
    assert is_archive("movie.7z")
    assert is_archive("movie.zip")
    assert is_archive("movie.rar")
    assert is_archive("movie.iso")
    assert is_archive("movie.ZIP")
    assert not is_archive("movie.bin")
    assert not is_archive("movie.par2")


def test_split_key_variants():
    assert _split_key("movie.part01.rar") == ("movie", 1, ".rar")
    assert _split_key("movie.part02.rar") == ("movie", 2, ".rar")
    assert _split_key("movie.001") == ("movie", 1, ".part")
    assert _split_key("movie.rar") is None
    assert _split_key("movie.bin") is None


# -- password list ------------------------------------------------------
def test_read_passwords_comments_blanks_dedup(tmp_path):
    plist = tmp_path / "pws.txt"
    plist.write_text("alpha\n\n# comment line\nbeta\nalpha\n  spaced  \n")
    ex = Extractor(str(tmp_path / "none"), password_list_path=str(plist),
                   app_dir=str(tmp_path))
    assert ex.read_passwords() == ["alpha", "beta", "spaced"]


def test_read_passwords_single_first(tmp_path):
    plist = tmp_path / "list.txt"
    plist.write_text("from-list\n")
    single = tmp_path / "single.txt"
    single.write_text("known-pw\nignored\n")
    ex = Extractor(str(tmp_path / "none"), password_list_path=str(plist),
                   password_file_path=str(single), app_dir=str(tmp_path))
    pws = ex.read_passwords()
    assert pws[0] == "known-pw"
    assert "from-list" in pws


def test_read_passwords_missing_files(tmp_path):
    ex = Extractor(str(tmp_path / "none"),
                   password_list_path=str(tmp_path / "absent.txt"),
                   app_dir=str(tmp_path))
    assert ex.read_passwords() == []


# -- one-shot extraction with the fake unpack ---------------------------
def test_extract_creates_output_dir(tmp_path):
    fake = make_fake_unpack(tmp_path)
    dl = tmp_path / "dl"
    dl.mkdir()
    arch = dl / "movie.zip"
    arch.write_bytes(b"zipdata")
    ex = Extractor(fake, app_dir=str(tmp_path))
    r = ex.extract(str(arch))
    assert r.ok and r.action == "extracted"
    out = dl / "unpack_movie.zip"
    assert out.is_dir()
    assert r.output_dir == str(out)


def test_extract_passes_password_list(tmp_path):
    fake = make_fake_unpack(tmp_path)
    dl = tmp_path / "dl"
    dl.mkdir()
    arch = dl / "secret.rar"
    arch.write_bytes(b"rardata")
    plist = tmp_path / "pws.txt"
    plist.write_text("pw1\npw2\n")
    ex = Extractor(fake, password_list_path=str(plist), app_dir=str(tmp_path))
    r = ex.extract(str(arch))
    assert r.ok
    given = (dl / ".pw_given").read_text().splitlines()
    assert given == ["pw1", "pw2"]


def test_extract_no_passwords_uses_placeholder(tmp_path):
    """Unpack's CLI refuses an EMPTY list (exit 2), so with no passwords
    configured we must still hand it a non-empty (placeholder) list; 7z
    ignores the password for unencrypted archives."""
    fake = make_fake_unpack(tmp_path)
    dl = tmp_path / "dl"
    dl.mkdir()
    arch = dl / "plain.zip"
    arch.write_bytes(b"zipdata")
    ex = Extractor(fake, app_dir=str(tmp_path))  # no password paths at all
    r = ex.extract(str(arch))
    assert r.ok and r.action == "extracted"
    given = (dl / ".pw_given").read_text().splitlines()
    assert len(given) == 1 and given[0] == Extractor._NO_PASSWORD_PLACEHOLDER


def _fake_unpack_exiting(code, tmp_path, text=""):
    """Fake unpack that just prints text and exits with ``code``."""
    p = tmp_path / f"unpack_exit_{code}"
    p.write_text(textwrap.dedent(f"""\
        #!/bin/sh
        if [ -n "$2" ]; then cat "$2" > "$(dirname "$1")/.pw_given"; fi
        echo "{text}"
        exit {code}
    """))
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return str(p)


def test_extract_failure_notes_by_exit_code(tmp_path):
    dl = tmp_path / "dl"
    dl.mkdir()
    arch = dl / "x.zip"
    arch.write_bytes(b"z")
    # 1 = no matching password
    ex = Extractor(_fake_unpack_exiting(1, tmp_path,
                                        "No matching password found."),
                   app_dir=str(tmp_path))
    r = ex.extract(str(arch))
    assert not r.ok and "no matching password" in r.note.lower()
    # 3 = 7-Zip engine missing
    ex = Extractor(_fake_unpack_exiting(3, tmp_path,
                                        "7-Zip engine not found."),
                   app_dir=str(tmp_path))
    r = ex.extract(str(arch))
    assert not r.ok and "7z.exe" in r.note


def test_extract_missing_binary_graceful(tmp_path):
    ex = Extractor(str(tmp_path / "absent/unpack.exe"), app_dir=str(tmp_path))
    arch = tmp_path / "a.zip"
    arch.write_bytes(b"x")
    r = ex.extract(str(arch))
    assert not r.ok and r.action == "error"
    assert "not found" in r.note


def test_extract_missing_archive(tmp_path):
    fake = make_fake_unpack(tmp_path)
    ex = Extractor(fake, app_dir=str(tmp_path))
    r = ex.extract(str(tmp_path / "nope.zip"))
    assert not r.ok and "not found" in r.note


# -- watcher readiness ---------------------------------------------------
def test_watcher_waits_for_stable_size(tmp_path):
    fake = make_fake_unpack(tmp_path)
    dl = tmp_path / "dl"
    dl.mkdir()
    ex = Extractor(fake, app_dir=str(tmp_path))
    w = ExtractWatcher(ex, str(dl), interval=999)
    arch = dl / "movie.zip"
    arch.write_bytes(b"1234")
    # first sighting: not ready (size not yet stable)
    assert w.scan_once() == []
    # still downloading: size changes -> not ready
    arch.write_bytes(b"12345678")
    assert w.scan_once() == []
    # now stable across two scans -> extracted
    assert len(w.scan_once()) == 1
    assert (dl / "unpack_movie.zip").is_dir()


def test_watcher_does_not_re_extract(tmp_path):
    fake = make_fake_unpack(tmp_path)
    dl = tmp_path / "dl"
    dl.mkdir()
    ex = Extractor(fake, app_dir=str(tmp_path))
    w = ExtractWatcher(ex, str(dl), interval=999)
    arch = dl / "movie.zip"
    arch.write_bytes(b"1234")
    w.scan_once()          # sighting 1
    w.scan_once()          # sighting 2 -> extracted
    assert (dl / "unpack_movie.zip").is_dir()
    # further scans must not attempt it again
    before = len(w.results)
    assert w.scan_once() == []
    assert len(w.results) == before


def test_watcher_split_archive_gaps(tmp_path):
    fake = make_fake_unpack(tmp_path)
    dl = tmp_path / "dl"
    dl.mkdir()
    ex = Extractor(fake, app_dir=str(tmp_path))
    w = ExtractWatcher(ex, str(dl), interval=999)
    # gap: part 1 and 3 present, part 2 missing -> never ready
    (dl / "movie.part01.rar").write_bytes(b"a")
    (dl / "movie.part03.rar").write_bytes(b"a")
    for _ in range(3):
        assert w.scan_once() == []
    # fill the gap -> the complete set is now considered
    (dl / "movie.part02.rar").write_bytes(b"a")
    w.scan_once()   # sighting 1 of the complete set
    assert w.scan_once()          # sighting 2 -> extracted
    # the set (represented by part 1) should have been extracted
    assert (dl / "unpack_movie.part01.rar").is_dir()


def test_watcher_ignores_non_archives(tmp_path):
    fake = make_fake_unpack(tmp_path)
    dl = tmp_path / "dl"
    dl.mkdir()
    ex = Extractor(fake, app_dir=str(tmp_path))
    w = ExtractWatcher(ex, str(dl), interval=999)
    (dl / "notes.txt").write_bytes(b"hi")
    (dl / "movie.bin").write_bytes(b"raw")
    assert w.scan_once() == []
    assert w.scan_once() == []
    assert not w.results


def test_watcher_start_stop(tmp_path):
    fake = make_fake_unpack(tmp_path)
    dl = tmp_path / "dl"
    dl.mkdir()
    ex = Extractor(fake, app_dir=str(tmp_path))
    w = ExtractWatcher(ex, str(dl), interval=1)
    w.start()
    assert w._thread is not None and w._thread.is_alive()
    w.stop()
    assert w._thread is None



# -- PAR 2 repair gate (NewsLeecher-style download -> repair -> extract) --

# Fake ParPar binary: behaviour is driven by the *contents* of the .par2
# file (so the set name can stay "movie" etc. to match the archive base):
#   "notenough" -> set still needs data (exit 1, real CLI wording)
#   "damaged"   -> one-shot repair fixes it (exit 0, "Repaired 1 block(s).")
#   anything else / empty -> set is intact ("All source files verified OK.")
FAKE_PAR2_BODY = """import sys, os
args = sys.argv[1:]
cmd = args[0] if args else ""
path = next((a for a in args[1:] if a.endswith(".par2")), "")
try:
    state = open(path, errors="ignore").read().lower()
except Exception:
    state = ""
if cmd in ("r", "repair"):
    if "notenough" in state:
        print("You need 2 more recovery block(s) to repair this set.")
        sys.exit(1)
    if "damaged" in state:
        print("Repaired 1 block(s).")
        sys.exit(0)
    print("All source files verified OK.")
    sys.exit(0)
if cmd in ("v", "verify"):
    if "notenough" in state or "damaged" in state:
        print("1 block(s) damaged; run repair to fix.")
        sys.exit(1)
    print("All source files verified OK.")
    sys.exit(0)
sys.exit(255)
"""


def make_fake_par2(tmp_path):
    exe = tmp_path / "fake_par2"
    exe.write_text("#!/usr/bin/env python3\n" + FAKE_PAR2_BODY)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return str(exe)


def _gate(tmp_path):
    from newzcrawl.repair import Par2
    from newzcrawl.extract import make_repair_gate
    return make_repair_gate(Par2(make_fake_par2(tmp_path)))


def test_base_name_variants(tmp_path):
    from newzcrawl.extract import _base_name
    assert _base_name("movie.zip") == "movie"
    assert _base_name("movie.iso") == "movie"
    assert _base_name("Movie.PART01.rar") == "movie"
    assert _base_name("movie.001") == "movie"
    assert _base_name("noextension") is None


def test_par2_sets_groups_main_and_volumes(tmp_path):
    from newzcrawl.extract import _par2_sets
    d = tmp_path / "dl"
    d.mkdir()
    for name in ("movie.par2", "movie.vol0+1.par2", "movie.vol1+2.par2",
                 "other.par2", "notapart.txt"):
        (d / name).write_bytes(b"x")
    # a set with only volumes falls back to a volume
    (d / "solo.vol0+1.par2").write_bytes(b"x")
    sets = _par2_sets(str(d))
    assert sets["movie"] == str(d / "movie.par2")
    assert sets["other"] == str(d / "other.par2")
    assert sets["solo"] == str(d / "solo.vol0+1.par2")
    assert len(sets) == 3


def test_remove_par2_set_removes_only_that_set(tmp_path):
    from newzcrawl.extract import _remove_par2_set
    d = tmp_path / "dl"
    d.mkdir()
    for name in ("movie.par2", "movie.vol0+1.par2", "other.par2"):
        (d / name).write_bytes(b"x")
    _remove_par2_set(str(d), "movie")
    assert not (d / "movie.par2").exists()
    assert not (d / "movie.vol0+1.par2").exists()
    assert (d / "other.par2").exists()


def test_repair_gate_none_when_par2_unavailable(tmp_path):
    from newzcrawl.repair import Par2
    from newzcrawl.extract import make_repair_gate
    assert make_repair_gate(None) is None
    assert make_repair_gate(Par2(str(tmp_path / "nope.par2"))) is None



def test_gate_waits_for_missing_data_then_extracts(tmp_path):
    """A complete archive whose PAR 2 set still needs data is NOT
    extracted: it reports waiting, keeps waiting (one deduplicated event),
    and extracts only once the set is repairable - with the .par2 files
    removed afterwards."""
    fake = make_fake_unpack(tmp_path)
    dl = tmp_path / "dl"
    dl.mkdir()
    ex = Extractor(fake, app_dir=str(tmp_path))
    w = ExtractWatcher(ex, str(dl), interval=999,
                       repair_gate=_gate(tmp_path))
    arch = dl / "movie.zip"
    arch.write_bytes(b"zipdata")
    (dl / "movie.par2").write_text("notenough")
    (dl / "movie.vol0+1.par2").write_text("notenough")

    w.scan_once()  # sighting 1 (not stable yet)
    assert w.scan_once() == []  # stable -> gate -> waiting (no action)
    waiting = [r for r in w.results if r.action == "waiting"]
    assert len(waiting) == 1
    assert "waiting for PAR 2 repair" in waiting[0].note
    assert not (dl / "unpack_movie.zip").exists()

    assert w.scan_once() == []  # still waiting: no NEW event
    assert len([r for r in w.results if r.action == "waiting"]) == 1

    # the missing recovery data arrives / set becomes repairable
    (dl / "movie.par2").write_text("damaged")
    (dl / "movie.vol0+1.par2").write_text("damaged")
    actions = w.scan_once()
    assert len(actions) == 1 and actions[0].ok
    assert (dl / "unpack_movie.zip").is_dir()
    # the repaired set's .par2 files are removed (monitor-style cleanup)
    assert not (dl / "movie.par2").exists()
    assert not (dl / "movie.vol0+1.par2").exists()


def test_gate_repairs_damaged_set_before_extract(tmp_path):
    fake = make_fake_unpack(tmp_path)
    dl = tmp_path / "dl"
    dl.mkdir()
    ex = Extractor(fake, app_dir=str(tmp_path))
    w = ExtractWatcher(ex, str(dl), interval=999,
                       repair_gate=_gate(tmp_path))
    (dl / "movie.zip").write_bytes(b"zipdata")
    (dl / "movie.par2").write_text("damaged")
    w.scan_once()  # sighting 1 (not stable yet)
    actions = w.scan_once()  # stable -> gate repairs -> extract
    assert len(actions) == 1 and actions[0].ok
    assert (dl / "unpack_movie.zip").is_dir()
    assert not (dl / "movie.par2").exists()


def test_gate_without_par2_files_proceeds(tmp_path):
    """Gate enabled but no PAR 2 data for the archive: extract as usual,
    no waiting events (the pre-existing behaviour is preserved)."""
    fake = make_fake_unpack(tmp_path)
    dl = tmp_path / "dl"
    dl.mkdir()
    ex = Extractor(fake, app_dir=str(tmp_path))
    w = ExtractWatcher(ex, str(dl), interval=999,
                       repair_gate=_gate(tmp_path))
    (dl / "movie.zip").write_bytes(b"zipdata")
    w.scan_once()  # sighting 1
    actions = w.scan_once()  # stable -> gate (no par2) -> extract
    assert len(actions) == 1 and actions[0].ok
    assert not any(r.action == "waiting" for r in w.results)


def test_gate_waits_for_split_set_until_repaired(tmp_path):
    """A multi-part archive whose PAR 2 set still needs data waits as one
    set (a single waiting event) and extracts after the set is fixed."""
    fake = make_fake_unpack(tmp_path)
    dl = tmp_path / "dl"
    dl.mkdir()
    ex = Extractor(fake, app_dir=str(tmp_path))
    w = ExtractWatcher(ex, str(dl), interval=999,
                       repair_gate=_gate(tmp_path))
    (dl / "movie.part01.rar").write_bytes(b"a")
    (dl / "movie.part02.rar").write_bytes(b"b")
    (dl / "movie.par2").write_text("notenough")

    w.scan_once()  # sighting 1
    assert w.scan_once() == []  # complete+stable -> gate -> waiting
    assert w.scan_once() == []
    waitings = [r for r in w.results if r.action == "waiting"]
    assert len(waitings) == 1 and "movie" in waitings[0].note
    assert not (dl / "unpack_movie.part01.rar").exists()

    (dl / "movie.par2").write_text("damaged")
    actions = w.scan_once()
    assert len(actions) == 1 and actions[0].ok
    assert (dl / "unpack_movie.part01.rar").is_dir()
    assert not (dl / "movie.par2").exists()



def test_gate_error_set_does_not_block_forever(tmp_path):
    """A set that is unreadable/corrupt as a .par2 (hard error, not
    'needs more data') must not block extraction forever."""
    from newzcrawl.extract import make_repair_gate
    fake = make_fake_unpack(tmp_path)
    dl = tmp_path / "dl"
    dl.mkdir()
    class HardErrorRepair:
        available = True
        def repair(self, main, timeout=900):
            from newzcrawl.repair import RepairResult
            return RepairResult(par2=main, action="error",
                                note="par2 set not found or unreadable")
    gate = make_repair_gate(HardErrorRepair())
    ex = Extractor(fake, app_dir=str(tmp_path))
    w = ExtractWatcher(ex, str(dl), interval=999, repair_gate=gate)
    (dl / "movie.zip").write_bytes(b"zipdata")
    (dl / "movie.par2").write_text("garbage")
    w.scan_once()  # sighting 1
    actions = w.scan_once()  # stable -> gate (hard error: proceed) -> extract
    assert len(actions) == 1 and actions[0].ok

def test_try_now_reports_waiting(tmp_path):
    """The manual button runs the gate: while the set needs data it keeps
    saying 'waiting' (and never marks the archive attempted), then
    extracts once the set is repairable."""
    fake = make_fake_unpack(tmp_path)
    dl = tmp_path / "dl"
    dl.mkdir()
    ex = Extractor(fake, app_dir=str(tmp_path))
    w = ExtractWatcher(ex, str(dl), interval=999,
                       repair_gate=_gate(tmp_path))
    arch = dl / "movie.zip"
    arch.write_bytes(b"zipdata")
    (dl / "movie.par2").write_text("notenough")
    r = w.try_now(str(arch))
    assert r.action == "waiting" and not r.ok
    assert not (dl / "unpack_movie.zip").exists()
    r = w.try_now(str(arch))  # still waiting, still usable
    assert r.action == "waiting"
    (dl / "movie.par2").write_text("damaged")
    r = w.try_now(str(arch))
    assert r.ok and r.action == "extracted"
    assert (dl / "unpack_movie.zip").is_dir()

def test_retryable_failure_is_retried_then_gives_up(tmp_path):
    """A missing-volume failure is retryable: the watcher re-attempts it
    up to max_auto_retries times, then stops for the session."""
    dl = tmp_path / "dl"
    dl.mkdir()
    ex = Extractor(_fake_unpack_exiting(1, tmp_path, "Missing volume"),
                   app_dir=str(tmp_path))
    w = ExtractWatcher(ex, str(dl), interval=999, max_auto_retries=2)
    (dl / "movie.rar").write_bytes(b"r")
    w.scan_once()  # sighting
    for _ in range(3):  # 1st + 2 retries -> 3 error results
        actions = w.scan_once()
        assert len(actions) == 1 and not actions[0].ok
        assert actions[0].retryable
    # budget exhausted -> no more attempts
    assert w.scan_once() == []
    assert w.scan_once() == []

def test_password_failure_is_not_retried(tmp_path):
    dl = tmp_path / "dl"
    dl.mkdir()
    ex = Extractor(_fake_unpack_exiting(1, tmp_path,
                                        "No matching password found."),
                   app_dir=str(tmp_path))
    w = ExtractWatcher(ex, str(dl), interval=999, max_auto_retries=2)
    (dl / "movie.rar").write_bytes(b"r")
    w.scan_once()  # sighting
    actions = w.scan_once()
    assert len(actions) == 1 and not actions[0].retryable
    assert w.scan_once() == []  # not retried in this session

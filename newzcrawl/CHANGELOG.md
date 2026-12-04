# Changelog

All notable changes to NewzCrawl are documented here.

## v0.4.0 - 2026-12-04

### Added
* **Repair-before-extract gate (NewsLeecher-style download → repair →
  extract).** Before an archive in `downloads/` is extracted, its PAR 2
  set is verified and, if needed, repaired with the bundled ParPar.
  * A download that contains an archive **and** PAR 2 repair files is now
    **only extracted once the set verifies**. While recovery or source
    data is still arriving, the archive is reported as *waiting* in the
    Extract tab and is re-checked on every scan — for single archives and
    for multi-part (split) sets alike (a split set waits as one set).
  * When the set is verified or repaired, the one-shot ParPar run does not
    remove the set's `.par2` files (only the `monitor` engine does), so
    the gate removes the main file **and all recovery volumes** of that
    set itself — the same cleanup the monitor performs.
  * A set that hard-errors as unreadable `.par2` (vs. "still needs data")
    does not block extraction forever; a missing ParPar binary degrades to
    the previous extract-as-usual behaviour.
  * The manual *Extract* button runs the same gate: it keeps reporting
    *waiting* (and never marks the archive attempted) until the set is
    ready, so the button stays usable.
  * New setting **`extract_wait_for_repair`** (default `true`) toggles the
    gate; changing it in Settings rebuilds the gate live.

* **Auto-retry of incomplete-data extraction failures.** Unpack failures
  caused by incomplete data (missing volume / truncated / corrupt read /
  timeout) are now *retryable*: the extraction watcher re-attempts such an
  archive automatically (up to 3 auto-retries by default) instead of
  giving up for the session, so a set that finishes downloading after a
  failed attempt is still extracted. Wrong-password and setup errors are
  not retried.

### Updated
* **Bundled ParPar upgraded to v1.3.1** (rebuilt self-contained single-file
  build; the release asset is a self-extracting wrapper). New in v1.3.1:
  the monitor no longer hangs on large sets — the shifted-block scan is
  O(1) per byte, scoped to the damaged file, and logs progress.
* **Bundled Unpack upgraded to v1.6.0** (self-contained .NET 8). New in
  v1.6.0: watch-mode stability (no false "missing volumes" after a
  verified extraction), GUI fixes, and per-run error transcripts.
  NewzCrawl's 2-argument CLI contract is unchanged.
* **Extract tab** shows a *waiting* result (amber) distinct from
  *failed*, and the manual-extract toast says *Waiting for PAR 2 repair*
  when an extract is held for repair.

### Fixed
* A one-shot ParPar run whose set still lacks source files is now
  classified as *waiting* (not *error*) in `repair.py`, so the gate waits
  for the download to settle instead of treating it as a hard failure.

## v0.3.6 - 2026-12-02

### Updated
* **Bundled Unpack upgraded to v1.4.2.** `tools/unpack/` is now the Unpack
  v1.4.2 bundle (self-contained .NET 8), replacing the v1.4.1 build. The
  only files that differ are the app's own (`unpack.dll`, `unpack.exe`,
  `unpack.deps.json`, `unpack.pdb`). New in Unpack v1.4.2:
  * **Watch mode no longer misreports a complete native 7-Zip
    multi-volume split as "some parts are missing - will retry"** when
    the archive's headers are encrypted (the default) and the first
    candidate password is wrong - that failure output is
    byte-identical to an incomplete split's. Native-set completeness is
    now decided from the files on disk
    (`SplitParts.IsNativeSetComplete`), not from 7-Zip's output; a
    genuinely incomplete set still waits and retries.
  * `IsIncompleteVolumes` is narrowed to only the ran-out-of-data message
    (`Unexpected end of archive` - a still-copying/truncated volume).

  The fix applies to Unpack's own GUI/watch folder (which NewzCrawl does
  not run). The one-shot 2-argument CLI NewzCrawl drives was never
  affected and is **unchanged** (`unpack.exe <archive>
  <password-list.txt>`, exit codes 0/1/2/3/130), so `extract.py` is
  untouched.

## v0.3.5 - 2026-12-01

### Updated
* **Bundled Unpack upgraded to v1.4.1.** `tools/unpack/` is now the Unpack
  v1.4.1 bundle (self-contained .NET 8, runtime 8.0.34), replacing the
  v1.4.0 build. New in Unpack v1.4.1 that NewzCrawl now ships:
  * **Native 7-Zip multi-volume split archives are handled end-to-end**
    (manual, watch and CLI), including the usual layout of a real 7z split
    where **only the numbered parts exist and there is no main archive
    file** (`example.7z.001`, `example.7z.002`, …, no `example.7z`) — 7-Zip
    is pointed at the first numbered part of the set, and pointing Unpack
    at *any* part of the set (a middle volume included) resolves to the
    correct entry volume. The same applies to native zip (`.z01…`) and
    native rar (`.r00…`) splits.
  * **Incomplete multi-volume sets are treated as "waiting for the missing
    volumes", not "no matching password"** — a set whose volumes are still
    arriving is kept pending and retried automatically until the set is
    complete.
  * **Watch mode no longer re-probes already-processed multi-volume sets**
    (every volume of a handled set is recognised, so periodic sweeps no
    longer re-queue `.002…` and flood `unpack.log` with "already present").

  NewzCrawl drives Unpack with the one-shot 2-argument CLI
  (`unpack.exe <archive> <password-list.txt>`, exit codes 0/1/2/3/130) and
  its own watcher only hands it *complete* sets (grouping a native 7z
  multi-volume set `movie.7z.001/…` and passing the lowest part), so the
  end-to-end multi-volume fix above is what makes those sets extract
  through NewzCrawl — no changes to `extract.py` were needed. The other
  two fixes (incomplete-set retry and the no-re-probe change) apply to
  Unpack's GUI/watch folder, which NewzCrawl does not run; they ship with
  the bundle. Generic split-part joining (v1.4.0, `--join`, GUI/watch
  only) is unchanged.

## v0.3.4 - 2026-11-29

### Updated
* **Bundled Unpack upgraded to v1.4.0.** `tools/unpack/` is now the Unpack
  v1.4.0 bundle (self-contained .NET 8, rebuilt on runtime 8.0.34), replacing
  the v1.2.0 build. New in Unpack v1.4.0 that NewzCrawl now ships:
  * **Automatic detection and joining of generic split archive parts** —
    archives cut by an external splitter (`archive.zip.part001/.part002/…`,
    `archive.rar.001/.002/…`) are combined back into the original file and
    then run through the normal password search + extraction. Available in
    the Unpack GUI (a "Combine split parts" checkbox, remembered in
    `unpack.settings.json`) and via the new opt-in CLI flag
    `unpack.exe <archive> <password-list.txt> [--join]` (off by default).
  * **Watch mode self-heals still-arriving split sets** — it never extracts
    while a set is incomplete (a gap like missing part 002 is detected and
    retried), reports "combined archive does not open yet — waiting for the
    remaining split parts" instead of a misleading "not a readable archive"
    error, and rebuilds the combined file and retries immediately when more
    parts land. Existing combined files are never re-joined.
  * **Auto-delete now covers generic split parts** — when a joined archive is
    extracted and verified, all original parts and the combined file are
    removed (still off by default, GUI/watch mode only).
  NewzCrawl's one-shot extraction driver calls `unpack.exe <archive>
  <password-list.txt>` — the same 2-argument contract (exit codes 0/1/2/3/130),
  so no changes to `extract.py` were needed. NewzCrawl's own auto-extraction
  already groups complete Usenet/RAR split sets (e.g. `movie.part01.rar`,
  `movie.001`) and hands the lowest part to Unpack; the new `--join` flag
  covers the separate "generic splitter" naming (`archive.zip.part001/…`) and
  is used by the Unpack GUI / watch mode, not NewzCrawl's CLI driver.

## v0.3.3 - 2026-11-29

### Updated
* **Bundled Unpack upgraded to v1.2.0.** `tools/unpack/` is now the Unpack
  v1.2.0 bundle (self-contained .NET 8, rebuilt on runtime 8.0.34),
  replacing the v1.0.0 build. New in Unpack that NewzCrawl now ships:
  * **Delete the archive after a verified extraction** (opt-in, off by
    default) — in the Unpack GUI / watch folder the original archive and
    every part of a split set are removed only after a complete, verified
    extraction (full 7-Zip integrity test passed); never on a failed
    password search, a partial/missing-volume result, an "already present"
    no-op, or a locked file. Remembered in `unpack.settings.json`.
  * The v1.1.1 watch-folder fixes — existing files are never overwritten
    (`-aos`) and unencrypted archives are extracted even without a password
    list (no password tried first).
  NewzCrawl's one-shot extraction driver calls
  `unpack.exe <archive> <password-list.txt>` (the same CLI contract, exit
  codes 0/1/2/3/130), which NewzCrawl uses unchanged, so no changes to
  `extract.py` were needed. The delete-archive option is a GUI/watch feature
  and does not affect NewzCrawl's automatic extraction (which always keeps
  the archive).

## v0.3.2 - 2026-11-29

### Updated
* **Bundled ParPar upgraded to v1.3.0.** `tools/par2/par2.exe` is now the
  ParPar v1.3.0 CLI, replacing v1.2.0. New in ParPar v1.3.0 that NewzCrawl
  now benefits from:
  * **Repair of files with a missing chunk in the middle.** When bytes are
    deleted (or inserted) inside a source file, every block after the gap
    sits at a shifted offset. v1.2.0 reported such a set as damaged-but-not
    repairable; v1.3.0 slides a block-sized window over the file (rolling
    CRC-32, confirmed with MD5), recovers the shifted blocks, reconstructs
    only the truly missing ones, and reassembles the file with every block
    at its canonical offset.
  * **Safe reassembly.** A rebuilt file is written to a temp file and
    verified against the set's stored full-file MD5 before it replaces the
    original; the damaged original is kept as `<name>.1`, and if
    verification ever fails the original is left untouched.

The CLI contract NewzCrawl drives (`create` / `verify` / `repair` /
`monitor`, and the `set <id>: ...` log lines) is unchanged, so no changes
to NewzCrawl's repair logic were needed. The v1.3.0 binary was verified on
Windows: a 1 MB set with a 60 KB mid-file deletion was repaired by the
one-shot `r` call (MD5 matched the original, damaged original kept as
`.1`), and the `monitor` engine repaired a corrupted set and removed its
`.par2` files.

## v0.3.1 - 2026-11-29

### Updated
* **Bundled ParPar upgraded to v1.2.0.** `tools/par2/par2.exe` is now the
  ParPar v1.2.0 CLI, replacing v1.1.1 (which did not work reliably in some
  cases). New in ParPar v1.2.0 that NewzCrawl now benefits from:
  * **Salvage of damaged recovery volumes** — a damaged `.par2` file is no
    longer discarded as a whole; every intact packet still contributes its
    recovery block, so a set with partially-damaged recovery is now
    repairable.
  * **Matching of renamed download parts** — source parts renamed by a
    downloader (e.g. `movie.7z.001` arriving as `movie.7z.001.1`) are now
    matched, then still verified block by block.
  * **Clearer "waiting for more recovery" message** and `.par2` deletion /
    per-file repair now logged after a successful verify/repair.
  * The monitor no longer re-processes an unchanged set on every scan, so
    auto-repair does redundant work less.

The CLI contract NewzCrawl drives (`create` / `verify` / `repair` /
`monitor`, and the `set <id>: ...` log lines) is unchanged, so no changes
to NewzCrawl's repair logic were needed. The v1.2.0 binary was verified on
Windows (create → verify → corrupt → repair, plus the `monitor` engine
repairing a corrupt set and cleaning up its `.par2` files).

## v0.3.0 - 2026-11-29

### Added
* **ParPar v1.1.1 integration** — the repair engine was switched from
  `par2cmdline` to [ParPar](https://github.com/kooijmanknoworries/parpar)
  v1.1.1.
  * **Continuous auto-repair via ParPar's `monitor` engine.** With *Auto
    repair* on, NewzCrawl runs `par2.exe monitor` on the downloads folder
    as a long-lived process; it repairs a set as soon as enough recovery
    blocks are present and moves on (revisiting later) when a set is still
    incomplete.
  * **Improved one-shot scan** (manual "Scan & repair"): `.par2` files are
    grouped by set and you get one result per set (verified / repaired /
    waiting / error).
  * **`waiting` state** in the repair tab when a set still lacks recovery
    blocks (in-progress download).
  * **Settings migration:** existing `par2cmdline_path` is automatically
    migrated to `par2_path` on first run.

## v0.2.2 - 2026-11-28

### Fixed
* **"Test" with SSL failed with `[SSL: WRONG_VERSION_NUMBER]`** — the
  default connection used SSL on the plaintext port (119). The default is
  now port **563 (NNTPS)** with SSL on, and a wrong port/SSL combination is
  explained in plain language instead of dumping a raw SSL error.
* **A UTF-8 BOM in `settings.json` silently reset every setting to its
  default.** The loader now tolerates a BOM.
* **Auto-repair (PAR2) silently never ran in the installed app.** The
  bundled `tools/par2/par2.exe` path was resolved against the wrong folder
  in the frozen build; it is now resolved against the app directory, so
  `par2_available` is True and auto-repair works.

## v0.2.1 - 2026-11-28

### Fixed
* TLS handshake failures (e.g. SSL on the plaintext port) now surface as a
  human-readable sentence instead of a raw error.

## v0.2.0 - 2026-11-28

### Added
* Classic NewsLeecher-style tabbed web UI (Manager, Browse Groups,
  SuperSearch, Downloads, Repairing, Extractor, Explorer, News & Log,
  Settings).
* Usenet client core: NNTP client, download queue, yEnc, NZB import/export,
  local header search, PAR2 repair, and auto extraction.

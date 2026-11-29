# Changelog

All notable changes to NewzCrawl are documented here.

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

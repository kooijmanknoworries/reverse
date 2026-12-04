# NewzCrawl (reverse repo) — project memory

## Status
- v0.4.0 (2026-12-04): **Repair-before-extract gate (NewsLeecher-style
  download → repair → extract) + bundled tool bumps.** `extract.py` now
  exposes `make_repair_gate(repair)` returning `gate(primary, related) ->
  (proceed, note)`. The `ExtractWatcher` (and the manual `try_now` button)
  run the gate before Unpack: the archive's PAR 2 set is one-shot
  `par2 repair`'d; a verified/repaired set's `.par2` files (main + all
  volumes) are REMOVED by the gate (one-shot ParPar does NOT delete them —
  only `monitor` does); a set that "still needs data" reports action
  `waiting` and the archive is NOT marked attempted (re-checked every scan,
  split sets wait as one set via `_wait_key`); a hard `error` set does not
  block forever; missing ParPar → gate None → old extract-as-usual. New
  setting `extract_wait_for_repair` (default True); `refresh_passwords`
  also rebuilds the gate (triggered by par2_path / extract_wait_for_repair).
  Also: Unpack failures classified *retryable* (missing volume / truncated /
  corrupt / timeout) are auto-retried up to `max_auto_retries` (3) instead
  of giving up for the session — wrong-password/setup errors are NOT.
  `ExtractResult.retryable` added; UI shows an amber *waiting* tag.
  **Bundled tools bumped:** ParPar v1.3.1 (rebuilt compressed single-file
  35,158,861 B; the release asset is a 71 MB self-extracting WPF wrapper, so
  it is built on the VM from `Par2.Cli` at tag v1.3.1) and Unpack v1.6.0
  (swap of unpack.dll/.exe/.deps.json; 2-arg CLI unchanged; v1.6.0 is
  watch-mode/GUI/error-transcript only). `repair.py` classify: a one-shot
  run with a missing source is now `waiting` (was `error`).
  171 tests pass. VM e2e with the REAL par2+unpack: source-missing set →
  gate waits (set kept); restored intact → verified → set removed; damaged
  byte → repaired (bytes restored, set removed); watcher+real unpack
  extracted an encrypted 7z. See v0.4.0 section in CHANGELOG.md.
- v0.3.6 (2026-12-02): **Bundled Unpack upgraded to v1.4.2.** `tools/unpack/`
  is now the Unpack v1.4.2 bundle (self-contained .NET 8; 469 files). New in
  Unpack v1.4.2 (GUI/watch-only — NOT driven by NewzCrawl): a COMPLETE native
  7z split with encrypted headers (`-mhe=on`) + wrong 1st password no longer
  misreports "some parts are missing — will retry"; completeness decided from
  files on disk (`SplitParts.IsNativeSetComplete`), `IsIncompleteVolumes`
  narrowed to "Unexpected end of archive". **2-arg CLI contract UNCHANGED
  (exit 0/1/2/3/130), extract.py untouched.** Content diff after swap: only
  unpack.dll/.exe/.deps.json/.pdb. VM-tested v1.4.2 CLI: complete native 7z
  parts-only split (3 vols, `-mhe=on`, wrong pw 1st) → exit 0, extracted MD5 ==
  source; wrong-pw list → exit 1; encrypted 7z (pw 2nd) → exit 0, MD5 match.
  NOTE v1.4.2 zip HAS a top-level `Unpack/` folder (like v1.4.0; v1.4.1 had
  none) — always `ls` after extracting. 159 tests pass.
- v0.3.5 (2026-12-01): **Bundled Unpack upgraded to v1.4.1.** Native 7-Zip
  multi-volume splits handled end-to-end (manual+watch+CLI) incl. parts-only
  layout with NO main file (`movie.7z.001/…`; any/middle part resolves to the
  entry volume); incomplete sets = "waiting for missing volumes". NewzCrawl
  drives the one-shot CLI, its watcher hands it only COMPLETE sets (lowest
  part). VM-tested: encrypted 7z correct-pw (exit 0), wrong-pw (exit 1),
  native 7z multi-volume parts-only via lowest + middle part (exit 0, MD5
  match). NOTE v1.4.1 release zip had NO top-level folder. 159 tests pass.
- v0.3.4 (2026-11-29): **Bundled Unpack upgraded to v1.4.0.** `tools/unpack/`
  is now the official Unpack v1.4.0 release bundle (self-contained .NET 8,
  runtime 8.0.34; 469 files, 13 locale dirs; ships `unpack.pdb` — kept for
  byte-exact match with the release). New in Unpack: **auto detection +
  joining of generic split parts** (`archive.zip.part001/…`, `archive.rar.001/…`)
  in GUI (checkbox) + watch mode (self-heals still-arriving sets; never
  re-joins an existing combined file) + opt-in CLI flag
  `unpack.exe <archive> <password-list.txt> [--join]`. **The 2-arg CLI
  contract NewzCrawl drives is UNCHANGED** (exit 0/1/2/3/130, `--join` off
  by default), so extract.py is untouched. NOTE the two split conventions are
  different: NewzCrawl's `_split_key` groups Usenet/RAR parts
  (`movie.part01.rar`, `movie.001`) and hands the lowest part to Unpack;
  `--join` covers the external-splitter naming and is used by Unpack's
  GUI/watch, not NewzCrawl's CLI driver. Verified on VM: v1.4.0 CLI encrypted
  7z (exit 0, `unpack_enc/` next to archive), wrong-pw list (exit 1), and
  `--join` re-joined a byte-split `movie.zip.part001/.part002` and extracted
  it (exit 0); installed-app e2e: `/api/status` → 0.3.4, `/api/extract/file`
  extracted an encrypted 7z from `%APPDATA%\NewzCrawl\downloads`. 159 tests pass.
- v0.3.3 (2026-11-29): **Bundled Unpack v1.2.0** (superseded). Opt-in
  "delete archive after verified extraction" (GUI/watch only), v1.1.1 watch
  fixes. Unpack CLI contract unchanged, extract.py untouched.
- v0.3.2 (2026-11-29): **Bundled ParPar v1.3.0** `tools/par2/par2.exe`
  (supersedes v1.2.0/v1.1.1/v1.1.0). Key mechanics still in force: auto-repair
  runs ParPar's long-lived `monitor` engine (`par2.exe monitor -t<seconds>
  <downloads>` — interval is ONE token) parsing set-level log lines into
  verified/repaired/waiting/error; one-shot scan (RepairWatcher.scan_once,
  /api/repair/scan) groups main+volume .par2 by set -> one result per set;
  settings key `par2_path` (was `par2cmdline_path`). v1.3.0 repairs
  mid-file-deletion damage (sliding rolling-CRC-32 window + MD5 confirm,
  rebuild+verify, damaged original kept as `.1`).
- v0.2.2: SSL fix (defaults port 563 + use_ssl, friendly TLS error),
  UTF-8-BOM-tolerant settings loader, tool paths resolved against app_root()
  not CWD (they had silently never run in the frozen build).
- v0.2.0: classic NewsLeecher-style tabbed web UI.
- App: pure-stdlib Python Usenet client + bundled tools (par2, 7z, Unpack),
  desktop window via pywebview, web UI on 127.0.0.1:8765.

## Decisions
- Default connection: SSL on port 563 (most providers, incl. NewsXS, serve
  NNTPS on 563; 119 is plaintext). UI hint says so.
- TLS handshake failures are converted to OSError with a human sentence in
  nntp_client._ssl_misuse_hint; api_connect/api_groups/api_search surface it
  (502 "server not reachable: ..." for groups/search).
- User's NewsXS account: schemeren774@newsxs.nl, reader2.newsxs.nl,
  SSL 563 works, 119 is plaintext (no STARTTLS advertised).

## Open
- None. v0.4.0 (repair gate + ParPar v1.3.1 + Unpack v1.6.0) verified on the
  VM with the REAL par2+unpack binaries (see Status) and the 171-test suite.
  Prior: v0.3.6 (Unpack v1.4.2) at
  https://github.com/kooijmanknoworries/reverse/releases/tag/v0.3.6

## Notes
- The ParPar CLI is NOT one of the ParPar GitHub *release* assets (those are
  the ~71 MB WPF app). It is built on the VM from the `Par2.Cli` console
  project at the tag:
  `dotnet publish Par2.Cli\Par2.Cli.csproj -c Release -r win-x64 --self-contained true
   -p:PublishSingleFile=true -p:EnableCompressionInSingleFile=true
   -p:IncludeNativeLibrariesForSelfExtract=true -p:DebugType=none -o out` → ~35 MB `par2.exe`.
  CLI gotchas: `create` needs `<baseName>` (no `.par2` needed) + explicit
  source files (`create -s8192 base file1 ...`); `-r<N>` is a *percentage*,
  `-c<N>` block count, `-s<N>` block size, `-b` unsupported; `verify`/`repair`
  take a `.par2` file path (main wins). Recovery volumes: `<base>.vol000+001.par2`
  (matches `_VOL_RE` in repair.py).
- Run: python -m newzcrawl.app (or --browser/--headless).
- Test: python -m pytest tests/ -q (159 passing). On the Windows VM the
  pre-existing POSIX-only test_extract.py fakes (#!/bin/sh scripts) fail —
  not a regression; deselect them.
- Build on Windows VM (source tar'd to C:\work\newzcrawl):
  `& 'C:\Program Files\Python312\python.exe' -m PyInstaller NewzCrawl.spec --noconfirm --clean`
  then `iscc NewzCrawl.iss` (ISCC 6 is on PATH at
  <LOCALAPPDATA>\Programs\Inno Setup 6; python 3.12 + PyInstaller preinstalled).
  NOTE: `build_windows.bat`'s `where python` guard fails in hidden cmd
  sessions — run PyInstaller/ISCC directly with the full python path.
  Portable zip: dist\NewzCrawl = NewzCrawl.exe + NewzCrawl.bat + tools\*,
  then Compress-Archive. Install: `Start-Process dist\NewzCrawl-Setup-<ver>.exe -ArgumentList /SILENT -Wait`.
- VM installed app: C:\Users\dev\AppData\Local\Programs\NewzCrawl;
  user data + settings.json: %APPDATA%\NewzCrawl.
- Publishing a release: build on VM (see above) + portable zip
  (dist/portable/ = NewzCrawl.exe + NewzCrawl.bat + tools\*, Compress-Archive),
  scp both back, POST /releases (tag vX.Y.Z), then upload assets to
  upload_url with ?name=... (Content-Type octet-stream / zip).
- tools/ is bundled in-repo (par2.exe, 7z.exe, unpack/ self-contained .NET8).
- **To rebuild the bundled `tools/par2/par2.exe` at a new ParPar version:** the
  GitHub *release* assets are the ~71 MB WPF app (`parpar-<v>-win-x64.exe`),
  NOT the CLI. Clone parpar, `git checkout v<ver>`, then on the VM:
  `dotnet publish Par2.Cli\Par2.Cli.csproj -c Release -r win-x64 --self-contained true
   -p:PublishSingleFile=true -p:EnableCompressionInSingleFile=true
   -p:IncludeNativeLibrariesForSelfExtract=true -p:DebugType=none -o out` →
  `out\par2.exe` (~35 MB). scp it to `newzcrawl/tools/par2/par2.exe`.
- **To update the bundled `tools/unpack/` to a new Unpack version:** the
  GitHub release asset `Unpack-v<ver>-win-x64.zip` IS the portable folder
  (self-contained .NET 8, CLI mode = `unpack.exe <archive> <password-list.txt>`,
  exit 0/1/2/3/130; v1.4.0 adds an opt-in third arg `--join` for generic split
  parts, off by default). Download via the API (`releases/assets/<id>`,
  Accept: octet-stream), extract into a CLEAN temp dir, then
  `rm -rf newzcrawl/tools/unpack && cp -a <extracted-root> newzcrawl/tools/unpack`
  (whole-folder swap; usually only `unpack.dll`/`unpack.exe`/`unpack.deps.json`/
  `unpack.pdb` differ — the .NET runtime DLLs are byte-identical between
  builds). Verify `unpack.dll`/`.deps.json` carries the new version before
  building. GOTCHAS: (a) `zipfile`/`unzip` extraction drops the +x bit the
  repo committed — re-apply it from `git ls-files -s tools/unpack/` (mode
  100755, 462 files) after the swap, or every .dll shows as a mode-only change;
  (b) the zip layout changes by release — v1.4.0 and **v1.4.2** unzip to a
  top-level `Unpack/` folder, but **v1.4.1 has NO top-level folder** (files at
  the zip root), so check `ls` after extracting and `cp -a` the right root;
  (c) `unpack.pdb` ships in the release — keep it for byte-exact match;
  (d) the `git ls-files -s` line is `<mode> <hash> <stage>\t<path>` — the mode
  is `meta.split()[0]` of the FIRST tab-field, not the whole field (a naive
  `line.split('\t')[0] == '100755'` test silently matches nothing).
- Original NewsLeecher binaries at repo root are analysis refs — never modify.

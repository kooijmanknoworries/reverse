# NewzCrawl (reverse repo) — project memory

## Status
- v0.3.3 (2026-11-29): **Bundled Unpack upgraded to v1.2.0.** `tools/unpack/`
  is now the official Unpack v1.2.0 release bundle (self-contained .NET 8,
  runtime 8.0.34; 260 top-level entries + 13 locale dirs), replacing the old
  v1.0.0 build. New in Unpack: opt-in "delete the archive after a verified
  extraction" (off by default, GUI/watch mode only — NewzCrawl's one-shot
  CLI driver always keeps the archive; remembered in `unpack.settings.json`)
  + v1.1.1 watch-folder fixes (`-aos` never overwrites, unencrypted first).
  **Unpack CLI contract UNCHANGED** (`unpack.exe <archive> <password-list.txt>`,
  exit 0/1/2/3/130), so extract.py was untouched. Verified on VM: v1.2.0 CLI
  extracted a pw-protected 7z (pw found 2nd try, exit 0, archive kept),
  wrong-pw list → exit 1, missing archive → exit 2; installed-app e2e via
  `/api/extract/file` extracted an encrypted archive from `%APPDATA%\NewzCrawl\downloads`.
  159 tests pass. NOTE: the official release bundle ships BOTH
  `mscordaccore_amd64_amd64_8.0.33*` and `8.0.34*` debuggables — that's how
  the upstream asset is (harmless; kept for byte-exact match with release).
- v0.3.2 (2026-11-29): **Bundled ParPar upgraded to v1.3.0.** `tools/par2/par2.exe`
  is the ParPar v1.3.0 CLI (replaces v1.2.0). New: repair of files with bytes
  deleted/inserted mid-file (shifted blocks found by a sliding rolling-CRC-32
  window + MD5 confirm, rebuilt file verified against stored full-file MD5,
  damaged original kept as `.1`). CLI contract NewzCrawl drives is UNCHANGED,
  so no repair.py changes. Verified on the VM: 1 MB set, 60 KB mid-file
  deletion → one-shot `r` repaired it (MD5 match, `.1` kept); `monitor -t2`
  repaired a corrupted set and removed its 5 `.par2` files. 159 tests pass.
- v0.3.1 (2026-11-29): **Bundled ParPar v1.2.0** (superseded). Salvage of
  damaged `.par2` volumes, matching renamed download parts (`x.7z.001.1`),
  monitor skips unchanged sets.
- v0.3.0 (2026-11-29): **ParPar v1.1.1 integration** (superseded by v0.3.1).
  Repair engine switched from par2cmdline to ParPar's CLI. Key mechanics
  still in force: auto-repair runs ParPar's long-lived `monitor` engine
  (`par2.exe monitor -t<seconds> <downloads>` — interval is ONE token, not
  `-t <seconds>`) and parses set-level log lines into
  verified/repaired/waiting/error; the one-shot scan (RepairWatcher.scan_once,
  also /api/repair/scan) groups main+volume .par2 files by set -> one result
  per set; settings migrate `par2cmdline_path` -> `par2_path`. The monitor
  deletes a set's .par2 files after a successful repair; the one-shot scan
  does not (that's by design).
- v0.2.2: SSL fix (defaults port 563 + use_ssl, friendly TLS error),
  UTF-8-BOM-tolerant settings loader, and par2cmdline_path resolved against
  app_root() not CWD (auto-repair had silently never run in the frozen build).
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
- None. v0.3.3 (Unpack v1.2.0) verified end-to-end on the VM and published at
  https://github.com/kooijmanknoworries/reverse/releases/tag/v0.3.3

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
  GitHub release asset `Unpack-v<ver>-win-x64.zip` is exactly the portable
  folder (unzips to `Unpack\`, self-contained .NET 8, CLI mode =
  `unpack.exe <archive> <password-list.txt>`, exit 0/1/2/3/130). Download it
  via the API (`releases/assets/<id>`, Accept: octet-stream), then
  `rm -rf newzcrawl/tools/unpack && cp -a <extracted>/Unpack newzcrawl/tools/unpack`
  (whole-folder swap; every framework .dll changes between runtime builds).
  Verify `unpack.deps.json` shows the new `unpack/<ver>` before building.
- Original NewsLeecher binaries at repo root are analysis refs — never modify.

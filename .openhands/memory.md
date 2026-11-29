# NewzCrawl (reverse repo) — project memory

## Status
- v0.3.1 (2026-11-29): **Bundled ParPar upgraded to v1.2.0.** `tools/par2/par2.exe`
  is now the ParPar v1.2.0 CLI (replaces v1.1.1, which "didn't work" in some
  cases). The v1.2.0 CLI is NOT one of the ParPar GitHub *release* assets
  (those are the ~71 MB WPF app); it is built from the `Par2.Cli` console
  project at tag v1.2.0:
  `dotnet publish Par2.Cli\Par2.Cli.csproj -c Release -r win-x64 --self-contained true
   -p:PublishSingleFile=true -p:EnableCompressionInSingleFile=true
   -p:IncludeNativeLibrariesForSelfExtract=true -p:DebugType=none -o out` → ~35 MB `par2.exe`.
  New v1.2.0 features NewzCrawl now benefits from: salvage of damaged `.par2`
  volumes, matching renamed download parts (`x.7z.001.1`), clearer "waiting"
  message, `.par2` deletion + per-file repair logged, monitor skips unchanged
  sets. The CLI contract NewzCrawl drives (create/verify/repair/monitor +
  `set <id>: ...` log lines) is UNCHANGED, so no repair.py changes were needed.
  Verified on the VM: create→verify→corrupt→repair, and `monitor -t2 <dir>`
  repairing a corrupt set then removing its 9 `.par2` files. 159 tests pass.
  Published as GitHub release v0.3.1.
- v0.3.0 (2026-11-29): **ParPar v1.1.1 integration.** Repair engine switched
  from par2cmdline to ParPar (kooijmanknoworries/parpar) v1.1.1 CLI
  (create/verify/repair/monitor). Auto-repair now uses ParPar's long-lived
  `monitor` engine: `par2.exe monitor -t<seconds> <downloads>` (interval is
  ONE token, not `-t <seconds>`), parsing set-level log lines into
  verified/repaired/waiting/error. One-shot scan (RepairWatcher.scan_once,
  also used by the manual /api/repair/scan) groups main+volume .par2 files
  by set -> one result per set. Settings migrate `par2cmdline_path` ->
  `par2_path`. tools/par2/par2.exe is now the real 35 MB ParPar CLI
  (sha256 149b2418...). Web repair tab shows `waiting` + code. 159 tests
  pass locally; all pass on the Windows VM except the pre-existing
  POSIX-only test_extract.py fakes (shell scripts). Built + verified on the
  VM: portable app boots (v0.3.0, par2_available=True) and spawns the
  monitor as a live child; installer installs/runs/uninstalls cleanly.
  Published as GitHub release v0.3.0 (Setup exe 92.7 MB + portable zip
  113.3 MB).
- v0.2.2 (2026-11-28): SSL fix + two install bugs found while installing it
  on the Windows VM and building 0.2.2 there:
  1. SSL error fix (from 0.2.1): defaults now port 563 + use_ssl=True;
     SSL/port mismatch shows "did not answer with TLS… SSL usually uses 563"
     instead of raw [SSL: WRONG_VERSION_NUMBER].
  2. settings.json loader now tolerates a UTF-8 BOM (PowerShell 5.1 / old
     Notepad writes one; plain utf-8 made the loader reject the whole file
     and silently reset ALL settings to defaults).
  3. par2cmdline_path resolved against app_root() (Core._resolve_tool), not
     CWD — in the frozen/installed build par2_available was False (auto-repair
     silently never ran). Unpack already resolved correctly; sevenzip_path is
     unused (7z.exe is found next to unpack.exe).
  Installed on VM: C:\Users\dev\AppData\Local\Programs\NewzCrawl (0.2.2),
  user settings fixed (port 563, no BOM). E2E verified on the installed
  exe: connect ok, connected=True, par2=True, unpack=True. 154 tests pass.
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
- None. v0.3.1 (ParPar v1.2.0) verified end-to-end on the VM and published at
  https://github.com/kooijmanknoworries/reverse/releases/tag/v0.3.1

## Notes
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
- Original NewsLeecher binaries at repo root are analysis refs — never modify.

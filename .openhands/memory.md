# NewzCrawl (reverse repo) — project memory

## Status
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
- None. v0.2.2 installed on the VM and verified end-to-end; published as
  GitHub release v0.2.2 (Setup exe + portable zip, sha256-verified) at
  https://github.com/kooijmanknoworries/reverse/releases/tag/v0.2.2

## Notes
- Run: python -m newzcrawl.app (or --browser/--headless).
- Test: python -m pytest newzcrawl/tests/ -q (154 passing).
- Build on Windows VM (source at C:\work\nc-021):
  `pyinstaller NewzCrawl.spec --noconfirm --clean` then
  `& '<LOCALAPPDATA>\Programs\Inno Setup 6\ISCC.exe' NewzCrawl.iss`
  (ISCC is per-user, not on PATH; python 3.12 + PyInstaller preinstalled).
  Install over existing: `Start-Process dist\NewzCrawl-Setup-<ver>.exe -ArgumentList /SILENT -Wait`.
- VM installed app: C:\Users\dev\AppData\Local\Programs\NewzCrawl;
  user data + settings.json: %APPDATA%\NewzCrawl.
- Publishing a release: build on VM (see above) + portable zip
  (dist/portable/ = NewzCrawl.exe + NewzCrawl.bat + tools\*, Compress-Archive),
  scp both back, POST /releases (tag vX.Y.Z), then upload assets to
  upload_url with ?name=... (Content-Type octet-stream / zip).
- tools/ is bundled in-repo (par2.exe, 7z.exe, unpack/ self-contained .NET8).
- Original NewsLeecher binaries at repo root are analysis refs — never modify.

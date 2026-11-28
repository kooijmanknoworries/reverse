# NewzCrawl (reverse repo) — project memory

## Status
- v0.2.1 (2026-11-28): fixed SSL connection error. Defaults are now port 563
  + use_ssl=True; SSL/port mismatch now shows an actionable message
  ("did not answer with TLS… SSL usually uses 563") instead of the raw
  [SSL: WRONG_VERSION_NUMBER]. Verified live against reader2.newsxs.nl:563
  (SSL+563 connects+auths; SSL+119 gives the friendly message). 152 tests pass.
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
- User should re-download/rebuild the portable app for the 0.2.1 fix, or just
  set port 563 in the current build's server dialog (works in 0.2.0 too —
  the code supported 563; the defaults were just wrong).

## Notes
- Run: python -m newzcrawl.app (or --browser/--headless).
- Test: python -m pytest newzcrawl/tests/ -q (152 passing).
- Build on Windows VM: winvm-run ./newzcrawl 'call build_windows.bat' or
  PyInstaller via NewzCrawl.spec; installer via NewzCrawl.iss (Inno).
- tools/ is bundled in-repo (par2.exe, 7z.exe, unpack/ self-contained .NET8).
- Original NewsLeecher binaries at repo root are analysis refs — never modify.

# Bundled external tools

NewzCrawl is **fully self-contained**: the helper tools below are checked
into the repo and copied into the portable build, so there is nothing to
collect by hand. They live here in the source tree and under the app's
`tools/` folder at runtime.

## `tools/7z/7z.exe`
7-Zip command line (7-Zip 26.05, x64; https://www.7-zip.org/a/).

## `tools/par2/par2.exe`
**ParPar** (https://github.com/kooijmanknoworries/parpar) **v1.3.0** — a
self-contained, zero-install, Windows 10/11 x64 PAR 2.0 recovery-volume tool
(built from the `Par2.Cli` console project, so nothing needs to be installed
on the target). v1.3.0 repairs files with bytes deleted or inserted in the
middle (the shifted blocks after the gap are found by a sliding rolling
CRC-32 scan, the file is rebuilt and verified against its full-file MD5
before the damaged original is replaced, which is kept as `<name>.1`);
v1.2.0 added salvage of partially-damaged recovery volumes and matching of
renamed download parts (e.g. `movie.7z.001.1`).
It speaks the same `create` / `verify` / `repair` verbs as par2cmdline and adds
a `monitor` engine. NewzCrawl uses both:

* the **auto-repair watcher** runs `par2 monitor -t<N> <downloads>` as a
  long-lived process. The monitor repairs a set as soon as enough recovery
  data is present, *never blocks on one incomplete set*, and removes a set's
  `.par2` files once it is verified or repaired.
* the **manual "Verify & Repair"** button runs a one-shot `par2 r` per set.

## `tools/unpack/`
The **Unpack** app (self-contained .NET 8, Windows 10/11 x64;
https://github.com/kooijmanknoworries/unpack) **v1.4.2** — a portable
archive password extractor. NewzCrawl drives its CLI:

```
unpack.exe <archive> <password-list.txt>
```

It tries each password in the list with the bundled 7-Zip engine and, on
the first match, extracts to `unpack_<name>/` next to the archive. NewzCrawl
watches `downloads/` and calls this automatically for ready archives (see
`newzcrawl/extract.py`). Add the passwords of your encrypted archives to
`passwords.txt` next to the app (or point `password_list_path` at your own
list).

**v1.4.2** fixes a watch-mode false positive: a *complete* native 7-Zip
multi-volume split whose **headers are encrypted** (the default) used to be
reported as "some parts are missing — will retry" whenever the first
candidate password was wrong, because that failure output is
byte-identical to an incomplete split. Native-set completeness is now
decided from the files on disk (`SplitParts.IsNativeSetComplete`) instead of
7-Zip's output, so a complete set proceeds to the normal password search
while a genuinely incomplete set still waits and retries. Manual/CLI mode
(the one NewzCrawl drives) was never affected and is unchanged. The fix
applies to Unpack's own GUI/watch folder (NewzCrawl does not run it) and
ships with the bundle.

**v1.4.1** fixed native 7-Zip multi-volume split archives end-to-end
(manual, watch and CLI). NewzCrawl drives the one-shot CLI and its own
watcher only hands it *complete* sets (grouping a native 7z multi-volume
set `movie.7z.001/…`, no `movie.7z`, and passing the **lowest part**), so
this is the part that affects auto-extraction:
* **a set with only numbered parts and no main archive file**
  (`example.7z.001`, `example.7z.002`, …, no `example.7z`) now extracts —
  7-Zip is pointed at the first numbered part of the set; pointing Unpack
  at *any* part (a middle volume included) resolves to the correct entry
  volume; the same applies to native zip (`.z01…`) and rar (`.r00…`)
  splits.

The other two v1.4.1 fixes apply to Unpack's GUI/watch folder (which
NewzCrawl does not run) and ship with the bundle:
* **incomplete multi-volume sets are "waiting for the missing volumes",
  not "no matching password"** — in watch mode a set whose volumes are
  still arriving is kept pending and retried;
* **watch mode no longer re-probes already-processed multi-volume sets**
  (every volume of a handled set is recognised, so periodic sweeps no
  longer re-queue `.002…` and flood `unpack.log` with "already present").

**v1.4.0** added (in the Unpack GUI / watch mode — not used by NewzCrawl's
one-shot CLI driver, which always keeps the archive):
* **automatic detection and joining of generic split archive parts** —
  files cut by an external splitter (`archive.zip.part001/.part002/…`,
  `archive.rar.001/.002/…`) are combined back into the original archive and
  then cracked + extracted normally; watch mode self-heals a set whose
  parts are still arriving (never extracts while incomplete, waits and
  re-joins as parts land) and never re-joins a combined file that already
  exists. Native multi-volume sets (`.rar`+`.r00…`, `.7z`+`.7z.001…`) are
  still opened directly by 7-Zip and never joined;
* the v1.2.0 opt-in **"delete the archive after a verified extraction"** —
  the original archive and every part of a split set (including joined
  generic parts) are removed only after a complete, verified extraction;
  never on a failed password search or a partial/missing-volume result (off
  by default, remembered in `unpack.settings.json`);
* the v1.1.1 watch-folder fixes — existing files are never overwritten
  (`-aos`) and unencrypted archives are tried first with no password.

All tool paths are configurable in the app (Settings → `sevenzip_path`,
`par2_path`, `unpack_path`), either relative to the app folder (as
above) or as absolute paths. If a tool is missing, the affected feature
degrades gracefully and reports "tool not found" instead of crashing.

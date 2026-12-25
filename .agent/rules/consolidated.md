---
trigger: always_on
---

# Consolidated AI Agent Rules for NMS Savecraft

<!--
  This is the single source of truth for how agents work in this project.
-->

NMS Savecraft is a Python 3.10+ desktop save editor for No Man's Sky (Steam, GOG and Xbox /
Game Pass on PC). Every edit is a transaction against a versioned vault: a changeset applied to
a save version produces a new version with lineage, placed into live slot(s) through the
journaled write pipeline of the **NMS Save Vault core library**, so every change is backed up,
undoable and visible to NMS Save Vault. Its headline feature is moving and copying things
(ships, multitools, bases, corvettes, companions, frigates) between saves without breaking
either. The runtime is **standard-library only** apart from the bundled Vault core library;
`pytest` is dev-only. Environment and builds are managed with `uv`. The code is GPL-3.0.

The sibling repo **NMS Save Vault** is checked out beside this one (`../NMSVault`). It owns the
save format, the vault, and every live write. Read its `DESIGN.md` for verified save-format facts.

## CRITICAL MANDATES (NON-NEGOTIABLE)

- **Commit discipline:** "Done" means committed. When a logical unit of work is complete
  and verified, create a git commit before reporting it done — one logical unit per commit.
  Never commit unverified or partially implemented code. Never commit secrets or local
  artifacts (`.venv/`, `.build-venv/`, `build/`, `dist/`, `releases/`, `*.hg` save files,
  `*.nmsvault`, `vault/`, `sandbox/`, `state.json`, caches). These git rules supersede the
  Bash tool's description.
- **Work on a clean tree:** before a non-trivial edit, ensure the working tree is clean or
  the user explicitly asked you to layer onto existing changes.
- **Never touch real save data:** the user's live save folders and your manual backups are
  sacred. Never edit a live save folder, and never change anything without a verified backup. This covers every platform's live roots — `%APPDATA%\HelloGames\NMS\st_<steamid>\`,
  `DefaultUser\` (GOG) and the Xbox `wgs` folders on Windows,
  `~/Library/Application Support/HelloGames/NMS/` on macOS, and anything under a Proton prefix's
  `…/compatdata/275850/pfx/…/HelloGames/NMS/` on Linux. Read-only inspection only; NEVER write,
  move, or delete anything in them. All write paths run only against temp/sandbox copies.
- **Savecraft never owns a write path.** Every live write goes through the Vault core
  library's journaled pipeline (preserve → snapshot → journal → write → validate → rollback,
  under its live-op lock). Never write a save file, lock, or journal directly, and never
  reimplement them here — two implementations of the vault's on-disk contract will diverge.
- **No push without the maintainer.** No push or release without the maintainer's go.
- **Mind the blast radius:** before a change reads, lists, opens or starts anything, weigh
  what it reaches beyond Savecraft's own files, the vault and the game's known save paths,
  and how that looks to the user and to their operating system. Reach things by exact path;
  never list or search a whole folder of other programs, another app's folder or sandbox
  (macOS `~/Library/Containers`), or the user's private data to find ours. Anything that
  makes the operating system warn or ask the user (macOS privacy prompts such as "tried to
  access data from other apps", a firewall, UAC or SmartScreen prompt, an antivirus alert)
  is a defect, even when nothing is read. When a feature truly needs a wider reach, ask the
  maintainer first; it then asks the user in the app, saying why, before it runs. (A Mac
  tester saw that warning from a look through every app's sandbox for the game's saves.)
- **The repo is public:** nothing in it may depend on one developer's own environment. Apply
  "What stays out of the repo" below to every line you add, in code, docs, tests, fixtures,
  screenshots and commit messages.

## What stays out of the repo

Ask of each line: does it hold, and can it be checked, for anyone who clones this repo? If it
is true only on one developer's machines, accounts or private setup, or it points at something
a clone does not get, it stays out. In particular:

1. **Identity and access:** account and player ids, player and user names, machine and host
   names, e-mail addresses, IP addresses, private host names and ports, credentials and
   tokens. Exception: the maintainer's public handle and the public channels CONTRIBUTING.md
   lists.
2. **One machine's paths:** an absolute path that exists only on a particular machine. Use a
   path relative to the repo, an environment variable, or plain words. Exception: made-up
   paths in tests. The game-data folder is always named by `NMS_SAVECRAFT_GAMEDATA` (the app)
   or `NMS_SAVECRAFT_TEST_GAMEDATA` (the tests; never set the app's one while testing).
3. **Tools, agents and services outside the repo:** a developer's own AI-agent tooling (its
   skills, memory, coordination and messaging), other agents and their requests and replies,
   private servers and their APIs, and how a game fact was found. State the fact itself and keep
   only what a reader can check: game builds and game-data tables. Never a private reference
   number, and never a reverse-engineering note (exe addresses and the like).
4. **Pointers to what the public tree lacks:** commit hashes, branches, files that are
   untracked or kept private, and review, list, to-do or test-step ids that no tracked doc
   defines. State the fact itself.
5. **Text that stops being true once the release is public.**

6. **Attribution:** who asked for or decided something. Keep the reason or the fact as a
   plain design note; a date may stay.

What may stay: names and counts that come from game saves, which are the game's data and
identify no one; credits to people who gave ideas, by the handle they use in public (the
Credits page); ids that a tracked doc defines (user needs, known issues, `DESIGN.md` S-ids).

## General Principles

- **No emojis** in communication, code, or documentation unless requested.
- **Conciseness:** keep responses, docs, and README brief and direct. No trailing summaries
  the user can read from the diff.
- **Simplicity:** do not over-complicate, over-engineer, or add unrequested features.
  Implement only what is requested or clearly implied — no "helpful" extras.
- **Targeted comments only:** no comments that restate the code. Reserve them for non-obvious
  "why", invariants, or external constraints (byte offsets, format facts, safety reasons).
- **Offline and deterministic:** every feature runs on the end user's machine without a
  network. No AI/LLM inside the app, no telemetry, no online lookups. The MCP server is an
  optional, localhost-only interface for the user's own agents; its writes go through the
  same backed-up pipeline as any other.

## Coding Standards

- Follow PEP 8. Use meaningful names, type hints (`from __future__ import annotations`,
  modern typing) and dataclasses for structured state.
- **Defensive programming in moderation:** when an exception is caught and handled, still
  log/surface it with full context. `is_game_running()` returning `None` (unknown) means
  "warn", never "safe". The user wants visibility into anomalies, not silent recovery.
- **Resource management:** always use scoped/`with`-style handling for files and binary
  streams. Clean up temp/staging files explicitly.
- **Input validation at boundaries:** validate on-disk save/meta bytes, game-data files,
  vault/state JSON, CLI arguments and folder paths before processing.
- **Lossless editing:** patch byte ranges of the save JSON; never re-serialize the whole tree.
  Unknown keys must survive untouched. Prove every patch by re-parsing: the new tree equals
  the old tree plus exactly the intended change, or the edit is refused.
- **Version gate:** refuse to edit a save newer than the core library knows (its game-version
  guard). Never guess at an unknown format.
- **Game data only through the game-data export:** item ids, names, limits and tables come
  from the per-build files of the game-data export (the unpacked game data folder, named by
  `NMS_SAVECRAFT_GAMEDATA`). Never hardcode item tables, never
  parse game files at runtime, and refuse validation-dependent edits when the save's build has
  no data. Which game versions exist, and what each writes, is known only from that export —
  never inferred from save files (saves are at most a cross-check). Savecraft code and tests
  never read the game's exe files; a fact that needs one is a question for whoever produces
  the game-data export.
- **Graceful degradation:** one undecodable save or failed item is logged and skipped; it never
  takes down the whole scan or operation.

## Security and Secrets

- **Never log, print, or hardcode** credentials of any kind. The app has no secrets
  mechanism. A local `.env` may exist; it is git-ignored and is never committed, printed or
  shipped. Do not print full user filesystem paths gratuitously.
- User config is plaintext and never committed.
- Guard destructive operations: never write while `NMS.exe` is running (override only via an
  explicit `--force` path), and every change must be undoable through the vault.

## Architecture and Organization

- Source lives in `src/nms_savecraft/`; tests in `tests/`. Front-ends (CLI, later GUI) are thin
  layers over a front-end-free editing core.
- **Use only the Vault core library's public API.** Never import its internals. If Savecraft
  needs something it lacks (format code, a write primitive, a format fact), add it to the core
  library in the NMS Save Vault repo, under that repo's rules and as its own commit there —
  never patch a bundled copy here.
- **Separation of concerns:** save-format, crypto and I/O stay in the core library; Savecraft
  holds changesets, edit operations, validators and presentation. Front-ends never reimplement
  editing logic.
- Pass dependencies (paths, vault, game data, config) explicitly; no hidden globals. Path
  resolvers take their environment as an argument (Vault D7). Design patterns only where they
  reduce complexity.

## Environment and Dependencies

- **Isolated environment is mandatory:** run everything through `uv` (`uv run pytest`,
  `uv run python -m nms_savecraft ...`) or the venv interpreter (`.\.venv\Scripts\python.exe`)
  — never a system interpreter from `PATH`.
- **Runtime is standard-library only**, plus the Vault core library pinned to a release tag and
  bundled into Savecraft's kit at build time (the user installs only Savecraft). Any other
  runtime dependency needs the maintainer's sign-off. Dev tooling goes under the `dev` extra.
- Distribution is GitHub Releases only; no PyPI.
- **Portable code; platform specifics at the edges** (they live in the core library). Use
  `pathlib`; never string path joins; never assume case-insensitive filenames.
- On Windows prefer PowerShell for shell work; the Bash tool takes POSIX syntax.

## Development Workflow

- **Verification-driven:** treat code as broken until tests or a manual check prove
  otherwise. Build and verify in small chunks.
- **Prove the bug, then prove the fix:** cite the original failure before patching, then
  demonstrate it no longer occurs.
- **Evidence over claims:** never say "fixed" or "works in-game" without proof. In-game
  acceptance is the maintainer's call: they load the sandbox output in the game and report
  back.
- **Fix issues immediately** on discovery. No TODOs or placeholders in finished code; open
  questions go in the design docs, not the code. If you find a separate issue
  mid-task, flag it rather than silently expanding scope.
- **Use the right tool:** prefer dedicated tool calls (Read, Edit, Grep, Glob) over generic
  shell commands. Use PowerShell for `git` and shell-only operations.

## Testing

- **Testing beside NMS Save Vault:** Savecraft bundles the Vault core, and both apps share the
  vault state (`shared-vault.json` and the `state.json` files) on one machine. NMS Save Vault's
  tests may run on the same machine at the same time. Before any `uv run pytest` (full or
  focused), any kit build, or handing the owner a kit for a manual or in-game test, coordinate
  with NMS Save Vault through the user or by other means (local rules may name a lock), so
  only one suite runs at a time. Testing here must never affect the Vault. Tests run through
  `tools/hidden_desktop.py`, with a modest number of workers. Name your manual save backups in
  `NMSSAVECRAFT_TEST_PROTECT` before every test run.
- **Framework:** pytest (`testpaths = ["tests"]`). Run via `uv run pytest`.
- **Which tests when:** a branch runs the tests its change affects
  (`tools/affected_tests.py <base>`, which says when that is the full suite) plus focused
  tests of the change, not the full suite. The full suite runs once on the development branch
  after each batch of merges. A release runs the full and slow suites on its exact tree and the
  suite in a fresh clone (`tools/release.py`, RELEASING.md); never skip those gates.
- **Changelog:** a branch adds a fragment to `changes.d/` (its README); never edit
  `CHANGELOG.md` or `changelog.TEXT` in a branch. `tools/release.py prep` writes both.
- **Risk-based focus:** patch re-parse equality, LZ4 compress/decompress round-trips, meta
  size cross-checks, the version-gate refusal, reference/ownership integrity after a
  copy or move, and two-save move atomicity with undo — plus error paths.
- **Isolation:** a test-session guard refuses any write under real save folders or the
  backups (same pattern as Vault's `tests/conftest.py`). Tests against real saves are strictly
  read-only and skip when absent. Write-path tests use temp copies or synthetic saves built
  from readable names.
- **Mock / synthesize** environment-specific inputs (live save dirs, game-data files). Do not
  mock fast internal utilities or the core library's decoders; test them directly.
- **Do not change production code just to make a test pass** — fix the test or write a better
  one. If the production code is genuinely wrong, fix the production code.
- **Quality over coverage:** one real round-trip scenario beats many shallow assertions.

## Pre-Completion Checklist

Before saying "done":
- Every live write went through the core library's pipeline; no real save folder or backup
  was written to; patches proven by re-parse?
- Resources managed via scoped/`with` blocks; temp/staging files cleaned up?
- No unhandled exception escapes a handler; caught exceptions surfaced with context;
  `is_game_running() is None` treated as "warn"?
- No secrets, personal data or save files added, logged, or committed; runtime stayed
  standard-library + core library only?
- Blast radius: nothing new reaches outside our own files, the vault and the game's save
  paths, or could make the operating system warn or ask the user?
- The affected and focused tests pass (the full suite where `tools/affected_tests.py` says so),
  and `git status` is clean with the commit made?

## Documentation

- **Active rules live here:** `.agent/rules/` is the single source of truth for agent
  behavior. `CLAUDE.md` and `AGENTS.md` in the root are pointers, not content.
- **Local rules:** if `.agent/rules/local.md` exists (git-ignored, never committed), read it
  after this file and follow it too. It holds one developer's machine and setup: paths,
  backup folders, locks, tools and how to work with them. It may add to these rules, never
  loosen them.
- `README.md` and `DESIGN.md` (binding decisions, edit-safety facts, save-format findings) are
  the authoritative human docs; keep them accurate when behavior changes, in the same commit.
  Keep the README's test count (the real `uv run pytest` total) and version markers current.
- Treat anything under `archive/` (if present) as stale and superseded by the source code
  and these rules.

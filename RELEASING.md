# Releasing NMS Savecraft

How to make a release of NMS Savecraft, after each game update or for any new version. Windows
and PowerShell, with `uv`, Git and the GitHub CLI (`gh`). Nothing is pushed or published
without the maintainer's go.

## Why a game update needs a release

A game update usually brings a new save version (the save's `BaseVersion`). Every save the new
game writes has it. The NMS Save Vault core and Savecraft change a save newer than they know
only after a warning, and without the new game's item names, limits and tables. So after an
update, the game data, the core and Savecraft move together, in one kit, and saves of the new
version are changed without a warning again.

Users get new game data only with a new kit: there is no data-only update in the app.

Release on the new game version, not before it. There is no warning before an update: start
when the game has updated.

## 1. Game data

Get the new game data from the game-file unpacking (see [CONTRIBUTING.md](CONTRIBUTING.md)).
Check the newest set's `sets/<build>/set.json`: its `game.base_versions` must name the new save
version. `packaging/bundle_gamedata.py` refuses to bundle a newest set without any.

Note what the update changed in the save format: a new save version, a new meta format or
length, new top-level save keys, and save fields added, removed or retyped. Steps 3 and 4
depend on it.

## 2. Saves of the new version

Savecraft never edits a save version it has not seen. Load two or three saves in the new game
and save each one; NMS Save Vault keeps them in the vault. That gives:

- saves of the new version, for the core's selftest and the slow real-data tests;
- playthroughs saved in both the old and the new version, which formatdiff needs (step 4).

## 3. The core (NMS Save Vault)

The core must know the new save version first. In the NMS Save Vault checkout
(`../NMSVault`), follow its own `RELEASING.md`: raise the known game version, handle any new
meta format or top-level key, test, bump the version, and publish its release with its core
wheel.

Savecraft's kit takes that released wheel (`-CoreWheel`, step 7), or the core built from
`../NMSVault` checked out at the release tag.

`-CoreWheel` takes only a wheel pinned in `packaging/core-wheels.sha256`. For a new core wheel
(a Vault release or a core-only release), add the line this prints, the SHA-256 published
with the wheel and its file name, to that file and commit it:

```
gh release view <tag> -R GoodGuysFree/nms-save-vault --json assets --jq '.assets[] | select(.name|endswith(".whl")) | (.digest|ltrimstr("sha256:")) + "  " + .name'
```

The build refuses a wheel with no line there, or with a different SHA-256.

## 4. Savecraft

1. Point the core at the new release: check `../NMSVault` out at its release tag, then
   `uv sync --extra dev`.
2. In `src/nms_savecraft/writer.py`:
   - add the new release to `RELEASES` (`<save version>: "<game release>"`). The window title
     shows the newest one;
   - `SAME_FORMAT` names the older save versions Savecraft changes as the newest one. When the
     update added, removed or retyped no field that Savecraft writes, add the new version to
     every entry, and add an entry for the previous version. A save keeps its own version
     stamp: never restamp it.
3. Confirm it on the playthroughs from step 2. formatdiff reads the vault, read-only:

   ```
   uv run python -m nms_savecraft.formatdiff <old version> <new version> --data <game-data export>
   ```

   Write what it shows to `docs/research/format-diff-<old>-<new>.md`, as the earlier ones do.
4. Update `tests/test_older_saves.py` (`SAME_FORMAT`, `RELEASES`) and
   `tests/test_window_title.py`.
5. Anything else the update changed that Savecraft relies on: test first, then fix.
6. A new expedition: its rewards and unlocks come with the game data. Check them on the
   Unlocks page with a save of the new version.
7. A fragment in `changes.d` for what users will notice (see its README); commit.

## 5. Prepare the release

The maintainer picks the version number. Then:

```
uv run python tools/release.py prep <version>
```

It writes the version into `pyproject.toml`, `src/nms_savecraft/__init__.py` and the README's
status line; the release's part of `CHANGELOG.md` (`## <version> - <date>`) from the
fragments in `changes.d` (see its README), and the app's copy of it (`TEXT` in
`src/nms_savecraft/changelog.py`, which the Changelog page and What's new show); and deletes
the fragments. A release shows at most seven highlights: with more, prep stops and says so,
and you merge fragments first. It also writes `dist\release-notes-<version>.md` from
`docs/release-notes-draft.md` and `docs/known-issues.md`: write its intro, check its Known
issues against `docs/known-issues.md`, and leave the checksum placeholders for the kits step.

Read every user-facing line again for what it implies, not only what it says (README,
changelog, release notes, kit READMEs, in-app help), then commit. The kits refuse a tree with
uncommitted changes.

## 6. Tests

```
uv run python tools/release.py test --gamedata <game-data export>
```

It runs the full suite and then the slow suite (`-m slow`), both with 4 workers through
`tools/hidden_desktop.py`, with `NMS_SAVECRAFT_TEST_GAMEDATA` set (never
`NMS_SAVECRAFT_GAMEDATA`), and prints each one's counts and failures. Both must pass. The slow
tests read copies of the real saves and the vault, and the game-data export, read-only. A test
that takes over 150 seconds is stopped and counted as failed, by name; the log in
`dist\release-tests` shows where it stood. On
a pass it records the tree tested (`dist\release-<version>-tested.txt`): the kits are built
only from that tree, so no further full run is needed. Change anything and run it again.

Then a short check by hand, on a copy of a save, never a live one: open it, make one edit,
apply it and undo it; open Outfits and Unlocks; the window title shows the new game version.

If your setup has a test lock (only one suite on the machine at a time), name its script with
`--lock` or `NMSSAVECRAFT_TEST_LOCK`, with `--who` and `--session`: every stage that tests or
builds then waits for the lock, checks it holds it, and releases it when done.

## 7. A fresh clone, and the kits

```
uv run python tools/release.py fresh-kits --core-tag <core tag> --core-wheel <core wheel> --gamedata <game-data export>
```

Both at once (a build opens no window):

- **fresh**: clones the checked-out branch from this checkout and the core from `../NMSVault`
  at `<core tag>` into a folder beside this checkout (`<checkout>-fresh`, emptied
  first), with user folders of its own, and runs the suite there without game data, as a new contributor would. It must pass.
- **kits**: makes the release commit on `main`: the tested tree, with main's last release as
  its parent and the release's highlights as its message (main is not checked out). From it,
  in a temporary worktree beside this checkout, it builds the Windows kit
  (`build_portable.ps1 -GameData -CoreWheel`), its zip (`make_release_zip.ps1`) and the Linux
  and macOS kits (`build_posix_kit.py all`), and copies them into `dist\`, the Windows kit
  into `dist\official-dev` too. It checks each `.sha256` and fills the checksums and the core
  into the release notes.

Each also runs alone (`fresh ...`, `kits ...`). `dist\` then holds:

- `NMSSavecraft-<version>-windows.zip` and its `.sha256`;
- `NMSSavecraft-<version>-linux-x86_64.tar.gz` and its `.sha256`;
- `NMSSavecraft-<version>-macos-arm64.tar.gz` and its `.sha256` (nobody has run it on a Mac
  yet: the release notes say so).

- `NMSSavecraft-<previous>-to-<version>-windows.update`, `...-linux-x86_64.update` and their
  `.sha256`: the update kits, the files that changed since the release before. `kits` makes each
  from the two releases' own kits, so the previous release's Windows zip, Linux archive and their
  `.sha256` must still be in `dist\` (it stops if not).

Savecraft's updater (0.1.2 and later) reads the list of releases and downloads the kit of every
release between its version and the new one. It takes the whole kit instead when the major
version changed, the minor version is more than one ahead, a release on the way has no update
kit, or the kits add up to more than 50 MB. So never leave an update kit out of a release, and
never delete or replace one that is published.

`dist\NMSSavecraft\BUILD-INFO.txt` names the release commit, the core wheel and its SHA-256.
Start the Windows kit once: the window title shows the new game version.

## 8. The GitHub release (the maintainer's go)

Publish the NMS Save Vault release first: Savecraft's kit carries its core. `kits` prints the
commands, with the version filled in. They push main and the tag, create the release as a
draft, upload the kits, compare each asset's digest with its `.sha256`, and only then publish
it as the latest:

```
git push origin main
git tag v<version> main
git push origin v<version>
gh release create v<version> -R GoodGuysFree/nms-savecraft --verify-tag --draft --title "NMS Savecraft <version>" --notes-file dist\release-notes-<version>.md
gh release upload v<version> -R GoodGuysFree/nms-savecraft <each kit, the update kits, and their .sha256 files>
gh release view v<version> -R GoodGuysFree/nms-savecraft --json assets --jq ".assets[] | .name + \"  \" + .digest"
gh release edit v<version> -R GoodGuysFree/nms-savecraft --draft=false --latest
```

The repository has immutable releases turned on: once a release is published, its files and
its tag can no longer be changed or added to. So every file, the update kits included, is
uploaded while the release is still a draft, and checked by its digest before it is published.
A mistake found after publishing is fixed by a new version.

The tag is pushed before the release is made (creating a release together with a new tag has
failed on GitHub's side before). The Windows zip must be the only `.zip` in the release:
Savecraft's update check takes the first `.zip` of the latest release.

# Changelog fragments

Each change that users will notice adds one small file here, in the branch that makes it.
Branches never edit `CHANGELOG.md`: at a release, `tools/release.py prep <version>` writes the
release's part of `CHANGELOG.md` (and the app's copy in `src/nms_savecraft/changelog.py`) from
these files, in the order of their names, and deletes them.

One file a highlight, named for the change (`corvette-parts.md`; start a name with a number to
put it first). The file holds one highlight line and its detail under it, as `CHANGELOG.md`
does:

```
- Shortcuts with any keyboard layout.
  - On Windows, letter shortcuts like Ctrl+C, Ctrl+V and Ctrl+A now work when a non-Latin
    keyboard layout is active, in text boxes too.
```

- The highlight is one line of at most 60 characters, `- ` included.
- Under it, at least one detail: indented lines; an indented `- ` starts each detail bullet
  (at most 450 characters each).
- Nothing else: no heading, no text outside the highlight and its detail.

`tests/test_changelog.py` checks every file here by these rules. A release shows at most seven
highlights: with more files than that, `prep` stops and asks you to merge some (one highlight,
several detail bullets) first. Several changes to the same thing can share a file from the start.

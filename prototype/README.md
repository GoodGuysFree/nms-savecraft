# UI prototype

A clickable Tkinter prototype of NMS Savecraft's **end-state** UI, used to design the app
before building it (`docs/roadmap.md`, phase 2). It is a design artifact, not product code:
demo data only, nothing is read from or written to any save.

```powershell
uv run python prototype/run.py
```

- **Preview** (top right) switches between the end state and the two release candidates
  `docs/roadmap.md` names: A (read-only) and B (editing). What a release does not include is greyed out and marked "(later)".
- Demo data is made up (`savecraft_proto/demo.py`). Item icons are borrowed from an icon catalog
  folder named by `NMS_SAVECRAFT_PROTO_ICONS`, when it is set; otherwise slots show the item
  name.

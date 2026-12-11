# Xbox writes: what is ready, what is missing (2026-11-10)

Superseded: Xbox / Game Pass writes have since been built. Kept as the record of the plan.

It was decided (2026-11-09) that Savecraft writes Xbox / Game Pass saves only after in-game
checks of the Steam writes. This note was the groundwork for that step, read from the code; no
Xbox write was built then.

## Ready

- **The rebuild.** `saveedit.rebuild("xbox", ...)` already makes an edited Xbox save: the data
  compressed again and the 360-byte meta's size (0x10) set, refused for a meta of another
  length or a newer game.
- **The placing.** The core's live operations place Xbox versions into a slot (restore, swap,
  promote, Steam-to-Xbox moves): the `containers.index`, the per-slot container and its blobs,
  the quota warning, rollback and undo.
- **The reading.** Savecraft reads Xbox saves already (`api.scan_save_dir`, `api.read_member`).

## Missing

1. **Core, `liveops/edit.py`.** `_gates` refuses every slot that is not Steam, and `_stage`
   stages the edited save as a Steam folder (`save*.hg`, `mf_save*.hg`, the meta encrypted for
   the slot's ordinal). An Xbox edit needs `_stage` to write the edited blob and its meta into
   a temporary `wgs` layout (`containers.index`, the slot's container file and blobs, as
   `msstore` writes them), so `versions.add_from_folder` keeps it as an Xbox extract; then
   `plan_place` places it as any Xbox version.
2. **Core, `plan_duplicate`.** The new id goes into the Xbox meta's slot-id field
   (`msstore.MS_OFF_SLOT_ID`, as `convert.py` copies it), and the target is an Xbox slot that
   has no container yet.
3. **Core, account data.** `plan_unlock` writes Steam account data only; the Xbox account
   blob is another container.
4. **Savecraft.** Remove the "Steam saves only, for now" checks in `gui/actions.py`
   (currencies, edits, copies, moves, unlocks, duplicate) and in `writer`, once the core
   accepts Xbox slots; the Changes page and undo need no change (they go through the core).
5. **Tests.** Synthetic `wgs` fixtures (NMS Save Vault's `tests/test_xgs.py` and the `msstore`
   tests make them), one per edit kind, then a read-only probe of a copy of an Xbox backup (never
   your manual backups themselves) to check every edited save reads back.

## Order

Core 1 and its tests first (every held change then works on Xbox), then 2 and 3, then
Savecraft 4. Each is a core change, so it ships in an NMS Save Vault release.

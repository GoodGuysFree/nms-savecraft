<!-- patch day 2026-11-25: Steam build 26918301, NMS.exe 186686, BaseVersion 4235 (7.15). Measured on a vault of 3 playthroughs saved in 7.14 and 7.15, with game data 26540391. -->

# Save format: game base version 4234 to 4235

From 3 playthroughs in the vault: the last save of version 4234 against the first of version 4235. Field paths only; no values. A change seen in every pair is the update's; one seen in a few is how those saves were played.

## Added

| Field | Type | Pairs |
|---|---|---|
| `BaseContext.PlayerStateData.Lel` | text | 3 of 3 |
| `CommonStateData.SeasonData.7Cp` | number | 3 of 3 |
| `CommonStateData.SeasonData.QYJ` | bool | 3 of 3 |
| `CommonStateData.SeasonData.gT6` | text | 3 of 3 |
| `CommonStateData.SeasonData.Stages[].Milestones[].TLQ` | list | 1 of 3 |
| `ExpeditionContext.PlayerStateData.Lel` | number | 1 of 3 |

## Removed

| Field | Type | Pairs |
|---|---|---|
| `BaseContext.PlayerStateData.CharacterCustomisationData[].CustomData.Colours[]` | object | 1 of 3 |
| `BaseContext.PlayerStateData.CharacterCustomisationData[].CustomData.DescriptorGroups[]` | text | 1 of 3 |
| `BaseContext.PlayerStateData.CharacterCustomisationData[].CustomData.TextureOptions[]` | object | 1 of 3 |
| `BaseContext.PlayerStateData.GalaxyWaypoints[]` | object | 1 of 3 |
| `BaseContext.PlayerStateData.KnownSpecials[]` | text | 1 of 3 |

## Retyped

| Field | Was | Is | Pairs |
|---|---|---|---|
| `BaseContext.PlayerStateData.CurrentMissionSeed` | text | number | 1 of 3 |
| `DiscoveryManagerData.DiscoveryData-v1.Enqueued[].DD.UA` | number | number|text | 1 of 3 |


## Conclusion

Seen in every pair: only the fields the update added (5 added, none removed or retyped): PlayerStateData.GameSeed (`Lel`) and season data (`7Cp`, `QYJ`, `gT6`; milestones' `TLQ`). The game fills them in when it loads an older save; Savecraft writes none of them. Changes in 1 of 3 pairs are how that save was played. So 7.00-7.14 saves are changed as 7.15's (writer.SAME_FORMAT).

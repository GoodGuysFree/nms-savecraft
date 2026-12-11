"""A stuck mission moved on, back or restarted (user need 14; the game's own
rules and the game data's ``missions`` table). No Tk.

A context's ``PlayerStateData.MissionProgress`` holds one entry per mission the game knows
(per seed for seeded ones): ``Progress`` -1 is not running, 0 to F-1 the stage it is at (an
index into the stage list the table's record gives: the game's own stages first, then the
table's, depth-first), F finished, 2147483647 finished and kept as an id only. The game
re-checks nothing on load; the saved stage begins again.

What Savecraft does, and only in a context whose ``MissionVersion`` is the game data's (41
for 7.14 to 7.15.1; 42 for 7.16, whose lists are 41's too: ALIKE) (older numbering
is translated by the game on load: load and save it in 7.14 first), never for an
expedition's milestones, community missions or missions that unlock things for the account,
nor for the few whose stage numbers the game data withholds:

- **back** to stage k: every stage from there runs again, rewards too (the save keeps no
  record of what was given);
- **skip ahead** to stage k: what the skipped stages would do is lost (rewards, follow-up
  missions, stats); never past a stage that starts a scan event a later stage waits for,
  but one stage on from a reward that gives one when the mission is at it;
- **finish**: ``Progress`` = F;
- **restart**: the game's own reset (-1, ``Data`` and ``Stat`` 0, its participants
  cleared), offered only for a mission the game starts by itself (``AutoStart``); for one
  of the game's own repair missions it runs that repair again.

``Data`` (the stage's scratch value) is set to 0 at every change, as the game does.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from nms_save_vault.core import api

from .edits import Edit, EditError
from . import gamedata
from .gamedata import GameData

#: The MissionVersion 7.14 to 7.15.1 write; the game data says its own (7.16: 42) and only a
#: context of that version is changed (GameData.mission_version).
VERSION = 41
#: The older MissionVersion a set's missions also number alike, by the set's version: 7.16's
#: stage lists are 7.15.1's but for one mission the game data withholds, so a 7.15 save's
#: missions are changed with 7.16 data, in the save's own numbering.
ALIKE = {42: frozenset({41})}
KEPT = 0x7FFFFFFF               # finished, kept in the completed list
CONTEXTS = (("BaseContext", "main game"), ("ExpeditionContext", "expedition"))

#: Stages that change nothing when they are skipped (the game's own rules).
QUIET = {
    "GcMissionSequenceWaitForConditions", "GcMissionSequenceWait",
    "GcMissionSequenceWaitRealTime", "GcMissionSequenceShowMissionUpdateMessage",
    "GcMissionSequenceShowMessage",
    "GcMissionSequenceShowHintMessage", "GcMissionSequenceDetailMessage",
    # not GcMissionSequenceBroadcastMessage: it signals other missions ("send done
    # message", "exit loop", "cancel mission"), which may then wait forever
    "GcMissionSequenceWaitForMessage", "GcMissionSequenceWaitForCompletionMessage",
    "GcMissionSequenceShowPodMessage", "GcMissionSequenceSendChatMessage",
    "GcMissionSequenceAudioEvent", "GcMissionSequenceCommunicator",
    "GcMissionSequenceCommunicatorOnTakeOff",
}
#: The game's own stages, which it adds before and after a table's.
GAME_STAGES = {"Wait for mission to be selected", "Auto Generated Mission Start Message",
               "Auto Generated Mission Completed Message"}
START_SCAN = "GcMissionSequenceStartScanEvent"
SCAN_REWARD = "GcRewardScanEvent"


def _marker(s: dict) -> bool:
    """Whether stage ``s`` starts a scan event (a marker): a StartScanEvent stage of any kind,
    or a reward that gives one."""
    kind = str(s.get("type") or "")
    return kind.startswith(START_SCAN) or SCAN_REWARD in (s.get("reward_kinds") or [])
AUTO = ("AllModes", "Seasonal", "OnSelected")


@dataclass(frozen=True)
class Mission:
    context: str                # "BaseContext" or "ExpeditionContext"
    number: int                 # its place in MissionProgress (when it was read)
    id: str                     # the mission id, without "^"
    seed: object                # as the save holds it
    progress: int
    record: dict | None         # the game data's record, None when it has none
    title: str                  # what the mission log calls it, else its id
    table: dict = field(default=None, compare=False, repr=False)   # the game data's missions
    data: object = field(default=None, compare=False, repr=False)  # the game data (its words)

    @property
    def finished(self) -> int | None:
        f = (self.record or {}).get("finished")
        return f if isinstance(f, int) and not isinstance(f, bool) else None

    @property
    def running(self) -> bool:
        return self.finished is not None and 0 <= self.progress < self.finished

    @property
    def stages(self) -> list:
        return [s for s in (self.record or {}).get("stages") or [] if isinstance(s, dict)]


def _psd(root: dict, context: str) -> dict | None:
    psd = api.get(root, context, "PlayerStateData")
    return psd if isinstance(psd, dict) else None


def _id(value: object) -> str:
    return value[1:] if isinstance(value, str) and value.startswith("^") else str(value or "")


def missions(root: dict, data: GameData | None) -> list[Mission]:
    """Every mission entry of both games of the save, as it is now."""
    table = data.table("missions") if data is not None else {}
    out = []
    for context, _label in CONTEXTS:
        psd = _psd(root, context)
        if psd is None:
            continue
        for n, e in enumerate(api.items(psd, "MissionProgress")):
            progress = api.get(e, "Progress")
            if not isinstance(progress, int) or isinstance(progress, bool):
                continue
            mid = _id(api.get(e, "Mission"))
            record = table.get(mid) if isinstance(table.get(mid), dict) else None
            title = ""
            if record and data is not None and record.get("title_id"):
                title = gamedata.plain(data.text(record["title_id"]))
                title = "" if title == record["title_id"] else title
            out.append(Mission(context, n, mid, api.get(e, "Seed"), progress, record,
                               title or mid, table, data))
    return out


def why_not(root: dict, m: Mission) -> str:
    """Why ``m`` is not changed, or "" when it may be."""
    psd = _psd(root, m.context) or {}
    version = m.data.mission_version if m.data is not None else VERSION
    if api.get(psd, "MissionVersion") not in {version, *ALIKE.get(version, ())}:
        return ("this save's game numbers its missions otherwise than Savecraft's game data "
                "does, so Savecraft leaves them alone (a save of an older game: load it and "
                "save once in the game, then try again)")
    r = m.record
    if r is None:
        return "the game data does not know this mission"
    if r.get("stage_numbers") == "withheld" or m.finished is None or not m.stages:
        return "the game data cannot tell this mission's stages for certain"
    if r.get("class") == "Seasonal":
        return ("it is an expedition milestone: the expedition keeps its state in the save "
                "and in your account too")
    if r.get("community"):
        return "it is a community mission: its progress is kept on the game's servers"
    if r.get("account_unlock"):
        return "it unlocks something for your whole account"
    return ""


def caution(m: Mission) -> str:
    """What to know before changing ``m`` (the game's own rules: with care)."""
    r = m.record or {}
    said = []
    if r.get("class") == "Primary" or r.get("is_critical"):
        said.append("It is part of the main story: other missions wait for it, and its "
                    "stages give runes, words and access the story needs.")
    if r.get("telemetry_upload"):
        said.append("The game reports its completion to Hello Games as if it was played.")
    if r.get("requires_settlement") or r.get("class") == "Settlement":
        said.append("It belongs to a settlement, whose own records it does not change.")
    if m.progress == KEPT:
        said.append("The game keeps it as finished, by its id only.")
    return " ".join(said)


#: Classes left out of the list (the mission log's own rule, as the game applies it:
#: running missions only; never a guide; an expedition milestone only while it is the
#: current one, and Savecraft never changes those; every other class needs a title of its own).
#: The log does not filter catalogue entries (Wiki) or milestones, but they are kept out too.
HIDDEN = frozenset({"Guide", "Wiki", "Seasonal", "Milestone"})
#: What stands for a value the game fills in a mission's words (%AMOUNT%, %ITEM%, %SYSTEM%,
#: ...) until it is known how each is filled: never a guessed word.
FILLED = "..."
_TOKEN = re.compile(r"%([A-Z0-9_]+)%")


def listed(m: Mission) -> bool:
    """Whether the game's mission log names ``m``: a title of its own and no guide or entry
    the log leaves out (never internal ids or guide and lore entries)."""
    return m.title != m.id and (m.record or {}).get("class") not in HIDDEN


def _words(m: Mission, text_id: object) -> str:
    """A text id in the game's words, its tokens said plainly; "" when the data has none."""
    data = m.data
    if data is None or not isinstance(text_id, str) or not text_id:
        return ""
    text = gamedata.plain(data.text(text_id) or "")
    if not text or text == text_id:
        return ""
    return " ".join(_TOKEN.sub(FILLED, text).split())


def stage_words(m: Mission, k: int) -> str:
    """Stage ``k`` of ``m`` as the game says it (its objective, else the objective's tip, else
    the step's message: nmsdata 1.10.0), else the stage's kind: "Wait for conditions"."""
    if k == m.finished:
        return "finished"
    s = m.stages[k] if 0 <= k < len(m.stages) else {}
    for key in ("objective_id", "objective_tip_id", "message_id"):
        said = _words(m, s.get(key))
        if said:
            return said
    return plain(str(s.get("type") or "")) + (f" ({s['debug']})" if s.get("debug") else "")


def stage_label(m: Mission, k: int) -> str:
    """Stage ``k`` of ``m`` as people read it: "3: Find the beacon"."""
    return f"{k}: {stage_words(m, k)}"


def repair_name(m: Mission) -> str:
    """One of the game's own repairs, named by what it mends, else by its title or id."""
    case = ((m.record or {}).get("self_repair") or {}).get("case")
    return case[:1].upper() + case[1:] if isinstance(case, str) and case else m.title


def plain(kind: str) -> str:
    """A stage type in words: "GcMissionSequenceWaitForScanEvent" -> "Wait for scan event"."""
    if kind in GAME_STAGES:
        return kind
    words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", kind.removeprefix("GcMissionSequence")).lower()
    return words[:1].upper() + words[1:] if words else "stage"


def _find(root: dict, m: Mission) -> tuple[tuple, dict]:
    """The entry of ``m`` in the save as it is now (by its id and seed, not its place)."""
    psd = _psd(root, m.context)
    for n, e in enumerate(api.items(psd, "MissionProgress") if psd else []):
        if _id(api.get(e, "Mission")) == m.id and api.get(e, "Seed") == m.seed:
            return (m.context, "PlayerStateData", "MissionProgress", n), e
    raise EditError("That mission is not in the save now; the list was read again.")


def _check(root: dict, m: Mission) -> None:
    why = why_not(root, m)
    if why:
        raise EditError(f"Savecraft does not change this mission: {why}.")


def _moves(where: tuple, entry: dict, progress: int) -> list:
    changes = [api.Replace(where + ("Progress",), api.dumps(progress))]
    if api.get(entry, "Data") != 0:
        changes.append(api.Replace(where + ("Data",), api.dumps(0)))
    return changes


def _skip_refusal(m: Mission, k: int) -> str:
    """Why ``m`` is not moved on to stage ``k`` past a stage that starts a marker a later
    stage waits for, naming a stage it can move to; "" when nothing stops it. Finishing
    is never stopped: no stage runs after it."""
    later = m.stages[k:] if k < m.finished else []
    for i, s in enumerate(m.stages[m.progress:k], m.progress):
        if not _marker(s) or not later:
            continue
        event = s.get("scan_event")
        if event and not any(x.get("scan_event") == event for x in later):
            continue
        if i > m.progress:
            return (_skip_refusal(m, i)
                    or f"Stage {i} starts the scan event (the marker) a later stage waits "
                       f"for: move it to stage {i} instead, so the game makes the marker "
                       f"again.")
        if SCAN_REWARD in (s.get("reward_kinds") or []):
            if k == i + 1:              # stuck at the reward that gives it: one stage on
                continue
            return (f"Stage {i}, where it is now, gives a scan event (a marker) a later "
                    f"stage may wait for: move it on to stage {i + 1} instead.")
        return (f"Stage {i}, where it is now, starts the scan event (the marker) a later "
                f"stage waits for, and the game runs it again when the save loads: "
                f"Savecraft does not skip it.")
    return ""


def step_to(root: dict, m: Mission, k: int) -> Edit:
    """The edit that puts the running mission ``m`` at stage ``k``: back (every stage from k
    runs again), ahead (the stages skipped never run) or finished (k = F)."""
    _check(root, m)
    if not m.running:
        raise EditError("Only a running mission is moved to another stage.")
    if not 0 <= k <= m.finished or k == m.progress:
        raise EditError("Choose another stage of that mission.")
    where, entry = _find(root, m)
    if api.get(entry, "Progress") != m.progress:
        raise EditError("That mission moved on since it was read; the list was read again.")
    stages = m.stages
    name = f"mission '{m.title}'"
    if k < m.progress:
        again = [s for s in stages[k:m.progress] if s.get("reward")]
        ask = (f"Every stage of {name} from stage {k} runs again when the save loads, so what "
               f"they give is given again" + (f": {len(again)} of them give a reward."
                                               if again else "."))
        what = f"move {name} back to stage {k}"
    else:
        refused = _skip_refusal(m, k)
        if refused:
            raise EditError(refused)
        skipped = stages[m.progress:k]
        lost = sorted({plain(str(s.get("type") or "")) for s in skipped
                       if s.get("type") not in QUIET and s.get("type") not in GAME_STAGES})
        rewards = sum(1 for s in skipped if s.get("reward"))
        ask = ""
        if lost:
            ask = (f"What the skipped stages of {name} would do is lost: "
                   f"{', '.join(lost)}" + (f" ({rewards} with a reward)" if rewards else "")
                   + ". The game does not give it later.")
        what = (f"finish {name}" if k == m.finished else f"move {name} on to stage {k}")
    group = _group_at(m, k)
    if group is not None:                    # the game tests it on its first update (2.2)
        ask = (ask + f" Stage {k} sits in a part of the mission the game skips when its "
                     f"conditions are met already: then it moves on to stage {group['end']} "
                     f"at once.").strip()
    changes = _moves(where, entry, k)
    if k == m.finished:
        moved, note = _untracked(root, m)
        changes += moved
        ask = (ask + " " + note).strip()
    more = caution(m)
    if more:
        ask = (ask + " " + more).strip()
    return Edit(what, tuple(changes), ask)


def _group_at(m: Mission, k: int) -> dict | None:
    """The innermost group with conditions whose stages hold stage ``k``."""
    found = None
    for g in (m.record or {}).get("groups") or []:
        if (isinstance(g, dict) and not g.get("conditions_empty", True)
                and isinstance(g.get("first"), int) and isinstance(g.get("end"), int)
                and g["first"] <= k < g["end"]):
            found = g                       # sorted outer before inner: the last is innermost
    return found


def can_restart(m: Mission) -> bool:
    """Whether the game starts ``m`` again by itself after a reset (``AutoStart``)."""
    return (m.record or {}).get("auto_start") in AUTO


def restart(root: dict, m: Mission) -> Edit:
    """The game's own reset of ``m``: ``Progress`` -1, ``Data`` and
    ``Stat`` 0, its 13 participants cleared; it starts again by itself when its conditions
    hold. Only for a mission the game starts by itself."""
    _check(root, m)
    if not can_restart(m):
        raise EditError("The game does not start this mission again by itself: a reset would "
                        "leave it waiting for whatever gave it first.")
    if m.progress == -1:
        raise EditError("That mission is not running: it starts by itself when its "
                        "conditions hold.")
    where, entry = _find(root, m)
    psd = _psd(root, m.context)
    changes = _moves(where, entry, -1)
    if api.get(entry, "Stat") != 0:
        changes.append(api.Replace(where + ("Stat",), api.dumps(0)))
    cleared = _cleared(psd, entry)
    if cleared is None:
        raise EditError("This save keeps its missions' participants in another shape; the "
                        "mission is not reset.")
    if cleared != api.items(entry, "Participants"):
        changes.append(api.Replace(where + ("Participants",), api.dumps(cleared)))
    moved, note = _untracked(root, m)
    changes += moved
    repair = (m.record or {}).get("self_repair")
    name = f"mission '{m.title}'"
    if repair is not None:
        what = f"run the game's repair {name} again"
        ask = (f"The game checks again what {name} repairs"
               + (f" ({repair['case']})" if isinstance(repair, dict) and repair.get("case")
                  else "") + ", and gives what is missing.")
    else:
        what = f"restart {name}"
        ask = (f"{name[0].upper() + name[1:]} starts again from its first stage when its "
               f"conditions hold, and gives what its stages give again.")
    more = caution(m)
    return Edit(what, tuple(changes), " ".join(x for x in (ask, note, more) if x))


def _cleared(psd: dict, entry: dict) -> list | None:
    """The 13 participants as the game's reset leaves them, in this save's own spelling: the
    list of a mission the game reset (not running, every UA 0, slot i of type i)."""
    mine = api.items(entry, "Participants")
    for e in api.items(psd, "MissionProgress"):
        parts = api.items(e, "Participants")
        if (api.get(e, "Progress") == -1 and len(parts) == len(mine) == 13
                and all(api.get(p, "UA") == 0 for p in parts)
                and all(isinstance(p, dict) and isinstance(q, dict) and set(p) == set(q)
                        for p, q in zip(parts, mine))):
            return [dict(p) for p in parts]
    return None


def _untracked(root: dict, m: Mission, data: GameData | None = None) -> tuple[list, str]:
    """When the log tracks ``m``, it tracks another mission that runs instead: the one
    tracked before it, else the first that runs (the game clears its tracker); with none, the
    log keeps pointing at it, which is said."""
    psd = _psd(root, m.context)
    base = (m.context, "PlayerStateData")
    if _id(api.get(psd, "CurrentMissionID")) != m.id or api.get(psd, "CurrentMissionSeed") != m.seed:
        return [], ""
    table = m.table or {}
    running = []
    for e in api.items(psd, "MissionProgress"):
        mid, p = _id(api.get(e, "Mission")), api.get(e, "Progress")
        f = (table.get(mid) or {}).get("finished")
        if (mid, api.get(e, "Seed")) != (m.id, m.seed) and isinstance(p, int) \
                and isinstance(f, int) and 0 <= p < f:
            running.append((api.get(e, "Mission"), api.get(e, "Seed")))
    prev = (api.get(psd, "PreviousMissionID"), api.get(psd, "PreviousMissionSeed"))
    pick = prev if prev in running else (running[0] if running else None)
    if pick is None:
        return [], ("The mission log keeps pointing at it until you pick another mission to "
                    "follow in the game.")
    return [api.Replace(base + ("CurrentMissionID",), api.dumps(pick[0])),
            api.Replace(base + ("CurrentMissionSeed",), api.dumps(pick[1]))], ""


def repairs(root: dict, data: GameData | None) -> list[Mission]:
    """The game's own repair missions this save has, that may run again."""
    return [m for m in missions(root, data) if (m.record or {}).get("self_repair") is not None
            and can_restart(m) and not why_not(root, m) and m.progress != -1]


#: Stages that wait at a scan event (a marker) another stage started.
WAITS_AT_MARKER = ("GcMissionSequenceWaitForScanEvent", "GcMissionSequenceGetToScanEvent",
                   "GcMissionSequenceWaitForFriendlyDroneScanEvent")


@dataclass(frozen=True)
class Stuck:
    text: str                   # what the save shows
    stage: int | None           # the stage to go back to that fixes it; None: a hint only


def stuck(m: Mission) -> Stuck | None:
    """What the save alone shows of a stuck mission: it
    waits at a marker, and the save does not show whether the marker still exists; going
    back to the stage that starts it makes the game set it again."""
    if not m.running or not 0 <= m.progress < len(m.stages):
        return None
    here = m.stages[m.progress]
    if here.get("type") not in WAITS_AT_MARKER:
        return None
    event = here.get("scan_event")
    start = next((i for i in range(m.progress - 1, -1, -1) if _marker(m.stages[i])
                  and (not event or m.stages[i].get("scan_event") == event)), None)
    if start is None:
        return Stuck(f"It waits at a marker (stage {m.progress}) whose start Savecraft cannot "
                     f"find in this mission.", None)
    return Stuck(f"It waits at a marker (stage {m.progress}). If the marker is gone, going "
                 f"back to stage {start} makes the game set it again.", start)


def tracking_note(root: dict, data: GameData | None, context: str) -> str:
    """When the mission log follows a mission that does not run."""
    psd = _psd(root, context)
    if psd is None:
        return ""
    current, seed = _id(api.get(psd, "CurrentMissionID")), api.get(psd, "CurrentMissionSeed")
    if not current:
        return ""
    m = next((x for x in missions(root, data) if x.context == context and x.id == current
              and x.seed == seed), None)
    if m is None or m.finished is None or m.running:
        return ""
    return (f"The mission log follows '{m.title}', which does not run: pick another mission "
            f"to follow in the game.")

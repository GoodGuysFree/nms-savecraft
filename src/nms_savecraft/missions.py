"""A stuck mission moved on, back or restarted (user need 14; the game's own
rules and the game data's ``missions`` table). No Tk.

A context's ``PlayerStateData.MissionProgress`` holds one entry per mission the game knows
(per seed for seeded ones): ``Progress`` -1 is not running, 0 to F-1 the stage it is at (an
index into the stage list the table's record gives: the game's own stages first, then the
table's, depth-first), F finished, 2147483647 finished and kept as an id only. The game
re-checks nothing on load; the saved stage begins again.

What Savecraft does, and only to a mission the context numbers as the game data does: its
``MissionVersion`` is the game data's (41 for 7.14 to 7.15.1; 42 for 7.16), or an older one
whose stage list for that mission the update left alike (patch day: only the missions that
changed are refused, :func:`numbers_alike`; a save of a newer game is left alone until
Savecraft has its data), never for an expedition's milestones, community missions or missions
that unlock things for the account, nor for the few whose stage numbers the game data
withholds:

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

#: The MissionVersion 7.14 to 7.15.1 write; the game data says its own (7.16: 42,
#: GameData.mission_version), and which missions an older one numbers alike (numbers_alike).
VERSION = 41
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
            title_id = numbered(record, "title", api.get(e, "Seed")) if record else None
            if title_id and data is not None:
                title = gamedata.plain(data.text(title_id))
                title = "" if title == title_id else title
            out.append(Mission(context, n, mid, api.get(e, "Seed"), progress, record,
                               title or mid, table, data))
    return out


#: From this roll on, a mission-board mission with procedural text shows that instead of a
#: numbered one (GcUIGlobals.MissionSpecificMissionPercent).
PROCEDURAL_ROLL = 50


def _seed_number(value: object) -> int | None:
    """A mission entry's seed as a number: the save keeps a number or "0x..." text."""
    if isinstance(value, list) and len(value) == 2:
        value = value[1]
    if isinstance(value, str):
        try:
            return int(value, 16) if value.lower().startswith("0x") else int(value)
        except ValueError:
            return None
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def numbered(record: dict | None, what: str, seed: object) -> str | None:
    """The text id of a mission's ``what`` ("title" or "description") as the game picks it
    from its seed when the id is numbered ("..._TITLE_%d": one of title_count):
    a roll first, then the number; None when the game shows procedural text instead (not
    made here), or there is no id."""
    text_id = (record or {}).get(f"{what}_id")
    if not isinstance(text_id, str) or not text_id:
        return None
    count = (record or {}).get(f"{what}_count")
    if "%d" not in text_id or not isinstance(count, int) or isinstance(count, bool) \
            or count < 1:
        return text_id
    from .namegen import Rng
    rng = Rng((_seed_number(seed) or 0) & 0xFFFFFFFFFFFFFFFF)
    if rng.below(100) >= PROCEDURAL_ROLL and record.get(f"{what}_procedural"):
        return None
    return text_id.replace("%d", str(rng.below(count) + 1))


def numbers_alike(data, version: object, mid: str) -> bool:
    """Whether a context of MissionVersion ``version`` numbers mission ``mid``'s stages as
    ``data`` does: its own version, or an older one the game update left that mission alike in
    (GameData.missions_alike); never a newer game's."""
    own = getattr(data, "mission_version", VERSION) if data is not None else VERSION
    if version == own:
        return True
    alike = getattr(data, "missions_alike", None)
    return callable(alike) and mid in alike(version)


def why_not(root: dict, m: Mission) -> str:
    """Why ``m`` is not changed, or "" when it may be."""
    psd = _psd(root, m.context) or {}
    version = api.get(psd, "MissionVersion")
    if not numbers_alike(m.data, version, m.id):
        own = m.data.mission_version if m.data is not None else VERSION
        if isinstance(version, int) and not isinstance(version, bool) and version > own:
            return ("this save is from a newer game than Savecraft's game data, which may "
                    "number this mission's steps otherwise, so Savecraft leaves it alone "
                    "(a newer Savecraft will know it)")
        return ("this save's game numbers this mission's steps otherwise than Savecraft's "
                "game data does (a game update changed it), so Savecraft leaves it alone "
                "(load the save and save once in the game, then try again)")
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


def skip_refusal(m: Mission, k: int) -> str:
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
            return (skip_refusal(m, i)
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


def step_to(root: dict, m: Mission, k: int, force: bool = False) -> Edit:
    """The edit that puts the running mission ``m`` at stage ``k``: back (every stage from k
    runs again), ahead (the stages skipped never run) or finished (k = F). ``force``: moved on
    past a stage that starts a marker a later stage waits for all the same (the question says
    what that risks)."""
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
        refused = skip_refusal(m, k)
        if refused and not force:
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
        if refused:
            ask = (f"It skips a step that sets a marker a later step waits for, so the "
                   f"mission may wait at a marker that is never there. {ask}").strip()
    linked = _link_warning(root, m, k)
    if linked:
        ask = (f"{linked} {ask}" if k < m.progress else f"{ask} {linked}").strip()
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
        again = restarted_links(root, m, 0, min(m.progress, len(m.stages)) - 1)
        if again:
            ask = (f"Careful: when its steps run again, finished missions start again from "
                   f"their beginning: {again}. " + ask)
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


# --- as the mission log shows it (7.16) ------------------------------------------

def _text(m: Mission, text_id: object, root: dict | None = None) -> str:
    """A text id in the game's words, its tokens filled where the save gives them (a
    settlement's name), else "..."; "" when the data has none."""
    data = m.data
    if data is None or not isinstance(text_id, str) or not text_id:
        return ""
    text = gamedata.plain(data.text(text_id) or "")
    if not text or text == text_id:
        return ""
    if "%SETTLEMENT%" in text and root is not None:
        town = _settlement(root, m)
        if town:
            text = text.replace("%SETTLEMENT%", town)
    return " ".join(_TOKEN.sub(FILLED, text).split())


def _settlement(root: dict, m: Mission) -> str:
    """The name of the settlement a settlement's mission is about: the one whose seed is the
    mission's (the game's settlement pass)."""
    psd = _psd(root, m.context) or {}
    for town in api.items(psd, "SettlementStatesV2"):
        seed = api.get(town, "SeedValue")
        if seed is not None and _same_seed(seed, m.seed):
            name = api.get(town, "Name")
            return name if isinstance(name, str) else ""
    return ""


def _same_seed(a: object, b: object) -> bool:
    return _seed_number(a) is not None and _seed_number(a) == _seed_number(b)


def log_title(m: Mission, root: dict | None = None) -> str:
    """The mission's title as the log shows it (its tokens filled where the save gives them)."""
    return _text(m, numbered(m.record, "title", m.seed), root) or m.title


def subtitle(m: Mission, root: dict | None = None) -> str:
    return _text(m, (m.record or {}).get("subtitle_id"), root)


def objective(m: Mission, k: int, root: dict | None = None) -> str:
    """The objective the log shows while ``m`` is at stage ``k``: its innermost shown group's
    (nmsdata gives it per stage); "" for a stage the log shows none for."""
    s = m.stages[k] if 0 <= k < len(m.stages) else {}
    return _text(m, s.get("objective_id"), root)


def log_line(m: Mission, root: dict | None = None) -> str:
    """One line for the list: "Awakenings - Find Us, Hear Us: Explore the planet ..."."""
    head = log_title(m, root)
    sub = subtitle(m, root)
    now = objective(m, m.progress, root) or stage_words(m, m.progress)
    return f"{head} - {sub}: {now}" if sub else f"{head}: {now}"


#: What a reward kind gives, in words (a step's "gives").
REWARD_WORDS = {
    "GcRewardSpecificProductRecipe": "a recipe", "GcRewardSpecificTech": "a technology",
    "GcRewardSpecificTechRecipe": "a technology", "GcRewardMoney": "units",
    "GcRewardNanites": "nanites", "GcRewardSpecificSpecial": "an unlock",
    "GcRewardMultiSpecificProducts": "items", "GcRewardSpecificProduct": "an item",
    "GcRewardMultiSpecificProductRecipes": "recipes", "GcRewardScanEvent": "a marker",
    "GcRewardSpecificSubstance": "a substance", "GcRewardStanding": "standing",
    "GcRewardWord": "a word", "GcRewardFreighter": "a freighter",
    "GcRewardSpecificShip": "a ship", "GcRewardSpecificFrigate": "a frigate",
    "GcRewardTeachWord": "a word", "GcRewardRepairWholeInventory": "an inventory repaired",
}


@dataclass(frozen=True)
class Step:
    first: int                  # its first stage
    last: int                   # its last stage
    words: str                  # what the log says for it, else what the stage does
    state: str                  # "done", "now" or "to do"
    gives: str                  # what its stages give, in words ("" when nothing)
    shown: bool                 # whether the log shows it (an objective of its own)
    links: str = ""             # what its stages do to other missions ("starts X")


def steps(m: Mission, root: dict | None = None, every: bool = False) -> list[Step]:
    """The steps of ``m`` as the log groups them: the stages under one objective together;
    with ``every``, each stage its own. Stages the log shows nothing for are left out unless
    ``every``, but for the one the mission is at."""
    stages = m.stages
    runs: list[tuple[int, int]] = []
    for k, s in enumerate(stages):
        key = s.get("objective_group") if s.get("objective_id") else None
        if not every and runs and key is not None and \
                stages[runs[-1][0]].get("objective_group") == key and \
                stages[runs[-1][0]].get("objective_id"):
            runs[-1] = (runs[-1][0], k)
        else:
            runs.append((k, k))
    out = []
    for first, last in runs:
        shown = bool(stages[first].get("objective_id"))
        here = first <= m.progress <= last
        if not every and not shown and not here:
            continue
        words = objective(m, first, root) if shown else ""
        if every or not words:
            detail = stage_words(m, first)
            words = detail if not words else f"{words}: {detail}"
        if not shown and not every:
            words = f"{words} (a step the log does not show)"
        kinds = []
        for s in stages[first:last + 1]:
            for kind in s.get("reward_kinds") or []:
                said = REWARD_WORDS.get(kind)
                if said and said not in kinds:
                    kinds.append(said)
        state = "done" if last < m.progress else "now" if here else "to do"
        said = []
        for k in range(first, last + 1):
            for line in link_words(m, k, root):
                if line not in said:
                    said.append(line)
        out.append(Step(first, last, words, state, ", ".join(kinds), shown, "; ".join(said)))
    return out

# --- what a stage does to other missions (nmsdata 1.38.0 stages[].links) -----

#: The link kinds shown and warned about: a start, a finish, a cancel, a message another
#: mission waits for. "set_current" (which mission the log tracks) changes nothing kept.
LINK_KINDS = ("start", "complete", "cancel", "message")


def _links(m: Mission, k: int) -> list[dict]:
    s = m.stages[k] if 0 <= k < len(m.stages) else {}
    return [x for x in s.get("links") or [] if isinstance(x, dict)
            and x.get("kind") in LINK_KINDS]


def _targets(link: dict) -> list[str]:
    many = link.get("targets")
    if isinstance(many, list):
        return [t for t in many if isinstance(t, str) and t]
    one = link.get("target")
    return [one] if isinstance(one, str) and one else []


def _random(link: dict) -> bool:
    """A start the game picks at random from a reward list (one of several: the links
    nmsdata marks ``pick``)."""
    return isinstance(link.get("pick"), dict)


def mission_name(m: Mission, mid: str, root: dict | None = None) -> str:
    """Mission ``mid`` as the log names it, for a link of ``m``: its title (picked from the
    seed of the save's entry for it, else of ``m``); "" for one the log does not show."""
    record = (m.table or {}).get(mid)
    if not isinstance(record, dict) or m.data is None:
        return ""
    seed = m.seed
    psd = _psd(root, m.context) if root is not None else None
    for e in api.items(psd or {}, "MissionProgress"):
        if _id(api.get(e, "Mission")) == mid:
            seed = api.get(e, "Seed")
            break
    other = Mission(m.context, -1, mid, seed, -1, record, mid, m.table, m.data)
    return _text(other, numbered(record, "title", seed), root)


def _named(m: Mission, mids, root: dict | None, last: str = "and") -> str:
    """Missions by their log names, those the log does not show counted: "A, B and 2 hidden
    missions"; "" when there are none."""
    names, hidden = [], 0
    for mid in dict.fromkeys(mids):
        name = mission_name(m, mid, root)
        if not name:
            hidden += 1
        elif name not in names:
            names.append(name)
    if hidden:
        names.append("a hidden mission" if hidden == 1 else f"{hidden} hidden missions")
    if len(names) > 1:
        return ", ".join(names[:-1]) + f" {last} " + names[-1]
    return names[0] if names else ""


def _listeners(m: Mission, message: str) -> list[str]:
    """The other missions that wait for ``message`` (rules.mission_messages)."""
    rules = m.data.table("rules.mission_messages") if m.data is not None else {}
    out = []
    for x in (rules.get(message) or {}).get("listeners") or []:
        mid = x.get("mission") if isinstance(x, dict) else None
        if isinstance(mid, str) and mid and mid != m.id and mid not in out:
            out.append(mid)
    return out


def link_words(m: Mission, k: int, root: dict | None = None) -> list[str]:
    """What stage ``k`` of ``m`` does to the missions the log shows, one line each: "starts
    Learn warp drive", "starts one of: A, B", "finishes X", "cancels X", "lets X go on".
    Missions the log does not show are left out here (the warnings count them)."""
    found: dict[str, list] = {"start": [], "pick": [], "complete": [], "cancel": [],
                              "message": []}
    for link in _links(m, k):
        kind = link["kind"]
        mids = _listeners(m, link.get("target")) if kind == "message" else \
            [t for t in _targets(link) if t != m.id]
        if kind == "start" and _random(link):
            kind = "pick"
        found[kind] += [t for t in mids if mission_name(m, t, root)]
    out = []
    for kind, head, tail in (("start", "starts ", ""), ("pick", "starts one of: ", ""),
                             ("complete", "finishes ", ""), ("cancel", "cancels ", ""),
                             ("message", "lets ", " go on")):
        said = _named(m, found[kind], root, "or" if kind == "pick" else "and")
        if said:
            if kind == "pick" and len({mission_name(m, t, root) for t in found[kind]}) == 1:
                head = "starts "               # the picks all have one name
            out.append(head + said + tail)
    return out


def _state_of(root: dict, m: Mission, mid: str) -> str:
    """Mission ``mid``'s state in ``m``'s game: "done", "running", "off", "never", or
    "unknown" (a game update numbered its stages otherwise since the save was made)."""
    return _states(_psd(root, m.context) or {}, m.table or {}, m.data).get(mid, "never")


def skipped_links(root: dict, m: Mission, k: int) -> list[str]:
    """What is lost when ``m`` moves on from where it is to stage ``k``: the skipped stages'
    starts of missions never started, finishes and cancels of running ones, and messages a
    running mission waits for (a skipped stage never runs)."""
    lost: dict[str, list] = {"start": [], "pick": [], "complete": [], "cancel": [],
                             "message": []}
    for i in range(m.progress, min(k, len(m.stages))):
        for link in _links(m, i):
            kind = link["kind"]
            if kind == "message":
                lost["message"] += [t for t in _listeners(m, link.get("target"))
                                    if _state_of(root, m, t) == "running"]
                continue
            want = {"start": "never", "complete": "running", "cancel": "running"}[kind]
            if kind == "start" and _random(link):
                kind = "pick"
            lost[kind] += [t for t in _targets(link)
                           if t != m.id and _state_of(root, m, t) == want]
    out = []
    for kind, tail in (("start", "will not start"), ("pick", "may not start"),
                       ("complete", "will not be finished"),
                       ("cancel", "will not be cancelled"),
                       ("message", "will not be told to go on")):
        said = _named(m, lost[kind], root, "or" if kind == "pick" else "and")
        if said:
            out.append(f"{said}: {tail}")
    return out


def restarted_links(root: dict, m: Mission, first: int, last: int) -> str:
    """The finished missions that start again from their beginning when stages ``first`` to
    ``last`` of ``m`` run again ("" when none): a reward's start, or a start stage that
    restarts, of a mission that is not running resets it, even a finished one."""
    again = []
    for i in range(max(first, 0), min(last, len(m.stages) - 1) + 1):
        for link in _links(m, i):
            if link["kind"] != "start" or not (link.get("reward") or link.get("restart")):
                continue
            again += [t for t in _targets(link)
                      if t != m.id and _state_of(root, m, t) == "done"]
    return _named(m, again, root)


def _link_warning(root: dict, m: Mission, k: int) -> str:
    """The warning for moving ``m`` to stage ``k`` (back: what restarts; on: what is lost)."""
    if k < m.progress:
        again = restarted_links(root, m, k, m.progress - 1)
        if again:
            return (f"Careful: when these steps run again, finished missions start again "
                    f"from their beginning: {again}.")
        return ""
    lost = skipped_links(root, m, k)
    if lost:
        return "Other missions: " + "; ".join(lost) + ". The game does not do it later."
    return ""


def move_target(m: Mission, step: Step) -> int | None:
    """The stage "Move mission here" puts ``m`` at for ``step``: its first; None when the
    mission is there already."""
    return None if step.first == m.progress else step.first


# --- the game's own repairs a save needs ------------------------------------

def _known(psd: dict, name: str) -> set[str]:
    return {v.lstrip("^").split("#")[0] for v in api.items(psd, name) if isinstance(v, str)}


class _Unknown(Exception):
    """A repair's condition names a mission whose state is not known (its stages were
    numbered otherwise by a game update): the condition is not judged."""


def _states(psd: dict, table: dict, data=None) -> dict[str, str]:
    """Each mission's state in ``psd``: "done", "running" or "off"; "unknown" for one whose
    progress the save numbers otherwise than ``table`` (a game update renumbered its stages
    since: review 2 D1), unless the game keeps it finished."""
    out = {}
    version = api.get(psd, "MissionVersion")
    for e in api.items(psd, "MissionProgress"):
        mid, p = _id(api.get(e, "Mission")), api.get(e, "Progress")
        f = (table.get(mid) or {}).get("finished")
        if not isinstance(p, int) or isinstance(p, bool):
            continue
        if p != KEPT and data is not None and not numbers_alike(data, version, mid):
            out.setdefault(mid, "unknown")
            continue
        state = "done" if p == KEPT or (isinstance(f, int) and p >= f) else \
            "running" if p >= 0 else "off"
        if out.get(mid) != "done":
            out[mid] = state
    return out


def _stat(psd: dict, stat: str) -> int:
    for group in api.items(psd, "Stats"):
        if api.get(group, "GroupId") != "^GLOBAL_STATS":
            continue
        for s in api.items(group, "Stats"):
            if api.get(s, "Id") == f"^{stat}":
                v = api.get(s, "Value", "IntValue")
                return v if isinstance(v, int) else 0
    return 0


def _freighter(psd: dict) -> bool:
    model = api.get(psd, "CurrentFreighter", "Filename")
    return isinstance(model, str) and bool(model.strip("^ "))


#: The repairs that act in a main game and leave a sign in the save that they are needed
#: : mission -> (the sign, what it gives). Not here: those the game runs
#: again by itself (restart on completion), those only another mission starts, the
#: expeditions' own, and those whose need the save does not show.
def _repair_needs():
    def done(st, *ids):
        if any(st.get(i) == "unknown" for i in ids):
            raise _Unknown
        return any(st.get(i) == "done" for i in ids)
    return {
        "NEXUS1_RECOVER": (lambda p, st: not done(st, "NEXUS1") and done(
            st, "NEXUS_DEFAULT", "NEXUS1A_SEASON", "NEXUS1A"),
            "finishes the Space Anomaly step the story missed"),
        "A2S5_RECOVERY": (lambda p, st: done(st, "ACT2_STEP5") and not done(
            st, "ACT2_STEP6", "ART_DEAD", "ART_SIM"),
            "starts the stuck Artemis step again"),
        "BOOST_FIX": (lambda p, st: done(st, "EXOTUT4") and "VEHICLE_BOOST" not in _known(
            p, "KnownTech"), "teaches the Exocraft Boost Module"),
        "BP_ANALYSER_FIX": (lambda p, st: done(st, "TUT_BASEBUILD") and "BP_ANALYSER" not in
                            _known(p, "KnownProducts"),
                            "teaches the Construction Research Unit"),
        "GLASS_FIX": (lambda p, st: done(st, "OVERSEER3") and "FARMPROD3" not in _known(
            p, "KnownProducts"), "teaches Glass"),
        "CIRCUIT_FIX": (lambda p, st: done(st, "SCIENTIST8") and "FARMPROD9" not in _known(
            p, "KnownProducts"), "teaches the Circuit Board"),
        "TRAY_FIX": (lambda p, st: done(st, "FARMER1") and "PLANTER" not in _known(
            p, "KnownProducts"), "teaches the Hydroponic Trays"),
        "CACHE_FIX": (lambda p, st: _freighter(p) and not {"BASECAPSULE", "FRE_ROOM_FLEET"}
                      <= _known(p, "KnownProducts"),
                      "teaches the Base Salvage Capsule and the Fleet Command Room"),
        "STORAGE_FIX": (lambda p, st: "FRE_ROOM_STORE0" not in _known(p, "KnownProducts"),
                        "teaches the freighter's Storage Rooms"),
        "FRE_WARP_FIX": (lambda p, st: _freighter(p) and "F_HYPERDRIVE" not in _known(
            p, "KnownTech"), "teaches the freighter's warp drive"),
        "FRIGFUEL_FIX": (lambda p, st: _stat(p, "EXPEDITIONS") >= 1 and "FRIGATE_FUEL_1" not in
                         _known(p, "KnownProducts"), "teaches the frigate fuels"),
        "FRIGFUEL_FIX_2": (lambda p, st: 0 < len({"FRIGATE_FUEL_1", "FRIGATE_FUEL_2",
                                                  "FRIGATE_FUEL_3"} & _known(p, "KnownProducts"))
                           < 3, "teaches the frigate fuels it is missing"),
        "FIX_DIVE_HAT": (lambda p, st: done(st, "WATERSTORY5") and "SPEC_DIVEHELMET" not in
                         _known(p, "KnownSpecials"), "unlocks the diving helmet"),
        "EGG5_RECOVERY": (lambda p, st: done(st, "BIOEGG5_SAFETY") and not done(
            st, "BIO_HATCHED"), "gives a new Cracking Void Egg if you have none"),
    }


REPAIR_NEEDS = _repair_needs()


def needed_repairs(root: dict, data: GameData | None) -> list[tuple[Mission, str]]:
    """The game's own repairs this save shows a need for, each with what it gives: a repair
    that ran already (one the game starts by itself), in a game Savecraft may change."""
    out = []
    for m in missions(root, data):
        need = REPAIR_NEEDS.get(m.id)
        if need is None or m.progress == -1 or m.running or not can_restart(m) or why_not(root, m):
            continue
        psd = _psd(root, m.context) or {}
        try:
            if need[0](psd, _states(psd, m.table or {}, m.data)):
                out.append((m, need[1]))
        except _Unknown:
            continue
    return out

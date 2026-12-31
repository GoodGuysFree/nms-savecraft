"""The Unlocks page: what the account has unlocked (the account file of the
save's folder) and what the chosen save has claimed, so the user knows what the reward vendors
give for free there; rewards chosen there are unlocked for the account (14 B), what a save
learns in it.

Reorganised ("Good! I like it."): the
kinds on the left, grouped, each with how many are unlocked of how many; the rows of the kind
picked on the right; a search in the kind picked ("it should search only
among titles"; every kind when Every kind is picked); Learn all of this kind."""
from __future__ import annotations

import logging
import tkinter as tk
from tkinter import ttk

from nms_save_vault.core import api

from .. import config, knowledge, present, rewards, titles, travel, writer
from . import actions, dots, savelist
from .waiting import wait_cursor, waits
from .widgets import (bind_context, follow_save, follows_sorting, make_sortable, popup, px,
                      scrolled_tree, bind_letters, wrap_to)

log = logging.getLogger(__name__)

#: The Saves page's Unlock purple systems, here too.
UNLOCK_PURPLE = "Unlock purple systems"
ALL = "Every kind"
#: The tag of a title row the account has not unlocked.
LOCKED = "locked"
#: A row the running expedition's milestones name (rewards.Reward.milestone): in red.
MILESTONE = "milestone"
#: Said after its name.
MILESTONE_NOTE = " (expedition milestone)"
#: The kind list's first row: every kind; a group's row: ``GROUP + key``.
EVERY = "all"
GROUP = "group/"
#: Where the rows shown are written, said over them.
ACCOUNT_WORDS = "Unlocked for the account, for all its saves."
SAVE_WORDS = "Learned in this save only, in the part of it the game plays."
BOTH_WORDS = "Rewards are unlocked for the account; the rest is learned in this save only."
#: The Status choice: which rows are listed, by what the save and the account hold.
STATUS_ALL = "All"
#: The save does not hold it, whatever the account: a reward not claimed (or owned) in it, an
#: unlock it does not know.
NOT_IN_SAVE = "Not in this save"
FREE = "Free to claim"
#: A reward the account never unlocked, whatever the save holds.
NOT_UNLOCKED = "Not unlocked for the account"
STATUS_CHOICES = (STATUS_ALL, NOT_IN_SAVE, FREE, NOT_UNLOCKED)
#: The row menu's entry for each choice.
STATUS_MENU = {NOT_IN_SAVE: "Show only what is not in this save",
               FREE: "Show only what I can claim",
               NOT_UNLOCKED: "Show only what is not unlocked for the account"}


def status_shows(r, choice: str) -> bool:
    """Whether the Status choice ``choice`` lists the reward or unlock ``r``."""
    if choice == NOT_IN_SAVE:
        return not r.unlocked if rewards.in_save(r.kind) else r.claimed is False
    if choice == FREE:
        return r.claimable
    if choice == NOT_UNLOCKED:
        return not rewards.in_save(r.kind) and not r.unlocked
    return True
#: The list's rows: high enough for each unlock's icon ("The mini icons next to
#: the glyphs are too small. I accept that we should use taller lines"; theme.UNLOCK_ROW).
UNLOCK_STYLE = "Unlock.Treeview"
#: An unlock's icon (at 96 dpi), and the room after it before the name ("they are too close -
#: touching the text").
ICON_PX = 34
GAP_PX = 8
#: A held change's dot, and the room after it, before the icon: never over it
#: (the red dot needs to have space for itself, not overlapping the icons).
DOT_PX = 10
DOT_GAP_PX = 4
#: Rows given their icons at a time, top first: the page answers between batches.
ICON_BATCH = 8
#: Rows above and below the view given their icons too, for a scroll by a line or two.
ICON_MARGIN = 4


class RewardsPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.snap = None
        self.saves: list = []           # the saves Savecraft changes to choose from, as the picker lists them
        self.found: list[rewards.Reward] = []
        self.shown: list[rewards.Reward] = []     # by row, as listed
        self._note = ""
        self.kind = EVERY                   # the kind list's row picked (the page's own)
        self._away = False                  # the save read plays its expedition
        self._creative = False              # the save read plays the Creative preset
        # the rows' icons still to give, by row: given as the rows come into view
        self._icon_wait: dict[str, tuple] = {}
        self._icon_job = None
        self._icon_gen = 0
        self._build()

    def _build(self) -> None:
        head = ttk.Frame(self)
        head.pack(fill="x")
        # "Rewards & Unlocks", then "change the name to 'Unlocks'"
        ttk.Label(head, text="Unlocks", font=self.app.f["title"]).pack(side="left")
        ttk.Label(head, text="   what your account unlocked, what a save has claimed, and what "
                             "it unlocked in play", style="Muted.TLabel").pack(side="left", pady=(6, 0))
        top = ttk.Frame(self, padding=(0, 8))
        top.pack(fill="x")
        ttk.Label(top, text="Save:").pack(side="left")
        self.save_box = ttk.Combobox(top, state="readonly", width=48)
        self.save_box.pack(side="left", padx=(4, 12))
        self.save_box.bind("<<ComboboxSelected>>", lambda e: self._picked())
        # a search in the kind picked (If something is selected like titles
        # and I'm searching, it should search only among titles); Every kind: in all of them,
        # each hit naming its kind
        ttk.Label(top, text="Search:").pack(side="left")
        self.search_text = tk.StringVar(value="")
        self.search_box = ttk.Entry(top, textvariable=self.search_text, width=24)
        self.search_box.pack(side="left", padx=(4, 0))
        self.search_text.trace_add("write", lambda *_a: self._refilter())
        self.top = top
        # one Status choice (it was two tick boxes, one of the two at a time)
        ttk.Label(top, text="Status:").pack(side="left", padx=(12, 0))
        self.status = tk.StringVar(value=STATUS_ALL)
        self.status_box = ttk.Combobox(top, state="readonly", textvariable=self.status,
                                       values=STATUS_CHOICES,
                                       width=max(len(c) for c in STATUS_CHOICES))
        self.status_box.pack(side="left", padx=(4, 0))
        self.status_box.bind("<<ComboboxSelected>>", lambda e: self._refilter())
        # held, written by Apply All Changes: no question; a reward for the
        # account, an in-play unlock in the save
        # every one of the kind picked the save does not know;
        # on the right of the selected one, each saying Learn or Unlock as its rows are
        # (should be swapped and reflect what is relevant)
        self.learn_all_btn = ttk.Button(top, text="Unlock all", command=self._learn_all)
        self.learn_all_btn.pack(side="right")
        self.unlock_btn = ttk.Button(top, text="Unlock selected", command=self._unlock)
        self.unlock_btn.pack(side="right", padx=(0, 8))
        # the Saves page's, here too, where a tester looked for it
        self.purple_btn = ttk.Button(top, text=UNLOCK_PURPLE, command=self._unlock_purple)
        self.purple_btn.pack(side="right", padx=(0, 8))
        clear_sort = ttk.Button(top, text="Clear sort", command=self.app.clear_sort)
        clear_sort.pack(side="right", padx=(0, 8))
        # its save list's platforms and order, its own ("Each
        # page should have its own stored state")
        self.filter = savelist.SaveFilter(self.app, "rewards", self._refill_saves)
        self.filter.bar(self).pack(fill="x", pady=(0, 4))
        # the kinds on the left, grouped, each with how many are unlocked of how many; the
        # rows of the kind picked on the right; the divider drags
        body = ttk.PanedWindow(self, orient="horizontal")
        body.pack(fill="both", expand=True, pady=(4, 0))
        kinds_frame, self.kinds = scrolled_tree(body, [("kind", "Kind", 170),
                                                       ("n", "Unlocked", 80)], height=12)
        self.kinds.configure(selectmode="browse")     # one kind at a time
        self.kinds.bind("<<TreeviewSelect>>", self._on_kind)
        body.add(kinds_frame, weight=0)
        right = ttk.Frame(body, padding=(10, 0, 0, 0))
        body.add(right, weight=1)
        # where the rows shown are written: the account, or this save
        self.where = ttk.Label(right, style="Muted.TLabel", justify="left")
        self.where.pack(anchor="w", pady=(0, 4))
        # the first column holds a pending unlock's dot
        # Group: what a technology fits, a product's or a part's subtitle
        frame, self.tree = scrolled_tree(right, [("name", "Reward or unlock", 300),
                                                 ("kind", "Kind", 130), ("group", "Group", 150),
                                                 ("source", "From", 170),
                                                 ("status", "Status", 170)], show_tree=True,
                                         height=12, style=UNLOCK_STYLE)
        # the icon, the room after it and Tk's own indent before it (they are
        # too close - touching the text)
        self.tree.column("#0", width=px(self.tree, DOT_PX + DOT_GAP_PX + ICON_PX + GAP_PX + 22),
                         stretch=False)
        frame.pack(fill="both", expand=True)
        # the view moved (a scroll, a resize, a row brought into view): its rows' icons
        bar_set = str(self.tree.cget("yscrollcommand"))

        def scrolled(*where):
            if bar_set:
                self.tree.tk.call(bar_set, *where)
            self._want_icons()
        self.tree.configure(yscrollcommand=scrolled)
        make_sortable(self.tree)
        follows_sorting(clear_sort, self.tree)
        # sorted another way: the line chosen stays in view
        self.tree.sorter.watchers.append(self._show_chosen)
        self.tree.sorter.watchers.append(self._want_icons)  # other rows in view
        # a title the account has not unlocked, in its own colour
        self.app.paint_tag(self.tree, LOCKED, foreground="locked")
        self.app.paint_tag(self.tree, MILESTONE, foreground="danger")
        self.menu = tk.Menu(self, tearoff=False)
        bind_context(self.tree, self._on_right)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._buttons(), add="+")
        # every row listed (After selecting an item on the right-side, CTRL-A
        # should select all), whatever the keyboard layout
        bind_letters(self.tree, self.tree.bind, {"<Control-a>": lambda e: self._select_all(),
                                                 "<Control-A>": lambda e: self._select_all()})
        self._buttons()
        self.count = ttk.Label(self, style="Muted.TLabel", justify="left")
        self.count.pack(anchor="w", pady=(4, 0))
        # not "the expedition terminal"
        about = ttk.Label(self, text="Claim rewards in the game at the Quicksilver shop. To "
                                     "unlock more, choose them and press Unlock selected "
                                     "(Learn selected for what a save learns): a reward for the "
                                     "account, the rest in this save. Unlock all (Learn all) "
                                     "does every one of the kind picked on the left.",
                          style="Muted.TLabel", justify="left")
        about.pack(anchor="w")
        # wrapped at the page's width, never cut off (Why does the text fill
        # only the left-side???)
        wrap_to(self.where, right, pad=px(self, 16))
        for words in (self.count, about):
            wrap_to(words, self, pad=px(self, 16))

    def _refill_saves(self) -> None:
        if getattr(self, "snap", None) is not None:
            self.on_snapshot(self.snap)

    def on_snapshot(self, snap) -> None:
        self.snap = snap
        keep = self._chosen()
        self.saves = [s for s in self.filter.shown(snap.live.saves)
                      if writer.changed_place(s.place)]     # Xbox too (core 0.6.5.4)
        labels = [snap.picker_label_of(s) for s in self.saves]
        self.save_box.configure(values=labels)
        at = next((i for i, s in enumerate(self.saves) if keep is not None and s.place == keep), 0)
        if self.saves:
            self.save_box.current(at)
        else:
            self.save_box.set("")
        # the save picked last: at start, the one kept at the last close
        follow_save(self.app, self.saves, self.save_box, self._chosen(),
                    in_view=self.app.current == "rewards")
        if self.winfo_ismapped():
            self.read()

    def on_show(self) -> None:
        follow_save(self.app, self.saves, self.save_box, self._chosen())
        self.read()

    def _picked(self) -> None:
        if actions.after_write(self.app, self._picked):
            return                      # read once the change being written ends
        self.app.pick_save(self._chosen())
        self.read()

    def _chosen(self):
        i = self.save_box.current() if self.saves else -1
        return self.saves[i].place if 0 <= i < len(self.saves) else None

    @waits                               # the reward tables read
    def read(self) -> None:
        """Read the chosen save's account file and the save (with the changes held for it)."""
        place, snap = self._chosen(), self.snap
        self._title, self._known = None, False
        if place is None or snap is None or snap.data is None:
            self.found = []
            self.fill(note=config.NO_GAME_DATA if snap is not None and
                      snap.data is None else "No save Savecraft changes is here.")
            return
        store = self.app.held

        def work():
            account = api.read_account(place.folder)
            root = writer.root_seen(store, place)      # only read
            psd = api.get(root, "BaseContext", "PlayerStateData")
            if not isinstance(psd, dict):
                psd = api.get(root, "PlayerStateData")
            # what it unlocked in play: in the context the game plays (the game's data)
            outer = "ExpeditionContext" if travel.active_context(root) == "expedition" \
                else "BaseContext"
            play = api.get(root, outer, "PlayerStateData")
            # the save's player, for a title's %NAME% (core 0.6.5.1): shown,
            # kept nowhere; GOG's as GOG's, and from another save of theirs when this one
            # names them nowhere yet
            player = rewards.player_name(root, place, present.platform_key(place))
            return (account, psd, play if isinstance(play, dict) else psd,
                    outer == "ExpeditionContext", player, titles.title_of(root), root)

        try:
            account, psd, play, away, player, title, root = actions.busy(
                self.app, "Reading the account...", work)
        except (OSError, ValueError, api.SaveDecodeError) as exc:
            log.warning("rewards: the save could not be read: %s", exc)
            account, psd, play, away, player, title, root = (None, None, None, False, None,
                                                              None, None)
        # the titles whose items the played part lacks and the account does not offer
        # (the game's data), as held now
        settings = api.get(account, "UserSettingsData") if account is not None else None
        self._account_items = {v.lstrip("^") for v in api.items(settings, "UnlockedSpecials")
                               if isinstance(v, str)}
        self._missing = self._missing_of(root) if root is not None else set()
        # the save's title (as held), and whether the account says which are unlocked
        self._title, self._known = title, account is not None
        self._title_held = self.app.held.holds(place)
        # on an expedition, never what its missions test (the game's data)
        self._away = away
        self._creative = rewards.is_creative(play)
        # what the played part knows: a legacy part's twin is not forgotten
        self._play_known = {v.lstrip("^") for v in api.items(play, "KnownProducts")
                            if isinstance(v, str)} if isinstance(play, dict) else set()
        # what its milestones name: listed, marked, learned only after the strongest
        # warning (GGF 2026-12-25); what the season drops on every load: not listed
        season = knowledge.season_milestone_ids(root) if away and root is not None \
            else frozenset()
        drops = knowledge.season_drop_ids(root) if away and root is not None else frozenset()
        self.found = rewards.rewards_of(snap.data, account, psd, play_psd=play, expedition=away,
                                        player=player, season=season, drops=drops)
        self.fill(note="" if account is not None else
                  "This account's file cannot be read, so nothing shows as unlocked.")

    def show_reward(self, kind: str, rid: str) -> None:
        """The reward or unlock ``kind``/``rid`` listed, chosen and in view, its kind picked,
        no search and every status listed (opened from Find items: in
        its kind)."""
        self._quiet = True                  # one fill, once all is set
        try:
            self.search_text.set("")
        finally:
            self._quiet = False
        self.status.set(STATUS_ALL)
        self.kind = kind
        if not self.found:
            self.read()
        else:
            self.fill(note=self._note)
        row = next((f"r{n}" for n, r in enumerate(self.shown) if (r.kind, r.id) == (kind, rid)),
                   None)
        if row is not None and self.tree.exists(row):
            self.tree.selection_set([row])
            self.tree.focus(row)
            self.tree.see(row)

    def on_held(self) -> None:
        """A held unlock shows at once, with its dot; the save's title as
        held now too (an Undo)."""
        if self.found:
            self._title_now()
            self.fill(note=self._note)

    def _title_now(self) -> None:
        """The chosen save's title as held now: a held save's from its kept parse; one whose
        changes were all taken back read again (only then)."""
        place = self._chosen()
        if place is None:
            return
        store = self.app.held
        root = store.shared_root(place) if store.holds(place) else None
        if root is None and getattr(self, "_title_held", False):
            try:
                root = api.read_member(writer.current_member(place)).root
            except (OSError, ValueError, api.SaveDecodeError):
                root = None
            self._title_held = False
        else:
            self._title_held = root is not None
        if root is not None:            # the title and the items missing, as held now
            self._title = titles.title_of(root)
            self._missing = self._missing_of(root)

    def _missing_of(self, root) -> set[str]:
        """The titles the account holds whose items the save ``root``'s played part lacks and
        the account does not offer (an unlock of them waiting counts as made)."""
        data = self.snap.data if getattr(self, "snap", None) is not None else None
        if data is None:
            return set()
        place = self._chosen()
        offered = set(getattr(self, "_account_items", set()))
        if place is not None:
            offered |= set(self.app.held.unlock_marks(place.folder))
        return {rid for rid in data.table(titles.TABLE)
                if titles.missing_items(root, data, rid, offered)}

    def _pending(self) -> dict[str, str]:
        place = self._chosen()
        return self.app.held.unlock_marks(place.folder) if place is not None else {}

    def _learning(self) -> dict[str, str]:
        """What a change held learns or forgets in the chosen save:
        id -> "new" or "old"."""
        place = self._chosen()
        if place is None:
            return {}
        return {**self.app.held.learn_marks(place), **self.app.held.forget_marks(place)}

    def _forgetting(self) -> dict[str, str]:
        """What a Forget held takes out of the chosen save: id -> "new" or "old"."""
        place = self._chosen()
        return self.app.held.forget_marks(place) if place is not None else {}

    def _waits(self, r, pending: dict, learning: dict) -> str | None:
        if rewards.in_save(r.kind):                 # the read holds it already when held
            return learning.get(r.id)
        return pending.get(r.id) if not r.unlocked else None

    @waits                               # every reward listed
    def fill(self, note: str = "") -> None:
        self._note = note
        # the rows chosen stay chosen when the list is made again (a held unlock's dot, a
        # re-read), by what they are
        kept = {(r.kind, r.id) for r in self._chosen_rewards()} if getattr(self, "shown", None)             else set()
        self.tree.delete(*self.tree.get_children())
        self._fill_kinds()
        wanted = self.search_text.get().strip().casefold()
        kinds = self._kinds_of(self.kind)       # a search too: the kind picked
        shown = [r for r in self.found
                 if (kinds is None or r.kind in kinds)
                 and (not wanted or wanted in r.name.casefold())
                 and status_shows(r, self.status.get())]
        self.shown = shown
        self.where.configure(text=self._where_words(shown, kinds))
        pending, learning = self._pending(), self._learning()
        forgetting = self._forgetting()
        icons = {}
        title, known = getattr(self, "_title", None), getattr(self, "_known", False)
        missing = getattr(self, "_missing", set())
        for n, r in enumerate(shown):
            waits = self._waits(r, pending, learning)
            used = r.kind == "titles" and r.id == title      # the save's title (as held)
            self.tree.insert("", "end", iid=f"r{n}", image=dots.image(self.app, waits),
                             values=(r.name + (MILESTONE_NOTE if r.milestone else ""),
                                     rewards.kind_title(r.kind), r.group, r.source,
                                     rewards.FORGET_PENDING if r.id in forgetting
                                     else rewards.PENDING if waits
                                     else self._title_status(r, used, missing)),
                             tags=(LOCKED,) if r.kind == "titles" and known and not r.unlocked
                             and not waits else (MILESTONE,) if r.milestone else ())
            if r.icon is not None:
                icons[f"r{n}"] = (r.icon, waits)
        self.tree.sorter.again()                # sorted as it was
        again = [f"r{n}" for n, r in enumerate(shown) if (r.kind, r.id) in kept]
        if again:
            self.tree.selection_set(again)
        self._icons_after(icons)
        text = rewards.summary(self.found) if self.found else ""
        self.count.configure(text="  ".join(t for t in (text, note) if t))
        self._buttons()

    # --- the kinds on the left ---

    def _kinds_of(self, iid: str) -> set[str] | None:
        """The kinds the kind list's row ``iid`` shows: None for every kind."""
        if iid.startswith(GROUP):
            return next((set(kinds) for key, _t, kinds in rewards.GROUPS
                         if GROUP + key == iid), set())
        return None if iid == EVERY else {iid}

    def _where_words(self, shown: list, kinds: set[str] | None) -> str:
        """Where the rows ``shown`` are written; with none shown, those of ``kinds`` (None:
        every kind) (a Status choice left only rewards, the words said both)."""
        listed = {r.kind for r in shown} or {r.kind for r in self.found
                                             if kinds is None or r.kind in kinds}
        account = any(not rewards.in_save(k) for k in listed)
        save = any(rewards.in_save(k) for k in listed)
        if account and save:
            return BOTH_WORDS
        words = ACCOUNT_WORDS if account else SAVE_WORDS if save else ""
        if len(listed) == 1 and next(iter(listed)) in rewards.KIND_NOTES:
            words = f"{words} {rewards.KIND_NOTES[next(iter(listed))]}".strip()
        return words

    @staticmethod
    def _counted(rows: list) -> str:
        return f"{sum(r.unlocked for r in rows):,} / {len(rows):,}"

    def _fill_kinds(self) -> None:
        """The kinds, grouped, each with how many are unlocked of how many; a kind (and a
        group) of nothing is not listed; the row picked stays picked, or every kind."""
        tree = self.kinds
        tree.delete(*tree.get_children())
        by_kind: dict[str, list] = {}
        for r in self.found:
            by_kind.setdefault(r.kind, []).append(r)
        tree.insert("", "end", iid=EVERY, values=(ALL, self._counted(self.found)))
        for key, title, kinds in rewards.GROUPS:
            listed = [k for k in kinds if by_kind.get(k)]
            if not listed:
                continue
            tree.insert("", "end", iid=GROUP + key, values=(
                title, self._counted([r for k in listed for r in by_kind[k]])))
            for k in listed:
                tree.insert("", "end", iid=k, values=(f"    {rewards.kind_title(k)}",
                                                      self._counted(by_kind[k])))
        if not tree.exists(self.kind):
            self.kind = EVERY
        if tree.selection() != (self.kind,):
            tree.selection_set(self.kind)
        tree.focus(self.kind)               # made again: its focus row too
        tree.see(self.kind)

    def _on_kind(self, _e=None) -> None:
        sel = self.kinds.selection()
        kind = sel[0] if sel else EVERY
        if kind != self.kind:
            self.kind = kind
            self._refilter()

    def on_read_only(self) -> None:
        self._buttons()

    def _buttons(self) -> None:
        """Unlock selected: on as its right-click entry is, for rows chosen that something
        can be unlocked of, the game closed (check if there are other buttons
        that need to be greyed out depending on the situation); the rows' Status says why
        not."""
        chosen = self._chosen_rewards()
        can = bool(chosen) and self._unlock_entry(chosen)[1] and not self.app.read_only
        self.unlock_btn.state(["!disabled"] if can else ["disabled"])
        can = bool(self._to_learn()) and rewards.IN_PLAY_WRITES and not self.app.read_only
        self.learn_all_btn.state(["!disabled"] if can else ["disabled"])
        # Learn what the game learns, Unlock the rest and a mixture
        kinds = self._kinds_of(self.kind)
        kind_word = self._word(kinds) if kinds else None
        chosen_word = self._word({r.kind for r in chosen}) if chosen else kind_word or "Unlock"
        self.unlock_btn.configure(text=f"{chosen_word} selected")
        self.learn_all_btn.configure(text=f"{kind_word or chosen_word} all")
        self._purple_state()

    def _purple_state(self) -> None:
        """Unlock purple systems greyed, saying why, as on the Saves page."""
        from . import itemactions
        place = self._chosen()
        snap = getattr(self, "snap", None)
        row = next((r for r in getattr(snap, "saves", ()) if r.place == place), None)             if place is not None else None
        has = travel.PURPLE_HAS if row is not None and row.purple else ""
        on = place is not None and not has and not self.app.read_only
        self.purple_btn.state(["!disabled"] if on else ["disabled"])
        itemactions.tip(self.purple_btn, has)

    def _unlock_purple(self):
        """The Saves page's Unlock purple systems, for the save shown:
        travel.unlock_purple, its question saying what the ship lacks; held."""
        place = self._chosen()
        if place is None:
            return None
        return actions.run_edit(self.app, place, travel.unlock_purple)

    @staticmethod
    def _word(kinds) -> str:
        """"Learn" when the game learns every one of ``kinds``, else "Unlock"."""
        return "Learn" if kinds and all(rewards.learned(k) for k in kinds) else "Unlock"

    def _to_learn(self) -> list:
        """What Learn all of this kind teaches: every one of the one kind picked (a save's,
        never the account's: rewards are unlocked one by one) the save does not know and no
        change held teaches it; what the Anomaly sells too (learn them)."""
        kind = self.kind
        if kind == EVERY or kind.startswith(GROUP) or not rewards.in_save(kind):
            return []
        # part of the kind listed (Not in this save lists all it learns)
        if self.search_text.get().strip() or self.status.get() not in (STATUS_ALL, NOT_IN_SAVE):
            return []
        learning = self._learning()
        return [r for r in self.found
                if r.kind == kind and not r.unlocked and r.id not in learning]

    def _learn_all(self):
        """Hold the learning of every one of the kind picked the save does not know
, a change of the save like any other. Returns the change held,
        or None."""
        place, rows = self._chosen(), self._to_learn()
        # never the running expedition's milestone items: each is learned only when
        # chosen, after the strongest warning (GGF 2026-12-25)
        rows = [r for r in rows if not r.milestone]
        if place is None or not rows:
            self.app.set_status("This save knows every one of those already.")
            return None
        return actions.learn_unlocks(self.app, place, rows)

    def _icons_after(self, icons: dict) -> None:
        """Give the rows in view their icons a few at a time, top first, and the others as
        they come into view (with the recipes every kind lists 8,558 rows, 4,368
        with icons; all of them took 15 s and 130 MB at each show): every row is listed at once
        and the page answers meanwhile; a new fill drops what is still to come."""
        self._icon_gen += 1
        job, self._icon_job = self._icon_job, None
        if job is not None:
            try:
                self.app.after_cancel(job)
            except tk.TclError:
                pass
        self._icon_wait = dict(icons)
        self._want_icons()

    def _want_icons(self) -> None:
        """The rows in view that wait for their icons get them soon."""
        if self._icon_job is None and self._icon_wait:
            # on the main window, whose Tk command outlives this page's
            self._icon_job = self.app.after(1, self._next_icons, self._icon_gen)

    def _in_view(self) -> list:
        """The rows in the list's view, and :data:`ICON_MARGIN` above and below it: from its
        first row as far as its height goes (the list's own view says all of it until it is
        drawn again)."""
        rows = self.tree.get_children()
        try:
            # never update_idletasks here: the view's callback would start a second loader,
            # and every idle job of the window would run inside this one
            top = float(self.tree.yview()[0])
            row_px = int(ttk.Style(self.tree).lookup(str(self.tree.cget("style")), "rowheight")
                         or 0)
        except (tk.TclError, ValueError):
            return list(rows)
        if row_px <= 0:
            return list(rows)
        first = int(top * len(rows) + 0.5)
        shown = max(1, self.tree.winfo_height() // row_px)
        return list(rows[max(0, first - ICON_MARGIN):first + shown + ICON_MARGIN])

    def _next_icons(self, gen: int) -> None:
        self._icon_job = None
        if gen != self._icon_gen or not self.tree.winfo_exists():
            return                                  # filled again since, or gone
        due = [iid for iid in self._in_view() if iid in self._icon_wait][:ICON_BATCH]
        for iid in due:
            path, waits = self._icon_wait.pop(iid)
            if self.tree.exists(iid):
                image = self.row_image(path, waits)
                if image:
                    self.tree.item(iid, image=image)
        if due and self._icon_job is None:          # more of the view may wait; one loader
            self._icon_job = self.app.after(1, self._next_icons, gen)

    def row_image(self, path, waits: str | None):
        """An unlock's icon (``path``) as the row shows it: room for a held change's dot first
        (the dot in it, never over the icon), then the icon, :data:`ICON_PX`
        square, and room after it before the name; the dot alone when the icon cannot be
        read."""
        size, gap = px(self.tree, ICON_PX), px(self.tree, GAP_PX)
        room = px(self.tree, DOT_PX + DOT_GAP_PX)
        cache = self.app._icons.setdefault("unlock", {})
        key = (path, size, gap, room, waits)
        if key not in cache:
            base = self.app.icon(path, size)        # shrunk only: a 128 px icon
            if base is None:
                return dots.image(self.app, waits)
            img = tk.PhotoImage(master=self.app, width=room + size + gap, height=size)
            img.tk.call(img, "copy", base, "-to", room + (size - base.width()) // 2,
                        (size - base.height()) // 2)
            dot = dots.image(self.app, waits)
            if dot:
                img.tk.call(img, "copy", dot, "-to", 0, (size - dot.height()) // 2)
            cache[key] = img
        return cache[key]

    # --- the row's menu (Let's also have right-click menus in that list) ---

    HEADINGS = {"name": "Reward or unlock", "kind": "Kind", "group": "Group", "source": "From",
                "status": "Status"}

    def _on_right(self, e) -> None:
        iid = self.tree.identify_row(e.y)
        col = self.tree.identify_column(e.x)
        n = int(col[1:]) if col.startswith("#") and col[1:].isdigit() else 0
        column = self.tree["columns"][n - 1] if 0 < n <= len(self.tree["columns"]) else ""
        menu = self.row_menu(iid, column)
        if menu.index("end") is None:
            return
        try:
            popup(menu, e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def _select_all(self, _e=None) -> str:
        rows = self.tree.get_children()
        if rows:
            self.tree.selection_set(rows)
        return "break"

    def _chosen_rewards(self) -> list:
        return [self.shown[int(i[1:])] for i in self.tree.selection()
                if i[1:].isdigit() and int(i[1:]) < len(self.shown)]

    def row_menu(self, iid: str, column: str) -> tk.Menu:
        """The menu of row ``iid`` ("" for none) at ``column``: the row is selected, unless it
        is one of several selected (then all of them stay); to unlock them for the account,
        to show only rows like the cell, and to sort by the column."""
        menu = self.menu
        menu.delete(0, "end")
        if iid and self.tree.exists(iid) and iid not in self.tree.selection():
            self.tree.selection_set(iid)
            self.tree.focus(iid)
        chosen = self._chosen_rewards()
        if len(chosen) == 1 and chosen[0].kind == "titles":
            mine = chosen[0].id == getattr(self, "_title", None)
            menu.add_command(label=titles.IN_USE_ALREADY if mine else titles.USE,
                             command=self._use_title, state="disabled"
                             if mine or self.app.read_only else "normal")
        repair = self._items_missing(chosen)
        if repair:                          # a title held without its items
            n = len(repair)
            menu.add_command(label=titles.GIVE_ITEMS if n == 1
                             else f"Give the items of the {n} selected in this save",
                             command=self._give_items,
                             state="disabled" if self.app.read_only else "normal")
        if chosen:
            label, enabled = self._unlock_entry(chosen)
            menu.add_command(label=label, command=self._unlock,
                             state="normal" if enabled and not self.app.read_only else "disabled")
            label, enabled = self._forget_entry(chosen)
            if label:                       # what a save knows
                menu.add_command(label=label, command=self._forget, state="normal"
                                 if enabled and not self.app.read_only else "disabled")
        heading = self.HEADINGS.get(column)
        row = self.tree.set(iid) if iid and self.tree.exists(iid) else {}
        shows = []
        clicked = self.shown[int(iid[1:])] if iid and iid[1:].isdigit() \
            and int(iid[1:]) < len(self.shown) else None
        searching = bool(self.search_text.get().strip())
        if column == "kind" and row and clicked is not None and self.kind != clicked.kind:
            value, key = row.get("kind", ""), clicked.kind
            shows.append((f"Show only Kind: {value}", lambda: self._only_kind(key)))
        if self.kind != EVERY or searching:
            # was "Show every kind again"
            shows.append(("Clear Filter", self._clear_filter))   # as on Assets
        if self.status.get() != STATUS_ALL:
            shows.append(("Show everything again", lambda: self._only_status(STATUS_ALL)))
        elif column == "status":
            shows += [(words, lambda c=choice: self._only_status(c))
                      for choice, words in STATUS_MENU.items()]
        if shows and menu.index("end") is not None:
            menu.add_separator()
        for text, command in shows:
            menu.add_command(label=text, command=command)
        if heading:
            sorter = self.tree.sorter
            down, mode = sorter.following(column)
            word = sorter.word(column, mode)
            if menu.index("end") is not None:
                menu.add_separator()
            menu.add_command(label=f"Sort by {heading}{' ' + word if word else ''} "
                                   f"({'descending' if down else 'ascending'})",
                             command=lambda: sorter.by(column))
        return menu

    def _unlock_entry(self, chosen: list) -> tuple[str, bool]:
        """The menu's unlock entry for the rows ``chosen``, and whether it can be pressed: a
        reward is unlocked for the account, an in-play unlock in this save."""
        pending, learning = self._pending(), self._learning()
        rewards_ = [r for r in chosen if not rewards.in_save(r.kind)]
        play = [r for r in chosen if rewards.in_save(r.kind)]
        open_rewards = [r for r in rewards_ if not r.unlocked and r.id not in pending]
        open_play = [r for r in play if not r.unlocked and r.id not in learning]
        if not open_rewards and not open_play:
            if any(r.id in self._forgetting() for r in play) and not rewards_:
                return "Forget pending: Apply All Changes writes it", False
            if any(r.id in pending for r in rewards_) or any(r.id in learning for r in play):
                return "Unlock pending: Apply All Changes writes it", False
            return ("Known in this save already" if play and not rewards_
                    else "Unlocked for the account already"), False
        if open_play and not rewards.IN_PLAY_WRITES and not open_rewards:
            return "Unlock in this save (after the in-game check)", False
        n = len(open_rewards) + len(open_play)
        if open_rewards and open_play:
            return f"Unlock the {n} selected (for the account and in this save)", True
        where = "in this save" if open_play else "for the account"
        word = self._word({r.kind for r in open_rewards + open_play})
        return (f"{word} {where}" if n == 1 else f"{word} the {n} selected {where}"), True

    def _forgettable(self, chosen: list) -> list:
        data = self.snap.data if self.snap is not None else None
        forgetting = self._forgetting()
        return [r for r in chosen if rewards.in_save(r.kind) and r.id not in forgetting
                and not rewards.forget_refused(r, data, self._away, self._creative,
                                               getattr(self, "_play_known", set()))]

    def _forget_entry(self, chosen: list) -> tuple[str, bool]:
        """The menu's Forget entry for the rows ``chosen`` ("" for none: no row a save knows),
        and whether it can be pressed; greyed, it says why."""
        save = [r for r in chosen if rewards.in_save(r.kind)]
        if not save:
            return "", False
        ok = self._forgettable(save)
        if ok:
            n = len(ok)
            return ("Forget in this save" if n == 1
                    else f"Forget the {n} selected in this save"), True
        if any(r.id in self._forgetting() for r in save):
            return "Forget pending: Apply All Changes writes it", False
        data = self.snap.data if self.snap is not None else None
        why = rewards.forget_refused(save[0], data, self._away, self._creative,
                                     getattr(self, "_play_known", set())).rstrip(".")
        return f"Forget: {why[:1].lower()}{why[1:]}", False

    def _forget(self):
        """Hold a Forget of the rows chosen the save may forget. Returns the
        change held, or None."""
        place = self._chosen()
        ok = self._forgettable(self._chosen_rewards())
        if place is None or not ok:
            self.app.set_status("Nothing selected that this save may forget.")
            return None
        made = actions.forget_unlocks(self.app, place, ok)
        if made is not None:
            self._show_chosen()
        return made

    def _refilter(self) -> None:
        """The list filtered anew: the line chosen stays chosen and in view, unless the filter
        leaves it out."""
        if getattr(self, "_quiet", False):
            return
        self.fill(note=self._note)
        self._show_chosen()

    def _only_kind(self, kind: str) -> None:
        """Pick ``kind`` (a kind's key) in the kind list, the search kept: it
        looks in the kind picked."""
        self.kind = kind
        self._refilter()

    def _clear_filter(self) -> None:
        """Every kind, the search cleared."""
        self._quiet = True
        try:
            self.search_text.set("")
        finally:
            self._quiet = False
        self._only_kind(EVERY)

    def _only_status(self, choice: str) -> None:
        """List the rows of the Status choice ``choice``."""
        self.status.set(choice)
        self._refilter()

    def _unlock(self):
        """Hold an unlock of the chosen rewards for the account of the chosen save (14 B; a
        pending change). Returns the change held, or None."""
        place = self._chosen()
        chosen = self._chosen_rewards()
        if place is None or not chosen:
            self.app.set_status("Select the rewards to unlock first.")
            return None
        account = [r for r in chosen if not rewards.in_save(r.kind)]
        # never a row with a Forget held: Undo takes that back
        forgetting = self._forgetting()
        play = [r for r in chosen if rewards.in_save(r.kind) and r.id not in forgetting]
        if play and actions.mixes_platforms(self.app, [place]):
            # the save's part could not wait beside the other platform's changes: none of
            # it is held, not the account's part alone
            actions.messagebox.showinfo("One platform at a time", actions.MIXED_PLATFORMS,
                                        parent=self.app,
                                        watch=actions.howto.message_link("one platform"))
            return None
        made = actions.unlock_rewards(self.app, place, account) if account else None
        if play:                            # in this save
            made = actions.learn_unlocks(self.app, place, play) or made
        if made is not None:
            self._show_chosen()
        return made

    @staticmethod
    def _title_status(r, used: bool, missing: set) -> str:
        """A row's status, a title's saying it is the save's and that its items are missing
        (both at once)."""
        lacks = r.kind == "titles" and r.unlocked and r.id in missing
        if used:
            return rewards.ITEMS_MISSING_IN_USE if lacks else rewards.IN_USE
        return rewards.ITEMS_MISSING if lacks else r.status

    def _items_missing(self, chosen: list) -> list:
        """The titles of ``chosen`` the account holds whose items the save lacks."""
        missing = getattr(self, "_missing", set())
        return [r for r in chosen if r.kind == "titles" and r.unlocked and r.id in missing]

    def _give_items(self):
        """Give the chosen save the items of the titles chosen it holds without them
        (a repair). Returns the change held, or None."""
        place, repair = self._chosen(), self._items_missing(self._chosen_rewards())
        if place is None or not repair:
            self.app.set_status("Select a title whose items this save lacks first.")
            return None
        made = actions.give_title_items(self.app, place, repair)
        if made is not None:
            self.read()
            self._show_chosen()
        return made

    def _use_title(self):
        """Make the title chosen the chosen save's, asking first, when the
        account has not unlocked it, whether to unlock it too. Returns the change held, or
        None."""
        place, chosen = self._chosen(), self._chosen_rewards()
        if place is None or len(chosen) != 1 or chosen[0].kind != "titles":
            self.app.set_status("Select one title first.")
            return None
        made = actions.use_title(self.app, place, chosen[0], known=self._known,
                                 current=self._title)
        if made is not None:
            self.read()                     # its status says it is the save's now
            self._show_chosen()
        return made

    def _show_chosen(self) -> None:
        """The rows just unlocked in view, with their dots, wherever the sort put them
        ("scrolling to ensure it's visible")."""
        rows = self.tree.selection()
        if rows and self.tree.exists(rows[0]):
            self.tree.focus(rows[0])
            self.tree.see(rows[0])

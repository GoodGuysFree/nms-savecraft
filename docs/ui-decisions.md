# UI decisions

Decisions about the UI, gathered while reviewing the prototype (`prototype/`). The real
app must follow them.

| # | Decision | Date |
|---|---|---|
| U1 | The first release already has the GUI; the end-state UI is designed up front, and each release switches on part of it. | 2026-11-08 |
| U2 | Items always show the game's real icon: inventory slots, search results, the Add item list, the slot details. Never just a box with a name. | 2026-11-08 |
| U3 | The copies badge shows two numbers: **elsewhere** (other saves and platforms that have it now) and **history** (earlier versions in which it differed). Raw version counts are never shown. | 2026-11-08 |
| U4 | Find items: a button and a double-click both jump to the inventory holding the stack, with its slot selected and in view. | 2026-11-08 |
| U5 | A ship or an exocraft can be made the current one, from its asset card and from its inventory (an edit, phase 6). | 2026-11-08 |
| U6 | Wherever an item stack is listed, show the amount against its stack limit, as in "1,674 / 9,999", once the limit is known from the game data. | 2026-11-08 |

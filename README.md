# Lucky's POE2 Utility Tools

A small always-on-top overlay for Path of Exile 2 with three read-only tools:

- **Exchange:** reads the Currency Exchange with OCR when you press a hotkey,
  keeps each rate for a few minutes, and shows the best currency loop and its
  margin.
- **Logbook:** reads the Island Rumours on the Uncharted Waters panel, fixes
  OCR typos against a known list, grades each rumour S to F, and logs every
  new book once per section.
- **Ritual:** prices the favours you copy with Ctrl+C, flags chase items such
  as Mageblood and Headhunter, advises when to reroll, and keeps an all-time
  record of what you have seen.

<p>
  <img src="docs/images/ex.png" alt="Exchange view" width="32%">
  <img src="docs/images/lb.png" alt="Logbook view" width="32%">
  <img src="docs/images/rt.png" alt="Ritual view" width="32%">
</p>

**Read-only.** It only takes screenshots and reads them. It never clicks,
types, or sends any input to the game. You make every trade and move every
book yourself.

Not affiliated with or endorsed by Grinding Gear Games. Use at your own risk.

## Install

1. Download **LuckysPOE2UtilityTools-Setup.exe** from the
   [latest release](https://github.com/luckyajinn/luckys-poe2-utility-tools/releases/latest).
2. Run it. It installs for your Windows user only, with no admin prompt. You
   can tick a desktop shortcut and starting with Windows.

That is all: the installer carries its own Python and every package, so you
do not need to install anything else. The app then updates itself. To remove
it, use Windows Settings, Apps, "Lucky's POE2 Utility Tools"; your settings
and logs in the `data` folder are kept.

Windows may show a SmartScreen warning because the installer is new and not
code-signed. Click "More info", then "Run anyway".

**Already have Python?** You can instead download the source (Code, Download
ZIP) and run `install.bat`, which installs the same app using your Python.

`run_debug.bat` in the install folder starts the app with a console that
shows errors, if something goes wrong.

Play in **windowed** or **borderless windowed** mode. A screenshot of a
fullscreen game can come out black. With several monitors the app reads the
one the game is on; if reads fail, use Settings, Files, **Test capture** to
see exactly what it captured.

## The window

- **The dock** is a strip of three tiles, one per tool: Exchange, Logbook and
  Ritual. Each tile shows that tool's answer in a word or a number, so you can
  read all three at a glance. A fourth tile appears while a price check is
  showing. The coloured edge of a tile is the verdict: green go, amber wait,
  red failed, grey nothing read yet.
- **A tool's key opens its flyout**, the panel beside the dock with the full
  answer. Clicking a tile does the same; clicking it again folds it. The
  flyout folds away by itself after a few seconds (set how long in Settings,
  0 keeps it open).
- **Details** at the bottom of the flyout shows more: the full tables, other
  loops, session numbers. **Less** goes back.
- **F6 hides everything** and shows it again, like the overlay key in Exiled
  Exchange. Pressing a read key also brings it back. Settings can start it
  hidden.
- **The gear** under the tiles opens Settings. It turns green when an update
  is ready. Quit from Settings, General, **Quit app**.
- **Tray icon.** The app sits in the hidden icons area by the clock. Click it
  to show or hide the window. Right-click for Settings, **Check for updates**
  and **Quit**.
- **Drag a tile to move the dock.** It remembers where you left it. Near the
  right edge of the screen the flyout opens on the left instead.
- **Night and Paper colours**: Night for dark scenes, Paper for bright rooms.
  Switch in Settings, General.
- It never takes keyboard focus from the game and stays out of Alt+Tab.
- The coloured word at the top right of the flyout tells you what just
  happened, for example `Read 0:04 ago`, `No read`, `NEW BOOK`, `SEEN BEFORE`,
  `NO PANEL` or `LOADING OCR`.

## Choose your tools

Setup asks which tools you want: Exchange, Expedition logbook and Breach (all
ticked by default). Only those get a tile, keys and Settings. Change it any
time in **Settings, Tools**. The download is the same size either way: the
overlay, Python and the OCR that every tool shares are nearly all of it.
For a scripted install: `LuckysPOE2UtilityTools-Setup.exe /VERYSILENT /TOOLS=cx,br`
(cx Exchange, lb Expedition logbook, br Breach).

## All keys

| Key | Action |
| --- | --- |
| F1 | Exchange: read the pair on screen |
| F2 | Exchange: clear rates, or Logbook: new section (whichever view is open) |
| F3 | Exchange: recalibrate |
| F4 | Logbook: read |
| F5 | Logbook: auto read on or off |
| F6 | show or hide the window |
| F7 | Ritual: new favour screen (Ritual is hidden for now) |
| F8 | Ritual: next map (Ritual is hidden for now) |
| F9 | price check your next Ctrl+C |
| F10 | Exchange: log filled orders (press again to log the ticked ones) |
| F11 | Exchange: read the open stash tab |
| F10 | Breach: Hiveblood tracking on or off (with Breach selected) |
| F11 | Breach: read the Hiveblood total on the Genesis Tree (with Breach selected) |
| Ctrl+F5 | open or close the debug window (fixed) |

Keys only work while the window is shown (F6 or the tray brings it back),
and only for the selected tool: click a tile to select it; its name and key
turn green. With Breach selected, the Exchange and Logbook keys do nothing,
so tools can share keys (F2, F10) without getting in each other's way.

Every key can be changed in Settings, except Ctrl+F5, which is kept for the
debug window: it cannot be given to an action, and pressing it never runs F5.

## Exchange

1. Open the Currency Exchange and load a pair, for example
   I Want: Exalted Orb, I Have: Divine Orb. Leave the quantity boxes empty.
2. Press **F1**. The first read scans the whole screen and remembers where the
   window is. Later reads are faster.
3. Load the next pair of the loop and press F1 again. Until the loop is
   complete, the window tells you which pair to read next, such as
   `2/3  Next: read Reaver Catalyst > Divine`.
4. Once every leg is read, the big number is the margin of the best loop. A
   bar shows how long each rate stays fresh (3 minutes by default).

**Run sizes.** Items trade whole, so a small run loses part of the margin to
rounding and can leave items stuck halfway. Under the best loop the window
suggests how much to start with, for example
`Run: 83 Chaos > 913 Exalted > 12 Annulment > 4 Divine > 93 Chaos (+10 Chaos)`.
Expand the window to see two options, each step by step:

- **Fewest items:** the smallest run that keeps at least 90% of the margin.
  It may leave a few items over, which are listed.
- **Even ending:** the smallest run that keeps 90% or more and leaves nothing
  over.

Runs start with the first currency of the route. To start with what you hold,
set **Start runs with** in Settings, for example `Divine`.

Each direction is its own market: Divine to Exalted and Exalted to Divine
must be read separately. Rates show the side that equals 1, for example
`1 Divine = 244 Exalted` or `40 Exalted = 1 Reaver Catalyst`.

Every rate you read is kept in `data/exchange_log.csv`. The expanded view shows
each pair's range over the last 7 days, so you can tell whether today's rate
is normal.

The margin uses the market ratio. Orders at that ratio may fill only in part,
so check the first trade of a run before committing more.

| Key | Action |
| --- | --- |
| F1 | read the pair on screen |
| F2 | clear stored rates (while Exchange is on screen) |
| F3 | recalibrate (after moving the game window or changing resolution) |

### Trade log: expected vs realized

1. Start a suggested run (Details, Runs, **Start run**), or just place the
   first order of a run: the first logged trade that fits a suggested run
   starts it, with whatever amount you put in (expected profit scales to it).
   A loop you trade your own way works too: once the trades you log come
   back to the currency you started with, they become a run by themselves.
2. When orders fill, open the Currency Exchange with your orders showing and
   press **F10**. The tool reads the cards marked **Order Completed** (listed
   ones are only counted), and the gold in your inventory if it is open.
3. It lists the new filled orders with ticks. Untick a wrong read, or **Edit**
   to fix a number or name, then press **F10** again (or **Log**).
4. While a run is going, the panel shows each leg: what was expected, what
   you got, and where the run is heading. When the last leg is logged, the
   tile shows the realized profit for a few minutes.
5. **Details, Trades** shows the session: expected vs realized profit (in
   Divine), gold expected vs spent, each run, and trades outside a run valued
   at poe.ninja prices. **New session** starts over; **Open CSV** opens
   `data\trades.csv`, where every logged trade is kept.

A filled order stays on the list until you collect it, so reading it twice
does not log it twice. Currency names come from the run, then from pairs you
read with F1, then from the item icon (shown with `?` when it is a guess).
Gold spent comes from your inventory gold at the start and end of a run when
the inventory was open for both reads, else from the fees shown with each pair.

### Starting point: your stash

Open a currency stash tab and press **F11**. Each slot's icon is matched to
poe.ninja's item pictures (downloaded once, about a minute) and the stack size
is read. League items poe.ninja does not list (Bloodvials, Irons, Hides and
more) get their pictures from poe2db.tw. Read each tab you trade from; reading a tab again updates it. The
Trades tab shows your total in Divine, the biggest holdings, and the change
since your starting point (**Set as start** to reset it). Items poe.ninja has
no price for are left out. Check the numbers: a stack size next to a bright
icon can be misread.

### Debug window (Ctrl+F5)

Shows what the last read of each kind saw, so a number in a banner can be
traced to what is behind it. Tabs: Stash tab, Exchange orders, Exchange pair,
Logbook and Trade log. Each section has a code and the same label the app
uses elsewhere, for example:

- `STASH-UNKNOWN` Not known: each slot with its row and column, a picture,
  the best icon guess and how close it was.
- `STASH-NOCOUNT` Without a count: recognised items whose stack size was not
  read.
- `TRADES-PENDING`, `TRADES-RUNS`, `TRADES-SINGLE`: each trade read, and why
  it is or is not part of a run.
- `OCR-TEXT`: everything the OCR read on screen (folded; click show).

**Copy report** puts the report on the clipboard as text, ready to paste.
**Open debug folder** opens `data\debug`, with the last screenshot of each
read.

## Breach

Click the BR tile, then press **F10** when you start a Breach. While tracking is on, the tool reads
the middle of the screen (around your character) about twice a second and
adds up the **+1,402 Hiveblood** popups. The BR tile shows this run's total
and Hiveblood per hour; the flyout shows the session total and the last
pickups. Press F10 again to stop; it also stops by itself after 10 minutes
with no Hiveblood. **F2** on the Breach view starts a new session.

Tracking reads only the game window, and only while the game is in front:
a browser or chat over the game is never read (the tile says "paused").

**Starting amount:** open the Genesis Tree and press **F11** with Breach
selected. The flyout then shows Hiveblood now: the tree's balance plus every
pickup counted since. Read the tree again after spending Hiveblood.

Only "+number Hiveblood" counts: the word must be found next to the number,
so gold and other popups are never counted. The total is close, not exact.
A popup seen on several reads counts once, even when a loot label sits
behind it. A popup covered by effects is missed,
and two pickups of the same amount within about three seconds count as one.
If the game slows down, raise the read interval in Settings, Breach. The
debug window (Ctrl+F5, Breach tab) lists every popup counted.

## Logbook

1. Hover a logbook, or move it in your inventory, so the Uncharted Waters
   panel shows its Island Rumours. The panel can be anywhere on screen.
2. Press **F4** to read it, or **F5** to read automatically while you shuffle
   books. Auto read turns itself off after 5 idle minutes to save CPU.
   Each F4 press takes its screenshot instantly, so you can move the book
   straight away; reads wait in line and are processed in order.
3. The big badge is the best grade in that book. Each rumour shows its grade
   and island. A book whose rumours you already saw in this section shows
   `SEEN BEFORE` and is not logged again.
4. Press **F2** to start a new section (a new batch of books).

Every new book is appended to `data/rumours_log.csv`.

Grades are a community consensus from December 2026 (novatus9 cheatsheet,
AOEAH, poe2mt, ConquestCapped and Exile Codex). To change a grade or add a
rumour, use Settings, Edit grades, and write entries like:

```json
{ "Sulphite": "S Scorched Cay (rarity)", "New rumour text": "B Some Island" }
```

| Key | Action |
| --- | --- |
| F4 | read once |
| F5 | auto read on or off |
| F2 | new section (while Logbook is on screen) |

## Ritual

Hidden for now while it is reworked, together with its F7 and F8 keys.

Prices your Ritual favours and keeps a long-term record of what you see, so
you learn your own odds for Mageblood, Headhunter and other chase items.

1. Open a Ritual altar. When the favours show, press **F7** (new screen).
   Press F7 again after every reroll.
2. Hover each favour and press **Ctrl+C**. That is the game's own item copy;
   the app reads the item text from the clipboard. It only reads the
   clipboard for 5 minutes after F7, so other copies are left alone.
3. Each favour gets a tag:
   - **CHASE**: Mageblood, Headhunter, or anything worth 100 Divine or more.
     The window flashes and beeps. If you cannot afford it, defer it.
   - **BUY**: worth at least 1 Divine. The best one is shown large, ranked by
     Divine per 100 Tribute when the cost is known.
   - **SKIP**: worth less. If everything is SKIP, reroll if you can.
4. Press **F8** when you move to the next map.

After 5 favour screens the app knows your average best favour per screen
(chase items capped). It then tells you when a screen is below your average
("Reroll if you can") or at or above it ("Buy before rerolling").

Prices come from poe.ninja's public PoE2 data and refresh every hour. The
Tribute cost is read from the tooltip with OCR when the tooltip shows it;
otherwise favours are ranked by value alone.

The expanded view shows this session (maps, favour screens, best favour) and
the all-time count of each chase item against the number of favour screens
you have seen and your active Ritual time, for example
`Mageblood: 1 in 1,904 screens, about 31.0 h each`. Breaks of more than 10
minutes between favour screens are not counted. Every copied favour is logged to `data/ritual_log.csv`, with
totals in `data/ritual_stats.json`.

| Key | Action |
| --- | --- |
| F7 | new favour screen (altar opened or rerolled) |
| F8 | next map |
| Ctrl+C | over a favour: the game copies it, the app reads it |

## Price check

Press **F9**, then hover any item and press **Ctrl+C** within 30 seconds. A
banner shows its poe.ninja price on whichever view is open, for example
`Omen of Light x3: About 31.5 Divine (10.5 div each)`. Uniques, currency,
omens, essences, runes and fragments have prices; rare items do not.

## Settings

Changes save as soon as you make them. You can rebind every hotkey: click the
key, then press the new one (Esc cancels). Exchange and Logbook can share
keys. By default F2 is shared: it clears rates on Exchange and starts a new
section on Logbook. A shared key acts on the view that is
on screen. Hotkeys are not blocked from the game, so pick keys the game does
not use.

## Updates

The app updates itself. At startup, and every 6 hours while it runs, it asks
GitHub whether a newer version is on the main branch. If there is one, it
downloads and installs it in the background:

- If you have not used the app yet this session, it restarts straight away
  on the new version.
- Otherwise the bottom bar shows `updated to x.y.z, click to restart`, so it
  never restarts in the middle of a trade or a logbook run.

Your `data` folder (settings, grades, logs) is kept. In Settings you can
turn off automatic installs (you then get an `update available` notice and
an **Update now** button) or turn off the check entirely, and use **Check
now** whenever you like.

The check only requests this repository's public files from api.github.com.
Nothing about you or your PC is sent.

Everything lives in the `data` folder next to the program: `config.json`,
`rumours.json`, `rumours_log.csv`, and `error.log` if something goes wrong.
If the older PoE2 CX Watch or PoE2 Logbook Watch folders sit next to this
one, their settings and grades are imported on first run.

## Testing without the game

```
py -3 -m luckys_tools --demo                  sample data, no hotkeys
py -3 -m luckys_tools --demo --expanded --logbook
py -3 -m luckys_tools --test-exchange shot.png
py -3 -m luckys_tools --test-logbook shot.png
```

## How it works

Python with tkinter for the window, `mss` for screenshots, RapidOCR
(ONNX Runtime) for text recognition, and `pynput` for global hotkeys. All
processing happens on your PC. Network requests: the optional update check
(api.github.com) and Ritual prices (poe.ninja). Nothing about you is sent.

## License

MIT. See `LICENSE`.

## Publishing an update (maintainers)

Raise `__version__` in `luckys_tools/__init__.py` and push to `main`. Every
copy of the app sees the higher version and offers the update. Push code
changes without raising the version to hold them back from users.

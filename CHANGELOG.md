# Changelog

## 1.8.0
- Choose your tools: Setup has a new page to pick Exchange, Expedition
  logbook and Breach. Settings, Tools changes it later without installing
  again. A tool that is off has no tile, no Settings topic, no keys and does
  nothing in the background; its data is kept. At least one tool stays on.
  Installing over an existing copy starts with its tools ticked; silent
  installs (the updater) change nothing, or take /TOOLS=cx,lb,br.

## 1.7.1
- Breach tracking is much lighter on the game: it reads with its own OCR on
  one CPU thread instead of every core. In a test with a CPU-heavy load on a
  4-core machine, the load lost about 10% while tracking, against 41 to 49%
  before; popup reads are just as fast (about 0.6 s). F1, F10 and F11 keep
  full speed. The tracking engine adds about 11 MB and is freed when
  tracking stops.

## 1.7.0
- Breach tracking reads only the game window, and only while the game is the
  window in front. Text in a browser, Discord or chat (even over the game)
  is never read; the tile says "paused" while another window is in front.
- Starting Hiveblood from the Genesis Tree: with Breach selected, open the
  tree and press F11. The flyout shows Hiveblood now: the tree's balance plus
  every pickup counted since. If the tree is open while tracking, it is read
  by itself.

## 1.6.6
- Breach tracking only counts "+number Hiveblood": the word Hiveblood must be
  found with a "+number" right before its icon (the + sign is checked too).
  A "+number" without the word, like a gold pickup, is never counted. When
  the OCR joins the word to a loot label that pickup is missed rather than
  guessed.
- Fixed: one popup could count twice when it was lost for a moment between
  reads. A popup like one just counted, in the same place and no lower, is
  taken as that one again.
- A popup needs a minimum combined confidence: one weak reading (an 11 read
  off a screenshot at 0.45) no longer counts. The debug window says why each
  left-out popup was not counted.

## 1.6.5
- Fixed: Breach tracking counted gold pickups ("+4,656 Gold") as Hiveblood.
  A "+number" with the word Gold beside it is left out, and the screen text
  read for a Hiveblood popup is the number right before its icon, not a gold
  popup further left.

## 1.6.4
- Fixed: Breach could count a number with an extra digit (713 read once as
  7131 beside a gold popup won over three readings of 713). Each reading now
  votes for the number it read; a shorter reading only backs a longer one a
  little. The screen OCR's own text of the popup ("+713") counts as one more
  reading, shown as "screen text" in the debug window.
- Fixed: the debug window's Breach tab showed "(none)" under Counted since
  1.6.2 (the counting itself was right).

## 1.6.3
- The window can be screenshotted and recorded again, so a problem can be
  reported with a picture. Reads still leave it out: the app blacks out its
  own windows in what it reads, so it never reads its own Breach total or
  rates. Existing installs switch over once; Settings, General, Hide this
  window from screenshots still hides it from OBS and recordings.

## 1.6.2
- Keys only act while the window is shown: with it hidden (F6 or the tray),
  every key but show/hide is ignored. Read keys no longer bring the window
  back; that setting is gone.
- Keys only act for the selected tool. With Breach selected, Exchange and
  Logbook keys do nothing; a short note says which tile to click. Price
  check works whenever the window is shown. The selected tile's name and key
  are green.
- Fixed: Breach tracking could count one popup twice when a read missed a
  digit (771 read as 77, then right: counted 848). A popup is now followed by
  its place on screen while it rises, read again right away while it is up,
  and counted once when it fades, with the number its readings support
  best. Each reading has a confidence; a fragment like 77 backs the full 771
  instead of counting on its own. The debug window shows every reading with
  its confidence.
- Fixed: Breach tracking sometimes counted a lone 1 or 7 (most likely gold
  picked up at the same time). A popup whose best reading is a single digit
  is left out; it shows under Left out in the debug window.
- Breach tracking on F10 works without sharing worries: F10 logs orders when
  Exchange is selected and toggles tracking when Breach is selected.

## 1.6.1
- Breach tracking moved from F12 (also Steam's screenshot key) to F10. F10
  is shared with Exchange: log filled orders and acts on the tool you used
  last: click the BR tile once, then F10 starts and stops tracking. Installs
  that still had F12 are moved over once; a key you picked yourself stays.
- Breach: the word Hiveblood also matches when the OCR reads an o as 0.

## 1.6.0
- Breach tracking (F12): counts the Hiveblood you pick up from the
  "+1,402 Hiveblood" popups above your character, for this run (since you
  turned it on) and this session, with Hiveblood per hour. It reads the middle
  of the screen about twice a second while on, and turns itself off after 10
  quiet minutes. A popup seen on several reads counts once. Close, not exact:
  a popup hidden by effects is missed. F2 on the Breach view starts a new
  session. Read interval and auto off are in Settings, Breach.
- Debug window: Breach tab with every popup counted and what each read saw.

## 1.5.1
- Stash reader knows this league's items: Bloodvials of Eldra, Komaki,
  Rithva and Sevira, Bloodstone of Sevira, Mark of Silas, the Irons, Golds,
  Hides, Sanguar Resin, Thread and Oil, Raw Bloodstone, and other stackable
  currency poe.ninja does not list. Their icons come from poe2db.tw the
  first time they are needed. poe.ninja has no price for most of them, so
  they show as "no price".
- F11 also reads the gold in your inventory when it is open beside the
  stash (it was only read by F10), shown in the banner and the debug window.
- Thaumaturgic Flux: the level is read from the numeral (XVIII is Level 18).
- Stack sizes read on white icons (Orb of Annulment), on digits touching the
  icon's edge, and in the thousands with a comma. A number cut off at the
  slot's edge is left blank instead of misread.
- Debug: full size pictures of unknown and count-less slots are saved to
  data\debug\stash_slots.
- The Ritual tool is hidden with no setting while it is reworked. League for
  prices moved to Settings, Exchange.

## 1.5.0
- Debug window on Ctrl+F5: what the last read of each kind saw. For the
  stash it lists every slot counted as "not known" or "without a count" with
  its row, column, a picture and the best icon guess. Also exchange orders,
  pair, logbook, the trade log (why each trade is or is not in a run) and
  the OCR text. Copy report puts it on the clipboard.
- Ctrl+F5 is fixed: it cannot be set as a bind, and it never runs F5.
- Fixed: a currency loop often did not show expected vs realized on the
  Trades tab. A run only started when the first trade was close to the
  suggested amount and ratio. Now any amount starts it (expected profit
  scales to what you put in), the ratio may be up to 30% off, and trades
  that come back to the currency they started with become a run by
  themselves, even without a suggested run.
- The banner after logging says the run result, or why the trades are not
  in a run yet.
- The Ritual tool is hidden for now, with its F7 and F8 keys. Settings,
  General, Show the Ritual tool brings it back.

## 1.4.2
- The window no longer flashes black when it updates. A redraw now changes
  the text and colours of the widgets already on screen and only adds or
  removes the rows that actually changed, instead of rebuilding the panel.
- Windows test run checks that redraws reuse widgets and look the same as a
  fresh build before a release.

## 1.4.1
- Fixed: F10 and F11 failed with "RapidOCR object has no attribute
  text_recognizer" on the installed version, which bundles a newer RapidOCR.
- Stash counts read more reliably: bits of the icon next to the digits are
  left out, and a count that cannot be read is left blank instead of guessed.
- Currency names that the newer OCR reads without spaces ("BreachSplinter")
  are split again.
- Windows test run now reads sample order quantities and stash counts with
  the bundled OCR before a release.

## 1.4.0
- Trade log (F10): reads your filled exchange orders, matches them to the
  suggested run you are doing, and shows expected vs realized profit and gold
  for each run and the session. Confirm or fix each read before it is logged.
  Kept in data\trades.csv.
- Reads the gold in your inventory when it is open, for gold spent per run.
- Starting point (F11): reads a currency stash tab by matching item icons and
  shows what you hold in Divine and how it changed since you started.
- Runs tab: Start run on a suggested run.
- Fixed: the pair read could fail with "Exchange window not found" when the
  OCR dropped the "I" of "I want".

## 1.3.2
- Fixed: Settings stopped opening partway (it showed only the topic names)
  since 1.3.1, which also hid the Update button.
- Tray icon in the hidden icons area by the clock: click to show or hide the
  window, right-click for Settings, Check for updates and Quit.
- Check for updates from the tray installs a newer version right away, then
  offers a restart.

## 1.3.1
- Fixed: reads looked at the wrong screen on PCs where Windows' main display
  is not the first monitor in the list. "Monitor to read" is now automatic by
  default: it reads the monitor the game is on, else Windows' main display.
- The overlay is left out of its own screenshots, so it never covers or adds
  text to a read (Windows 10 2004 and later). Turn this off in Settings,
  General if you want it to show in OBS or recordings.
- Settings, Files: "Test capture" saves and opens exactly what the readers
  see. A failed Exchange or Logbook read is saved to data\debug.

## 1.3.0
- New look: a small dock of three tiles shows each tool's answer at a glance.
  A tool's key opens its panel beside the dock, which folds away after a few
  seconds. Night and Paper colours.
- Settings shows one row per topic with its current values; one topic opens
  at a time.
- Price check has its own panel and tile.
- Windows installer (Setup.exe) with its own Python: no Python install needed,
  no admin prompt, uninstall from Windows Settings. Each new version is
  published as a GitHub release.

## 1.2.2
- Settings scrolls when it is taller than the screen (high Windows scaling).
- First start shows a welcome note with the main keys.

## 1.2.1
- After an update, the bottom bar shows "what's new" and opens this list.
- Tests run on Windows on every change (GitHub Actions).
- Ritual counts your active Ritual time (breaks over 10 minutes are left out)
  and shows chase items as "1 in N screens, about X h each", with the likely
  range, the chance of one in the next 100 screens, and your dry streak.
- Ritual session summary: active time, screens per hour, and the best BUY
  favour offered per hour.
- Logbook all-time summary: books read and how often a book has an S or A island.
- Price check: F9, then Ctrl+C over any item, shows its poe.ninja price.
- Exchange keeps every rate you read in data/exchange_log.csv and shows each
  pair's 7 day range in the expanded view.

## 1.2.0
- Updates are safer: the previous version is kept, and if a new version crashes
  twice while starting, the app goes back to the previous one by itself.
- Only one copy of the app runs at a time.
- Exchange: "Start runs with" setting, so run sizes start from the currency you
  hold. Alerts fire again for a loop that expired and came back. Clocks and chat
  timestamps on screen can no longer be read as a market ratio.
- Ritual: reroll advice based on your own average screen. A favour copied again
  on a later screen (for example a deferred one) still counts. Only unique and
  currency copies count as favours. Favours are logged with their final cost.
- Logbook: S and A island counts for the current section. A rumours CSV that is
  open in Excel no longer stops the app.
- Closing Settings while a hotkey rebind waits no longer grabs your next key.
- Hand-edited or damaged settings fall back to defaults instead of crashing.
- The installer keeps your settings on reinstall and finds the running app.

## 1.1.0
- Ritual tab: price favours copied with Ctrl+C (poe.ninja), CHASE / BUY / SKIP
  tags, chase item alerts, session and all-time tracking.

## 1.0.6
- Exchange suggests run sizes: fewest items, and an even ending with nothing
  left over.

## 1.0.5
- Windows installer with Start menu, desktop and sign-in shortcuts, and an
  uninstaller.

## 1.0.4
- F6 shows or hides the window. The window never takes focus from the game.

## 1.0.3
- Updates install themselves.

## 1.0.2
- Logbook reads the map version of the Island Rumours panel.

## 1.0.1
- Logbook screenshots are taken the moment you press the key. F1 to F5 defaults.

## 1.0.0
- First release: Exchange loop finder and Logbook rumour grader in one overlay.

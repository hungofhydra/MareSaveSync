# Mare Save Sync — the full guide

Everything Mare Save Sync can do, in detail. New here? Start with the [README](../README.md).

## Cover art (SteamGridDB)

1. Make a free account at steamgriddb.com, then Preferences → API → generate a key.
2. Settings → Artwork → paste the key → Save key.
3. **Add game** opens a picker after you type the name: choose which game it is (its official name and
   description are previewed, and you can use the official name in the library) and click a cover. **Skip**
   adds it with the first search result picked automatically. Games added before you set a key get that too.
   The description comes from the game's Steam store page; games that aren't on Steam (Epic exclusives,
   console games you run in an emulator, …) get the one from their Wikipedia article.
4. To change it later: right-click a cover → **Game info & artwork…**. The current images are marked, and only
   what you pick changes: open the tab (Cover, Banner, Wide cover or Logo) and click an image, or click **Use image
   from file…** to use your own picture. Click it again to undo. A dot on a tab means it will change.
   The name and description only change if you tick that box. If the wrong game was found, select the right one and
   click **Use everything from this game**: it picks all its images and its info, for you to check before **Use this**.
5. The artwork and its images are saved in the cloud in the game's `art/` folder, so every PC shows the
   same art (other PCs don't even need a SteamGridDB key). Like playtime, it's kept apart from the saves:
   deleting cloud saves or removing the game doesn't erase it (only _Purge all data_ does).

### IGDB (optional)

IGDB can be used instead of SteamGridDB for covers, banners and game info (description, developers, genres).

1. Register an application at dev.twitch.tv/console (any name, redirect `http://localhost`, category
   _Application Integration_), then copy its **Client ID** and generate a **Client Secret**.
2. Settings → Artwork → IGDB → paste them as `client_id:client_secret` → Save key.
3. In **Game info & artwork…** (or **Add game**) pick **IGDB** as the Source. The choice is remembered and used
   for automatic lookups; fullscreen mode switches it under ☰ → Settings → Covers and game info from.

IGDB has covers and artwork/screenshots but no logos. Games already showing art keep it until you reload them.

### VNDB, for visual novels

[VNDB](https://vndb.org) is a database of visual novels, with many that the others don't have. It needs no key: in
**Game info & artwork…** (or **Add game**) pick **VNDB** as the Source. You can search by the English, romanized or
Japanese title.

- **Covers** are those of all its releases, **banners** are its screenshots. It has no logos or wide covers.
- The **About** tab also shows the original title and how long it takes to play.
- The choice is remembered for automatic lookups, like IGDB. There a game only gets what VNDB has if the title matches;
  the others are looked up on SteamGridDB (if its key is set), so other kinds of games are fine too.
- Images that VNDB's users rated as sexually explicit, or haven't rated, are never shown. Suggestive or violent ones can
  be picked by hand, but are never picked for you.
- Spoilers are left out of the description and genres.

### Keys on every PC

Keys are saved on each PC, so a new PC would ask for them again. Settings → Artwork → **Sync up** puts this PC's
SteamGridDB and IGDB keys (including ones typed but not saved yet) in your storage; **Sync down** on another PC takes
them (and starts the artwork look-ups). Fullscreen mode has the same in ☰ → Settings → Sync up / Sync down API keys.
Nothing is sent or taken unless you press a button, and neither button ever removes a key: Sync up leaves the cloud's
other key alone, Sync down leaves this PC's other key alone.

The keys are kept in `shared-settings.json` inside the `MareSaveSync` folder (the Drive account or synced folder),
as plain text: anyone who can open that can read them. Delete the file to remove them from the cloud.

## The window

Click a cover to select a game: its art, playtime and **Play** show on top. The line under the art says how its saves
are doing (_Synced_, _Cloud is newer_, _Not uploaded_, _Conflict_) with a button for the next step.

- **Saves and notes** (or a double-click on the cover) shows the game's page in place of the covers: **Saves**,
  **My notes**, **About** and **Game** (its program and options). **◀ Library** goes back.
- **Options ▾**, or a right-click on a cover or the art, has the rest: artwork, desktop shortcut, removing the game…
- **Show**, **Sort** and **Find** are next to Add game. Enter in Find selects the first game found.
- The art grows with the window; at least one row of covers always fits below it.

### Looks

Settings → Appearance → **Look** changes the whole app at once, without a restart (in fullscreen mode: ☰ → Settings →
**Look of the whole app**). The choice is kept on this PC.

- **Classic:** silver windows, a teal desktop and a starry night.
- **Visual novel:** no classic windows at all. The app opens on a title screen: the menu on the left, your games in a
  row, and a text box about the chosen one with **Continue** (or **Start**). Its banner fills the screen; games without one
  get a moonlit academy and its heroine. Buttons, fields, tabs, windows and messages are drawn in the same style.
  - Menu: **Continue** plays the chosen game, **Library** shows all covers with search and sorting, **Save data** is the
    game's page (saves, notes, info, program), **Memories** is the playtime window and **Config** the settings. The **⋯**
    button has the log, updates, backups folder and Exit.
  - ← → choose a game on the title screen; the mouse wheel moves the row. A dot on a cover: its saves need something.
  - Your own heroine: Settings → Appearance, an image with a transparent background. She stands there for every game.
- **Sakura:** the same windows in pink, with cherry blossoms on the banner, behind the covers and on games without art.
  Each game has up to five hearts that fill up as you play it, after 1, 5, 15, 40 and 100 hours. Fullscreen mode turns
  pink too, and uses the **Novel** theme unless you've chosen another one there. Novel always has these colours, so you
  can also use it with the Classic look.

A **mascot image** in the same place puts a character of your own in the corner of the desktop.

## Playing

- Set the game's .exe once per PC (you're asked on first Play, or Saves and notes → Game tab → Browse).
  Launch options go in the Game tab.
- The app treats the game as running while its process — or any program inside the game's folder — is
  running, so launchers that start the real game and exit are handled. If it ever keeps saying
  “Playing” after you quit, press **Playing…** (or Options → Game has closed) to stop tracking.
- **Started a game from Steam or a shortcut instead?** While the app is open (the tray is enough) it notices within a
  few seconds, counts the playtime and syncs the saves when the game closes. Nothing can be downloaded before the
  game starts, so if the cloud has newer saves a Windows notification says so: close the game without saving and
  they're downloaded, then start it again. If you play on, you're asked which saves to keep when it closes.
  Windows may hold notifications back while a game is fullscreen (Focus assist / Do not disturb).
- **Played while the app was closed or offline?** The saves are uploaded the next time it connects or checks the
  library, if only this PC's saves changed since the last sync. If the cloud's changed too, nothing is
  touched: the game shows _⚠ Conflict_, and you're asked on Play. Games that have never been synced on this PC, or have no
  .exe set, aren't uploaded this way. To have the app always there, turn on starting with Windows in Settings.
- Turn off “Sync automatically” in the Game tab for games you want to sync by hand.
- **Desktop shortcuts:** right-click a game's cover (or its Options menu) → **Add desktop shortcut**. The shortcut
  starts the game's own .exe (or its emulator with the ROM) directly, with the launch options set in the app, and
  has the game's icon. The app isn't involved, so newer saves are **not** downloaded first; otherwise it's like any game
  started outside the app (above). Set the game's .exe on this PC first, and make the
  shortcut again if you move the game or change its .exe or launch options.
- Achievements are not synced
- **View → Playtime stats…** shows your playtime on all PCs together: this week, the last 30 days and all
  time, hours per week for the last 12 weeks (a chart, or the same as a table; hover a week to see its games),
  and every game's hours on each PC with where and when it was last played. A game's Game tab also shows its
  hours on each PC. In fullscreen mode it's ☰ → **Playtime stats** (◀ ▶ pick a week to see its games), and a
  game's page shows its hours on each PC. Weekly numbers start with the first session played on this version: older playtime only
  has totals, not dates.
- **Edit playtime…** (a game's Game tab or Options menu; in fullscreen mode its page → More → **Playtime**)
  sets a game's playtime by hand, for hours played before you used the app or a game left running overnight.
  Type it as `12h 30m`, `90m`, `12:30` or `12.5` (hours). You set the total of all PCs; the change is made to
  this PC's part, so the total can't go below what your other PCs counted (lower it there instead). Lowering
  it takes the extra off the most recent days of the weekly numbers; added hours have no date.

## Your own notes: status, tags, notes

A game's **My notes** tab (**Saves and notes**) has a **status** (Backlog, Playing, On hold, Completed, Dropped), your own
**tags** (separated by commas) and free **notes**. They are only for you, unrelated to the game info that comes from
the internet, and saved with the game in the cloud (in its `savesync.json`), so every PC has them; a change made on
another PC shows up with the next save check. Changes save as you type.

- The status shows on the game's cover in the library; right-click a cover → **Status** changes it quickly.
- **Show:** in the library's toolbar lists the statuses and tags in use, with how many games each has, and shows
  just those games. The search box finds tags too.
- In fullscreen mode the game's page shows its status and tags, and ⋯ More has **Status**, **Tags** and **My notes**
  (read them, and add a line with the on-screen keyboard: a longer note written on the desktop is never cut).
  ☰ → **Show** lists the games with one status; Y search finds tags; **B** clears the filter.
- If a change can't be written to the cloud (offline), a message says so; it stays on this PC and is sent again at
  the next save check (also after restarting the app), without being overwritten by the older copy in the cloud.

## Save history

A bad save, a slot overwritten by mistake, the wrong side kept in a conflict: go back to an earlier save with
**Saves and notes → Save history…** (also in the Options menu; in fullscreen mode a game's page → ⋯ More → **Save history**).

- **Snapshots:** each time a game closes, its whole save is zipped if it changed, also while offline. The last 10 of each
  game are kept on this PC. Saves over 200 MB and saves with a file that can't be read are skipped (the log says so).
  Switch it off with the box at the top of the window, or in fullscreen mode's ☰ → Settings.
- **Backups:** what a sync or a restore replaced or deleted (see Safety nets) is in the same list. These have only those files.
- **Restore…** shows what will change and asks first. A snapshot brings back the whole save, removing files that didn't
  exist then; a backup puts back just its files. Excluded files are left alone. What you have now is backed up first
  (_Before restoring_), so a restore can be undone the same way. Close the game first.
- **After restoring** the saves are uploaded so your other PCs get them (with _Sync automatically_ off, press Sync up). If
  another PC has uploaded newer saves meanwhile, you're asked which to keep.
- **Take a snapshot now…** makes one by hand, with a name if you like. Those, named ones and **Always keep** are never cleaned up.
- **Keep in the cloud** puts one in the game's cloud folder (`history/`), where every PC can restore it. They take up space in
  your storage until you delete them here.

## Commands before and after a game

For things like switching the audio device or display mode, closing an overlay or starting a helper. Game tab →
**Command before launching** / **Command after it closes** (in fullscreen mode: the game's ⋯ More). They are kept
per PC, like the launch options, and work for emulated games too.

- Written as on a command line and run by Windows' own shell, in the game's (or emulator's) folder, with no
  window. Variables: `%MSS_GAME%` (the game's name), `%MSS_PROGRAM%` (the program Play starts) and, after the game,
  `%MSS_SECONDS%` (how long it was played).
- **Before:** Play waits for it to finish (up to 2 minutes) before the game starts, after syncing down the saves.
  If it fails or runs too long you're asked “Play anyway?”. To start a program that should stay open, use
  `start "" "C:\Path\helper.exe"` so the command ends right away.
- **After:** runs when the game closes, alongside the save upload (which doesn't wait for it), and also if the game
  couldn't start, so it can undo what the first command did. A failure is only written to the log.
- Only for games Play started; one started outside the app (Steam, a shortcut) runs neither command.
- The on-screen keyboard can't type every character (no `\` or `%`), so enter longer commands on the desktop;
  fullscreen mode can read, replace or clear them.

## Emulators

- **Set up an emulator once per PC:** Settings → Emulators… → **Add emulator…** and pick its program. The arguments
  that start a ROM are filled in for common emulators (RetroArch, Dolphin, PCSX2, DuckStation, PPSSPP, RPCS3, Cemu,
  Ryujinx, xemu, mGBA, melonDS, Azahar, Flycast, Snes9x, Mesen); `{rom}` is replaced by the game's ROM. RetroArch
  needs its core: change `CORE` in its arguments, or add one RetroArch profile per core.
- **Each game:** its Game tab → **Run with:** the emulator, then choose its **ROM**. Play starts the emulator with
  it. The emulator and ROM are set on each PC, like a game's .exe. Games run by an emulator aren't noticed when
  the emulator is started outside the app (it can't tell which game is running): start them with Play.
- **Saves in one file:** emulators often keep every game's saves in one folder (RetroArch's `saves\` has one
  `.srm` per game). Saves tab → Choose… → **Choose a single file…** syncs just that game's file. It keeps the
  name it had when first chosen in the cloud, so on another PC the file can be called something else (choose it
  there the same way, or let Sync down create it). Extra save locations (Add folder…) can be single files too.

## Fullscreen mode (handheld PCs)

A full-screen view made for an Xbox controller, like Steam Big Picture — for the ROG Ally, Legion Go and
other Windows handhelds (their built-in controls count as an Xbox controller).

- Open it with **View → Fullscreen mode**, **F11**, or Settings → Fullscreen mode → **Open Fullscreen mode**.
  Tick **Start in Fullscreen mode** (off by default) to always start in it, or start the app with `--fullscreen`.
- The selected game's art fills the screen and you pick from the library next to it, most recently played first
  (☰ → **Sort** changes the order). **A** opens a game (Play, Sync up, Sync down, Check saves), **X** plays
  it, **Y** searches the library, **LB / RB** page through the games, **☰** opens the menu (Add game, Desktop
  mode, Exit, …), **B** goes back or clears the search. The keyboard works too (arrows, Enter, Esc, Tab for the
  menu), and so do touch and the mouse.
- **Themes:** ☰ → **Theme** changes how it all looks. ◀ ▶ flips through the themes with your own games, **A** keeps
  the one you see, **B** goes back to the one you had. (The desktop Settings → Fullscreen mode has the list too.)

  | Theme | |
  |---|---|
  | **Gallery** | One game's art fills the screen, small covers in the corner (the default; with the Sakura look it's Novel) |
  | **Panels** | Tall slices of every game's art; the selected one opens wide |
  | **Marquee** | Wide covers along the bottom |
  | **Reel** | Wide covers down the side (▲ ▼ moves) |
  | **Moonrise** | Games as moons; opening one spreads its art over the screen |
  | **Shelf** | Boxed games on a shelf; the selected one turns to face you |
  | **Slash** | Slashed bars in each game's own colour (▲ ▼ moves) |
  | **Hand** | A hand of cards; opening a game plays it |
  | **Novel** | A visual novel: your games stand behind a pink text box with their story and hearts |
  | **Classic** | The original look, with each game's details |

  **Game art** in Settings chooses how a game's banner is shown behind it all: **Whole picture** (all of it, its colours
  fading out below), **Whole, centred** (the same in the middle of the screen), **Fill the screen** (the sides are cut
  off), **Balanced** (cut a little and pulled a little taller) or **Stretch** (all of it, pulled taller). Moonrise and
  Panels always cut their moons and slices out of it.

  The themes show little text: a game's status appears on the home screen only when its saves need attention, and
  its description is under its page → ⋯ More → **About this game**. Marquee and Reel use a wide cover for each game,
  looked up on SteamGridDB the first time you choose one of them (without one it's made from the banner and logo).
  Pick another in **Game info & artwork…** → Wide cover. **Animations** can be switched off in ☰ → Settings.
- **Add game** (☰) works with the controller: type the name on the on-screen keyboard (**A** types, **X**
  deletes, **Y** is a space, **LB** is Shift, **☰** is Done), pick which game it is (needs a SteamGridDB key, see
  Cover art), pick its program from where Steam, the Epic Games Launcher or GOG installed it, and confirm the
  save folder that was found. Anything you skip can be done later. A game with no .exe set offers the same
  programs when you press Play, and one with no save folder has **Find save folder** on its page.
- Save conflicts and sync questions appear inside fullscreen mode, so you answer them with the controller.
- Fullscreen mode stays open behind the game while you play and comes back to the front when it closes.
- **Sounds and vibration:** moving, choosing and going back make quiet sounds, and a question has its own. The
  controller vibrates when something fails (two short knocks) or a save conflict needs you (one long one). Both
  can be switched off in ☰ → Settings, or in the desktop Settings → Fullscreen mode.
- **☰ → Settings:** the look of the whole app (see Looks), theme, how game art is shown, animations, sounds, vibration, start in fullscreen mode, start with Windows, Discord status, mirror deletions, update
  checks, the SteamGridDB key and this PC's name (typed on the on-screen keyboard). **A** changes the selected one.
- A game's page → **⋯ More:** **Show save files** lists the comparison with the cloud (differences first; **A** on a
  file shows both sides and can exclude it or its folder, **X** compares again), plus Sync automatically, Launch
  options and Look for the save folder again.
- Extra save folders, writing exclusion patterns, emulators, storage and appearance are set up in desktop mode
  (☰ → Desktop mode), as is choosing a game's .exe or save folder by hand.

**AnyFSE** (use it as the home app of the Xbox full screen experience): in AnyFSE's settings choose a
**Custom** launcher, pick `MareSaveSync.exe`, and give it the argument `--fullscreen`. Settings →
Fullscreen mode shows the exact path and has a Copy button. AnyFSE finds the app by its window, and its
_exit full screen experience when the launcher closes_ option works when you choose ☰ → Exit.

Only one copy of the app runs at a time. Starting it again (from AnyFSE, a shortcut, …) brings the copy that is
already running — for example the one waiting in the tray after **Start with Windows** — to the front;
with `--fullscreen` it switches to fullscreen mode.

**Discord status:** while a game is running (started with Play, from the tray or a shortcut, or noticed
running), your Discord status shows **Playing** _the game_ with its cover, how long this session has lasted and
your total playtime. It needs the Discord desktop app running on the same PC, with activity sharing switched on
(Discord's User Settings → Activity Privacy). If Discord starts after the game, the status appears within about 20
seconds. It's cleared when the game closes. Turn it off in Settings → Discord (or fullscreen mode's ☰ → Settings).
Your own covers (picked from a file) aren't shown, since Discord can only show pictures from a web link.

**The tray icon** (next to the clock; minimizing puts the app there): click it to open the
app, or right-click for your 6 most recently played games: pick one to play it straight from the tray (its saves
sync as usual; a game that's running shows as playing). The menu also opens Fullscreen mode and exits.

## Install (each PC)

**Easiest:** copy the `MareSaveSync` folder to each PC — a USB stick works too — and double-click
`MareSaveSync.exe` inside it. No Python needed, nothing is installed. Windows SmartScreen may
say “Windows protected your PC” because the exe isn't code-signed — click _More info → Run anyway_.

The app is fully portable — everything stays in its folder:

```
MareSaveSync\
  MareSaveSync.exe
  _internal\        the program's runtime (Python, libraries, artwork) — nothing is unpacked to %TEMP%
  data\             created on first start: settings, Google sign-in, cached covers, backups
```

Move or copy the folder anywhere you can write to (not Program Files): if it can't write its `data` folder, it
says so and closes rather than keeping settings somewhere else. If you used an older version, its
`%APPDATA%\SaveSync` is copied into `data` on first start (the original is left as it was). The only thing
outside the folder is the optional **Start with Windows** entry; it follows the folder if you move it (it's
updated the next time you start the app). Running from source uses `%APPDATA%\SaveSync` instead.

**Updates:** the app checks GitHub for a newer release when it starts and every 12 hours, and shows an
**Update to v…** button in the status bar (also in the Start menu and fullscreen mode's ☰ menu, plus a Windows
notification once per version). Nothing is installed until you click it and say yes. The update is downloaded
into `data\update\`, checked against the checksum GitHub publishes, and then the app closes, swaps in the new
`MareSaveSync.exe` and `_internal`, and starts again. The `data` folder is left alone, and if the swap fails the
old version is put back. Help → **Check for updates…** checks right away; Settings → Updates turns the
automatic check off. Close any game you're playing first. Only release builds update themselves: a copy run
from source or built on your own PC doesn't know which release it is.

**From source:**

1. Install Python 3.10+ from python.org (on Windows, tick “Add python.exe to PATH”; tkinter is included).
2. In this folder run:
   ```
   pip install -r requirements.txt
   python app.py
   ```
   (Use `pythonw app.py` on Windows to run without a console window.)

To build the exe yourself, double-click `build_exe.bat` (Windows, Python 3.12 installed). Both it and the
release workflow run `build.py`.

### Releases

Every push to `main`/`master` runs the tests and, if they pass, builds the app on GitHub Actions
(`.github/workflows/release.yml`) and publishes a
release `v<major>.<minor>.<patch>` with `MareSaveSync-…-windows.zip` — unzip it anywhere and run
`MareSaveSync\MareSaveSync.exe`. `VERSION` in `mss/__init__.py` is the major.minor (e.g. `3.1`); the patch is one
more than the highest existing `v3.1.*` release (`python build.py --release`), so the first release after changing
`VERSION` is `.0` and each push after it adds 1 (a failed build doesn't use up a number). To release a new minor or
major version, change `VERSION`. The workflow passes the
patch to `build.py` (`MSS_BUILD`), which builds it into the exe so the app knows which release it is and can
update itself (`mss/updater.py`). Google sign-in is built
in from the repository secrets `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` (Settings → Secrets and variables →
Actions); without them the release still builds, just without built-in sign-in.

The Discord status needs a Discord application: create one at
[discord.com/developers/applications](https://discord.com/developers/applications) (name it `Mare Save Sync`,
which Discord shows under the game) and put its **Application ID** in the repository secret `DISCORD_CLIENT_ID`,
or in `.env` as `DISCORD_CLIENT_ID=` for a build of your own (see `.env_example`). Without it the release still
builds, and the Discord setting says it isn't available.

### Project layout

```
app.py                  entry point (python app.py)
mss/
  paths.py              assets, exe/source folder, local data folder
  launcher.py           start a game and wait for it to close; start with Windows
  applog.py             the log file (data\logs), tracebacks of errors, the bug report text
  updater.py            check GitHub releases, download an update and swap it in (--finish-update)
  instance.py           one copy at a time: a second start hands over to the running one
  discord.py            the Discord status (Rich Presence over Discord's local pipe)
  buildenv.py           values built in from .env (Google and Discord client IDs)
  core/                 no GUI: scan.py, excludes.py, diff.py, sync.py, compare.py, playtime.py, settings.py,
                        history.py (snapshots and restoring), registry.py (saves in the Windows registry),
                        folders.py, savepaths.py (paths that work on every PC), detect.py (finding save folders),
                        installs.py (where Steam / Epic / GOG installed a game, and its .exe),
                        emulators.py (emulator presets and launch arguments), commands.py (a game's commands
                        before and after it), mine.py (your status, tags and notes), keys.py (API keys in the cloud)
  storage/              cloud backends: folder.py, webdav.py, gdrive.py (+ oauth_client.py, the Google client), common.py
  providers/            online services: sgdb.py (SteamGridDB API), igdb.py (IGDB API), steam.py (Steam store details),
                        wikipedia.py, ludusavi.py (Ludusavi's list of save locations)
  art/                  cover art: sources.py (registry), images.py (local cache)
  info/                 game info: sources.py (registry; SteamGridDB + Steam store, or IGDB)
  ui/
    app.py              main window, built from mixins:
    library.py  details.py  play.py  sync.py  artwork.py  info.py (About tab)  savefind.py (finding save folders)
    history.py          snapshots after playing, restoring;  dialogs/history_window.py  the Save history window
    mine.py             the My notes tab, saving it, the library's Show box;  keysync.py  Sync up / down of the keys
    update.py           the Update button, Help → Check for updates…
    fullscreen.py       fullscreen mode (controller UI); gamepad.py reads the Xbox controller (XInput) and
                        makes it rumble;  fs_sound.py  its sounds (generated tones)
    fs_themes.py        fullscreen mode's themes, and what moves and fades in them;  fs_art.py  draws their pictures
    fs_keyboard.py      the on-screen keyboard;  fs_add.py  Add game in fullscreen mode
    fs_settings.py      settings, a game's options and its save files in fullscreen mode;  fs_stats.py  playtime
    theme.py (the looks' colours)  widgets.py  theme_art.py (banner/icon drawing)  sakura_art.py (the pink look's)
    novel.py (the Visual novel look's window)  novel_kit.py (its buttons and fields)  novel_art.py (its scenes)
    frameless.py (windows without Windows' title bar)  boxes.py (questions and messages)
    dialogs/            settings, metadata (game info & artwork picker), conflict, remove, diff_window
```

## Storage options

- **Google Drive** — Sign in with Google. Saves go to `My Drive/MareSaveSync/`. The app uses the `drive.file`
  permission, so it can only see files it created, not the rest of your Drive.
- **A synced folder** — e.g. your Google Drive for desktop folder `G:\My Drive`. No sign-in setup needed;
  wait for the Drive client to finish syncing before you Sync down on another PC.
- **WebDAV** — Nextcloud, ownCloud, many NAS boxes: Settings → Storage: WebDAV → **Set up…**. For Nextcloud the address is
  `https://<server>/remote.php/dav/files/<user name>`. The password is kept as plain text in `data\config.json`, so use
  an app password if the server has them. The files are laid out as in a synced folder, so one PC can use WebDAV and
  another the server's own sync client. WebDAV has no checksums: `hashes.json` in each game's folder holds them, and a file
  that something else changed is downloaded once to compare it.

## Using it

- **Sort** the library by name, last played, most played or recently added (the **Sort** box). The order
  is remembered, and updates when a game closes. Games you've never played go last when sorting by playtime.
  For games added by older versions, "added" is when their cloud folder was created.
- **Add game** → name it → choose the .exe on this PC. The save folder is then found automatically and you're asked
  whether to use it. If it isn't found, choose it yourself: _Choose… → Type or paste a path_ accepts things like
  `%USERPROFILE%\AppData\LocalLow\AcrobaticChirimenjako\SchrodingersCallAdv` (AppData is hidden in the normal
  folder picker).
- **Finding save folders automatically** uses [Ludusavi's list of save locations](https://github.com/mtkennerly/ludusavi-manifest)
  (over 20,000 PC games, from PCGamingWiki). It's downloaded the first time it's needed (about 18 MB, once) and checked
  for updates once a week. The game is matched by its Steam id, else its name; games kept in the install folder
  are found through the game's .exe or your Steam libraries. Saves in Steam Cloud's own folder and Xbox app containers
  aren't synced. To look again later: Saves tab → _Choose… → Find automatically_.
- **Saves in the Windows registry** (many Unity games) are found the same way: _Choose… → Find automatically_ offers them,
  alone or together with a save folder. Everything under the game's key is synced, which can include settings such as the
  screen resolution. They're compared, backed up and restored as one file, `registry.json`. Only a game's own keys under
  `HKEY_CURRENT_USER\Software` are used, and the app never deletes the key itself. PCs with an older version leave them alone.
- **Every other PC finds the folder by itself.** When a save folder is under your user folder, AppData, Documents
  or ProgramData, where it is gets stored with the game in the cloud (e.g.
  `<home>/AppData/LocalLow/Team Cherry/Hollow Knight`), and other PCs use the same place in their own user folder:
  opening the game or pressing Play there is enough. Folders elsewhere (like `D:\Games\…`) are chosen on each PC.
  Press **Play** on a PC where the save folder isn't set yet and it's looked for first, so you start from the
  saves in the cloud.
- Game keeps saves in more than one place? **Saves** tab → **Add folder…** as many times as needed. Each
  extra folder is named once and every PC sees it; choose where it is on each PC. Until it's chosen on a
  PC, its files are left alone there. In the cloud each extra folder is stored under `@2/`, `@3/`, …;
  **Remove** stops syncing it and deletes its cloud copy (files on the PCs are kept).
- The **Saves** tab shows when this PC's and the cloud's saves were last changed, and every file: _Same_, _Different_, _Only on this PC_, _Only in cloud_, _Excluded_,
  with sizes and dates on both sides. The **Note** column says which side changed since this PC last
  synced; _⚠ Changed on both sides_ means a conflict. Double-click a file to compare its contents
  (text/JSON line diff, or a hex diff for binary saves).
- **Exclusions…** (Saves tab): add a file, a folder or a pattern. Or right-click any file in the diff →
  _Exclude this file / folder / all \*.ext files_. Rules are stored with the game in the cloud, so every
  PC uses the same list. Excluded files are never uploaded, downloaded or deleted. Good first rules:
  `*.log`, `Player.log`, crash dumps, shader caches.
- **Library badges** mark games whose saves need something: _☁ Cloud is newer_ (another PC uploaded newer saves:
  Play or Sync down gets them), _▲ Not uploaded_ (this PC has saves the cloud doesn't; usually uploaded by itself, see Playing) and _⚠ Conflict_ (both changed).
  Every game is checked in the background after connecting, on Refresh, and every 30 minutes; a note says when
  games have newer saves in the cloud. Save files that haven't changed aren't read again.
- **Sync up / Sync down** always rescan first and show a confirmation with what will be uploaded,
  downloaded or deleted, and warn if you're about to overwrite progress made elsewhere.
- **Mirror deletions** (on by default): makes the target exactly match the source. Turn it off to only
  add/overwrite files.

## Safety nets

- All of these are in the game's **Save history**, to restore from there.
- Before every Sync down, local files that will be replaced or deleted are zipped to
  `data\backups\<game>\` next to the exe (last 20 kept).
- Before Sync up deletes files from the cloud, or replaces ones changed on another PC, the cloud's copies are zipped
  to the same folder (last 20 kept).
- If a save folder is empty or missing on one side (the game was reinstalled, a drive isn't connected), automatic
  sync asks which saves to keep instead of deleting the other side's. Save files that can't be read are left alone
  on both sides and shown as _Can't be read_.
- On Google Drive, files deleted by Sync up go to the Drive trash, and Drive keeps older versions of
  overwritten files (right-click → Manage versions).
- Close the game before syncing; files the game has locked are reported in the log.

## Where things are stored

Local files are in the `data` folder next to `MareSaveSync.exe` (or `%APPDATA%\SaveSync` when running from
source — that folder keeps the original “SaveSync” name so existing settings carry over after the rename).

- This PC's settings (which folder each game uses here, sync baseline): `data\config.json`
- Registry saves, as the file that's synced: `data\registry\`
- Google sign-in: `data\token.json` (Settings → Sign out removes it)
- Cached cover art: `data\art\`; backups: `data\backups\`; the list of save locations: `data\ludusavi.json`;
  hashes of unchanged saves, so they aren't read again: `data\hashes.json` (safe to delete);
  fullscreen mode's sounds: `data\sounds\` (made by the app the first time each is played)
- The log: `data\logs\MareSaveSync.log` (about the last 3 MB). **Help → Log…** shows it, with **Errors only**
  and **Copy for bug report**, which copies the app and Windows versions, the storage type and the end of the
  log with your user name taken out of paths. Paste that into a GitHub issue (**Report a problem on GitHub…**).
- The only thing outside the folder: **Start with Windows** adds a registry entry pointing at the exe. It's
  updated when you start the moved app; turn it off before deleting the folder.
- In the cloud, everything about a game is in its own folder `My Drive/MareSaveSync/<game>/`:
  the save files, `savesync.json` (exclusions, extra save folders, where the save folders are), `info.json` (name, description, …), `art/` (artwork choice +
  images), `history/` (snapshots you chose to keep in the cloud) and `playtime/` (one file per PC, with its total and its seconds per day for the last 400 days).
  **Remove from library** only hides the folder; add the game again with the same name and its saves,
  playtime, artwork and exclusions come back. Tick **Purge all data** in that dialog to delete the whole
  folder instead (on Google Drive it goes to the trash, so it can still be restored from there).
- Older versions used a top folder called `SaveSync`. The first time this version connects it renames that
  folder to `MareSaveSync` (nothing is copied or lost), and picks up the old `.mss-stats/` and `.mss-art/`
  data inside it. Update the app on every PC: older versions keep looking for `SaveSync`, and still show
  removed games.

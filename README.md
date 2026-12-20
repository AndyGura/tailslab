<p align="center">
  <img src="icons/tailslab-256.png" alt="TailsLab logo" width="160" />
</p>

<h1 align="center">TailsLab</h1>

<p align="center">
  <b>A growing library of reverse-engineered old game file formats, with an editor, a converter and specs for each.</b><br/>
  <i>Formerly known as <b>NFS Resources Converter</b>.</i>
</p>

<p align="center">
  📖 <a href="https://andygura.github.io/tailslab/"><b>Need for Speed file format specs</b></a>: every format, byte by byte
</p>

---

TailsLab is a library of file formats from old games, reverse-engineered one by one and described down to the
byte. Every format in the library can be opened and edited in a desktop editor, converted to formats any modern tool
opens, and read as a precise specification to build your own tools on. Files outside the library are not supported:
TailsLab does not guess unknown formats.

Right now the lab works on **EA's Need for Speed series 1 to 9**, from The Need for Speed (1994) to NFS Most Wanted
(2005). Many EA Canada formats (FSH images, FFN fonts, QFS compression...) are shared across other EA titles of that
era too.

TailsLab started as a part of [The Need For Speed Web](https://tnfsw.guraklgames.com/), a browser remake of The Need
for Speed, written to get the original game's files into it. Its exports still feed it.

<p align="center">
  <img src="docs/screenshots/nfsmw-car-nitrous.jpg" alt="NFS Most Wanted's BMW M3 GTR on nitrous in the TailsLab model editor" width="900" />
</p>

## Why TailsLab

- 📖 **Every format is documented, and the documentation is the parser.** Each file format is described once, in
  Python. That one description reads the file, writes it back, drives the editor and generates the
  [format specs](https://andygura.github.io/tailslab/). The docs can't drift away from the code, because they are
  the code.
- 🛠️ **A modding tool.** Open a game file, change it, save it, play it. The game reads it back, byte-exact where you
  changed nothing.
- 🔍 **A preview of your mod, the way the game draws it.** Cars and tracks show with the game's own lighting, skies,
  light flares and effects. Made your model in another tool? Check it here before you start the game.
- 🧩 **Or build your own tools.** The specs are complete enough to write a parser from them alone, in any language.
  AI agents can do it too: point one at a spec and it writes a working reader.
- 🔄 **A converter.** Get the game's content out in widely used formats, in bulk or one file at a time.

## See it as the game does

The 3D editors draw cars, tracks and whole cities the way the game draws them, with its lighting and shading rules
ported from the game's executable: light flares and glows, skies, fog, day and night. Cars come with what the game
puts on them: paints and vinyls, body kits and rims, brake lights and sirens, nitrous and damage. A city streams its
sections and switches levels of detail as in the game, and you can fly anywhere in it.

So TailsLab is also a debugging tool, whatever you model with. Save the file in your editor of choice, open it here
(or **File > Reload from disk**) and see how it is going to look in the game, without starting the game and driving
to the spot.

| | |
|---|---|
| ![Rockport, NFS Most Wanted](docs/screenshots/nfsmw-rockport.jpg) | ![Damaged BMW M3 GTR, NFS Most Wanted](docs/screenshots/nfsmw-car-damage.jpg) |
| **NFS Most Wanted**: Rockport downtown, streamed as in the game | **NFS Most Wanted**: damage, cracked glass and scratches |
| ![Bayview at night, NFS Underground 2](docs/screenshots/nfsu2-bayview.jpg) | ![Nissan 350Z with a NOS purge, NFS Underground 2](docs/screenshots/nfsu2-car-nos-purge.jpg) |
| **NFS Underground 2**: Bayview at night | **NFS Underground 2**: body kit, vinyl, NOS purge |
| ![Olympic City's Chinatown, NFS Underground](docs/screenshots/nfsu-olympic-city.jpg) | ![Police Lamborghini Murcielago, NFS Hot Pursuit 2](docs/screenshots/nfshp2-cop-car.jpg) |
| **NFS Underground**: Olympic City, wet streets and neon | **NFS Hot Pursuit 2**: police skin, sirens on |
| ![Tropics at sunset, NFS Hot Pursuit 2](docs/screenshots/nfshp2-tropics.jpg) | ![Monaco with its AI lines, lanes, lights and sounds, NFS Porsche Unleashed](docs/screenshots/nfs5-monaco-editor.jpg) |
| **NFS Hot Pursuit 2**: Tropics at sunset | **NFS Porsche Unleashed**: Monaco by night in the track editor: AI lines, lanes, lights, sounds |
| ![Lamborghini Diablo with high beams, NFS High Stakes](docs/screenshots/nfs4-car-headlights.jpg) | ![Coastal, The Need for Speed](docs/screenshots/tnfs-coastal.jpg) |
| **NFS High Stakes**: high beams, driver in the car | **The Need for Speed**: Coastal |

## Games and formats

What TailsLab does with each game's files. The first table holds the EA formats many of the games share, the tables
after it the formats of each game.

- **Understood**: ✅ the meaning of every field is known; 🟡 every byte is read and written back, but some fields'
  meaning is unknown; 🟠 parts of the file are kept as undecoded bytes (unknown chunks, untyped text)
- **Editor**: every supported file opens in an editor: one made for the format, or the **generic** editor, a tree
  of every field with its description, editable in place
- **Export**: what the converter writes
- **Import**: what the editor reads back into the game file

### Shared EA formats

| Resource | Files | Games | Understood | Editor | Export | Import |
|---|---|---|---|---|---|---|
| Images | FSH, QFS, ENV | TNFS to NFS Hot Pursuit 2 | 🟡 | Image editor | PNG | PNG |
| Fonts | FFN | TNFS to NFS Hot Pursuit 2 | 🟡 | Font editor | fnt + png | fnt + png |
| Sound banks | BNK | TNFS | 🟡 | Player | WAV | — |
| Sound banks | BNK | NFS II to NFS Hot Pursuit 2 | 🟡 | Generic | WAV | — |
| Music and speech | ASF, AS4, EAS, MUS | TNFS to NFS Hot Pursuit 2 | 🟡 | Player | WAV | — |
| Interactive music maps | MAP, LIN | NFS II, NFS III | 🟡 | Generic | JSON | — |
| Archives | VIV, MSK (BIGF), WWWW, C0FB | TNFS to NFS Hot Pursuit 2 | ✅ | Item list | Folder | — |
| Videos | TGV, UV | TNFS, NFS II | — | — | MP4 | — |

### The Need for Speed (PC, 3DO)

| Resource | Files | Understood | Editor | Export | Import |
|---|---|---|---|---|---|
| Cars | CFM: ORIP models and their textures | 🟡 | Model editor | OBJ, blend, GLB | OBJ |
| Tracks | TRI | 🟡 | Track editor | OBJ, blend, GLB | — |
| Track textures, props, horizon | FAM | 🟡 | Model and image editors | OBJ, blend, GLB; PNG | OBJ |
| Car physics | PBS | 🟡 | Specs editor (charts) | JSON | — |
| Car AI and crash body | PDN | ✅ | Specs editor (charts) | JSON | — |
| 3DO car physics | BigSpecsFam | ✅ | Specs editor (charts) | JSON | — |
| Replays | RPL | 🟡 | Generic | JSON | — |
| Saved config | `CONFIG.DAT` | 🟡 | Generic | JSON | — |

### The Need for Speed (PlayStation), Over Drivin' Skyline Memorial

| Resource | Files | Understood | Editor | Export | Import |
|---|---|---|---|---|---|
| Images | PSH | 🟡 | Image viewer | PNG | — |
| Tracks | `Z<track>.TRI` | 🟡 | Track editor | OBJ, blend, GLB | — |
| Track props and textures | `Z<track>_POR.FAM`, `Z<track>_PSH.FAM` | 🟡 | Model editor | OBJ, blend, GLB; PNG | — |
| Horizon settings | INF | ✅ | Generic | JSON, sky texture | — |
| Cars: physics, AI, ORIX models, textures | VSM, WSM (Skyline Memorial: C0FB, GRO) | 🟡 | Specs and model editors | JSON; OBJ, blend, GLB; PNG | — |
| Sound banks | VH + VB, VAG | 🟡 | Generic | WAV; JSON | JSON (VH) |

### Over Drivin' GT-R (Sega Saturn)

| Resource | Files | Understood | Editor | Export | Import |
|---|---|---|---|---|---|
| Cars: physics, textures, cockpit pictures | `CARS/<car>.ALL`, `CAR2/<car>.ALL` | 🟡 | Generic | JSON, PNG | — |
| Car models | `MODELS/<car>/high.orix`, `low.orix` | 🟡 | Model editor | OBJ, blend, GLB | — |
| Car models, in-car views and car AI in the executable | `0` | 🟡 | Generic | JSON | — |
| Engine sounds | `SOUNDS/*.BIN` | 🟡 | Generic | WAV | — |
| Menu art, pictures | `FRONTEND.DAT`, `SHOWCASE.DAT`, IM, `ELOAD` / `ECREDITS` BIN, `GEN` / `MEC` / `PER.DAT`, PCX | 🟡 | Generic (PCX: image viewer) | PNG | PNG (PCX) |

### NFS II / II SE

| Resource | Files | Understood | Editor | Export | Import |
|---|---|---|---|---|---|
| Cars | GEO | 🟡 | Model editor | OBJ, blend, GLB | — |
| Tracks | TRK, COL, AI speeds and lanes (QAS, QAL...) | 🟡 | Track editor | OBJ, blend, GLB; JSON | — |
| Track skies | HRZ | ✅ | Generic | JSON, sky texture | — |
| Car physics and AI (SE) | `p<car>.DAT`, `simtune.dat`, `<car>.dat`, QDA | ✅ | Specs editor (charts) | JSON | JSON |
| AI and traffic setup (SE) | `TRAFCFG.DAT`, `PRSONAL.DAT` | ✅ | Generic | JSON | JSON |
| Developers' field descriptions (SE) | DES | ✅ | Field descriptions viewer | JSON | JSON |
| Replays (SE) | `replay.rpy` | 🟡 | Generic | JSON | — |

### NFS III Hot Pursuit

| Resource | Files | Understood | Editor | Export | Import |
|---|---|---|---|---|---|
| Cars and props | FCE (`car.fce` in `car.viv`), ART | 🟡 | Model editor | OBJ, blend, GLB; PNG | — |
| Car physics | `carp.txt` | ✅ | Specs editor (charts) | JSON | JSON |
| Showroom data | `fedata.<lang>` | ✅ | Showroom editor | JSON | JSON |
| Tracks | FRD | 🟡 | Track editor | OBJ, blend, GLB; collision JSON | — |
| Track additional data | COL | 🟡 | Generic | JSON | — |
| Track skies | `3TR<nn>.HRZ` | ✅ | Generic | JSON, sky texture | — |
| AI speeds and lanes, ceiling heights | `SPEEDSF.BIN`, `SPEEDSR.BIN`, `SIMHTS.DAT` | ✅ | Generic | JSON | — |
| Animation paths | CAN | 🟡 | Generic | JSON | — |

### NFS High Stakes

| Resource | Files | Understood | Editor | Export | Import |
|---|---|---|---|---|---|
| Cars | FCE (`car.fce` in `car.viv`) | 🟡 | Model editor | OBJ, blend, GLB | — |
| Car physics | `carp.txt` | ✅ | Specs editor (charts) | JSON | JSON |
| Showroom data | `fedata.<lang>` | ✅ | Showroom editor | JSON | JSON |
| Tracks | `Tr.frd` | 🟡 | Track editor | OBJ, blend, GLB; collision JSON | — |
| Track settings and sky | `Tr.ini` | ✅ | Generic | JSON, sky texture | — |
| AI line, ceiling heights | `spdFA.bin`, `spdRA.bin`, `heights.sim` | ✅ | Generic | JSON | — |
| Animation paths | CAN | 🟡 | Generic | JSON | — |

### NFS Porsche Unleashed

| Resource | Files | Understood | Editor | Export | Import |
|---|---|---|---|---|---|
| Cars, front end models | CRP | 🟡 | Model editor | OBJ, blend, GLB | OBJ |
| Tracks | CRP | 🟡 | Track editor | OBJ, blend, GLB; collision JSON | — |
| Track scenes: sounds, objects, triggers, cameras | `<track>*.scn` | 🟠 | Generic; sound sources in the track editor | JSON | — |
| AI racing lines | LSP | ✅ | Generic; in the track editor | JSON | JSON |
| Junctions, wall edges | JNC, EDG | 🟡 | Generic | JSON | — |
| Skies | `Sky/<track>.fsh`, `.txt`, `.bin` | 🟡 | Image editor, generic | PNG, JSON, sky texture | PNG |
| Car physics and AI | SIM, AIS | ✅ | Specs editor (charts) | JSON | JSON |
| Car parts, car database | `nfs5.prt`, `nfs5.car` | 🟡 | Parts and car editors | JSON | JSON |
| Factory Driver missions, tournaments | `nfs5.fac`, `nfs5.trn` | 🟡 | Mission and tournament editors | JSON | JSON |
| AI setup | `nfs5.per`, `prsonal.bin`, `SCRIPTS.BIN`, `GLUE.BIN`, `TRAFCFG.DAT` | ✅ | Generic | JSON | JSON |
| Texture pages, stripe packages | TPG, `packages.ini` | ✅ | INI editor | JSON | JSON |
| Light flares | `flare.dat` | 🟡 | Generic | JSON | JSON |

### NFS Hot Pursuit 2 (PC)

| Resource | Files | Understood | Editor | Export | Import |
|---|---|---|---|---|---|
| Cars | `car.viv` (EAGL `car.o` and its variants), `skin.viv` | ✅ | Model editor | OBJ, blend, GLB | — |
| Car physics | `car.ini`, `car_hp.ini`, `car_cop.ini`, `carracer.ini` | ✅ | Specs editor (charts) | JSON | JSON |
| Car and game settings | `vehicle.ini`, `bounds.ini`, `geomdata.ini`, `Cars.ini`, `Cameras.ini`... | ✅ | INI editor | JSON | JSON |
| Engine sound tables | `cartable.viv` | 🟡 | Engine sound editor | JSON | JSON |
| Tracks | `levelNN`: `aipaths.dat`, `level.dat`, `drvpath.ini`; EAGL geometry | 🟡 | Track editor | OBJ, blend, GLB | — |
| Sky, actors | `persist.viv` (`skyg.o`, `sky.fsh`), `actors/<actor>/Model<m>/model.o` | ✅ | Model editor | OBJ, blend, GLB | — |

### NFS Hot Pursuit 2 (PlayStation 2)

| Resource | Files | Understood | Editor | Export | Import |
|---|---|---|---|---|---|
| Tracks | `TRACKS/TRACKB<track>.LZC` | 🟠 | Track editor | OBJ, blend, GLB; collision JSON | — |
| Cars | `CARS/<car>/GEOMETRY.LZC` | 🟠 | Model editor | OBJ, blend, GLB | — |
| Car types and paints | `GLOBAL/GLOBALB.LZC` | ✅ | Car types editor (charts) | JSON | JSON |
| Props, drivers, front end models | `GLOBAL/INGAMEB.LZC`, `FRONTEND/FRONTB.LZC`, `DASHGEOM.BIN`, `GLOBAL/CHARACTERSA.BIN` | 🟠 | Model editor | OBJ, blend, GLB | — |
| Texture packs | `TRACKS/TEX*.BIN`, `GLOBAL/*.BIN` | 🟡 | Image list | PNG, one texture at a time | PNG |
| Music | `SOUND/JUKEBOXM.JBC` | 🟡 | Player | WAV | — |

### NFS Underground, Underground 2, Most Wanted

| Resource | Files | Understood | Editor | Export | Import |
|---|---|---|---|---|---|
| Cars | `CARS/<car>/GEOMETRY.BIN` | 🟡 | Model editor: parts, paints and vinyls, lights, nitrous, damage | OBJ, blend, GLB | OBJ |
| Cities and races | NFSU `TRACKS/TRACKB<race>.lzc`, NFSU2 `TRACKS/L4RA.BUN` (roads: `ROUTESL4RA/Routes*.bin`), NFSMW `TRACKS/L2RA.BUN`, each with its `STREAM*.BUN` | 🟠 | World editor | OBJ, JSON | — |
| Props | model packs of `GLOBAL/INGAMEB.BUN`, `InGameA.bun`... | 🟡 | Model editor | — | — |
| Car types | in `GLOBAL/GLOBALB` | NFSU ✅, NFSU2 / NFSMW 🟡 | Car types editor (charts) for NFSU, generic for NFSU2 / NFSMW | JSON, from the editor | JSON |
| Global data: part database, light materials, effects | `GLOBAL/GLOBALB.BUN`, `GLOBALB.LZC` | 🟠 | Item list | — | — |
| Texture packs | `CARS/<car>/TEXTURES.BIN`, `GLOBAL/*.BIN`, `TRACKS/TEX*TRACK.BIN` | 🟡 | Image list | PNG, one texture at a time | PNG |

The full list, with every field of every format, is in the [file specs](https://andygura.github.io/tailslab/). Coverage differs
from file to file; if something you need is missing or wrong, [open an issue](https://github.com/AndyGura/nfs-resources-converter/issues).

# Installation

Converting audio and video needs `ffmpeg`, converting 3D models needs `blender` (version 4+). Set their paths in the
app's System Configuration if they are not on your `PATH`.

### Windows and macOS

Download the installer (`tailslab-windows-setup-<version>.exe` or `tailslab-macos-<version>.dmg`) from the
[Releases page](https://github.com/AndyGura/nfs-resources-converter/releases). The Windows installer also sets up
file associations (`*.fsh`, `*.qfs`, `*.ffn`, `*.pbs`, `*.pdn`...).

Windows also has a portable build, `tailslab-windows-portable-<version>.exe`: one file that runs from anywhere without
installing (it unpacks itself to a temporary folder on every start, so it starts a few seconds slower). It sets up no
file associations, needs the Edge WebView2 Runtime (part of Windows 10 and 11) and keeps its settings and log in your
user folder, like the installed app. On macOS the app in the `.dmg` is already portable: copy `TailsLab.app` anywhere.

The builds are unsigned, so the system warns you the first time:

- **Windows (SmartScreen)**: click **More info**, then **Run anyway**.
- **macOS (Gatekeeper)**: in **Finder**, right-click the app and choose **Open**, then **Open** again. If it is still
  blocked, go to **System Settings > Privacy & Security** and click **Open Anyway**.

The app runs in a native web view (WebView2 on Windows, WebKit on macOS): no browser needed.

### From source (Linux, or anyone who wants the latest)

1. Install Python 3.14 and pip.
2. `pip install -r requirements.txt`
3. `python run.py`

On Linux the GUI opens in a Chrome / Chromium app window, so one of them needs to be installed. A pre-built Linux
binary is not available yet: the standalone build fails to launch, and help with it is very welcome.

# Usage

## GUI

```bash
python run.py                                  # or the installed app
python run.py NFSSE/SIMDATA/MISC/AL1.TRI       # open a file directly
```

**WARNING**: the editor does not make backups. Work on copies of your game files.

## Command line

Commands below use `python run.py`; the installed app's executable takes the same arguments.

### Convert

```bash
python run.py convert /media/fast/NFSSE --out /tmp/NFSSE_PARSED
```

Walks the input directory recursively, converts every supported file and writes the result to the output directory
with the same structure. The input can also be a single file. **Don't point the output at a directory with data you
care about**: it can be overwritten.

Conversion settings come from the settings file: the default ones (the `[Conversion]` section, "No preset" in the GUI
converter), or a user-defined preset created in the GUI converter. A preset also keeps input and output paths, used
when the command doesn't give them:

```bash
python run.py convert --preset "My Preset"
python run.py convert /media/fast/NFSSE --out /tmp/NFSSE_PARSED --preset "My Preset"
```

A preset is a `[Conversion: <name>]` section of the settings file. Its name has letters, digits, spaces, `-`, `_` and
`.` only; quote it if it has spaces.

### Show settings location

```bash
python run.py show_settings
```

Prints the path of the settings file (in your home directory) and the names of the conversion presets.

### Uncompress

```bash
python run.py uncompress /path/to/compressed/file.qfs
```

Writes the uncompressed data next to the original, with `_uncompressed` appended (`AL1.QFS` becomes
`AL1.QFS_uncompressed`).

### Custom commands

Scripts for particular file types, also available in the GUI from the block actions menu (flash icon at the top).

```bash
# TNFS *.TRI: make an open track fully flat (handy for testing acceleration)
python run.py custom_command --custom-command flatten_track examples/maps/TR3.TRI --out examples/maps/flat/

# TNFS *.TRI: make a track go backwards (may have glitches)
python run.py custom_command --custom-command reverse_track examples/maps/TR3.TRI --out examples/maps/reversed/

# TNFS *.TRI: scale track length without touching road width, props etc.
python run.py custom_command --custom-command scale_track --custom-command-args=0.5 /media/fast/AL1.TRI --out /media/fast/AL1_SCALED.TRI
```

# Development

Python tests: `python -m unittest`. Frontend (Angular, in `frontend/`): `npm install`, then
`npm run test -- --watch=false --browsers=ChromeHeadless`.

### Debugging the Angular frontend

The JavaScript ⟷ Python bridge (`window.pywebview.api`) only exists inside the app's native window, so development
mode points that window at the Angular dev server: live reload, source maps and DevTools, talking to the real backend.

1. Once: `cd frontend && npm install`.
2. Start the dev server from `frontend`: `npm run start`. It serves `http://localhost:4200` and its `proxy.conf.json`
   forwards `/eel.js` (the bridge shim) and `/resources` (serialized previews) to `http://127.0.0.1:8000`.
3. In another terminal, from the project root: `python run.py --dev` (optionally with a file to open, and
   `--dev-server http://localhost:4200` if you changed the port). It opens the native window with developer tools
   enabled and serves the shim and the previews on port `8000`.
4. Right-click in the window and choose **Inspect Element** for DevTools. Frontend edits reload instantly; Python
   edits need a restart of `python run.py --dev`.

**On Linux** the GUI runs on Eel (a Chrome app window) instead. In `--dev` mode it opens no window at all, only the
backend on port `8000`: open `http://localhost:4200` in a normal browser tab and use its DevTools.

# Contributing and support

- Feedback, bug reports, feature requests and anything you know about these formats:
  [Issues](https://github.com/AndyGura/nfs-resources-converter/issues)
- Fork and send a [Pull Request](https://github.com/AndyGura/nfs-resources-converter/pulls)
- [!["Support me on Ko-fi"](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/andygura)

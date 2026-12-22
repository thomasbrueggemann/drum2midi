<p align="center">
  <img src="app/src-tauri/icons/icon.png" alt="Drum to MIDI icon" width="160">
</p>

<h1 align="center">Drum to MIDI</h1>

<p align="center">
  <strong>Play it live. Get the drums as MIDI, on a grid that follows the band.</strong>
</p>

<p align="center">
  Drop in a rehearsal, a live take or your kit mics. You get the drum hits as editable notes,<br>
  and a tempo map that speeds up and slows down where you did. No click needed.
</p>

<p align="center">
  <a href="https://github.com/thomasbrueggemann/drum2midi/releases/latest"><strong>Download for macOS and Windows</strong></a>
  &nbsp;·&nbsp; <a href="#install">How to install</a>
</p>

![The editor: a chorus with its waveform, tempo line and the detected drum hits](docs/screenshots/editor.png)

## What you can do with it

- **Rehearse when the drummer can't make it.** Play along to the parts from your last take, through any drum instrument you like.
- **Overdub on a take that had no click.** The bars in your DAW line up with what you played, so editing and looping work as usual.
- **Fix or replace the drums.** Move a hit, change how hard it was played, or swap the whole kit sound.
- **Try out new parts.** Ask for "a chorus for this verse that opens up and hits harder", hear the ideas and save the ones you like as MIDI.
- **Practise without the drums.** Export the song with the drums taken out, or a click that follows the band.

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/ideas.png" alt="An idea for a 16-bar chorus, drawn as a pattern, with buttons to play and save it"><br>
      <strong>New parts, in your own words</strong><br>
      Pick a verse or open a MIDI file, say what you're after, and get ideas you can hear and save. Needs <a href="#ideas-new-parts-from-a-language-model">Claude Code</a>.
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/kit.png" alt="Variations on a groove, one of them playing, with Own kit switched on"><br>
      <strong>Played on your own kit</strong><br>
      The app cuts single hits out of your recording, so the MIDI drums and every new part sound like your drums.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/rehearsal.png" alt="A rehearsal recording split into 18 songs"><br>
      <strong>A whole rehearsal at once</strong><br>
      Drop in one long recording. It finds the songs by the pauses between them and transcribes them all.
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/grooves.png" alt="The grooves found in a song, with how often each was played"><br>
      <strong>Your drummer's grooves, as clips</strong><br>
      See which grooves and fills a song is made of, save them as MIDI clips, or make new variations in the same style.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/tempo.png" alt="A tempo curve for each bar and an average for each section"><br>
      <strong>See where you rush or drag</strong><br>
      Tempo for every bar and every section, and a comparison between two takes.
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/export.png" alt="The export window with its options"><br>
      <strong>Export what you need</strong><br>
      MIDI with tempo map and section markers, a click, the song without drums, or a drum chart.
    </td>
  </tr>
</table>

## How it works

1. **Open a recording.** A full band mix, a drum track, one file per mic, or a whole rehearsal.
2. **Transcribe.** A whole song takes about a minute and a half on an M-series Mac.
3. **Check it by ear.** Play the MIDI drums along with the recording and fix what's off.
4. **Export** and drop the file into your DAW.

**How good is it?** On our own test song, it found 96 % of the kicks and 97 % of the snares from the full mix, with practically no false ones. Toms, hi-hats and cymbals need checking by ear. [See the numbers](#accuracy-measured-on-our-recordings).

**Your recordings stay with you.** Everything runs on your computer and no audio is ever uploaded. The app only goes online to get the model that separates the drums, and when you ask for new parts in **Ideas**: then the drum pattern, the section names and your request go as text to the language model you chose.

Built by and for The Plinths, a band that records without a click.

## Install

Download the installer from the [latest release](https://github.com/thomasbrueggemann/drum2midi/releases/latest). Python, the engine and FFmpeg are inside.

- **macOS** 14 or newer on Apple silicon: open the `.dmg` and drag the app to Applications. The app isn't notarised by Apple, so macOS blocks it the first time. Allow it under **System Settings › Privacy & Security › Open Anyway**.
- **Windows** 64-bit: run the `-setup.exe`. It isn't signed, so SmartScreen warns about it. Choose **More info › Run anyway**.

The first time you transcribe a full mix, the app downloads the Demucs model, so it needs an internet connection once.

---

# Details

There are three parts, and all of them use the same engine:

- **Desktop app** (`app/`): pick a recording, choose part of it on the waveform, check and fix the hits, export.
- **Command line** (`drum2midi`): the same work from the terminal, plus batch jobs.
- **Engine** (`drum2midi/engine/`): plain Python functions with no printing. The app talks to it through `drum2midi-sidecar` (JSON-RPC over stdin/stdout).

## What goes in

| Recording | Mode | What happens |
|---|---|---|
| Full band mix | `mix` | Demucs separates the drums, then ADTOF transcribes them. The rest of the band can be saved as a backing track. |
| Drums only (drum bus) | `drums` | ADTOF transcribes it directly. |
| Kit stems, one file per mic | `stems` | Close mics (kick, snare, toms) are read hit by hit, ignoring bleed from the other drums. Overheads go through ADTOF for hats and cymbals. Most accurate. |
| Whole rehearsal | `batch` | Split into songs at the pauses, then one MIDI file per song. |
| MIDI file with drums | `ideas` | Nothing to transcribe: a language model writes [new parts](#ideas-new-parts-from-a-language-model) from it. |

Any recording can be cut to a range. The tempo is found only for that part, and tick 0 is the start of the range.

## What comes out

- **`song.mid`**: type 1, 480 PPQ. Track 1 holds the tempo map (a tempo at every beat), time signatures and section markers. Track 2 holds the drums on channel 10 with General MIDI notes (kick 36, snare 38, closed hat 42, open hat 46, toms 48/45/43, crash 49, ride 51; change them in [drum2midi/notemap.yaml](drum2midi/notemap.yaml) or with `--notemap`).
- **`song.json`**: beats, tempo, hits and sections. The app can reopen it with all your edits.
- Optional:
  - one MIDI file per section
  - a click that follows the band, as audio or MIDI
  - the song without drums
  - a MusicXML drum chart
  - groove and fill clips
  - variations in the drummer's style

### Getting it into LUNA

1. Open a session that doesn't have a tempo of its own yet, such as a new one.
2. Drag `song.mid` below the tracks and drop it **at the very start of the timeline**. LUNA puts the clip where you drop it, but the tempo map and markers always start at bar 1. If the clip lands later, move it to the start of the session.
3. LUNA says the file contains a tempo map and asks whether to change the current tempo. Choose **Use Tempo Map**.

The grid then follows the band, and the sections show as markers. In a test, LUNA took over every tempo change, time signature and marker exactly.

LUNA doesn't ask about the tempo if the session already has one, and then it keeps its own tempo and leaves the markers out. In that case, use a new session. For named clips instead of markers, export with **One MIDI file per section** (`--split-sections`).

## Working from the source

To work from the source, or to use the command line, you need [uv](https://docs.astral.sh/uv/). It gets Python 3.11 and FFmpeg by itself. Node 20+ and Rust are only needed to build the app.

```bash
uv sync --extra dev
```

To run the app from the source, with the engine from `.venv`:

```bash
cd app && npm install && npm run tauri dev
```

To build the installer for the system you are on (on Windows, in Git Bash):

```bash
./packaging/build.sh
```

The result is in `build/installers`.

`npm run dev` inside `app/` runs the same interface in a browser at http://127.0.0.1:5183, talking to the same engine. File pickers then ask for paths instead.

## Using the app

1. Choose what you recorded, then drag over the waveform to pick the part to transcribe (or type the times).
2. **Transcribe**. A 30-second range of a full mix takes about 15–20 s on an M-series Mac; a whole song about a minute and a half.
3. Check the hits against the waveform and by ear: the transport mixes the recording, the MIDI drums and the click.
   - The MIDI drums play with your own kit, see below. Switch **Own kit** off for plain built-in sounds, which stand out more next to the recording.
   - Click a hit to hear it, or drag it to move it (also to another drum).
   - Drag up or down in the velocity strip to change its velocity.
   - Double-click a lane to add a hit; Delete removes one. Every edit can be undone.
4. **Grid** tab: fix a wrong downbeat (Beat earlier / later, or start a bar at the playhead), switch to half or double time, change the beats per bar, smooth the tempo map, quantize.
5. **Sections** tab: find sections automatically, or add and rename them.
6. **Grooves**, **Feel** and **Takes** tabs: grooves and fills, new variations you can play before saving them, the drummer's feel, and where the band rushes or drags.
7. **Ideas** tab: have a language model write new parts, see below.
8. **Export**.

The app keeps generated audio (separated drums, decoded copies of MP3s) in `~/Library/Caches/drum2midi/work` (on Windows `%LOCALAPPDATA%\drum2midi\work`), the six most recent recordings only. A long rehearsal MP3 takes about 1 GB there.

### Your own kit's sound

After a transcription the app cuts a few single hits of every drum out of the recording and plays the MIDI drums, variations and ideas with them. This runs on your computer and needs no language model.

How clean they are depends on the recording, because drums are rarely hit alone: with one track for the whole kit, some hi-hat stays audible in the kick and snare. Close mics give the cleanest sounds. Cymbals are mostly cut off by the next hit, so the end of their ring is made up. A drum that wasn't found borrows the sound of a similar one, such as a high tom from the mid tom, or else keeps the built-in sound.

### Ideas: new parts from a language model

![The Ideas tab: a request for a chorus based on verse 2, and the first of three ideas playing](docs/screenshots/ideas-tab.png)

This tab shows up when [Claude Code](https://code.claude.com/docs) is installed on your computer. Pick a section or some bars to start from, say what you want in your own words, and choose how many bars and how many ideas. After about a minute they show up as patterns. **Play** loops one with your own kit's sound, and **Save MIDI…** writes it as a clip.

The model only decides which drum is hit where, and whether it's a ghost note, a normal hit or an accent. The exact timing and velocity come from your drummer's feel in this song. Ideas are on a sixteenth-note grid, so no triplets. They aren't saved with the song, so save the ones you want to keep.

You can also start from drums you already have as MIDI: choose **MIDI file** on the first screen. It needs General MIDI drum notes and one time signature throughout. The tempo changes and markers in the file are used too. There is no recording to take sounds from, so these play with the built-in ones.

The app needs no API key. It runs the `claude` command with your own login (`claude auth login`), your Claude plan and the model you set there. An `ANTHROPIC_API_KEY` in your environment is ignored, so it can't be billed by accident. If you have [Codex](https://developers.openai.com/codex/cli) as well, you can choose which of the two writes.

## Command line

```bash
.venv/bin/drum2midi "Song - MAIN.wav" --start 1:02.5 --end 1:45 --auto-sections --json song.json
```

```bash
.venv/bin/drum2midi --stem kick=Kick.wav --stem snare=SnareTop.wav --stem snare=SnareBottom.wav \
  --stem tom1=Tom1.wav --stem tom2=Floor.wav --stem oh=OH-L.wav --stem oh=OH-R.wav --stem room=Room.wav \
  --section "Verse 1=0:12" --section "Chorus 1=0:48" --split-sections --click click.wav
```

```bash
.venv/bin/drum2midi batch "2026-11-29.mp3" --out-dir rehearsal/
```

Times are `seconds`, `m:ss` or `h:mm:ss`. Section times are in recording time and snap to the nearest bar line. Repeat a stem label to combine mics, for example snare top and bottom (polarity is aligned). `drum2midi --help` lists every option; each of these subcommands has its own `--help`:

| Command | What it does |
|---|---|
| `batch` | split a rehearsal into songs; `--list` only shows them |
| `compare` | tempo report for one take, or two takes against each other |
| `feel learn` / `feel apply` | measure the drummer's timing and dynamics from `song.json` files, then apply them to any MIDI file |
| `library` | cut a song into groove and fill clips for EZdrummer |
| `variations` | new bars in the style of one of the song's grooves |
| `ideas` | have Claude Code or Codex write new parts: `drum2midi ideas song.json "a bigger chorus" --from "Verse 1"`. Takes a `.mid` file too |
| `finetune` | train the model on this kit, see below |

### Fine-tuning on our own stems

Close mics give near-perfect kick, snare and tom labels, and those teach the model this kit and room. Write a YAML file listing takes, each with its stems and the mixes the model should learn to read:

```yaml
- stems:
    kick: Kick.wav
    snare: [SnareTop.wav, SnareBottom.wav]
    tom1: Tom1.wav
    tom2: Floor.wav
    oh: [OH-L.wav, OH-R.wav]
  targets: [Drum Bus.wav, MAIN.wav]
```

```bash
.venv/bin/drum2midi finetune takes.yaml --out ours.pth
```

The last 20 % of every take is held back for testing. The new weights are saved only if no drum gets worse than with the stock model. Use them with `--model ours.pth`, or in the app under **Source › Transcription model**. With kit stems open, the app's **Source** tab can also train on that song directly.

## Accuracy, measured on our recordings

Measured on "Something In Between Us" (5:23) against hits from the close mics:

| | Kick | Snare | Toms | Hi-hat | Crash |
|---|---|---|---|---|---|
| Drum bus, precision / recall | 1.00 / 0.95 | 1.00 / 0.98 | 0.90 / 0.69 | 0.74 / 0.84 | 0.99 / 0.91 |
| Full mix, precision / recall | 1.00 / 0.96 | 1.00 / 0.97 | 0.93 / 0.59 | 0.57 / 0.74 | 0.98 / 0.73 |

Bar lines land within 20 ms of the kick or snare on the downbeat for 94–96 % of bars. Kick and snare are reliable. Toms, hats and cymbals need checking by ear. The bleed settings for stems were tuned on this one song.

## Limits

- Open hi-hat is in the note map but is not detected: every hat comes out closed.
- From a mix or drum bus there is one tom (mid) and one cymbal (crash). Stems give each tom its own note.
- Sections are named by guesswork from what repeats and how loud it is. Rename them.
- Practice tools (looping, slowing down) are left to LUNA.
- FFmpeg comes with the installers as a separate program, under the GPL.
- Licences: the ADTOF and madmom models are CC BY-NC-SA 4.0. Fine for the band's own use, not for a product that is sold.

## Development

```bash
.venv/bin/python -m pytest
```

```bash
cd app && npm run check
```

### Releases

Versions follow [semantic versioning](https://semver.org) and come from the commit messages, written as [conventional commits](https://www.conventionalcommits.org):

| Commit starts with | Next version |
|---|---|
| `fix:` | patch, 0.1.0 → 0.1.1 |
| `feat:` | minor, 0.1.0 → 0.2.0 |
| `feat!:` or `fix!:` (breaks something) | major, 1.2.0 → 2.0.0. Before 1.0.0: minor |
| `docs:`, `test:`, `chore:`, `ci:` … | no release |

To release, open **Actions › Release › Run workflow** on GitHub, or run:

```bash
gh workflow run release.yml
```

It works out the version from the commits since the last release, builds and tests both installers, and publishes them with release notes. If anything fails, nothing is published. The version in the source files stays 0.0.0; the build fills it in. Start the **Installers** workflow to check the installers without releasing.

### Engine

The engine's entry points are `engine.job.analyze` (slow: separation, transcription, beats), `engine.job.render` (instant: applies options such as downbeat, quantize and sections) and `engine.job.export`. `engine.job.transcribe(job)` does all three for the CLI.

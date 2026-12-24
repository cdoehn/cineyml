# ![CineYML](docs/branding/cineyml-lichtband.jpg)

[![Version 2.5.0](https://img.shields.io/badge/Release-2.5.0-176253)](https://github.com/cdoehn/cineyml/releases/tag/v2.5.0)
[![Checks on main](https://github.com/cdoehn/cineyml/actions/workflows/development.yml/badge.svg?branch=main&event=push)](https://github.com/cdoehn/cineyml/actions/workflows/development.yml?query=branch%3Amain)
[![Checks on dev](https://github.com/cdoehn/cineyml/actions/workflows/development.yml/badge.svg?branch=dev&event=push)](https://github.com/cdoehn/cineyml/actions/workflows/development.yml?query=branch%3Adev)
[![Python 3.14](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Ubuntu 26.04 LTS](https://img.shields.io/badge/Ubuntu-26.04%20LTS-E95420?logo=ubuntu&logoColor=white)](#installation)
[![FFmpeg 8.0.1](https://img.shields.io/badge/FFmpeg-8.0.1-237A34?logo=ffmpeg&logoColor=white)](#command-reference)
[![SpecRoad 1.2.0](https://img.shields.io/badge/SpecRoad-1.2.0-5937A4)](spec/README.md)

**CineYML is designed for making films with AI coding agents such as Codex and Claude Code.**

Tell your agent, “Move the close-up before the wide shot and keep the original audio.” The agent edits the YAML project and runs the CLI. CineYML checks the cut and renders it locally with FFmpeg. Use another agent or edit and run everything yourself. CineYML never starts an agent or calls ChatGPT image generation.

**New in 2.5.0** · Write all six story levels, link prompt references, measure motion and sound, and access Kling from the CLI. See [every command and subcommand](#all-commands-at-a-glance).

[Installation](#installation) · [First film](#first-film) · [Command reference](#command-reference) · [Cuts and approvals](#cuts-and-approvals) · [Production](#production) · [Development](#development) · [Music tools](#free-music-tools-for-the-command-line) · [Audio analysis](#audio-analysis)

## Installation

The supported environment is Ubuntu 26.04 LTS with its Python 3.14.x and FFmpeg packages. The latter provide both `ffmpeg` and `ffprobe`. Use an isolated environment.

```bash
sudo apt update
sudo apt install git python3.14-venv ffmpeg
git clone --branch v2.5.0 --depth 1 https://github.com/cdoehn/cineyml.git
cd cineyml
/usr/bin/python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install .
cineyml --version
cineyml doctor
```

In a new shell, reactivate the environment with `source .venv/bin/activate` from the repository root. To install just the CLI, download the wheel and `SHA256SUMS` from the [release](https://github.com/cdoehn/cineyml/releases/tag/v2.5.0) into an empty folder. With a Python 3.14 environment active, verify and install it.

```bash
sha256sum --check --ignore-missing SHA256SUMS
python -m pip install ./cineyml-2.5.0-py3-none-any.whl
cineyml doctor --json
```

The source distribution `cineyml-2.5.0.tar.gz` also includes recipes, tests and the SpecRoad project. The Python package depends on `ruamel.yaml`. Once installed, the editor works offline. Optional media generation has separate dependencies.

<a id="bahnhof"></a>
<a id="regie"></a>
## First film

Run this from the source directory. Use a new or empty destination. The example uses the scene ID `bahnhof` for the station. The [station recipe](example/regie.py) generates three shots, local test media and two costume states. It approves its own sample candidates. No accounts or external services are needed.

```bash
python example/regie.py ../last-train
cd ../last-train
cineyml validate --full
cineyml storyboard --html
cineyml render --animatic
cineyml render --animatic --scene bahnhof --passage 2 --scale 0.5
cineyml render
```

Open `output/film.storyboard.html` in a browser. In `output/film.animatic.mp4`, the station returns after a flashback at 3.4 seconds. A gong carries over from the preceding shot. The two-second excerpt in `output/film.animatic.section.small.mp4` starts at that same frame. The recipe uses an 880 Hz test tone for draft dialogue and 440 Hz for the approved take in `output/film.mp4`. The [simpler six-second recipe](example/bahnhof.py) leaves its two stills unapproved for you to review.

## Command reference

Run `cineyml --help` or `cineyml -h` to see the command tree. Every group and every command also accepts `--help` and `-h`. Try `cineyml asset --help` and `cineyml asset import --help`. Every help page is in English, including arguments, options, examples and exit codes. Commands, option names and JSON keys are also in English. Runtime messages, diagnostics and generated labels are in English. Project text stays in its original language. Angle brackets denote values to replace. Square brackets denote optional arguments. A vertical bar separates alternatives.

Help uses SpecRoad’s terminal colors for headings, commands, options, values and notes. It adapts to the width of the terminal. Set `NO_COLOR` to disable colors. Pipes, redirected files and terminals with `TERM=dumb` receive plain text automatically.

```bash
cineyml --help
cineyml audio --help
cineyml audio export -h
NO_COLOR=1 cineyml render --help
cineyml deliver create --help > delivery-help.txt
```

| Global syntax | Behavior |
| --- | --- |
| `cineyml --version` | Print the installed package version without opening a film project. |
| `cineyml --project <directory> <command>` | Use this root instead of searching the current directory and its parents. Supply it once, **before** the command. Omit it for `init`, `doctor` and `validate` with a directory argument. |
| `cineyml doctor [--json]` | Inspect Python and query both media tools on `PATH`. Reports `ok`, `missing`, `failed` or `timeout` per executable. A version probe times out after five seconds. Check the first matching executable with `command -v ffmpeg` or `command -v ffprobe`. |

Commands return **0** for success, **1** for project, tool or execution failures and **2** for invalid syntax. Diagnostics go to stderr. On commands that support `--json`, the option follows the command and selects structured stdout. A failed `doctor --json` still prints the diagnostic object.

### All commands at a glance

Each row is a separate example. Replace paths and IDs with values from your project. A command group needs a subcommand to do work. Use the group’s `--help` example to explore it without opening a film. Read the linked sections for options, defaults and file locations.

| Example | What it does |
| --- | --- |
| `cineyml --help` | Show all commands and subcommands, grouped by initial letter. |
| `cineyml doctor --json` | Check the [installation](#installation) and print a machine-readable report. |
| `cineyml init ../new-film` | Create a [film project](#project-and-screenplay) and its Git repository in a new or empty folder. |
| `cineyml validate --full` | Check the edit and Git exclusions and verify every candidate against its recorded size and digest. |
| `cineyml edit --help` | Explore [offline editing](#writing-a-film-from-the-terminal). |
| `cineyml edit get scene station --json` | Read one entry in the working project. |
| `cineyml edit set film --field synopsis --file - --dry-run --json` | Preview a UTF-8 synopsis from stdin. |
| `cineyml inspect --help` | Explore [source measurements](#motion-and-edit-boundaries). |
| `cineyml inspect motion assets/media/videos/take.mp4 --expect left --json` | Report source-frame vectors and holds. |
| `cineyml inspect join assets/media/videos/a.mp4 assets/media/videos/b.mp4 --json` | Compare the outgoing and incoming frames. |
| `cineyml inspect sound assets/media/sounds/cue.wav --json` | Find attacks, silence, channel balance and dominant frequencies. |
| `cineyml inspect sync assets/media/videos/a.mp4 assets/media/sounds/cue.wav --json` | Compare sudden brightness changes and sound attacks. |
| `cineyml inspect output --animatic --json` | Verify a full render and list the two files to transfer. |
| `cineyml kling --help` | Explore [developer and app commands](#direct-kling-commands). |
| `cineyml kling endpoints --match 4.5 --json` | Filter the offline developer API catalog. |
| `cineyml kling api GET /tasks --query task_ids=123 --dry-run` | Check a developer API query offline. |
| `cineyml kling app account --submit --json` | Check the signed-in app account and credit balance. |
| `cineyml screenplay --help` | **[Screenplay](#project-and-screenplay)** · Browse scenes in story order and look up characters. |
| `cineyml screenplay list` | List scene numbers, identifiers and headings. |
| `cineyml screenplay show bahnhof` | Read the action and dialogue of the station scene. |
| `cineyml screenplay character mara` | Inspect Mara’s role, appearance, voice and notes. |
| `cineyml asset --help` | **[Assets](#assets-and-approvals)** · Manage source files and human decisions about takes. |
| `cineyml asset list` | List assets and their decision states. |
| `cineyml asset show station-wide` | Compare candidates with the current selection and approval. |
| `cineyml asset import station-wide ../station.png` | Copy an external image into the project and register a candidate. |
| `cineyml asset select station-wide cand-example` | Choose a take while keeping the existing approval. |
| `cineyml asset approve station-wide` | Verify the selected file and approve it for the film. |
| `cineyml cut --help` | **[Cuts](#cuts-and-approvals)** · Review alternate edits and freeze a version. |
| `cineyml cut list` | List available cuts and show which have an approval. |
| `cineyml cut status main` | Inspect shot boundaries, open comments and missing media. |
| `cineyml cut approve main` | Save the edit and its media bindings once under `approvals/`. |
| `cineyml storyboard --html` | Write an [offline storyboard](#storyboard-and-previews) with thumbnails in edit order. |
| `cineyml render --animatic` | Render a [preview](#storyboard-and-previews) using draft takes. Omit `--animatic` for the film. See also [resumable renders](#resuming-a-render). |
| `cineyml audio --help` | **[Audio](#audio-analysis)** · Measure recordings or export the finished mix. |
| `cineyml audio analyze assets/media/sounds` | Report duration, integrated loudness and sample peak for each WAV in the folder. |
| `cineyml audio export --cut main` | Write [synchronized WAV files](#layers-sound-and-stems) for the mix, music and effects, groups and tracks. |
| `cineyml subtitles --help` | **[Subtitles](#color-timing-and-languages)** · Export captions separately from the picture. |
| `cineyml subtitles export en --cut main` | Write the English captions as a new UTF-8 SRT file. |
| `cineyml deliver --help` | **[Delivery](#master-and-editorial-delivery)** · Create or verify a handoff from an approved cut. |
| `cineyml deliver create main --fps 24` | Produce a 24 fps master, review copy, mixes, editable timeline and report. |
| `cineyml deliver check output/delivery-main-EXAMPLE` | Recheck a delivery against its report and original media. |
| `cineyml prompt --help` | **[Prompts](#production)** · Inspect descriptions used for media generation. |
| `cineyml prompt list` | List prompt IDs and types. |
| `cineyml prompt show platform` | Read the prompt, negative prompt, tags and local references. |
| `cineyml job --help` | **[Jobs](#production)** · Inspect production requests before submitting them. |
| `cineyml job list` | List job IDs and operations. |
| `cineyml job show view` | Inspect the stored inputs, target and settings of a job. |
| `cineyml generate view --dry-run` | Check a [generation request](#production) locally. Omitting `--dry-run` starts a new run and may incur charges. |
| `cineyml run --help` | **[Runs](#recovering-a-run)** · Track progress, costs and interrupted work. |
| `cineyml run status run-example` | Read a saved run without contacting the provider. |
| `cineyml run costs --json` | Report actual, reserved and estimated costs by currency. |
| `cineyml run resume run-example` | Resume on the original account and collect results. Further variants can cost money. |
| `cineyml element --help` | **[Kling elements](#reusable-kling-elements)** · Manage reusable character and scene references. |
| `cineyml element list` | List local bindings for the active account. |
| `cineyml element show mara` | Inspect an alias, its account and external ID or pending run. |
| `cineyml element create mara --dry-run` | Check a new element before submitting a potentially billable request. |
| `cineyml element delete mara --confirm studio:42 --dry-run` | Check the deletion target. Omitting `--dry-run` permanently removes the confirmed remote element. |

### Project and screenplay

| Command | Result |
| --- | --- |
| `cineyml init <directory>` | Create project YAML, folders, a local Git repository and media exclusions without an initial commit. Reject a nonempty destination. |
| `cineyml validate [project-directory] [--full]` | Check paths, edit, media, production configuration and Git exclusions. `--full` checks the size and SHA-256 of every registered candidate. |
| `cineyml validate [project-directory] [--cut <cut-id>] [--full]` | Use the timeline and frame rate of a named cut. The default cut is `main`. |
| `cineyml screenplay list [--json]` | Show scene numbers, IDs and headings in story order. Either number all scenes or use list order. |
| `cineyml screenplay show <scene-id>` | Read the action and dialogue of one scene. |
| `cineyml screenplay character <character-id>` | Inspect identity, role, voice, appearance and notes for one character. |
| `cineyml audio analyze <directory>` | Measure duration, integrated loudness in LUFS and sample peak in dBFS for WAV files directly in the project-relative directory. Missing, empty or unreadable inputs fail. Files are read only. |

```bash
cineyml init ../new-film
cineyml validate ../new-film
cineyml --project ../last-train screenplay list --json
cineyml screenplay show bahnhof
cineyml screenplay character mara
cineyml audio analyze assets/media/sounds
```

<a id="filmprojekt"></a>
### Writing a film from the terminal

```text
cineyml edit get LEVEL [ENTRY] [--scene ID] [--timeline PATH] [--cut ID] [--json]
cineyml edit set LEVEL [ENTRY] [--file PATH] [--field NAME] [--scene ID] [--timeline PATH] [--cut ID] [--before ID | --after ID] [--dry-run] [--json]
```

Start in a new project. These commands create a story without any images or accounts. The last two commands assume a local video in the ignored media directory.

```sh
printf 'One traveller.\nOne unexpected departure.\n' | cineyml edit set film --field synopsis --file -
echo 'title: Encounter' | cineyml edit set act a --file -
echo '{title: Discovery, act: a}' | cineyml edit set sequence discovery --file -
echo '{heading: Cave, sequence: discovery}' | cineyml edit set scene cave --file -
echo 'summary: A shadow crosses the mouth of the cave.' | cineyml edit set beat shadow --scene cave --file -
echo 'content: [{type: action, beat: shadow, text: The traveller turns.}]' | cineyml edit set scene cave --file -
cineyml edit get scene cave --json
echo '{scene: cave, beats: [shadow], source: assets/media/videos/take.mp4}' | cineyml edit set shot pass --timeline timeline/cave/exit.yml --file -
cineyml edit get shot pass --cut main --json
```

Use `film` without an ID for `title`, `logline`, `synopsis`, `treatment` or `tone`. Other levels take a stable ID. Optional levels can be skipped. Use `character` to define a speaker, `scene.content` for ordered action and dialogue, and `--scene` to identify a beat’s parent. Use `prompt` to manage [local prompt references](#prompt-references). The film title in the screenplay is independent of the project name.

`--file` reads a project-relative UTF-8 YAML mapping, or stdin with `-`. With `--field`, the entire input becomes one literal string. Omitted fields survive. A supplied list or nested mapping replaces the entire previous value. Use YAML `null` to remove an optional field. Standalone `--before` or `--after` moves an existing entry within its file. Moving a numbered scene updates scene numbers. For example, `cineyml edit set scene exit --after cave` changes the screenplay. `cineyml edit set shot close --before wide` changes the cut. For shots use `--cut` to search a particular working cut, default `main`. Shared definitions affect every referencing cut. `--timeline` selects a linked file or adds a new YAML file below `timeline/` with an include at the end of the selected cut.

The editor checks affected documents and working cuts, including references and Git exclusions. Invalid changes fail before publication. Split a shared YAML list or mapping into independent copies before editing it. Unrelated aliases and comments can stay in the document. Use `--dry-run` to inspect the proposed entry, previous values, files and any new order. Remove that option to save. Both commands print JSON, indented by default and compact with `--json`. They do not render, call a provider, approve assets or commit changes.

### Project layout

A film has six levels of detail. The film description, optional acts and sequences, scenes and optional beats lead to **shots**, the renderable units. The screenplay defines story order. The timeline defines edit order. The project format remains `cineyml_version: "1.1"` for projects dating back to CineYML 1.0.

```text
cineyml.yml            Project identity, file paths and render settings
screenplay.yml          Story, characters, scenes and dialogue
timeline.yml            Main edit
timeline/               Optional scene parts
assets/manifest.yml     Descriptions, candidates and approval decisions
assets/media/           Local source files
output/                 Local previews, reports and movies
```

Use one UTF-8 YAML 1.2 document per file, unique keys and booleans such as `strict: false`. Stored paths are relative to the project root, even inside nested files. Absolute paths, escaping symlinks and references outside the project fail validation. Use `asset import` for external files. Keep YAML, approved cut descriptions and sound programs in Git. Exclude all media, outputs, caches and credentials. If you move a directory, update the project’s `.gitignore` too. Validation checks the working tree and the Git index. A personal ignore rule does not replace a project exclusion.

Split a long edit into parts. Each referenced file has its own `timeline` list. Swap the lines to reorder the scenes. Only referenced parts enter the edit. Cycles, missing parts and ambiguous shot IDs fail.

```yaml
timeline:
  - include: timeline/station/01.yml
  - include: timeline/station/02.yml
```

### Assets and approvals

An asset describes what the film needs. A candidate is one concrete file. Declare a new asset under `assets` in `assets/manifest.yml` before importing.

```yaml
assets:
  - id: station-wide
    kind: image
    description: Empty station at night
    candidates: []
```

| Command | Effect |
| --- | --- |
| `cineyml asset list [--json]` | List all assets and their decision state. |
| `cineyml asset show <asset-id> [--json]` | Show candidates, selection and approval separately. JSON includes checksums and media properties. |
| `cineyml asset import <asset-id> <file>` | Register a new candidate. External files are copied. A free file in the correct media directory can stay there. A registered file must be used through its asset. |
| `cineyml asset select <asset-id> <candidate-id>` | Record a human selection without changing the active approval. |
| `cineyml asset approve <asset-id>` | Verify and approve the selected file. Fails if no file is selected or the file has changed. |

```bash
cineyml asset import station-wide ../material/station.png
cineyml asset list
cineyml asset show station-wide --json
cineyml asset select station-wide cand-example
cineyml asset approve station-wide
```

Replace `cand-example` with the candidate ID from the import. Keep an existing approved file intact when importing another take. Decisions record the time and actor. To override the local username, set `actor: Director` in `$XDG_CONFIG_HOME/cineyml/config.yml` or `~/.config/cineyml/config.yml`.

### Storyboard and previews

The complete render syntax is shown first. Use the shorter forms below when you only need a preview or a single passage.

```text
cineyml render [--cut <cut-id> | --approved <cut-id>] [--animatic] [--shot <id> | --scene <id> | --sequence <id> | --range <start> <end>] [--passage <n>] [--scale <factor>] [--solo <name>] [--mute <name>] [--subtitles <language>] [--cache] [--chunk-frames <frames>] [--jobs <workers>] [--verify-cache]
```

```text
cineyml storyboard [--shot <id>] [--json | --html]
cineyml render [--animatic] [--shot <id> | --scene <id> | --sequence <id> | --range <start> <end>] [--passage <n>] [--scale <factor>]
cineyml storyboard [--cut <cut-id>] [--shot <id>] [--json | --html]
cineyml render [--cut <cut-id> | --approved <cut-id>] [--animatic] [--shot <id> | --scene <id> | --sequence <id> | --range <start> <end>] [--passage <n>] [--scale <factor>]
```

`cineyml storyboard` follows the edit, including dialogue, direction, neighbors and missing media. Use `--json` for a `shots` array or `--html` to write a self-contained offline board with embedded JPEGs to `output/film.storyboard.html`. The first frame of the selected source range represents a video. `--shot` selects one occurrence. Missing pictures and unknown durations remain visible. Status values include `open`, `direct`, `preview` and `approved`.

`cineyml render` produces H.264 video and AAC audio in `output/film.mp4` by default. `cineyml render --animatic` writes `film.animatic.mp4` using explicit draft candidates. Other tracks keep their approved sources. Missing approvals cause a failure under `strict: true`. Otherwise they produce black or silence when the duration is known. A damaged source is always an error.

| Option | Selection and example |
| --- | --- |
| `--cut <cut-id>` | Work on a named cut, e.g. `cineyml storyboard --cut trailer --html`. |
| `--approved <cut-id>` | Render the frozen edit, e.g. `cineyml render --approved cinema`. Excludes `--cut` and `--animatic`. |
| `--shot <id>` | Render one occurrence including overlapping images and sound. Try `cineyml render --shot zurueck`. |
| `--scene <id>` | Select a contiguous run of a scene. Try `cineyml render --scene bahnhof --passage 2`. |
| `--sequence <id>` | Select a contiguous run of a sequence. Try `cineyml render --sequence nacht --passage 1`. |
| `--passage <n>` | Count runs from 1. Required for repeated, noncontiguous scenes or sequences. Errors list the available frame intervals. |
| `--range <start> <end>` | Use whole-film seconds, frame indices or timecode, e.g. `cineyml render --range 3.4 5.4`. End is exclusive. |
| `--scale <factor>` | Scale both dimensions by a positive factor up to 1, with whole-pixel results. At `0.5`, a 100-pixel camera offset becomes 50 pixels. |

Choose at most one range selector. Without one you get the entire cut. Section outputs add `.section` and scaled outputs add `.small` before the extension. Repeating an output type replaces only a verified file owned by the project. Preserve the hidden `.film.mp4.cineyml.json` receipt. The render report includes frame and sample boundaries. A short excerpt may still need other shots for transitions and sound.

```text
cineyml inspect output [--cut ID | --approved ID] [--animatic] [--json]
```

Run `cineyml inspect output --json` before copying a full render between project checkouts. Copy both project-relative paths in `files`, including the hidden receipt. Run the same command at the destination and compare byte counts and SHA-256 digests. The default checks the full film of working cut `main`. Use `--cut ID` for another working cut, `--approved ID` to check a frozen cut and its bound sources, or add `--animatic` to check the full preview. For playback alone you only need the MP4.

The check is read-only and requires no analysis packages. Missing files, a changed movie or mismatched project, cut, output type or target fail with a nonzero exit code. This check compares the movie with its receipt. It cannot tell whether the working edit has changed since rendering or authenticate an untrusted pair of files.

Here is a shot with a moving camera, a brief shake, an outgoing crossfade and draft speech. Use real IDs from your own project. `preview_candidate` must belong to the same asset. It works for stills, videos and on `sfx`, `ambience` and `j_cut` sound tracks. Dialogue requires a speech asset.

```yaml
timeline:
  - id: return
    scene: bahnhof
    source: {asset: mara-now}
    duration: 4
    motion:
      keyframes:
        - {time: 0, zoom: 1.10, x: -40, y: 0}
        - {time: 4, zoom: 1.15, x: 40, y: 0}
    shake: {start: 0.4, duration: 0.8, strength: 8, seed: 1234}
    transition: {type: crossfade, duration: 1}
    sfx:
      - {asset: voice, dialogue: line-01, at: 0.4, preview_candidate: cand-example}
```

Use `ambience` for a looping bed, `sfx` for timed sounds and `video_audio: true` for embedded audio. A J-cut brings sound in before the picture. An L-cut extends ambience after the picture ends. Positive X and Y offsets move right and down. Visible gaps are black. Free media paths can point to project-local images, video or sound.

### Motion and edit boundaries

Optional Ubuntu packages for analysis are installed with `sudo apt install python3-opencv python3-numpy`. The analysis worker tries the active Python environment and then `/usr/bin/python3` in isolated mode. The normal renderer and project editor do not require these packages.

```text
cineyml inspect motion [VIDEO] [--shot ID] [--cut ID] [--region X Y W H] [--first N] [--end N] [--freeze N] [--expect DIRECTION] [--json]
cineyml inspect join LEFT RIGHT [--json]
```

Run `cineyml inspect motion --shot pass --json` to measure the preview source for a shot occurrence. To compare takes, pass a project-relative video path as well. This overrides the source without changing the shot. Use `--cut` with `--shot` to choose another working cut. CLI options override the optional shot block below.

```yaml
inspection:
  region: [820, 240, 260, 140]
  expect: left
  first: 12
  end: 48
  freeze: 6
```

- Coordinates refer to the unrotated source before cuts, effects or retiming. The range starts at zero by default and excludes `end`. Omit the end to read to EOF. Each `pairs` entry measures one frame to the next in source pixels. Positive x points right and positive y points down. `source_fps` gives the nominal rate. Frame indices are authoritative for variable-rate sources.
- Without a region CineYML reports dominant screen motion. With a rectangle in source pixels (left, top, width, height), it follows local features and estimates the background transform from outside the region. Use a textured patch at least 8 pixels on each side and leave room for the background. `screen_px` is the measured screen displacement. `background_px` estimates how the background moved there. `vector_px` gives the region motion after compensation. The [OpenCV optical flow method](https://docs.opencv.org/4.x/d4/dee/tutorial_optical_flow.html) uses a forward and backward check. Frames are reduced to at most 960 pixels on the long side for measurement.
- `--expect` accepts `left`, `right`, `up`, `down`, `diagonal` or `stationary`. A measurement can return `unclear` with a reason and a null `matches` field. Check point counts and the frame pairs near a stop. A single direction describes the dominant moving pairs. It cannot establish subject identity or world speed. A region can lose the subject behind smoke. A mismatch is data and does not change approvals or cause an execution error.
- `freeze_frames` reports nearly identical whole frames (mean absolute grayscale difference at most 0.4 on a 0–255 scale). `stationary_frames` marks near-zero tracked movement. `--freeze` controls the minimum run length for both, default 6, minimum 2. Intervals use an exclusive end. The report also includes near-black frames and abrupt luma changes. A hold may be intentional.
- `inspect join` compares the last frame of the left file and the first frame of the right file. Each file may be a video or a still. Check the signed change in mean brightness, dimensions, frame rate and [histogram distance](https://docs.opencv.org/4.x/d8/dc8/tutorial_histogram_comparison.html) from 0 (matching color bins) to 1 (disjoint bins). Equal histograms can represent different scenes. Both commands produce text or `--json` without creating files. Bad paths, unusable ranges and decoder failures return an error.

For a short frame-accurate edit use a shot field such as `frame_map: [0, 0, 2, 3, 3, 3]`. It produces six output frames from four source frames. Indices start at zero and must be nondecreasing. Repeat an index to hold and skip one to remove a frame. A frame map replaces `start`, `end`, `duration` and `speed`. Use an available video and separate audio with `video_audio` off. The source stays intact. The render report includes the mapping. Use `--bake` for an editorial handoff that preserves the effect.

### Film bible and direction

Add `bible: bible/index.yml` under `files` in `cineyml.yml`. An entry can live inline or in a separate project-relative YAML file. In the station sample, the same character wears a damaged coat at the station and an intact one in a flashback.

```yaml
entries:
  - id: mara
    kind: character
    character: mara
    description: Traveller
    states:
      torn:
        clothing: Torn coat
        references: [{asset: mara-now, kind: image}]
      before:
        clothing: Clean coat
        references: [{asset: mara-close, kind: image}]
visual_style:
  description: Blue with amber highlights
  references: [{asset: station-wide, kind: image}]
sound_style:
  description: A single gong in the silence
direction:
  perspective: Eye level
  light: Overhead
```

- Entry kinds are `character`, `location`, `costume`, `prop` and `vehicle`. A character can link to the screenplay and inherit its voice. States support `description`, `clothing`, `injuries`, `props`, `voice` and `references`. A reference needs a matching type, intact file and approved candidate.
- Set `states: {mara: torn}` in the bible or scene and `states: {mara: before}` in the flashback shot. The state follows that shot on a recut. Compare `previous` and `next` in `storyboard --json`.
- Direction fields are `shot_size`, `perspective`, `focal_length` (e.g. `50 mm`), `light`, `camera` and `acting`. A shot overrides individual scene fields, and a scene overrides the project. Each style can be a document or its path. A more specific style replaces the whole style. Direction notes never trigger motion, change prompts or approve media.

## Cuts and approvals

Keep `files.timeline` for the default cut `main`. Add a `cuts` mapping to `cineyml.yml`. Give each cut its own output. A cut can override the project frame rate.

```yaml
cuts:
  cinema: {timeline: cuts/cinema.yml, output: output/cinema.mp4, fps: 25}
  trailer: {timeline: cuts/trailer.yml, output: output/trailer.mp4}
```

Use `include` for entire sections. Use `use` for a file with a single shot definition. An explicit range replaces that definition’s range. Assign an `occurrence` ID to **each use** of a repeated shot. Only the occurrence ID and time range may differ. Here is a trailer reusing the same video, assuming an existing `station` scene and at least four seconds of footage.

```yaml
timeline:
  - use: timeline/arrival.yml
    occurrence: arrival-1
    start: {frame: 0}
    end: {frame: 25}
  - use: timeline/arrival.yml
    occurrence: arrival-2
    start: "00:00:02:00"
    end: "00:00:04:00"
review:
  scenes: {station: review}
  shots: {arrival-1: approved}
  comments:
    - {id: gong, author: Editor, status: open, frame: 4, occurrence: arrival-2, text: Start earlier}
```

The second use spans 50 frames at 25 fps. Frame zero is the first frame. Seconds, `{frame: 50}` and quoted timecode are alternatives for timeline time fields. The CLI writes a frame as `50f`. Timecode uses the nominal whole frame rate without drop-frame numbering. Durations use the actual edit rate. The status view separates film time from source time.

Production states are `open` (default), `working`, `review` and `approved`. A scene decision cannot grant a missing media approval. In the edit file, give a comment an ID, author, text, status, `frame` and optional exclusive `end_frame`. Without an occurrence it stays at the same film frame. With an occurrence it follows the shot. Removed or out-of-range references appear as unresolved.

| Command | Result |
| --- | --- |
| `cineyml cut list [--json]` | List available cut IDs and whether each has an approval file. |
| `cineyml cut status <cut-id> [--json]` | Show scene and shot status, missing sources, pending approvals, comments and frame intervals. |
| `cineyml cut approve <cut-id>` | Write `approvals/<cut-id>.json` once. It records project text, resolved sources, ranges, settings, versions, actor, time and checksums. Missing approvals stop the operation. Use a new ID for revisions. |

```bash
cineyml cut list
cineyml cut status trailer --json
cineyml validate --cut cinema --full
cineyml cut approve cinema
cineyml render --approved cinema
cineyml render --cut trailer --shot arrival-2
```

Commit the approval text to the film repository. Back up the media separately. Playback reads the saved edit and checks the original files, even if the working cut or the selected candidate has changed. A missing or modified bound file stops the export. `output/cinema.approved.mp4` stays separate from the active edit.

<a id="produktion"></a>
## Layers, sound and stems

Keep `timeline` as the primary edit. Add `tracks` beside it in the cut’s root timeline file. This example uses a three-second still, an overlay from 1 to 3 seconds and a cue 12 frames after the flash.

```yaml
timeline:
  - id: storm
    scene: station
    source: assets/media/rain.png
    duration: 3
    events: {flash: 0.6}
tracks:
  video:
    - {id: inset, file: assets/media/window.png, at: 1, duration: 2, width: 320, height: 180, x: 20, y: 30, opacity: 0.8, rank: 1}
  audio:
    - id: score
      group: music
      clips: [{file: assets/media/theme.wav, duration: 3, loop: true}]
      volume: [{time: 0, value: 0}, {time: 1, value: 0.6}]
    - id: speech
      group: dialogue
      clips: [{file: assets/media/line.wav, at: 1}]
    - id: thunder
      group: effects
      pan: [{time: 1, value: -1}, {time: 2, value: 1}]
      clips:
        - file: assets/media/thunder.wav
          event: {occurrence: storm, id: flash, offset_frames: 12}
      effects: [{type: reverb, delay_ms: 21, decay: 0.35}]
  groups:
    music:
      duck: {threshold: 0.02, ratio: 6, attack_ms: 10, release_ms: 150}
```

Use unique IDs made of letters, digits, hyphens and underscores. Choose `file` or `asset`. Set `at` in film time, `start` in source time and `duration` in seconds, frames or timecode. Stills need a duration. The primary edit sets the length. Validation reports overhangs and rendering clips them. Higher ranks appear on top, with later entries on top for ties. Size defaults to the full frame. Position is in pixels from the top left. Opacity ranges from 0 to 1.

A sound clip can follow a shot occurrence with a signed `offset_frames` instead of `at`. The four groups are `dialogue`, `music`, `ambience` and `effects`. Set `volume` (0 to 8) and `pan` (−1 to 1) per track or group as numbers or linearly interpolated points in film time. Track processing precedes group processing. List `effects` in application order. Use `enabled: false` to bypass a step. `echo` and `reverb` take `delay_ms` and `decay`, `equalizer` takes `hz`, `gain_db` and `q`. `compressor` uses the same four controls as `duck` above. Ducking follows the dialogue signal even when listening to music in isolation.

```text
cineyml render --animatic [--solo <name>] [--mute <name>]
cineyml audio export [--cut <cut-id> | --approved <cut-id>]
```

Repeat `--solo` to hear the union of tracks or groups. Repeat `--mute` to silence tracks or groups, including soloed ones. These options require `--animatic`. Legacy shot sounds use `shot-N-M`, counting shots and active sounds from 1. `audio export` takes a working cut or a frozen approval and ignores monitoring. It creates a new folder under the output directory with 24-bit stereo WAV files from sample zero through the end of the film. Find the full mix in `mix.wav`, music and effects without dialogue in `me.wav`, and aligned groups and tracks in `group-*.wav` and `track-*.wav`. `mix.json` records channel order, processing, routing and digests.

## Color, timing and languages

Place `finish` alongside `timeline` in a cut. The example uses a project font for both titles and burned-in text.

```yaml
finish:
  output: bt709
  sequences:
    memory:
      color: {contrast: 1.1, saturation: 0.6}
      lut: {file: assets/media/look.cube, input: bt709, output: bt709, intensity: 0.7}
  look: {color: {temperature: 6300}}
  grain: {strength: 5, seed: 42}
  titles:
    - {text: "The station", at: 0, duration: 2, font: assets/media/type.ttf, size: 44, color: "FFFFFF", fade_in: 0.3}
  subtitles:
    de:
      - {text: "Der Zug kommt.", at: 0.2, duration: 1.6, font: assets/media/type.ttf}
    en:
      - {text: "Here comes the train.", at: 0.2, duration: 1.6, font: assets/media/type.ttf}
```

Set `profile` on a shot or overlay and `finish.output` on the cut. Use `bt709` (default), `smpte170m` or `{file: profiles/source.yml}` pointing to project YAML with one `profile` field. `color` can set `exposure` in stops, `temperature` in kelvin, `contrast` and `saturation` as factors. CineYML converts into BT.709, corrects the source, applies framing and motion, then combines layers. Add `mask: {file: assets/media/matte.png, start: 0, invert: false, softness: 2}` to a video layer. White reveals the layer. The mask multiplies existing alpha and opacity. Softness is in pixels.

Each side of a transition gets its own sequence look before mixing. A global look and seeded grain follow. Use 3D CUBE files in the BT.709 working space. Titles and optional subtitles come last before output conversion. Set `x`, `y`, `size`, six hexadecimal RGB digits, `fade_in`, `fade_out` and `roll: true` for scrolling credits. Store fonts, masks and LUTs under the ignored media directory. Use a project TTF or OTF to draw text. A text-only subtitle export can omit the font.

For a video shot use `speed: 0.5` for half speed or `speed: [{until: 1, rate: 0.5}, {until: 2, rate: 2}]` for a variable rate. The second example plays two seconds of source in 2.5 seconds. Each `until` is an absolute source position. The last must match the end of the source interval. `duration` sets source length. Rates range from 1/16 to 16. Coupled `video_audio` changes speed and pitch with the picture. Music on its own track keeps its timing. Choose an event binding with `events: {bell: {bind: source, time: 1}}`. Use `source` for a point in the original, `shot` for elapsed playback time (default) or `film` for a fixed time in the edit. Read the mapping with `cineyml cut status main --json`.

```text
cineyml render [--subtitles <language>]
cineyml subtitles export <language> [--cut <cut-id> | --approved <cut-id>]
```

For example, `cineyml render --subtitles de` burns German captions into the selected render. Omit the option for a clean picture. `cineyml subtitles export en --approved cinema` writes a new UTF-8 SRT file in the output folder with times measured from the beginning of the approved film. Without either selector the command uses the working `main` cut. A missing language, missing required font or invalid time range fails before export.

## Resuming a render

```text
cineyml render [--cache] [--chunk-frames <frames>] [--jobs <workers>] [--verify-cache]
```

You can combine these flags with the other `render` options. For example, run `cineyml render --cut cinema --chunk-frames 250 --jobs 3`. Repeat the command after interruption or after an edit. No media generation is triggered. A completed output stays in place until the new film passes its checks.

| Option | Behavior |
| --- | --- |
| `--cache` | Store checked sections under `.cineyml-sections-v1` inside the output directory. Without any of these four flags, render directly. |
| `--chunk-frames <frames>` | Use this many frames per section, except for a shorter final section. Positive integer, default 250. Enables caching. |
| `--jobs <workers>` | Render up to 1–32 sections concurrently. Default 1. Each job runs FFmpeg and needs its own memory. Enables caching. |
| `--verify-cache` | Enable caching and compare the joined picture and sound with a new serial render, byte for byte before final encoding. An error reports the first affected frame or sample. Allow temporary disk space for **two uncompressed copies**. |

The render report lists the frame and sample ranges, reuse decisions and reasons. A section uses lossless FFV1 and floating-point stereo PCM. Cache keys cover effective sources, timing, overlaps, active fonts and LUTs, sound tails, profile, monitoring and tool versions. Finite echoes affect later sections up to the last tap. Filters with indefinite state can invalidate the remainder of the film. Each worker preserves the time history needed by those effects. A short preview cannot substitute for a full-resolution section. Removing the cache while CineYML is idle only discards reusable results.

## Master and editorial delivery

Approve the cut once, then use its ID as the required argument to `deliver create`. The command checks the original files against the frozen approval. It rejects missing media, drafts and placeholders. You can keep editing the working timeline. Delivery is local and does not submit production jobs.

```text
cineyml deliver create <cut-id> [--width <pixels>] [--height <pixels>] [--fps <rate>] [--color-space <profile>] [--codec <format>] [--sample-rate <hz>] [--language <code>=<track>] [--subtitles <language>] [--bake] [--json]
cineyml deliver check <directory> [--json]
```

For example, after running the first-film recipe, use the following commands in the film directory. Skip approval if you have already frozen `main`. Use the actual directory printed by `deliver create` for the last command.

```bash
cineyml cut approve main
cineyml deliver create main --fps 24 --sample-rate 48000 --bake
cineyml deliver check output/delivery-main-EXAMPLE --json
```

| Option | Selection |
| --- | --- |
| `--width` and `--height` | Set either master dimension in pixels from 1 to 16384. Each defaults to the approved dimension. Set both to preserve a chosen aspect ratio. |
| `--fps` | Use a positive rate up to 240 fps, such as `24` or `24000/1001`. The default is the film’s original frame rate. |
| `--color-space` | Use `bt709` or `smpte170m`. Defaults to the approved output profile. |
| `--codec` | `ffv1` writes lossless `master.mkv` by default. `prores` writes ProRes 4444 to `master.mov`. Both carry uncompressed 24-bit stereo audio. |
| `--sample-rate` | Use 44100, 48000, 88200, 96000 or 192000 Hz. Defaults to the film’s audio rate. |
| `--language` | Add a dialogue track as a separate language WAV. Example `--language de=voice`, where `voice` is a track in the dialogue group. Repeat once per language. |
| `--subtitles` | Include an SRT file for a language in `finish.subtitles`. Repeat for more languages, for example `--subtitles de --subtitles en`. No separate language or subtitle files are requested by default. |
| `--bake` | Replace unsupported effects in the edit with rendered media. Without this option, keep the source references and report the limitations. |
| `--json` | Print the project-relative directory and full report as JSON. Available on both commands. |

Each successful run creates a new directory within the project's ignored output folder. The master uses the selected profile. `review.mp4` and `edit.otio` keep the approved edit’s timing. `mixes/` contains sample-aligned WAV files and routing details. `delivery.json` records the approval, file digests, frame count, duration, color space, channel order, integrated loudness in LUFS, sample peak in dBFS and any rounding adjustment. `deliver check` reads the directory relative to the project, checks the original bindings and verifies the files against the report. Missing or altered members cause a nonzero exit.

CineYML rounds the approved duration to the nearest target frame, with ties rounded up. Each target frame uses the image visible at that instant. At 24 fps a six-second edit contains 144 frames and 288,000 samples per channel at 48 kHz. Resampling preserves tempo. A different final frame boundary can trim the end or append silence. `sample_delta` records that change.

The master carries the exact 24-bit audio from `mixes/mix.wav`. CineYML mixes once and copies those samples into the master. Both delivery commands compare the decoded audio with the WAV mix, so you can also check audio integrity after a transfer.

Open `edit.otio` from its original directory, or move the **whole project** to keep relative references intact. The timeline carries source ranges, gaps, picture layers, audio and representable dissolves. Check `editorial.limitations` for effects the receiver cannot reproduce directly. With `--bake`, individual shot replacements retain the editable dissolve. Effects on the finished composite can require one rendered picture track for the film. The report retains the original transition times and lists each replacement’s tracks, occurrences, effects, frame interval and relative path. Sound remains on separate tracks. The same picture or sound is never added twice.

## Production

A prompt describes content. A job selects the operation, source assets, target asset and number of candidates. A profile chooses the account, model, voice or Csound program. A run records the resolved request and its results. Add the optional production fields under `files` in the project manifest. Keep the existing paths.

```yaml
files:
  screenplay: screenplay.yml
  timeline: timeline.yml
  assets: assets/manifest.yml
  generation: generation.yml
  runs_dir: generation-runs
generation_profile: default
```

Keep the run history, prompts, profiles and sound programs with the project. Run history is needed for budget tracking. Keep keys out of project files, logs, URLs and prompts.

| Command | Behavior |
| --- | --- |
| `cineyml prompt list [--json]` | List prompt IDs and types. |
| `cineyml prompt show <prompt-id> [--json]` | Read text, negative prompt, tags and local references. |
| `cineyml job list [--json]` | List job IDs and operations. |
| `cineyml job show <job-id> [--json]` | Read the stored job before resolving inputs. |
| `cineyml generate <job-id> --dry-run [--json]` | Resolve inputs, check credentials locally and check budget without submitting a job or starting synthesis. |
| `cineyml generate <job-id> [--json]` | Start a new run. Online jobs may incur charges. Results are unapproved candidates. |
| `cineyml run status <run-id> [--json]` | Inspect the stored run without calling the provider. |
| `cineyml run costs [--json]` | Report actual, reserved and estimated costs by currency. |
| `cineyml run resume <run-id> [--json]` | Reconcile a submission on its original account and download available results. Additional variants may incur charges. |

### Prompt references

Any prompt type can carry ordered local references without a production profile or credentials. Start with files in the film directory. The first `edit set prompt` in a new project creates and binds `generation.yml`. The following example assumes a video with at least 25 frames and the named project files.

```sh
cineyml edit set prompt flight --file - <<'YAML'
type: video
text: Follow the craft as it accelerates to the left.
negative_text: No pause at the end.
references:
  - {kind: image, file: assets/media/images/sky.png, purpose: Match the warm light}
  - {kind: image, file: assets/media/images/hull.png, purpose: Preserve the silhouette}
  - {kind: frame, file: assets/media/videos/take.mp4, frame: 24, purpose: Match the sparks}
  - {kind: video, file: assets/media/videos/take.mp4, purpose: Follow the pan}
  - {kind: audio, file: assets/media/sounds/cue.wav, purpose: Time the flyby}
  - {kind: file, file: notes.pdf, purpose: Art direction}
YAML
cineyml prompt show flight --json
```

Use `asset: sky` in place of `file` for the approved asset, or add `candidate: cand-example` to identify a particular take. A frame uses either an integer `frame` or a source `timecode` such as `"00:00:00:12"`. Errors identify the prompt and zero-based reference index. Replace the `references` list to add, reorder or remove links, or use `references: []` to clear it. Links never embed, upload, run or commit the referenced files. They are distinct from approved job `inputs`. `prompt show` includes the ordered links in both output modes.

### Local Csound synthesis

The [production recipe](example/produktion.py) adds a [gong](example/gong.csd) and a [recurring motif](example/motiv.csd). It uses Csound 7.0.0 Minimal for Linux x86-64, bubblewrap and strace. From the repository with the virtual environment active, run the following in a fresh directory for the example.

```bash
sudo apt install bubblewrap strace curl
mkdir -p .local
curl -fLsS https://github.com/csound/csound/releases/download/7.0.0/csound-linux-minimal-x86_64-7.0.0.zip -o .local/csound.zip
echo 'f74e897cbd1f266d85aaa0dc9d331dfb8fe4b976d8724b44aefe7eb5f4f6a43f  .local/csound.zip' | sha256sum --check
python -m zipfile -e .local/csound.zip .local
chmod +x .local/csound-linux-minimal-x86_64-7.0.0/csound
export PATH="$PWD/.local/csound-linux-minimal-x86_64-7.0.0:$PATH"
python example/produktion.py ../station-sound
cd ../station-sound
cineyml job list
cineyml generate job-station-gong --dry-run
cineyml generate job-station-gong
cineyml generate job-main-motif
cineyml asset show station-gong
```

Copy the desired candidate ID from `asset show`. Run `cineyml asset select station-gong cand-example`, then `cineyml asset approve station-gong` and `cineyml render --animatic`. The station gong starts at 3.4 seconds. Once rendered, the WAV files can be edited without Csound.

### Provider configuration

This `generation.yml` example expects a declared image asset `station-wide`. Replace all example prices with reliable upper bounds in your billing currency **before** sending any request. Under the illustrated EUR budget, other routes also need a pricing entry before use.

```yaml
budget: {EUR: "20.00"}
prompts:
  - id: platform
    type: image
    text: Station at night, light falling from tall windows.
    negative_text: No visible lettering.
    tags: [outdoors, night]
jobs:
  - id: view
    operation: image.generate
    target_asset: station-wide
    prompt: platform
    candidate_count: 9
    budget: {EUR: "12.00"}
    requirements: {aspect_ratio: "16:9"}
profiles:
  default:
    routes:
      image.generate:
        adapter: kling
        account: studio
        model: kling-3.0-omni
        parameters: {resolution: 2k}
        pricing: {currency: EUR, maximum: "3.00", estimate: "2.50"}
      video.generate:
        adapter: kling
        account: studio
        model: kling-3.0-omni
        parameters: {resolution: 1080p, audio: "off"}
      speech.generate:
        adapter: elevenlabs
        account: audio
        model: eleven_multilingual_v2
        output_format: wav
      sound.generate:
        adapter: elevenlabs
        account: audio
        model: eleven_text_to_sound_v3
        output_format: wav
      music.generate:
        adapter: elevenlabs
        account: audio
        model: music_v2
        output_format: wav
    voices:
      mara-main:
        adapter: elevenlabs
        account: audio
        external_voice_id: YOUR_VOICE_ID
```

Use one stable account name per provider account, starting with a lowercase letter and continuing with lowercase letters, digits or hyphens. The example reads `CINEYML_KLING_STUDIO_TOKEN` and `CINEYML_ELEVENLABS_AUDIO_API_KEY` from the environment. Account names are uppercased, with hyphens converted to underscores. A dry run cannot establish online validity, plan permissions or the provider’s remaining balance.

```bash
cineyml validate --full
cineyml prompt list
cineyml prompt show platform
cineyml job list
cineyml job show view
cineyml generate view --dry-run --json
cineyml run costs --json
```

| Operation | Supported inputs in CineYML |
| --- | --- |
| `image.generate` | Kling Omni text, approved reference images and elements, up to ten references combined. Resolution `1k`, `2k` or `4k`. Up to four images per order. |
| `video.generate` | Kling Omni text, start frame, optional end frame, reference images and an optional video. Integer `duration_seconds` from 3 to 15, default 5. Resolution `720p`, `1080p` or `4k`, audio `off` or `native`. |
| `speech.generate` | ElevenLabs speech with `voice: mara-main`, screenplay `content: {dialogue: line-01}` or `content: {text: "The train is here!"}`. Otherwise uses the prompt text. A character can supply a voice. |
| `sound.generate` | ElevenLabs effects with e.g. `requirements: {duration_seconds: 12, loop: true}`. Set 0.5 to 30 seconds or let the provider choose. |
| `music.generate` | ElevenLabs music with an optional 3 to 600 seconds in millisecond increments. |

The prompt type is the part before `.generate`. ElevenLabs maps `wav` to `wav_44100` and `mp3` to `mp3_44100_128`. Keep multiple takes as separate files.

An ordered `inputs` list can include `{role: reference_image, asset: station-wide}`, `start_image`, `end_image` and `reference_video` as appropriate. For Kling, use approved PNG or JPEG files of at least 300 pixels per side and up to 10 MB. Choose an aspect ratio and supported resolution instead of exact dimensions. A reference video must be an approved result from the same Kling account. CineYML rechecks its remote bytes. Expired or changed results stop the order. Imported clips remain available for local editing.

### Direct Kling commands

Use the managed `video.generate` route with `adapter: kling` and `model: kling-4.5-preview` for text-to-video or start/end frames. Choose `parameters: {resolution: 1080p}` or `480p` draft. The optional `prompt_mode` is `director` or, with provider entitlement, `precision`. Set `requirements.duration_seconds` to a whole number from 3 to 45. CineYML defaults to five seconds. Text-only jobs default to 16:9. Image jobs need one `start_image` and optionally an `end_image` (JPEG or PNG up to 30 MB each, at least 300 pixels per side, ratio 2:5 to 5:2). Describe sound in the prompt. Managed Kling requests append a supplied negative prompt on a new line beginning with `Avoid: `. Prompt languages are preserved.

```text
cineyml kling endpoints [--match TEXT] [--json]
cineyml kling api METHOD ROUTE [--query NAME=VALUE] [--id ID] [--account ACCOUNT] [--confirm ACCOUNT] [--data PATH] [--dry-run | --submit] [--collect ASSET] [--json]
cineyml kling app TOOL [--data PATH] [--dry-run | --submit] [--collect ASSET] [--json]
```

`endpoints` lists 85 method and route combinations from the [official developer reference](https://kling.ai/document-api/llms.txt) as reviewed on 24 December 2026. Filter by a case-sensitive substring with `--match`. This includes draft upgrades, image generation, motion control, video, audio, elements, voices, solutions, billing and task operations. The two request commands run inside a film project. Both **default to offline preview**. Use `--submit` for a single live request, including account reads. Write compact JSON with `--json`. Provider links and credentials are redacted. Account entitlements and actual costs depend on Kling.

- **Developer API** uses `CINEYML_KLING_DEFAULT_TOKEN` unless `--account studio` selects `CINEYML_KLING_STUDIO_TOKEN`. Copy a literal catalog path. Substitute `{id}` with `--id`. Repeat `--query` for query parameters. For POST use the documented JSON body in `--data`, a project-relative file or `-` for stdin. Default body is `{}`. Supply `{"$asset":"sky"}` in a Base64 input slot for approved bytes or `{"$prompt":"flight"}` in a text slot for the combined local prompt. Destructive delete and clear requests require `--confirm` with the account name.
- **App credits** use the signed-in [official Kling CLI](https://kling.ai/app/mcp/guide) on `PATH`. Log in separately. Use `account` for credits, `tool_list` for tools, `who_am_i` for available models or `query_tasks` with `{"id":"GENERATION_ID"}` for progress. Supported tools also include `text_to_image`, `image_to_image`, `text_to_video`, `image_to_video`, `omni_ref_video`, `draft_to_final_video`, `motion_control`, `motion_library_list`, `element_list`, `element_get`, `voice_list`, `text_to_audio` and `audio_edit`. Put supported option names and scalar values in `--data`. Use `inputs` for approved media. Check the live model and slot names before ordering. The app balance and developer balance are separate.
- **Direct requests** do not use the managed job ledger. Project-wide budgets block direct paid requests. Use `generate` for managed pricing, recovery and run records. Check task history after an uncertain submission. Repeating it can incur another charge. Invalid requests, unrecognized routes and unavailable tools fail with a nonzero exit code.
- **Collecting media** requires one completed task and one matching result. Add `--collect ASSET` to an explicit `GET /tasks` query with a single `task_ids` or `external_task_ids` value, a versioned GET query by ID or an app `query_tasks` request. The asset must already exist. For audio results with both formats, CineYML imports WAV. The new candidate remains unselected and unapproved.

```sh
cineyml kling endpoints --match /account
cineyml kling api POST /account/billing/balance --account studio --submit --json
cineyml kling api GET /tasks --account studio --query task_ids=123 --submit --json
cineyml kling api GET /tasks --account studio --query task_ids=123 --submit --collect sky --json
cineyml kling app who_am_i --submit --json
echo '{"model":"kling-video-v4_5_preview","duration":3,"resolution":"1080p","prompt":{"$prompt":"flight"},"inputs":[{"slot":"first_image","asset":"sky"}]}' | cineyml kling app image_to_video --data - --dry-run
```

### Reusable Kling elements

Under `elements` in `generation.yml`, bind an alias to an existing screenplay character or scene. Supply the front view first, followed by one to three other approved images. Where a budget applies, specify `element_pricing` on the image route.

```yaml
elements:
  - id: mara
    kind: character
    local_id: mara
    name: Mara
    description: Mara in a red scarf
    references: [mara-front, mara-side]
```

| Command | Behavior |
| --- | --- |
| `cineyml element list [--json]` | List local bindings for the active account. |
| `cineyml element show <alias> [--json]` | Resolve the local ID, account and external ID or pending run. |
| `cineyml element create <alias> [--dry-run] [--json]` | Create an element via the Kling image route. A real request can cost money. |
| `cineyml element delete <alias> --confirm <account>:<element-id> [--dry-run] [--json]` | Permanently delete the confirmed external element. Local screenplay, candidates and run history remain. |

Try `cineyml element list`, `cineyml element show mara` and `cineyml element create mara --dry-run`. Reuse an existing binding with `elements: [mara]` on the same account. For a revised element, use another alias. To check a deletion without sending it, replace the sample account and ID in `cineyml element delete mara --confirm studio:42 --dry-run`.

### Recovering a run

Each `generate` without `--dry-run` starts a new request. After an interruption inspect `cineyml run status run-example`, then use `cineyml run resume run-example` with the actual run ID. A `created` run interrupted before submission can finish without ordering. For `submitted` or `running` jobs, resume later. A `submission_unknown` run can retain its reservation if the provider cannot confirm acceptance. A lost synchronous ElevenLabs response may require manual reconciliation.

For `completed` results, inspect candidates before selection and approval. For `partially_completed` or `failed`, check retained results and costs before retrying. Uncertain submissions, partial results and failures exit with code 1. `run status` and `run costs` never submit jobs. The optional `keep_response: true` retains a limited response summary.

A budget of EUR 20 with EUR 12 spent and EUR 5 reserved leaves EUR 3. Each suborder needs a reliable `maximum` under a limit. An estimate alone is insufficient. A reported actual charge replaces the reservation once. An unresolved cost may keep funds reserved after media delivery. A currency without a limit is unrestricted. Local accounting cannot enforce a provider-side spending cap.

<a id="entwicklung"></a>
## Development

Use `dev` for changes. Install the package again after editing. [GitHub Actions](https://github.com/cdoehn/cineyml/actions/workflows/development.yml) checks Python 3.14, FFmpeg, Csound, the full test suite, packages, SpecRoad and both offline documents on pushes to `dev` and `main`. The [acceptance tests](tests/README.md) generate temporary media and simulate remote provider responses.

The tests also need `fonts-dejavu-core`, `bubblewrap`, `strace` and the Csound 7 executable on `PATH`. CI installs an independent OpenTimelineIO reader in a separate Python 3.13 environment for the interchange tests. The CineYML CLI itself runs on Python 3.14 and writes OTIO JSON without requiring that reader.

```bash
python -m pip install '.[dev]' 'uv==0.14.0'
reader="$(mktemp -d)/reader"
uv venv --python 3.13 "$reader"
uv pip install --python "$reader/bin/python" opentimelineio==0.18.1
export CINEYML_OTIO_READER="$reader/bin/python"
ruff format --check src tests tools example
ruff check src tests tools example
python -m unittest discover -s tests -v
```

The [native SpecRoad project](spec/specroad.json) is the source of truth. The [specification](spec/generated/CineYML.html) and [implementation plan](spec/generated/CineYML-Implementierungsplan.html) are German offline documents. Open them from the source distribution or download them together from the release. The [plan source](spec/spec/implementation-plans/SR-IPLAN-5T0GDQNMT2P47DQMRC8V8W6BEH.md) lists acceptance criteria, dependencies and the completed milestones through 2.3. See the [SpecRoad guide](spec/README.md) and [contributor instructions](AGENTS.md).

## Free music tools for the command line

Write the notes as text, listen to a draft and fit the cue to a scene before importing it. The following tools are free and open source. They work from a terminal on Ubuntu 26.04 LTS. The file-based examples work over SSH without a sound card or a desktop.

| Task | Ubuntu packages | How to use them |
| --- | --- | --- |
| Compose a theme | `abcmidi`, `abcm2ps` | [abc2midi](https://manpages.ubuntu.com/manpages/resolute/man1/abc2midi.1.html) turns ABC notation into MIDI. `midi2abc` goes the other way. `abcm2ps` prints a score to PostScript. |
| Arrange a backing track | `mma` | [MMA](https://manpages.ubuntu.com/manpages/resolute/man1/mma.1.html) creates MIDI accompaniment from chords, a groove and a tempo. |
| Prepare sheet music | `lilypond` | `lilypond` turns a text score into printable music. Include a MIDI block to audition it. |
| Check note timing | `midicsv` | [midicsv](https://manpages.ubuntu.com/manpages/resolute/man1/midicsv.1.html) exposes note events, velocity and tempo as CSV. `csvmidi` writes the edited events back to MIDI. |
| Record or route MIDI | `midish`, `alsa-utils` | `midish` sequences and filters MIDI. `aconnect`, `arecordmidi` and `aplaymidi` use ALSA MIDI ports when available. |
| Render MIDI to audio | `fluidsynth`, `timgm6mb-soundfont`, `timidity` | [FluidSynth](https://manpages.ubuntu.com/manpages/resolute/man1/fluidsynth.1.html) plays MIDI through an instrument bank called a SoundFont. The example uses [TimGM6mb](https://packages.ubuntu.com/resolute/all/timgm6mb-soundfont/filelist). `timidity` is a second MIDI renderer. |
| Use tracker music | `openmpt123` | Listen to or render tracker modules such as MOD, XM and IT from a shell. |
| Fit a cue to a shot | `rubberband-cli`, `soundstretch` | `rubberband` adjusts duration or pitch. `soundstretch` can change tempo, pitch or playback rate. |
| Edit and mix | `sox`, `ecasound` | Use `sox` to trim, fade or combine takes. `ecasound` processes multiple tracks and effect chains. |
| Share a listening copy | `flac`, `lame`, `vorbis-tools` | Use `flac` for lossless audio, `lame` for MP3 or `oggenc` for Ogg Vorbis. Keep the WAV for editing. |

For a custom synthesizer or a recurring motif, see [local Csound synthesis](#local-csound-synthesis). CineYML can run Csound 7 as a production job. The tools above run independently. You can install just the packages you need or the whole set.

```bash
sudo apt install --no-install-recommends \
  abcmidi abcm2ps mma lilypond midicsv midish fluidsynth timgm6mb-soundfont \
  timidity openmpt123 rubberband-cli soundstretch ecasound sox alsa-utils \
  flac lame vorbis-tools
```

### Write a ten-second cue

Run this in Bash. It writes four bars in D minor to a fresh temporary directory. MIDI stores performance instructions. FluidSynth supplies the sound, including the release of the final note. Rubber Band then fits the whole recording to ten seconds.

```bash
score=$(mktemp -d)
cat > "$score/cue.abc" <<'ABC'
X:1
T:Last platform
M:4/4
L:1/8
Q:1/4=100
K:Dm
D2 A2 d2 e2 | f2 e2 d4 | A2 G2 F2 E2 | D4 z4 |]
ABC
abc2midi "$score/cue.abc" -o "$score/cue.mid"
fluidsynth -ni -r 48000 -T wav -F "$score/cue.wav" \
  /usr/share/sounds/sf2/TimGM6mb.sf2 "$score/cue.mid"
rubberband --duration 10 "$score/cue.wav" "$score/cue-10s.wav"
soxi "$score/cue-10s.wav"
echo "$score"
```

Check the `soxi` report for two channels and 480,000 samples per channel at 48 kHz. Listen to the ending and check that the accents still line up with the picture. To change only the notes, edit `cue.abc` and render it again. Keep each take under a new filename.

### Add an accompaniment

In the same shell, create a four-bar backing track and inspect the first few MIDI events. The chord names in this example are instructions to the arranger. To find the beat or pitch in an existing recording, use the [audio analysis tools](#find-beats-and-estimate-notes).

```bash
cat > "$score/bed.mma" <<'MMA'
Tempo 100
Groove Swing
1 Dm
2 Gm
3 A7
4 Dm
MMA
mma -f "$score/bed.mid" "$score/bed.mma"
midicsv "$score/bed.mid" "$score/bed.csv"
head "$score/bed.csv"
```

To hear the accompaniment, repeat the FluidSynth command with `bed.mid` as input and `bed.wav` as output. Mix the parts before applying a final duration change so they stay in sync.

For a CineYML project, declare a music asset such as `platform-theme` in the [asset manifest](#assets-and-approvals). From the project directory, import the rendered file with `cineyml asset import platform-theme "$score/cue-10s.wav"`. Review the candidate before selection and approval. Keep the text score in version control and rendered takes out of Git.

## Audio analysis

Start with **FFmpeg** for loudness and silence, **aubio** for the timing of sudden sounds, and **Vamp** for a text spectrum with timestamps. These tools run locally without a desktop session. The examples below use Ubuntu 26.04 LTS and work with a film clip or a separate recording.

| Editing question | First tool | What to look for |
| --- | --- | --- |
| Where does a bang or a cut in the sound occur? | `aubioonset`, then FFmpeg `astats` | A sudden rise in a short window, followed by a peak |
| When does dialogue get too quiet? | FFmpeg `ebur128` and `silencedetect` | A dip in momentary loudness or a sustained interval below a threshold |
| Is the bright sound hiss, a cymbal or a sibilant? | FFmpeg `aspectralstats` and a high-pass measurement | High-frequency energy, its duration and its relationship to speech |
| Which frequencies dominate at a given moment? | `vamp-simple-host` or SoX | Power by time and frequency, or a list of frequency and power pairs |
| Where can I cut to the music? | `aubiotrack`, `bpm`, `aubiopitch` | Beat positions, tempo and a prominent pitch |
| Which take is this? | `ffprobe`, `mediainfo`, `fpcalc` | Stream details and an acoustic fingerprint |

### Source measurements in CineYML

```text
cineyml inspect sound AUDIO [--window-ms N] [--silence-db DB] [--json]
cineyml inspect sync VIDEO AUDIO [--window-ms N] [--silence-db DB] [--json]
```

Use local files relative to the project. The audio argument can be a video with sound. Use the same path twice for a clip with its original sound. The analysis uses the first audio stream decoded at 48 kHz stereo. NumPy measures non-overlapping windows of 50 ms by default. Choose 10–1000 ms with `--window-ms`. The quiet threshold defaults to −60 dBFS and accepts integers from −119 to 0 with `--silence-db`. The two commands print text or compact JSON with `--json`. Neither writes media.

`sound` reports RMS and peak dBFS, right minus left in dB, dominant frequency and the spectral energy fractions below 200 Hz and from 6 kHz. A positive channel difference means the right channel is louder. The level floor is −120 dBFS. An attack marks a rise of at least 10 dB between adjacent windows that ends above the quiet threshold. An attack within the first window cannot be detected this way.

`sync` uses OpenCV to compare mean luma jumps of 35 or more levels with the nearest attack. Both sources start at time zero. Timing uses nominal video fps and audio window starts, so offsets are approximate. Positive `offset_ms` means the sound comes later. No detected attack gives a null offset. A camera cut can resemble a flash. Review the event before adjusting a cue.

### Choose the right source

Inside a CineYML project, run the built-in command on a project-relative directory of WAV files.

```bash
cineyml audio analyze assets/media/sounds
```

This reports duration, integrated loudness in LUFS and sample peak in dBFS for each WAV directly in the directory. For an event timeline, use the commands below. Run `cineyml audio export --cut main` to create [synchronized WAV files](#layers-sound-and-stems). Analyse a dialogue or music stem to isolate one source. Choose `mix.wav` in the printed directory to check what the audience hears.

### Install the command-line tools

The following Ubuntu packages cover the walkthrough below. Skip installation if they are already available. For the built-in command above, follow the [CineYML installation guide](#installation).

```bash
sudo apt install --no-install-recommends ffmpeg sox aubio-tools vamp-examples bpm-tools bs1770gain
```

### Prepare a working copy

Run the following examples in the same Bash session. Replace `clip.mp4` with a local MP4 or WAV file. Inspect the audio streams first. The selector `0:a:0` means the first audio stream in the first input. For another language track, change the selector, for example to `0:a:1`.

```bash
export LC_ALL=C
input="$PWD/clip.mp4"
stream=0:a:0
work=$(mktemp -d)
echo "$work"
ffprobe -v error -select_streams a \
  -show_entries stream=index,codec_name,start_time,duration,sample_rate,channels,channel_layout \
  -of json "$input"
mono="$work/analysis.wav"
ffmpeg -nostdin -v error -n -i "$input" -map "$stream" -vn \
  -ac 1 -ar 48000 -c:a pcm_s16le "$mono"
```

The new directory holds the reports and a 48 kHz mono copy. Mixing to mono can cancel out-of-phase signals. Keep the original channels for loudness and final peak measurements. If an event disappears in mono, check the channels separately.

### Find impacts and sudden changes

```bash
aubioonset "$mono" > "$work/onsets.txt"
ffmpeg -nostdin -v error -i "$mono" \
  -af 'asetnsamples=n=480:p=0,astats=metadata=1:reset=1:measure_perchannel=none:measure_overall=Peak_level+RMS_level,ametadata=mode=print:file=-' \
  -f null - > "$work/peaks.txt"
head "$work/onsets.txt"
```

`aubioonset` lists candidate times in seconds. In `peaks.txt`, `pts_time` starts a 10 ms window. Compare its peak and RMS level with nearby windows. A sharp increase can be a door slam, a drum hit or the start of a word. Listen around the candidate before cutting.

For example, a test tone starting at 0.300 s produced an aubio onset near 0.293 s. The peak report showed the rise at 0.300 s. At 25 fps, a 10 ms window spans one quarter of a frame.

### Measure loudness and quiet intervals

```bash
ffmpeg -nostdin -hide_banner -nostats -i "$input" -map "$stream" \
  -af 'ebur128=peak=true' -f null - 2> "$work/summary.txt"
ffmpeg -nostdin -v error -i "$input" -map "$stream" \
  -af 'ebur128=metadata=1,ametadata=mode=print:key=lavfi.r128.M:file=-' \
  -f null - > "$work/loudness.txt"
ffmpeg -nostdin -hide_banner -nostats -i "$input" -map "$stream" \
  -af 'silencedetect=noise=-40dB:duration=0.25' -f null - 2> "$work/silence.txt"
grep 'silence_' "$work/silence.txt" || true
```

- `summary.txt` contains the integrated programme loudness, loudness range and true peak. True peak estimates inter-sample peaks. CineYML's WAV summary reports sample peak.
- `loudness.txt` reports momentary loudness every 100 ms using a 400 ms window. Use it for changes in perceived level. A brief transient is easier to locate in `peaks.txt`.
- `silence.txt` lists the start, end and duration of quiet intervals. The example uses −40 dB for at least 0.25 seconds. Adjust both settings to the room tone. An empty match list is valid.

### Read the spectrum as text

```bash
export VAMP_PATH="/usr/lib/x86_64-linux-gnu/vamp:/usr/lib/vamp"
vamp-simple-host -l
vamp-simple-host vamp-example-plugins:powerspectrum "$mono" \
  > "$work/spectrum.txt" 2> "$work/spectrum-settings.txt"
sox "$mono" -n stat -freq 2> "$work/frequencies.txt"
```

For **Vamp**, each row starts with a timestamp in seconds followed by power values in ascending frequency order. Check the block size and step size in `spectrum-settings.txt`. With a 1,024-sample block at 48 kHz, bin 0 is DC and bin 32 is 1,500 Hz. The spacing is `48000 / 1024 = 46.875 Hz`. A step of 512 samples yields a new row roughly every 10.7 ms.

For **SoX**, `stat -freq` prints frequency in Hz and power in successive 4,096-sample blocks, followed by summary statistics on stderr. These are linear spectral values. Use the loudness report for LUFS.

For long films, extract a short passage first. A full text spectrum can be much larger than the audio file.

### Investigate hiss and sibilance

```bash
ffmpeg -nostdin -v error -i "$mono" \
  -af 'aspectralstats=measure=centroid+flatness+rolloff,ametadata=mode=print:file=-' \
  -f null - > "$work/brightness.txt"
ffmpeg -nostdin -v error -i "$mono" \
  -af 'highpass=f=5000,asetnsamples=n=2400:p=0,astats=metadata=1:reset=1,ametadata=mode=print:key=lavfi.astats.Overall.RMS_level:file=-' \
  -f null - > "$work/high-band.txt"
```

The first report tracks the spectral centre of gravity, flatness and roll-off. The second measures the signal after a 5 kHz high-pass filter in 50 ms windows. Compare passages with and without speech. A continuous elevated noise floor suggests hiss. Short bright bursts aligned with words can indicate sibilance. Wind, cymbals and effects can produce similar readings.

### Find beats and estimate notes

```bash
aubiotrack "$mono" > "$work/beats.txt"
aubiopitch -u Hz "$mono" > "$work/pitch.txt"
aubionotes "$mono" > "$work/notes.txt"
```

`aubiotrack` returns beat times. `aubiopitch` estimates a prominent pitch, and `aubionotes` suggests note events. A clip with no clear pulse can yield an empty beat list. A solo instrument or isolated voice is easier to analyse than a full mix.

**Can these tools identify chords?** A dominant pitch alone cannot identify a chord. For automatic chord estimates, [Chordino](https://isophonics.net/nnls-chroma) is a dedicated Vamp plugin. It is absent from the Ubuntu 26.04 package selection used here. The commands above make no claim to recognise chord progressions.

### Transfer a cue to the edit

The WAV copy starts at zero. For an untrimmed clip with aligned picture and sound, a cue at 2.37 s belongs to zero-based frame `floor(2.37 × 25) = 59` at 25 fps. Use the actual frame rate, including fractions such as `24000/1001`. Account for stream offsets, trims, speed changes, overlaps and repeated shots. Measuring the exported mix directly is the simplest way to get final cut times.

When recording a cue, keep the source or cut ID, measured time, frame rate, frame number and the observation. Mark the interpretation separately, for example “peak at 2.37 s, possible door slam, needs listening check”.

### More Ubuntu CLI packages

| Packages | Useful commands and purpose |
| --- | --- |
| `mediainfo`, `audiofile-tools`, `sndfile-programs` | `mediainfo`, `sfinfo`, `sndfile-info` and `sndfile-cmp` inspect tracks or compare files. |
| `vamp-examples`, `rubberband-vamp`, `cava` | `vamp-simple-host` runs spectral, onset and timing plugins. `cava` provides a live terminal spectrum. |
| `aubio-tools`, `bpm-tools`, `speech-tools`, `sphinxbase-utils` | `aubioquiet`, `aubiomfcc`, `bpm`, `pda`, `sig2fv` and `sphinx_pitch` cover segmentation, tempo and speech features. |
| `bs1770gain`, `loudgain`, `rsgain`, `mp3gain` | Measure loudness and compare tracks. `bs1770gain recording.wav` prints a report. |
| `libchromaprint-tools`, `shntool` | `fpcalc` creates a local acoustic fingerprint. `shninfo` and `shncmp` help inspect PCM audio. |
| `sox`, `libsox-fmt-opus`, `sndfile-tools` | `soxi` inspects audio. `sndfile-spectrogram` and `sndfile-waveform` can export images from the command line. |
| `flac`, `wavpack`, `opus-tools`, `vorbis-tools`, `oggz-tools` | `metaflac`, `wvunpack`, `opusinfo`, `ogginfo` and `oggz-validate` inspect format-specific details. |
| `mp3guessenc`, `mp3val`, `mp3check` | Identify MPEG encoding characteristics and check stream integrity. |

Run gain, repair, tagging and conversion tools in read-only mode or work on a copy. Some options rewrite audio or metadata. Keep analysis files outside the versioned film sources.

See the [FFmpeg audio filter reference](https://ffmpeg.org/ffmpeg-filters.html), [Ubuntu Vamp host manual](https://manpages.ubuntu.com/manpages/resolute/man1/vamp-simple-host.1.html) and [aubio onset manual](https://aubio.org/manpages/latest/aubioonset.1.html) for detailed options.

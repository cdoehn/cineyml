# ![CineYML](docs/branding/cineyml-lichtband.jpg)

[![Version 3.3.0](https://img.shields.io/badge/Release-3.3.0-176253)](https://github.com/cdoehn/cineyml/releases/tag/v3.3.0)
[![Checks on main](https://github.com/cdoehn/cineyml/actions/workflows/development.yml/badge.svg?branch=main&event=push)](https://github.com/cdoehn/cineyml/actions/workflows/development.yml?query=branch%3Amain)
[![Checks on dev](https://github.com/cdoehn/cineyml/actions/workflows/development.yml/badge.svg?branch=dev&event=push)](https://github.com/cdoehn/cineyml/actions/workflows/development.yml?query=branch%3Adev)
[![Python 3.14](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Ubuntu 26.04 LTS](https://img.shields.io/badge/Ubuntu-26.04%20LTS-E95420?logo=ubuntu&logoColor=white)](#installation)
[![FFmpeg 8.0.1](https://img.shields.io/badge/FFmpeg-8.0.1-237A34?logo=ffmpeg&logoColor=white)](#command-reference)
[![SpecRoad 1.2.1](https://img.shields.io/badge/SpecRoad-1.2.1-5937A4)](spec/README.md)

**CineYML is designed for making films with AI coding agents such as Codex and Claude Code.**

Tell your agent, “Move the close-up before the wide shot and keep the original audio.” The agent edits the YAML project and runs the CLI. CineYML checks the cut and renders it locally with FFmpeg. Use another agent or edit and run everything yourself. CineYML never starts an agent or calls ChatGPT image generation.

**New in 3.3.0** · [Annotate original media](#source-notes-and-generation-records), [recover a take’s prompt and inputs](#recover-the-inputs-behind-a-take) and [export a smaller reading copy](#read-the-film-offline). The new metadata is optional in format 2.0.

Store media by content on SSH servers, restore complete source archives, use account-independent film subjects with Kling Elements, animate Blender, POV-Ray and Csound with shared keyframes, compare picture and sound events, and control effects, checks and preview encoding. See [every command and subcommand](#all-commands-at-a-glance).

[Installation](#installation) · [SSH storage](#your-first-media-library) · [Source archives](#archive-and-restore-a-film) · [Offline concept](#read-the-film-offline) · [Film subjects](#film-subjects-and-kling-elements) · [Local programs and keyframes](#local-programs-and-keyframes) · [Postproduction](#effects-mastering-and-quick-previews) · [First film](#first-film) · [Command reference](#command-reference) · [Cuts and approvals](#cuts-and-approvals) · [Production](#production) · [Development](#development) · [Music tools](#free-music-tools-for-the-command-line) · [Audio analysis](#audio-analysis)

## Installation

### Ubuntu archive

On Ubuntu 26.04 LTS (amd64), install the CLI from the [signed CineYML archive](https://cdoehn.github.io/cineyml/). The package installs the command at `/usr/bin/cineyml`. Run this once in Bash with curl and sudo. The keyring belongs to this APT source only. The command checks its SHA-256 digest and pins CineYML’s dedicated signing subkey.

```bash
(set -eu
repo=https://cdoehn.github.io/cineyml
key=$(mktemp)
trap 'rm -f "$key"' EXIT
curl -fsSL "$repo/cineyml-archive-keyring.gpg" -o "$key"
echo '88a2f3c0960dfbd0b5bf42eb1bf70b8e479b9f92d215e9d939142a723615bcff  '"$key" | sha256sum --check
sudo install -d -m 0755 /etc/apt/keyrings
sudo install -m 0644 "$key" /etc/apt/keyrings/cineyml.gpg
sudo tee /etc/apt/sources.list.d/cineyml.sources >/dev/null <<'EOF'
Types: deb
URIs: https://cdoehn.github.io/cineyml/
Suites: resolute
Components: main
Architectures: amd64
Signed-By: /etc/apt/keyrings/cineyml.gpg 9AC74230987208432DABDA1CD9500D5311DAAAA4!
EOF
sudo apt update
sudo apt install cineyml
/usr/bin/cineyml --version)
```

Use `sudo apt update && sudo apt install --only-upgrade cineyml` to update. Check `type -a cineyml` if an existing virtual environment takes precedence. Remove the package with `sudo apt remove cineyml`. To stop receiving updates, remove only `/etc/apt/sources.list.d/cineyml.sources` and `/etc/apt/keyrings/cineyml.gpg`. Film projects and media stay in place.

The [archive workflow](.github/workflows/ubuntu-archive.yml) packages the latest stable release after comparing its wheel to the published checksums and tagged Python code. The first archive is built from the packaging tag `v3.0.0-apt.1` for the published `v3.0.0` wheel. Future stable releases trigger the same verification, signed installation test and Pages deployment. APT configuration and optional renderers are independent of film migration.

### Virtual environment

The supported environment is Ubuntu 26.04 LTS with its Python 3.14.x and FFmpeg packages. The latter provide both `ffmpeg` and `ffprobe`. Use an isolated environment.

```bash
sudo apt update
sudo apt install openssh-client git python3.14-venv ffmpeg
git clone --branch v3.3.0 --depth 1 https://github.com/cdoehn/cineyml.git
cd cineyml
/usr/bin/python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install .
cineyml --version
cineyml doctor
```

In a new shell, reactivate the environment with `source .venv/bin/activate` from the repository root. To install just the CLI, download the wheel and `SHA256SUMS` from the [release](https://github.com/cdoehn/cineyml/releases/tag/v3.3.0) into an empty folder. With a Python 3.14 environment active, verify and install it.

```bash
sha256sum --check --ignore-missing SHA256SUMS
python -m pip install ./cineyml-3.3.0-py3-none-any.whl
cineyml doctor --json
```

The source distribution `cineyml-3.3.0.tar.gz` also includes recipes, tests and the SpecRoad project. The Python package depends on `ruamel.yaml`. Once installed, the editor works offline. Optional media generation has separate dependencies.

## Your first media library

CineYML 3 creates films in **project format 2.0**. Git stores the edit, decisions, metadata and source programs. One or more SSH libraries hold the original bytes. The film only needs the ID and SHA-256 of each object. Two names for the same bytes can share one object. You can clone the film and choose an entirely different server carrying those hashes.

Use a Linux account with Python 3.12 or newer on the storage host. Check its SSH host key independently and set up public-key login, preferably with a passphrase-protected key loaded into `ssh-agent`. The client uses batch mode and strict host-key checking. For storage on the same machine, configure SSH to `localhost` and substitute that for `studio` below. The SSH login defaults to your OpenSSH user, normally your local username. Override it with `--user` and optionally `--port`. The remote helper runs through SSH without a resident CineYML service or administrator rights.

```bash
ssh -o BatchMode=yes studio python3 --version
cineyml server setup studio
cineyml server doctor studio
cineyml init ../encounter
cd ../encounter
cineyml media import ../take.mp4 --id take
echo 'heading: Cave' | cineyml edit set scene cave --file -
echo '{scene: cave, source: {media: take}}' | cineyml edit set shot pass --file -
cineyml render --preview --dry-run --json
cineyml render --preview
```

Setup registers `studio/home` under `~/.local/share/cineyml/media` on the host. A missing writable target stops initialization and prints the setup command. Keep connection settings in the private `$XDG_CONFIG_HOME/cineyml/config.yml` (default `~/.config/cineyml/config.yml`). Film documents cannot authorize SSH hosts. Use `server attach`, `detach` and `prefer` in the film to adjust its private selection. Use `server list` for offline settings and `server status` for live capacity.

### Additional disks, copies and exports

```bash
cineyml volume add studio ssd /mnt/ssd/film --mount /mnt/ssd --reserve-bytes 1073741824
cineyml volume doctor studio/ssd
cineyml media placement set studio/ssd studio/home
cineyml media import reel.mov --from-inbox studio --id reel
cineyml media import scans/plan.pdf --from-volume studio/ssd --id plan
cineyml media collect --cut main --scene cave --dry-run
cineyml media collect --all
cineyml media verify --all
cineyml media replicate --all --to studio/ssd
cineyml media export take --to ../exports
```

Use a dedicated directory and specify the mount point for removable media. The volume identity and expected mount protect against writing to a missing drive. Choose `--read-only` for an existing archive. New writes try eligible targets in order and can fall back if one is full or offline. Use `--only-volume` to forbid fallback. Import also supports `--server HOST --setup`. An asset import registers a candidate without approving it. Export writes the original bytes to `ID.ext` and refuses collisions by default. Keep enough **local** space for the working cache, temporary files and outputs. A second SSH volume supplies space for originals. It cannot provide working space to FFmpeg on a full workstation by itself.

Use `media show take` to inspect the portable record and `media find --sha256 HASH` to list matching IDs. Collection populates a disposable cache. Verification checks the remote bytes. With `--all`, collection, verification and replication include older IDs held only in cut approvals. Export can stream to its destination without filling the project cache. Set `CINEYML_SCRATCH` to an existing absolute directory outside the film to place the working media cache, temporary imports from a volume or Kling and the lossless section cache on another disk. For example, `CINEYML_SCRATCH=/mnt/ssd/work cineyml render --preview --cache` uses that disk for temporary media. The output folder still needs space for the result. The private cache directory must be owned by your account and inaccessible to other users. Replication copies objects to another destination without editing the timeline. Use `media publish output/film.mp4` to retry an output upload independently of rendering. Outputs never become source assets through publication.

To collect existing Kling results, register the official app CLI or an API account privately. For example, run `cineyml media source add shots --via app`, then `cineyml media import --from-source shots --task 123 --all-results --submit`. Use `--result 2` for a single result. Use the actual task ID. Here `--submit` permits retrieval only. If the destination has FFprobe with the `fd:` protocol, the client relays the download directly to SSH in blocks of at most 1 MiB. Only a complete, verified transfer is published. Credentials and signed URLs stay on the client. A Python-only server uses a temporary client file on the scratch disk. App history can be incomplete. An expired result may require fresh access from the provider. Once imported, the film uses the archived bytes independently of the provider.

### Copy a film to a second server

With `studio` already registered, run the following in a film. Verify the SSH host key of `backup` first. The replication target is explicit, so a full backup disk causes an error instead of writing to another disk. The last command reports the verified copies for every media ID. Check that `backup/home` appears for each one before taking the primary offline.

```sh
cineyml server setup backup
cineyml server attach backup
cineyml media replicate --all --to backup/home
cineyml server prefer backup
cineyml media verify --all --json
```

On another workstation, clone the versioned film and register the same storage under your own SSH alias. For a home library, run `cineyml server setup archive` where `archive` points to the second server and the same SSH user. Then run `cineyml media collect --cut main` for the working cut or `cineyml media collect --all` for the entire film. Verify with `cineyml validate --full`. A separate volume also works if it contains the same hashes. No edits to the film are required. Server preference controls lookup and placement. Replicate again after adding new originals.

### Migrate a 1.1 film

Back up the complete project including media. Keep the old source files and the private `.cineyml/migration.yml` journal until you have checked the new film. Run these commands in the old project with a registered library.

```bash
cineyml migrate --dry-run --json
cineyml migrate --apply
cineyml validate --full
cineyml media verify --all
```

Review the inventory before applying it. The migration includes alternate cuts, frozen approvals, candidates and references. Use `cineyml migrate --resume` after an interrupted transfer or `cineyml migrate --rollback` to restore the previous project documents. Rollback leaves stored objects in place. Keep your review of the migrated cut separate from accepting a new cut. The bundled station recipes deliberately create format 1.1 films so you can practice this migration.

### Archive and restore a film

```bash
cineyml package create ../encounter.cineyml.zip --dry-run --json
cineyml package create ../encounter.cineyml.zip
cineyml package inspect ../encounter.cineyml.zip --verify --json
cineyml package import ../encounter.cineyml.zip --to ../restored
cineyml --project ../restored validate --full
```

Create a **new archive outside the film**. ZIP64 stores the source inventory, project documents, approvals, recorded takes and every registered original, including unused alternatives and attachments. A shared hash is stored once. The inventory records sizes and SHA-256 values. Project notes and source programs such as Markdown, plain text, Csound and subtitles can travel with the film. Register other attachments using `media import`. Outputs, previews, local caches, the Git history and private workstation configuration stay behind.

The archive contains unencrypted source material. Review its inventory before sharing it and keep secrets out of film text. Import requires a new directory and a writable registered library. Add `--only-volume studio/ssd` to restrict the destination. Import checks names, membership, sizes and hashes before publishing a project. Repeat `cineyml deliver create main` for a restored approved main cut, using the same profile and tools as the original. Compare decoded frames and PCM when verifying a master. Container metadata can change between builds.

See [Film subjects and Kling Elements](#film-subjects-and-kling-elements) to reuse a character or setting across shots and keep account IDs private.

## Source notes and generation records

A click at 1.235 seconds belongs to the original recording. A cut comment belongs to an occurrence in the edit. Use `media note` for the first and [review the rendered film](#review-the-rendered-film) for the second. Source notes follow the media ID through trims, repeated uses and new approvals. Even two IDs with identical bytes have separate notes.

In a format 2.0 project, these commands read and write the Git-tracked asset manifest (normally `assets/manifest.yml`). The optional maps `media_notes` and `media_origins` are keyed by media ID. Your media servers keep the original bytes. You can edit the text offline. Existing projects need no conversion. Run the following in a project with an imported video called `arrival`, at least four seconds long with sound, and an image called `wardrobe`.

```bash
cineyml media note add arrival click --file - <<'YAML'
text: Check the two clicks in the original soundtrack.
scope: audio
timestamps: [1.235, 3.712]
category: sound
priority: high
tags: [cleanup]
YAML
cineyml media note add arrival strap --file - <<'YAML'
text: Keep the bag on this shoulder.
scope: picture
frame: 2
references:
  - {kind: image, media: wardrobe, purpose: Match the bag position}
YAML
cineyml media note list --media arrival --frame 2
cineyml media note search --scope audio --time 1.235 --status open --tag cleanup --text click --json
cineyml media note show arrival strap --json
cineyml media note backlinks wardrobe
echo 'author: Editor' | cineyml media note update arrival click --file -
cineyml media note resolve arrival click
cineyml media note reopen arrival click
cineyml media note remove arrival strap --dry-run
```

Choose a unique note ID per source. Only `text` is required in the mapping. Scope defaults to `whole`. A `picture` note needs an image or video. An `audio` note can cover a recording or a video's soundtrack. Omit the position to cover the full source, including arbitrary files. Use at most one position field.

| Position | Meaning on the original |
|---|---|
| `frame: 2` or `frames: [2, 8]` | Zero-based video frames |
| `timestamp: 1.235` or `timestamps: [1.235, 3.712]` | Source seconds, independent of the edit frame rate |
| `range: {start: 1.2, end: 2.5}` | Seconds, including the start and excluding the end |
| `range: {unit: frames, start: 2, end: 8}` | Source frames 2 through 7 |

Updates preserve unspecified fields. A new position replaces the previous position. Set an optional field to YAML `null` to clear it. Use [references](#reference-material-across-story-levels) to compare sources. Give each a purpose. `backlinks` follows a single hop. `list`, `search` and `backlinks` combine filters, including `--category` and `--priority`. Position queries include full-source notes on eligible timed media. Choose `--time` or `--frame` per query. Status defaults to `open`.

### Recover the inputs behind a take

CineYML records each managed result separately, with its zero-based result index, original prompt, negative prompt, effective text when known, model, settings and ordered inputs. Changing the live prompt or approval later leaves this snapshot intact. Keep review links and proposed references separate from actual inputs.

For an external result, save known fields in a project file such as `origin.yml`. Use `inputs: []` for a known empty list. Omit unknown fields. Each input can carry a role or purpose, a frame or timecode, start and end seconds, a normalized crop (`rect: [x, y, width, height]`), a sheet, a revision and a view. CineYML fills known checksums from the dictionary. Avoid secrets, URLs and machine paths.

```yaml
provider: local-studio
model: sky
version: "1"
prompt: The traveller enters the station in the rain.
negative_text: Crowds
settings: {seed: 47, width: 1920, height: 1080}
inputs:
  - {media: wardrobe, role: reference_image, purpose: Bag and coat}
```

```bash
cineyml media origin attach arrival --file origin.yml --dry-run
cineyml media origin attach arrival --file origin.yml
echo 'origin: true' | cineyml media note update arrival strap --file -
cineyml media origin show arrival --json
cineyml media origin inputs arrival --json
cineyml media origin results wardrobe
cineyml media origin draft arrival --json > new-draft.json
```

For a past managed job, use `cineyml media origin attach MEDIA --run RUN_ID` in place of `--file`. This checks the saved run against the actual candidate and digest. Only manual records can be replaced with `--replace`. Inspect `partial`, `unknown`, `missing_media` and `unverified_inputs` before reuse. A draft is editable input data without the old run identity. None of these commands submits a generation request or spends credits. Repeating a model request cannot guarantee identical output.

All note and origin commands support `--json`. Add `--dry-run` to preview a write. Use `--file -` for standard input. Duplicate IDs, unknown note targets, invalid source ranges and incompatible scopes fail with exit 1 and leave the manifest unchanged. A missing historical input remains visible as a gap in the record.


## Read the film offline

Export a concept while the film is still in development. The reading copy includes the film idea, acts, sequences, **all screenplay scenes**, action, dialogue and beats. Its edit section lists shots in playback order, with timecodes and durations where available. A scene can have no shot yet. Click a scene still to jump to the edit. The film bible groups people, locations, costumes, vehicles and props with their states. Prompts, assets, production notes and sound references show how the material fits together.

```bash
cineyml concept export --html --dry-run --json
cineyml concept export --html
cineyml concept export --html --layout desktop
cineyml concept export --html --layout mobile --audio-seconds 3
cineyml concept export --html --cut main --audio-seconds 3 --output output/main-concept.html --json
cineyml concept export --html --no-audio --output output/silent.html
```

Choose a reading layout for each export. The three default filenames let you keep all three copies in the film's output folder.

| Layout | Default file | Reading experience |
|---|---|---|
| `--layout auto` (default) | `concept.html` | Adapts to the window. Wide screens show a horizontal contents bar. Narrow screens use the phone view. |
| `--layout desktop` | `concept-desktop.html` | On wide screens, a section index stays beside the film and related images sit together. The page also fits a narrow window. |
| `--layout mobile` | `concept-mobile.html` | A single column with large touch targets, including in landscape orientation and on larger screens. |

Copy just the chosen HTML file to your phone and open it in a browser. Layout changes keep the same scenes, links, images, sound excerpts and source notes. Use `--no-audio` for a smaller copy. Override the destination with `--output`. Add `--dry-run --json` to see the layout, target path and counts for `media` and `notes` without fetching media or creating a file.

Open `output/concept.html` in a browser. The single file works offline. Videos appear as stills, including explicit source frames where selected. Audio controls play embedded excerpts on demand. A short source ends at its natural length. Longer recordings stop after five seconds by default. Choose a cap from 1 through 10 seconds with `--audio-seconds`, or omit all audio with `--no-audio`. Use `--cut` to focus the edit on one working cut. Shared screenplay and bible references remain in scope. The default includes every working cut. Existing destinations are protected. Choose a fresh name inside the output folder for a new revision.

The reader includes current selections, sources used in the chosen cuts, explicit references and one level of actual generation inputs. If a selected draft differs from the take in the cut, both are labelled. Source notes and original generation details appear with the relevant media. Repeated previews share the same data. An excluded note target appears only as its ID and purpose. Unused alternatives and superseded sheet revisions contribute no hidden previews or notes.

Treat the HTML as **private material**. The report lists any unavailable previews. Arbitrary attachments are described by name and type. The export never creates a new generation task, embeds video, publishes a master or changes approvals. The [source archive](#archive-and-restore-a-film) is the separate backup for reproducing a film.


## Character sheets

A traveller changes coats. The face stays the same, and a close-up needs just the right hand. Give the character independent studies in its bible entry. Use existing library IDs and the [reference syntax](#reference-material-across-story-levels). The following example assumes a prop with ID `satchel` and the media listed below.

```yaml
entries:
  - id: traveller
    kind: character
    description: A courier returning from the coast
    character_sheets:
      - id: body
        media: coat-turnaround
        height: 178
        unit: cm
        measured: true
        landmarks: {head: 0.06, sole: 0.94, ground: 0.95}
        props: [{entry: satchel, side: left, ratio: 0.24, measured: false}]
      - id: identity
        focus: face
        media: head-plate
        views:
          front: {rect: [0, 0, 0.25, 1]}
          right_profile:
            facing: left
            rect: [0.25, 0, 0.25, 1]
            references: [{kind: frame, media: actor-turn, frame: 48}]
          back: {rect: [0.5, 0, 0.25, 1]}
          left_profile: {rect: [0.75, 0, 0.25, 1]}
      - id: hand
        focus: hand
        side: right
        panels: [palm, back]
        views:
          palm: {media: palm-close}
          back: {media: knuckles}
    states:
      wet:
        character_sheets:
          - {id: body, media: coat-wet}
  - {id: satchel, kind: prop, description: Canvas bag on the left hip}
```

`full_body` is the default focus. It and `face` default to front, right profile, back and left profile. Name extra panels or declare a custom focus such as `forearm` with its own panels. Anatomical side belongs to the character. Record gaze or camera direction separately in `facing`. CineYML never mirrors the opposite side. A panel image takes precedence over the composite. Its `rect` on a composite is normalized left, top, width and height from the top left. Supply that rectangle for a single-panel prompt or private single-panel export. For an asset, use `asset` and optionally `candidate` in place of `media`. Use `costume: {entry: coat, state: wet}` for an existing costume entry.

An inline sheet starts as revision 1. `sheet set` appends a numbered draft. Mapping fields in the patch replace their earlier values. Use null to remove an optional field. Each sheet owns its `revisions`, `selected` and `approved` pointers. Approval requires complete declared panels. Use `sheet select` to recall a revision before approving it again. A state overrides matching sheet IDs only. Use `--shot` to resolve scene and shot state, or `--state` to inspect it directly.

```bash
cineyml sheet list traveller --json
cineyml subject show traveller --sheet identity --view right_profile --json
cineyml sheet show traveller body --state wet
printf 'media: palm-new\n' | cineyml sheet set traveller hand --view palm --file - --dry-run
printf 'media: palm-new\n' | cineyml sheet set traveller hand --view palm --file -
cineyml sheet compare traveller hand --json
cineyml sheet select traveller hand --revision 2
cineyml sheet check traveller hand --draft
cineyml sheet approve traveller hand
cineyml sheet check traveller identity --four --tolerance 0.05 --json
cineyml sheet export traveller identity --view right_profile --layout mobile
```

The optional check compares the largest declared vertical span to the smallest, using `head` and `sole` for bodies or `crown` and `chin` for heads. With fewer than two comparable spans, scale is unknown. A missing view or excess variation returns 1. A human judges likeness. Whole-sheet HTML presents the approval first and folds older revisions. Share only the intended export. Full concepts and source packages can contain private references.

A prompt reference such as `{kind: bible, entry: traveller, sheet: identity, revision: 1, view: right_profile}` resolves to the chosen media ID and crop metadata. `edit get prompt ID --resolve-references --json` lets an agent inspect the choice before a handoff. A composite still names the complete file. For isolated pixels use a separate panel image or the cropped HTML export. Individual actor references stay separate. These operations create no provider jobs.

## One edit in several formats

Keep the story and soundtrack in one cut. Give a genuinely shorter edit its own cut. A variant changes the canvas, framing and graphic layout for any cut using those shot IDs. Encoding profiles control compression. The following commands assume existing shots `tower`, `arrival` and `title`, at least 49 frames of arrival, and a library image `title-tall`.

```bash
cineyml variant add wide --width 3840 --height 2160
cineyml variant add phone --width 1440 --height 2560
cineyml variant add square --width 1080 --height 1080 --fit contain --background 1a1820
cineyml variant frame phone --shot tower --rect 400,0,1215,2160 --units pixels
cineyml variant frame phone --shot arrival --focus 0.27,0.5
cineyml variant frame phone --shot arrival --focus 0.69,0.5 --zoom 1.2 --at 48f --easing ease_in_out
cineyml variant source phone --shot title --media title-tall
cineyml variant show phone --resolved --draft --json
cineyml variant compare --shot arrival --variants wide,phone --frame 24 --guides
cineyml render --variant phone --animatic --scene opening
cineyml variant approve phone --shot title
cineyml render --all-variants --dry-run --json
cineyml render --all-variants --animatic
cineyml inspect output --variant phone --animatic --json
```

On an existing project, run `variant list` first. Add `--dry-run` to a change for its before and after values. Target a definition with `--shot` or a single use with `--occurrence`. Resolution proceeds from cut to variant to definition to occurrence. IDs shared across cuts receive the same setting. The default unqualified render retains its existing target unless you declare `default_variant`. A typical output is `output/film.phone.animatic.mp4`. Rendering all formats returns an `outputs` array with one result per format and exits 1 on partial failure. Output names, receipts, approvals and section cache keys distinguish formats. A delivery such as `cineyml deliver create main --variant phone --bake` uses a previously frozen cut and its recorded format.

The same settings can be written in `cineyml.yml`. This example uses a previously approved asset, an overlay named `badge` and a title with `id: card` in `finish.titles`.

```yaml
variants:
  wide:
    canvas: {width: 3840, height: 2160}
  phone:
    canvas: {width: 1440, height: 2560}
    safe_area: {left: 0.06, right: 0.13, top: 0.10, bottom: 0.18}
    shots:
      arrival:
        focus:
          - {frame: 0, x: 0.27, y: 0.5}
          - {frame: 48, x: 0.69, y: 0.5, zoom: 1.2, easing: ease_in_out}
      title:
        source: {asset: title-tall}
    occurrences:
      reprise:
        focus: [{frame: 0, x: 0.42, y: 0.5}]
    titles:
      card: {text: "AFTER\nTHE STORM", size: 96}
    subtitles:
      en: {size: 62, y: 1890}
    overlays:
      badge: {anchor: top_right, width: 120, height: 72}
```

- **Framing** uses the entire oriented source with square-pixel dimensions. `cover` centres the largest target-shaped window. Rectangles use normalized coordinates or oriented pixels. The target aspect fits inside the requested rectangle. Focus clamps the window at source edges. Zoom ranges from 1 to 32. Keyframes belong to the occurrence, starting at frame zero. Window edges interpolate linearly, hold or ease into a key. The first and last values extend to the shot boundaries. `contain` needs a six-digit RGB background in quotes if numeric. Motion, shake, perspective, compositing and transitions follow framing.
- **Replacement** accepts an image or video, even across media types. Try `cineyml variant source phone --shot arrival --asset arrival-tall --candidate take-02 --start 0.25 --policy hold`. Trim is the default. A short video needs explicit hold, which freezes its last picture. Only `--audio` replaces the embedded production sound. Separate tracks stay on the original timeline. A replacement has its own `framing` mapping. Use `variant frame ... --alternate` to save a new crop for the selected take.
- **History** keeps the original crop and a one-based list of `choices`. A CLI source change selects a draft. Animatics and `--draft` inspection show the selection. Film rendering uses the approved choice or inherited picture. An inline YAML `source` is a direct decision. `variant select phone --shot title --revision 1` recalls a choice. `variant reset phone --shot title --inherit-source` restores inheritance, `--original` forces the base picture and `--remove` discards that local override including history. Project asset approvals are independent.
- **Layout** permits a named encoding `profile`, language styles, title text and layer overrides. Use `visible: false` to hide an element. Overlay anchors are `top_left`, `top_right`, `bottom_left` and `bottom_right` with pixel insets `x` and `y`. A mask accepts e.g. `mask: {media: badge-mask}`. Guides appear only in review. Alternate sources must be in the project library. Source archives preserve the dictionary and choices and exclude generated outputs.

## Review the rendered film

Use a storyboard to plan. For a final check, read an existing complete film or animatic. JSON alone returns a plan without decoding sample images. Add `--html` for a standalone offline viewer, `--frames-dir` for selected JPEGs or both. Choose new paths inside the output folder. Include only private material that the recipients may see.

```bash
cineyml review --animatic --html --layout mobile
cineyml review --variants wide,phone --animatic --events all --offsets=-1,0,1 --html --guides --output output/pair.html
cineyml review --variants wide,phone --animatic --event door-opens --frames-dir output/door --json
cineyml review --scene opening --passage 1 --samples first,last --limit 40 --json
```

`cineyml-review-1` includes output hashes, edit fingerprints, sample IDs, exact times in seconds as fractions, local frame indices, active occurrences, reasons and diagnostics. Exported images have artifact IDs and SHA-256 digests. The first format supplies the clock. Default samples are first, middle (later centre for even lengths) and last visible frames. A named event alone selects its neighbourhood. `--events` accepts event, cue, cut, transition or all. Duplicate frame requests share an artifact. Offsets outside coverage are counted and dropped. Time ranges exclude their end. For equivalent cuts with different frame rates, use `--cuts main,other`. The closest frame wins with ties rounded forward. Each `delta` reports actual time minus requested time. Missing coverage remains visible.

The report separates file integrity from agreement with the edit. The latter is `current`, `stale` or `unverifiable`. A single legacy receipt can only offer provisional positions based on available edit data. Missing or changed files, a stale edit and incompatible pairs return 1. Review never changes the render or records an artistic approval. The optional `--originals` view uses available verified local sources and shows crop outlines. An unavailable original leaves the rendered frame viewable.

Use left/right arrows or swipe to move between samples. Up/down moves between shots at the same sample position when available. Tap the image to zoom. Stack toggles the layout. The default limit is 600 distinct instants, maximum 2,000, in up to four outputs. The plan reports omitted instants. Thumbnails default to 480 pixels on the long edge with a 64–1,280 pixel setting. Embedded pictures share a 96 MiB budget. Narrow the selection if needed.

## Repeat media analysis

Identical metadata requests share one FFprobe result. Automatic mode also reuses successful measurements across processes. Content, operation, parameters, schema and the tool build distinguish entries. Exact frame counting is separate from quick metadata. Each invocation still checks access and current project rules. Ordinary rendering starts no review extraction or background analysis.

```bash
cineyml validate --full --analysis-cache auto --cache-stats --json
cineyml validate --full --analysis-cache refresh
cineyml validate --full --analysis-cache off
cineyml cache analysis stats --json
cineyml cache analysis prune --max-size 16MiB --dry-run
cineyml cache analysis clear --media take-01 --dry-run
```

`auto` is the default. `refresh` renews measurements and `off` skips persistent reads and writes. In-process reuse applies in all three modes. `--cache-stats` prints timing, requests, unique keys, memory and disk hits, misses, invalidations, launches and storage usage to stderr. With `--json`, stdout contains `result` and `analysis_cache`. The default 64 MiB per-project cache uses a private directory under `CINEYML_SCRATCH`, otherwise `XDG_CACHE_HOME` or `~/.cache`. Failure to use the directory produces a warning and in-memory fallback. Remove `--dry-run` to prune oldest entries or clear a digest and its aliases. Without `--media`, clear removes all analysis entries for this project. Working media, render sections, quality reports and approvals stay separate.

## Effects, mastering and quick previews

Use `cineyml effects list` and `cineyml effects describe bloom` to discover types, defaults and ranges. Add these sections to `cineyml.yml` for a reusable look, an SDR delivery, a named set of optional checks and a fast MP4 profile.

```yaml
encoding:
  profiles:
    quick:
      scale: 0.25
      video: {preset: ultrafast, crf: 30}
      audio: {bitrate: 96k}
  defaults: {preview: quick}
mastering:
  presets:
    glow: {type: bloom, threshold: 0.8, radius_px: 4}
  profiles:
    archive:
      video: {codec: ffv1, color_space: bt709, bit_depth: 10}
      audio: {mode: gain_only, target_lufs: -18, max_true_peak_dbtp: -1, on_conflict: limit_gain}
  validation:
    sets:
      review: [video.dimensions, video.color_tags, audio.true_peak]
    on_render: none
    on_preview: none
    on_delivery: none
  recipes:
    lights: {action: compare, shot: pass, bypass_effect: flash}
```

```bash
cineyml effects set flash --shot pass --file - <<'YAML'
preset: glow
mix:
  timebase: shot
  points: [{frame: 0, value: 0}, {frame: 5, value: 1}, {frame: 9, value: 0}]
YAML
cineyml effects list --shot pass --resolved --json
cineyml mastering run lights --json
cineyml render --preview --range 0 5 --encode-profile quick --dry-run --json
cineyml render --preview --shot pass --scale 0.5 --video-bitrate 3M --preset veryfast
cineyml mastering doctor --json
cineyml mastering analyze --profile archive --json
cineyml check list --json
cineyml check run --media take --only video.dimensions --only video.frame_rate
```

Picture and sound chains run in list order. Set `effects` on a shot, overlay, audio track, group or master bus. Scene and sequence looks use `finish.scene_effects` and `finish.sequence_effects`. Select a target with the matching CLI flag. Use `--file -` for YAML on stdin and `--dry-run` to preview a change. Automate the wet mix with increasing frame, time or timecode points. Choose linear or hold interpolation. Use masks for local picture adjustments and a registered impulse response for convolution. Comparison recipes produce separate previews with the chosen step enabled as authored and bypassed. Reapprove the cut before delivering updated creative decisions.

MP4 encoding uses libx264 and AAC. A preview has its own output. Without a project default it uses half size, ultrafast, CRF 30 and 96k audio. CLI overrides win. Choose CRF **or** video bitrate. Bitrates `3000000`, `3000k` and `3M` are equivalent. Pair `--maxrate` with `--bufsize` or clear inherited limits with `--no-vbv`. The JSON report estimates payload size from average video and audio rates. Container overhead and encoder variation affect the actual byte count. Quality-based encoding has no size estimate. Use `--profile` for mastering and `--encode-profile` for MP4. Audio mode `off` skips normalization, `measure` reports levels, `gain_only` applies constant gain and `dynamic` explicitly allows limiting. Monitor true peak after encoding.

Quality checks are opt-in. Select individual IDs with repeated `--only`, a named set with `--checks review` or the whole catalog with `--all` on `check run`. Use `--checks none` to override a project default. `--strict` makes unsuccessful checks return an error while preserving the output. `--advisory` reports the result without stopping production. Recheck a file or delivery with `check run --file output/film.mp4 --checks review` or `check run --delivery output/delivery-id --only audio.pcm_match`. Use `--refresh` for a fresh measurement. Scope reports are numeric, with picture distributions sampled at 64 × 36. They assist review and cannot certify a broadcast master. Mandatory input safety and project checks still apply.

Use `cineyml check run --file output/film.mp4 --range 0.5 1.5 --only video.frame_count` to decode a half-open interval in seconds. Use `--shot ID` to inspect the shot's input file. For an existing delivery, select `--scene ID` and an optional one-based `--passage N` to measure the saved edit. Add `--track ID` or `--group ID` to check a single delivered stem. Partial results carry the measured time range and bypass the whole-file cache. Whole-file tests such as integrity return `not_applicable` for a partial selection. To reproduce a check, put `{action: check, range: [0.5, 1.5], group: effects, only: [audio.sample_count]}` under `mastering.recipes.second` and run `cineyml mastering run second --delivery DIRECTORY`.

To create and verify a lossless delivery, inspect the look and sound, then approve only when ready. With the profile defined above, run these steps in order.

```bash
cineyml render --preview --only audio.integrated_loudness --json
cineyml cut approve main
cineyml deliver create main --profile archive --checks review --json
```

Use the reported `directory` in `cineyml check run --delivery DIRECTORY --only audio.pcm_match --strict --json`. Keep the project archive and exact profile alongside your release notes. The archive intentionally omits the finished master.

<a id="bahnhof"></a>
<a id="regie"></a>
## First film

To try a self-contained legacy example before migrating it, run this from the source directory. Use a new or empty destination. The example uses the scene ID `bahnhof` for the station. The [station recipe](example/regie.py) generates three shots, local test media and two costume states. It approves its own sample candidates. No accounts or external services are needed.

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
| `cineyml subject --help` | Manage reusable film subjects separately from provider accounts. |
| `cineyml subject list --json` | List local film subjects, types and states offline. |
| `cineyml subject show ship --state flying` | Show a film subject, effective references and fingerprint. |
| `cineyml subject status --provider kling` | Inspect account-specific bindings without remote calls. |
| `cineyml subject bind ship --external-id 42 --dry-run` | Verify and attach an existing element to this local version. |
| `cineyml subject sync ship --state flying --dry-run` | Create missing versions or query pending API tasks. Never overwrite an earlier design. |
| `cineyml server --help` | Configure trusted OpenSSH hosts privately. Use public keys and ssh-agent. |
| `cineyml server setup studio` | Provision a private home library over SSH and register it locally. |
| `cineyml server list --json` | List privately registered hosts without contacting them. |
| `cineyml server doctor studio` | Check the SSH host and its volumes. |
| `cineyml server attach studio` | Authorize a registered host for this project. |
| `cineyml server detach studio` | Remove a project binding without deleting data. |
| `cineyml server prefer studio` | Prefer a host for reads and new writes. |
| `cineyml server status --json` | Check availability, capacity and writable targets. |
| `cineyml volume --help` | Register or inspect remote directories, including removable storage. |
| `cineyml volume add studio footage /srv/footage` | Register an absolute directory on a trusted host. |
| `cineyml volume list studio` | List a server's registered volumes. |
| `cineyml volume doctor studio/home` | Check volume identity, mount and free space. |
| `cineyml volume scan studio/home --dry-run` | List remote import files and optionally refresh the private index. |
| `cineyml media --help` | Manage original media, source notes and generation records by ID. |
| `cineyml media placement --help` | Control private write priority independently from the film. |
| `cineyml media placement show --json` | Show effective read and write orders. |
| `cineyml media placement set studio/home` | Prefer writable volumes in order, then use remaining eligible targets. |
| `cineyml media source --help` | Collect existing Kling results. No generation orders. |
| `cineyml media source add studio --provider kling --via app` | Register a Kling account alias without storing credentials. |
| `cineyml media source show studio --task 123 --json` | Inspect existing task metadata without signed URLs. |
| `cineyml media source scan studio --json` | List accessible tasks or known app IDs. |
| `cineyml media source sync studio --json` | Archive missing project results without new jobs. |
| `cineyml media publish output/film.mp4 --dry-run` | Retry publishing an existing output without registering it as a new source. |
| `cineyml media show arrival --json` | Read a portable record without a transfer. |
| `cineyml media find --sha256 aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa` | List every ID for an exact SHA-256 digest. |
| `cineyml media search arrival` | Search the project and authorized remote catalogs by name. |
| `cineyml media export arrival --to ./exports --dry-run` | Copy one verified original to ID.ext without transcoding. |
| `cineyml media collect --all --dry-run` | Fetch missing dependencies into the private cache. |
| `cineyml media verify --all --dry-run` | Check remote copies against their exact digests. |
| `cineyml media replicate --all --dry-run --to archive/home` | Copy verified objects to another authorized volume. |
| `cineyml media import take.mp4 --id arrival` | Import local, remote or Kling results into managed storage. |
| `cineyml migrate --dry-run` | Inventory a 1.1 project offline or migrate to 2.0 with recovery. |
| `cineyml package --help` | Move the complete source project between independent SSH libraries. |
| `cineyml package create ../film.cineyml.zip --dry-run` | Archive all source variants, project documents and approvals. Exclude outputs, credentials and caches. |
| `cineyml package inspect film.cineyml.zip --verify` | Read the inventory locally. Use --verify to check every byte. |
| `cineyml package import film.cineyml.zip --to restored` | Verify and restore to a new directory and your own registered media library. |
| `cineyml effects --help` | Inspect or edit ordered picture and sound processing. |
| `cineyml effects list --json` | List types or display the selected effect chain. |
| `cineyml effects describe bloom --json` | Show defaults, ranges and extra input fields. |
| `cineyml effects set lights --file - --shot pass --dry-run` | Create or patch this effect. |
| `cineyml effects move lights --before background --shot pass --dry-run` | Reorder in one chain. |
| `cineyml effects duplicate lights --as copy --shot pass --dry-run` | Copy a step with a new ID. |
| `cineyml effects bypass lights --shot pass --dry-run` | Disable a step without discarding parameters. |
| `cineyml effects enable lights --shot pass --dry-run` | Re-enable a bypassed step. |
| `cineyml effects remove lights --shot pass --dry-run` | Remove one effect from the chain. |
| `cineyml mastering --help` | Choose delivery profiles and run optional measurement or preview recipes. |
| `cineyml mastering profile --help` | Manage reusable mastering profiles. |
| `cineyml mastering profile set review --file - --dry-run` | Create or replace a named mastering profile. |
| `cineyml mastering profile remove review --dry-run` | Remove a named mastering profile. |
| `cineyml mastering profile list --json` | List named profiles in this project. |
| `cineyml mastering doctor --json` | Report local FFmpeg processing capabilities. |
| `cineyml mastering analyze --cut main` | Measure the full program before profile gain. |
| `cineyml mastering preview --shot pass --dry-run` | Encode a separate quick preview for a profile. |
| `cineyml mastering run compare --json` | Run a named preview, comparison or quality recipe. |
| `cineyml check --help` | Run selected quality checks only. Normal production skips these checks. |
| `cineyml check list --json` | List check IDs, scopes and costs. |
| `cineyml check describe audio.true_peak` | Explain the input and cost of a check. |
| `cineyml check run --delivery output/delivery-id --only audio.true_peak` | Measure an existing output or source without rendering. |
| `cineyml concept --help` | Read a film project as an offline, illustrated concept. |
| `cineyml concept export --html --layout mobile --audio-seconds 5 --json` | Create one private HTML file with scenes, stills, bible entries and optional audio excerpts. Existing files are protected. |
| `cineyml encoding --help` | Manage MP4 profiles in cineyml.yml without rendering. |
| `cineyml encoding list --json` | List profiles, built-in settings and x264 speed presets. |
| `cineyml encoding describe quick --json` | Show effective film settings for a named profile. |
| `cineyml encoding set quick --file - --dry-run` | Create or update a profile from a YAML fragment. |
| `cineyml encoding remove quick --dry-run` | Remove an unused profile. |
| `cineyml encoding default preview quick --dry-run` | Set the default for film, preview, animatic or review. |
| `cineyml edit --help` | Explore [offline editing](#writing-a-film-from-the-terminal). |
| `cineyml edit get scene station --json` | Read one entry in the working project. |
| `cineyml edit set film --field synopsis --file - --dry-run --json` | Preview a UTF-8 synopsis from stdin. |
| `cineyml inspect --help` | Explore [source measurements](#motion-and-edit-boundaries). |
| `cineyml inspect homography --shot panel --frame 12 --json` | Read [projected corners and the matrix](#perspective-for-stills-and-video) without rendering. |
| `cineyml inspect output --animatic --json` | Verify a full render and list the two files to transfer. |
| `cineyml inspect motion take --expect left --json` | Report source-frame vectors and holds. |
| `cineyml inspect join opening closing --json` | Compare the outgoing and incoming frames. |
| `cineyml inspect sound cue --json` | Find attacks, silence, channel balance and dominant frequencies. |
| `cineyml inspect sync opening cue --json` | Compare sudden brightness changes and sound attacks. |
| `cineyml kling --help` | Explore [developer and app commands](#direct-kling-commands). |
| `cineyml kling endpoints --match 4.5 --json` | Filter the offline developer API catalog. |
| `cineyml kling api GET /tasks --query task_ids=123 --dry-run` | Check a developer API query offline. |
| `cineyml kling app account --submit --json` | Check the signed-in app account and credit balance. |
| `cineyml kling element --help` | Read the element library of the separately signed-in Kling app. |
| `cineyml kling element list --dry-run` | List remote Kling app elements and IDs. |
| `cineyml kling element show 42 --dry-run` | Read a Kling app element by its external ID. |
| `cineyml asset --help` | **[Assets](#assets-and-approvals)** · Manage source files and human decisions about takes. |
| `cineyml asset list` | List assets and their decision states. |
| `cineyml asset show station-wide` | Compare candidates with the current selection and approval. |
| `cineyml asset import station-wide ../station.png` | Copy an external image into the project and register a candidate. |
| `cineyml asset select station-wide cand-example` | Choose a take while keeping the existing approval. |
| `cineyml asset approve station-wide` | Verify the selected file and approve it for the film. |
| `cineyml deliver --help` | **[Delivery](#master-and-editorial-delivery)** · Create or verify a handoff from an approved cut. |
| `cineyml deliver create main --fps 24` | Produce a 24 fps master, review copy, mixes, editable timeline and report. |
| `cineyml deliver check output/delivery-main-EXAMPLE` | Recheck a delivery against its report and original media. |
| `cineyml element --help` | **[Kling elements](#reusable-kling-elements)** · Manage reusable character and scene references. |
| `cineyml element list` | List local bindings for the active account. |
| `cineyml element show mara` | Inspect an alias, its account and external ID or pending run. |
| `cineyml element create mara --dry-run` | Check a new element before submitting a potentially billable request. |
| `cineyml element delete mara --confirm studio:42 --dry-run` | Check the deletion target. Omitting `--dry-run` permanently removes the confirmed remote element. |
| `cineyml prompt --help` | **[Prompts](#production)** · Inspect descriptions used for media generation. |
| `cineyml prompt list` | List prompt IDs and types. |
| `cineyml prompt show platform` | Read the prompt, negative prompt, tags and local references. |
| `cineyml job --help` | **[Jobs](#production)** · Inspect production requests before submitting them. |
| `cineyml job parameters flight --frame 12 --json` | Inspect the values of local job controls at a time without executing a program. |
| `cineyml job list` | List job IDs and operations. |
| `cineyml job show view` | Inspect the stored inputs, target and settings of a job. |
| `cineyml run --help` | **[Runs](#recovering-a-run)** · Track progress, costs and interrupted work. |
| `cineyml run status run-example` | Read a saved run without contacting the provider. |
| `cineyml run costs --json` | Report actual, reserved and estimated costs by currency. |
| `cineyml run resume run-example` | Resume on the original account and collect results. Further variants can cost money. |
| `cineyml generate view --dry-run` | Check a [generation request](#production) locally. Omitting `--dry-run` starts a new run and may incur charges. |
| `cineyml cut --help` | **[Cuts](#cuts-and-approvals)** · Review alternate edits and freeze a version. |
| `cineyml cut list` | List available cuts and show which have an approval. |
| `cineyml cut status main` | Inspect shot boundaries, open comments and missing media. |
| `cineyml cut approve main` | Save the edit and its media bindings once under `approvals/`. |
| `cineyml audio --help` | **[Audio](#audio-analysis)** · Measure recordings or export the finished mix. |
| `cineyml audio analyze assets/media/sounds` | Report duration, integrated loudness and sample peak for each WAV in the folder. |
| `cineyml audio export --cut main` | Write [synchronized WAV files](#layers-sound-and-stems) for the mix, music and effects, groups and tracks. |
| `cineyml render --animatic` | Render a [preview](#storyboard-and-previews) using draft takes. Omit `--animatic` for the film. See also [resumable renders](#resuming-a-render). |
| `cineyml subtitles --help` | **[Subtitles](#color-timing-and-languages)** · Export captions separately from the picture. |
| `cineyml subtitles export en --cut main` | Write the English captions as a new UTF-8 SRT file. |
| `cineyml storyboard --html --layout mobile` | Write an [offline storyboard](#storyboard-and-previews) with thumbnails in edit order. |
| `cineyml doctor --json` | Check the [installation](#installation) and print a machine-readable report. |
| `cineyml init ../new-film` | Create a [film project](#project-and-screenplay) and its Git repository in a new or empty folder. |
| `cineyml validate --full` | Check the edit and Git exclusions and verify every candidate against its recorded size and digest. |
| `cineyml screenplay --help` | **[Screenplay](#project-and-screenplay)** · Browse scenes in story order and look up characters. |
| `cineyml screenplay list` | List scene numbers, identifiers and headings. |
| `cineyml screenplay show bahnhof` | Read the action and dialogue of the station scene. |
| `cineyml screenplay character mara` | Inspect Mara’s role, appearance, voice and notes. |
| `cineyml sheet --help` | Manage independent body, face and detail studies in the film bible. |
| `cineyml sheet list traveller --json` | List studies, their origins and gaps. |
| `cineyml sheet show traveller identity --view front` | Show approved panels or a requested draft. |
| `cineyml sheet check traveller identity --four` | Check declared views and landmark ratios on demand. |
| `cineyml sheet compare traveller identity --json` | Compare the approved sheet with its selected draft and history. |
| `cineyml sheet export traveller identity --layout mobile` | Create a private printable study in a new HTML file. |
| `cineyml sheet set traveller identity --file - --dry-run` | Append a new draft or merge a panel patch into the current selection. |
| `cineyml sheet select traveller identity --revision 2` | Select a revision without replacing the approval. |
| `cineyml sheet approve traveller identity --dry-run` | Approve the selected sheet revision only. |
| `cineyml variant --help` | Compose multiple outputs from one cut and its shared audio. |
| `cineyml variant list --json` | List named output formats. |
| `cineyml variant add phone --width 1080 --height 1920` | Create a shared canvas and optional default. |
| `cineyml variant show phone --resolved --json` | Show overrides and optionally resolve every occurrence. |
| `cineyml variant frame phone --shot tower --focus 0.25,0.5` | Set the crop for the original or the chosen take. |
| `cineyml variant source phone --shot tower --media tower-tall` | Select a new alternate. Preview before local approval. |
| `cineyml variant select phone --shot tower --revision 1` | Recall a saved alternate for preview. |
| `cineyml variant approve phone --shot tower` | Approve only this format's selected take. |
| `cineyml variant reset phone --shot tower --inherit-source` | Restore inheritance or remove an override. |
| `cineyml variant compare --variants wide,phone --shot tower --guides` | Compare the full input and composed frame in offline HTML. |
| `cineyml review --animatic --html --layout mobile` | Sample verified renders by edit time. Never render or approve media. |
| `cineyml cache --help` | Maintain disposable project caches. |
| `cineyml cache analysis --help` | Inspect or remove measured facts for this project. |
| `cineyml cache analysis stats --json` | Show private entry count and bytes. |
| `cineyml cache analysis clear --media take --dry-run` | Delete analysis entries only. |
| `cineyml cache analysis prune --max-size 16MiB --dry-run` | Remove oldest entries down to a byte limit. |
| `cineyml media note --help` | Review original media independently of the cut. Works offline. |
| `cineyml media note list --media arrival` | List matching source notes. With no filters, show all notes. |
| `cineyml media note search --text click --scope audio` | Search note text and metadata together. |
| `cineyml media note backlinks arrival` | Find notes that directly reference the specified medium. |
| `cineyml media note add arrival click --file note.yml` | Create a note with text. Scope defaults to whole, status to open. |
| `cineyml media note show arrival click` | Show one note with resolved source links and any attached origin. |
| `cineyml media note update arrival click --file note.yml` | Patch one note. Use null to clear optional fields. |
| `cineyml media note resolve arrival click` | Mark the note resolved. Keep its text and links. |
| `cineyml media note reopen arrival click` | Restore open status. Keep its text and links. |
| `cineyml media note remove arrival click` | Delete only this note. Originals and generation history stay intact. |
| `cineyml media origin --help` | Inspect or attach generation inputs. Never submits a job. |
| `cineyml media origin attach arrival --file origin.yml --dry-run` | Attach a manual record or recover the matching result from a saved run. |
| `cineyml media origin show arrival --json` | Show the saved prompt, settings, ordered inputs and missing information. |
| `cineyml media origin inputs arrival --json` | List the recorded source inputs and their current dictionary status. |
| `cineyml media origin results arrival --json` | Find all results that used this input directly. |
| `cineyml media origin draft arrival --json` | Print a reusable copy of the input settings without run identity or submission. |

### Options by command

Use global options before the command. Put each command’s own options after its name. See `--help` for positional values and mutually exclusive groups.

**`cineyml subject list`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml subject show`** · `--state` Choose a state of the entry. Default is the base entry. `--sheet` Limit the result to one local sheet ID. `--view` Choose one declared panel. Requires --sheet on subject show. `--draft` Use the selected draft explicitly. `--revision` Pin a numbered sheet revision. `--shot` Use effective scene and shot states. `--cut` Choose the working cut for --shot. Default main. `--json` Print stable JSON instead of the terminal summary.

**`cineyml subject status`** · `--state` Choose a state of the entry. Default is the base entry. `--prompt` Select only subjects used in this prompt. `--provider` Provider adapter. Default kling. `--via` App library or separate developer API. Default app. `--account` Private account alias, default default. Use a distinct alias for each login. `--history` Include previous versions for this account. `--json` Print stable JSON instead of the terminal summary.

**`cineyml subject bind`** · `--state` Choose a state of the entry. Default is the base entry. `--provider` Provider adapter. Default kling. `--via` App library or separate developer API. Default app. `--account` Private account alias, default default. Use a distinct alias for each login. `--external-id` Provider element ID, distinct from a task ID. `--page` Developer library page starting at one. `--dry-run` Plan offline without writing or contacting a provider. Default. `--submit` Send the requested operation. Creating elements may cost credits. `--json` Print stable JSON instead of the terminal summary.

**`cineyml subject sync`** · `--state` Choose a state of the entry. Default is the base entry. `--prompt` Select only subjects used in this prompt. `--provider` Provider adapter. Default kling. `--via` App library or separate developer API. Default app. `--account` Private account alias, default default. Use a distinct alias for each login. `--name` External name for one entry. Does not rename the film subject. `--description` Provider description for one entry. `--tag` Use a tag from the current provider catalog. `--image` Choose two to four referenced image IDs in order, repeating this option. The first is the cover. Defaults to all distinct images. `--video` Explicitly use one referenced video instead of images. May also capture a voice. `--dry-run` Plan offline without writing or contacting a provider. Default. `--submit` Send the requested operation. Creating elements may cost credits. `--json` Print stable JSON instead of the terminal summary.

**`cineyml server setup`** · `--user` Override the SSH user. Default follows OpenSSH. `--port` Override the SSH port. `--json` Print stable JSON instead of the terminal summary.

**`cineyml server list`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml server doctor`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml server attach`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml server detach`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml server prefer`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml server status`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml volume add`** · `--mount` Require this remote mount point. `--read-only` Keep the archive unchanged. `--reserve-bytes` Keep a minimum number of bytes free. `--json` Print stable JSON instead of the terminal summary.

**`cineyml volume list`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml volume doctor`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml volume scan`** · `--dry-run` Preview the operation without publishing any changes. `--apply` Apply the changes after review. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media placement show`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml media placement set`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml media source add`** · `--provider` Supported provider is kling. `--via` Use the official app CLI or the developer API. `--account` Private API credential alias. `--route` Developer task list route. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media source show`** · `--submit` Allow read-only provider requests. Never submit a generation job. `--task` Existing generation or task ID. `--project-only` Limit to recorded project tasks. `--missing` Skip already collected results. `--page` Developer list page starting at one. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media source scan`** · `--submit` Allow read-only provider requests. Never submit a generation job. `--task` Existing generation or task ID. `--project-only` Limit to recorded project tasks. `--missing` Skip already collected results. `--page` Developer list page starting at one. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media source sync`** · `--submit` Allow read-only provider requests. Never submit a generation job. `--task` Existing generation or task ID. `--project-only` Limit to recorded project tasks. `--missing` Skip already collected results. `--page` Developer list page starting at one. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media publish`** · `--dry-run` Preview the operation without publishing any changes. `--only-volume` Restrict publication to one writable destination. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media show`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml media find`** · `--sha256` 64 lowercase hexadecimal digits. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media search`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml media export`** · `--to` Destination on this computer. `--dry-run` Preview the operation without publishing any changes. `--overwrite` Replace a regular external export only. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media collect`** · `--cut` Choose a cut. Default main. `--scene` Only include this scene. `--all` Include unused takes and attachments. `--dry-run` Preview the operation without publishing any changes. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media verify`** · `--cut` Choose a cut. Default main. `--scene` Only include this scene. `--all` Include unused takes and attachments. `--dry-run` Preview the operation without publishing any changes. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media replicate`** · `--cut` Choose a cut. Default main. `--scene` Only include this scene. `--all` Include unused takes and attachments. `--dry-run` Preview the operation without publishing any changes. `--to` Required target volume. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media import`** · `--id` Logical name. Default derives from the file or task. `--asset` Add as a candidate without selection or approval. `--server` Restrict writes to this SSH host. `--setup` Provision --server before import. `--from-inbox` Read a relative path under the remote inbox. `--from-volume` Read from a registered directory. `--only-volume` Restrict import to this destination. `--prefer-volume` Try this destination first. `--from-source` Stream an existing Kling result to SSH with remote ffprobe. Otherwise use private temporary storage. `--task` Existing generation or task ID. `--result` One-based result number. `--all-results` Collect every output of this task. `--submit` Allow read-only provider requests. Never submit a generation job. `--dry-run` Preview the operation without publishing any changes. `--json` Print stable JSON instead of the terminal summary.

**`cineyml migrate`** · `--dry-run` Preview the operation without publishing any changes. `--apply` Apply the changes after review. `--server` Limit migration to these registered servers. Repeatable. `--resume` Continue a journaled transfer. `--rollback` Restore pre-migration project documents. `--json` Print stable JSON instead of the terminal summary.

**`cineyml package create`** · `--dry-run` List the planned transfer without publishing files or contacting storage. `--json` Print stable JSON instead of the terminal summary.

**`cineyml package inspect`** · `--verify` Read and hash all entries without extraction. `--json` Print stable JSON instead of the terminal summary.

**`cineyml package import`** · `--to` New project folder. Existing destinations are refused. `--only-volume` Restrict new writes to one volume. `--dry-run` List the planned transfer without publishing files or contacting storage. `--json` Print stable JSON instead of the terminal summary.

**`cineyml effects list`** · `--cut` Choose a working cut. Default main. `--shot` Select a shot in the working cut. `--scene` Select a scene look. `--sequence` Select a sequence look. `--track` Select a sound track. `--group` Select a sound group. `--overlay` Select a video overlay. `--master-bus` Process the complete audio sum. `--resolved` Resolve presets, validated defaults and order. `--json` Print stable JSON instead of the terminal summary.

**`cineyml effects describe`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml effects set`** · `--cut` Choose a working cut. Default main. `--shot` Select a shot in the working cut. `--scene` Select a scene look. `--sequence` Select a sequence look. `--track` Select a sound track. `--group` Select a sound group. `--overlay` Select a video overlay. `--master-bus` Process the complete audio sum. `--file` Read a YAML fragment from this project, or - for stdin. `--dry-run` Preview without publishing changes. `--json` Print stable JSON instead of the terminal summary.

**`cineyml effects move`** · `--cut` Choose a working cut. Default main. `--shot` Select a shot in the working cut. `--scene` Select a scene look. `--sequence` Select a sequence look. `--track` Select a sound track. `--group` Select a sound group. `--overlay` Select a video overlay. `--master-bus` Process the complete audio sum. `--before` Move before this effect. `--after` Move after this effect. `--dry-run` Preview without publishing changes. `--json` Print stable JSON instead of the terminal summary.

**`cineyml effects duplicate`** · `--cut` Choose a working cut. Default main. `--shot` Select a shot in the working cut. `--scene` Select a scene look. `--sequence` Select a sequence look. `--track` Select a sound track. `--group` Select a sound group. `--overlay` Select a video overlay. `--master-bus` Process the complete audio sum. `--as` ID of the new effect. `--dry-run` Preview without publishing changes. `--json` Print stable JSON instead of the terminal summary.

**`cineyml effects bypass`** · `--cut` Choose a working cut. Default main. `--shot` Select a shot in the working cut. `--scene` Select a scene look. `--sequence` Select a sequence look. `--track` Select a sound track. `--group` Select a sound group. `--overlay` Select a video overlay. `--master-bus` Process the complete audio sum. `--dry-run` Preview without publishing changes. `--json` Print stable JSON instead of the terminal summary.

**`cineyml effects enable`** · `--cut` Choose a working cut. Default main. `--shot` Select a shot in the working cut. `--scene` Select a scene look. `--sequence` Select a sequence look. `--track` Select a sound track. `--group` Select a sound group. `--overlay` Select a video overlay. `--master-bus` Process the complete audio sum. `--dry-run` Preview without publishing changes. `--json` Print stable JSON instead of the terminal summary.

**`cineyml effects remove`** · `--cut` Choose a working cut. Default main. `--shot` Select a shot in the working cut. `--scene` Select a scene look. `--sequence` Select a sequence look. `--track` Select a sound track. `--group` Select a sound group. `--overlay` Select a video overlay. `--master-bus` Process the complete audio sum. `--dry-run` Preview without publishing changes. `--json` Print stable JSON instead of the terminal summary.

**`cineyml mastering profile set`** · `--cut` Choose a working cut. Default main. `--file` Read a YAML fragment from this project, or - for stdin. `--dry-run` Preview without publishing changes. `--json` Print stable JSON instead of the terminal summary.

**`cineyml mastering profile remove`** · `--cut` Choose a working cut. Default main. `--dry-run` Preview without publishing changes. `--json` Print stable JSON instead of the terminal summary.

**`cineyml mastering profile list`** · `--cut` Choose a working cut. Default main. `--json` Print stable JSON instead of the terminal summary.

**`cineyml mastering doctor`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml mastering analyze`** · `--cut` Choose a working cut. Default main. `--profile` Choose a mastering profile from cineyml.yml. `--json` Print stable JSON instead of the terminal summary.

**`cineyml mastering preview`** · `--cut` Choose a working cut. Default main. `--shot` Select a shot in the working cut. `--profile` Choose a mastering profile from cineyml.yml. `--dry-run` Preview without publishing changes. `--json` Print stable JSON instead of the terminal summary.

**`cineyml mastering run`** · `--cut` Choose a working cut. Default main. `--delivery` Use a delivery folder relative to the project. `--dry-run` Preview without publishing changes. `--json` Print stable JSON instead of the terminal summary.

**`cineyml check list`** · `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml check describe`** · `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml check run`** · `--cut` Choose a working cut. Default main. `--shot` Select a shot in the working cut. `--profile` Choose a mastering profile from cineyml.yml. `--delivery` Use a delivery folder relative to the project. `--file` Existing output file relative to the project. `--media` Measure one managed original. `--range` Measure only this half-open interval in seconds. Whole-file checks do not apply. `--scene` Measure a scene in an existing delivery, using its saved edit. `--passage` Select a repeated scene in playback order, starting at 1. `--track` Check a delivered sound track instead of the master. `--group` Check a delivered sound group instead of the master. `--refresh` Recompute selected decode measurements without using cached results. `--dry-run` Preview without publishing changes. `--json` Print stable JSON instead of the terminal summary. `--checks` Choose a named check set. Use none to suppress configured checks. `--only` Run just this quality check. Repeat for more. `--all` Run all quality checks. `--strict` Return an error on failed or unavailable checks. `--advisory` Report findings without failing the operation. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml concept export`** · `--html` Export a standalone HTML document. This is the default format. `--layout` Choose auto (default, responsive), desktop (side navigation on wide screens) or mobile (one column with touch controls at any width). `--cut` Limit the edit and its media to one cut. Default all cuts. Story references remain shared. `--output` New HTML file in the output folder. Defaults by layout are concept.html, concept-desktop.html and concept-mobile.html. `--audio-seconds` Maximum seconds per snippet, from 1 to 10. Default 5. `--no-audio` Omit every sound excerpt and retain the written sound notes. `--dry-run` List the scope without loading media or writing a file. `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml encoding list`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml encoding describe`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml encoding set`** · `--file` Project file or - for stdin. `--dry-run` Validate and print the proposed change without saving. `--json` Print stable JSON instead of the terminal summary.

**`cineyml encoding remove`** · `--dry-run` Validate and print the proposed change without saving. `--json` Print stable JSON instead of the terminal summary.

**`cineyml encoding default`** · `--dry-run` Validate and print the proposed change without saving. `--json` Print stable JSON instead of the terminal summary.

**`cineyml edit get`** · `--resolve-references` Verify and expand authored research links. `--include-ancestors` Include the film, act, sequence, scene and assigned beats in context order. `--scene` Parent scene, required for beats. `--timeline` Linked shot file. Set can create a new file under timeline/. `--cut` Working cut for shot lookup. Defaults to main. `--json` Emit compact JSON instead of indented JSON.

**`cineyml edit set`** · `--scene` Parent scene, required for beats. `--timeline` Linked shot file. Set can create a new file under timeline/. `--cut` Working cut for shot lookup. Defaults to main. `--json` Emit compact JSON instead of indented JSON. `--file` UTF-8 YAML mapping, relative to the project. Use - for stdin. `--field` Read the input as literal text for one field. `--before` Place the entry before this sibling. Renumber numbered scenes. `--after` Place the entry after this sibling. Renumber numbered scenes. `--dry-run` Report the proposed change without writing anything.

**`cineyml inspect homography`** · `--shot` Shot occurrence with a homography. `--layer` Visible video layer with a homography. `--cut` Working cut with preview candidates. Defaults to main. `--approved` Use a frozen cut and its bound media. `--frame` Local output frame, starting at zero. Defaults to 0. `--all-frames` Check every visible frame and report the requested matrix once. `--json` Print a JSON report. Geometry errors use JSON on stderr. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml inspect output`** · `--variant` Verify one named output format. Defaults to the project choice. `--cut` Working cut to check. Defaults to main. `--approved` Check the render for this recorded approval and its bound sources. `--animatic` Check the full animatic instead of the film. `--json` Print a machine-readable measurement report. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml inspect motion`** · `--grid` Dense screen vectors. One cell per source pixel at most. Overrides inspection.grid. `--crop` Fixed grid area in source pixels. Cannot follow a region. `--jsonl` Stream header, pair, row and end records. A missing end means incomplete output. `--shot` Use the preview source and inspection defaults of this occurrence. `--cut` Cut for shot lookup. Defaults to main. `--region` Track an initial rectangle in source pixels relative to the background. Omit for screen motion. `--expect` Compare with left, right, up, down, diagonal or stationary. Does not fail or approve a take. `--first` First source frame. Defaults to zero. `--end` Exclusive source frame. Default is the end of the video. `--freeze` Minimum frames to report a hold, at least two. Default is six. `--json` Print a machine-readable measurement report. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml inspect join`** · `--json` Print a machine-readable measurement report. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml inspect sound`** · `--window-ms` Window length in milliseconds, 10 to 1000. Default 50. `--silence-db` Quiet threshold in dBFS, -119 to 0. Default -60. `--json` Print a machine-readable measurement report. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml inspect sync`** · `--delay-ms` Signed expected sound delay in milliseconds. Default 0. Negative means earlier sound. `--tolerance-ms` Inclusive margin on each side in milliseconds, at least zero. Default half an audio window. `--window-ms` Window length in milliseconds, 10 to 1000. Default 50. `--silence-db` Quiet threshold in dBFS, -119 to 0. Default -60. `--json` Print a machine-readable measurement report. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml kling endpoints`** · `--match` Filter by a case-sensitive path fragment. `--json` Write compact JSON, with credentials and links redacted in provider reports.

**`cineyml kling api`** · `--id` Substitute a task ID for the literal {id} placeholder. `--account` Developer credential alias. Defaults to default. `--query` Append an encoded query parameter. Repeat for more. `--confirm` Repeat the account name to permit a destructive submission. `--data` JSON object in a project file, or - for stdin. Default is an empty object. `--dry-run` Preview method and field names offline. This is the default. `--submit` Send one request. Check remote history before repeating it. `--collect` Import one completed result by task ID as an unapproved candidate. Prefer WAV for audio. `--json` Write compact JSON, with credentials and links redacted in provider reports.

**`cineyml kling app`** · `--account` Private subject namespace for the current app login. Default default. Does not change the login. `--confirm` Confirm element_update or element_delete with the account alias and element ID. `--subject-mode` Auto prefers bound elements, then images on supported routes, then text. Require a single method with elements, images or text. `--max-references` Lower the combined subject and input limit for the selected model. `--max-elements` Declare the model element limit for Omni reference video. Zero disables elements. `--data` JSON object in a project file, or - for stdin. Default is an empty object. `--dry-run` Preview method and field names offline. This is the default. `--submit` Send one request. Check remote history before repeating it. `--collect` Import one completed result by task ID as an unapproved candidate. Prefer WAV for audio. `--json` Write compact JSON, with credentials and links redacted in provider reports.

**`cineyml kling element list`** · `--dry-run` Preview the request offline. Default. `--submit` Read from the current app login. `--json` Print stable JSON instead of the terminal summary.

**`cineyml kling element show`** · `--dry-run` Preview the request offline. Default. `--submit` Read from the current app login. `--json` Print stable JSON instead of the terminal summary.

**`cineyml asset list`** · `--json` Print asset details as JSON.

**`cineyml asset show`** · `--json` Print asset details as JSON.

**`cineyml deliver create`** · `--variant` Deliver the named canvas in this approval. Default recorded project choice. `--review-encode-profile` Set the MP4 review profile only. Master and WAV formats remain independent. `--width` Master width in pixels. Defaults to the approved width. `--height` Master height in pixels. Defaults to the approved height. `--fps` Target frame rate, such as 24 or 30000/1001. Defaults to the cut's frame rate. `--color-space` Choose bt709 or smpte170m. Defaults to the approved output profile. `--codec` Use ffv1 for lossless Matroska (default) or prores for ProRes 4444 in MOV. `--sample-rate` Choose 44100, 48000, 88200, 96000 or 192000 Hz. Defaults to the cut's sample rate. `--language` Export a dialogue track as a separate language WAV, for example en=voice. Repeat for more languages. `--subtitles` Include an SRT file for this language. Repeat for more languages. `--bake` Replace effects that OTIO cannot represent with rendered media. By default, only report the limitations. `--profile` Choose a mastering profile. Normalization is off by default. `--checks` Choose a named check set. Use none to suppress configured checks. `--only` Run just this quality check. Repeat for more. `--all` Run all quality checks. `--strict` Return an error on failed or unavailable checks. `--advisory` Report findings without failing the operation. `--json` Print the project-relative path and full verification report as JSON. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml deliver check`** · `--profile` Choose a mastering profile. Normalization is off by default. `--checks` Choose a named check set. Use none to suppress configured checks. `--only` Run just this quality check. Repeat for more. `--all` Run all quality checks. `--strict` Return an error on failed or unavailable checks. `--advisory` Report findings without failing the operation. `--json` Print the project-relative path and full verification report as JSON. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml element list`** · `--json` Print the result as JSON.

**`cineyml element show`** · `--json` Print the result as JSON.

**`cineyml element create`** · `--json` Print the result as JSON. `--dry-run` Check the request locally without contacting the provider.

**`cineyml element delete`** · `--json` Print the result as JSON. `--dry-run` Check the request locally without contacting the provider. `--confirm` Confirm the account and remote element ID, for example studio:42.

**`cineyml prompt list`** · `--json` Print the result as JSON.

**`cineyml prompt show`** · `--json` Print the result as JSON. `--resolve-references` Verify media and expand entry and state links in authored order.

**`cineyml job parameters`** · `--frame` Zero-based frame in the job. Default zero. `--time` Seconds from the beginning of the job. `--timecode` Job timecode HH:MM:SS:FF at the project frame rate. `--json` Print stable JSON instead of the terminal summary.

**`cineyml job list`** · `--json` Print the result as JSON.

**`cineyml job show`** · `--json` Print the result as JSON.

**`cineyml run status`** · `--json` Print the result as JSON.

**`cineyml run costs`** · `--json` Print the result as JSON.

**`cineyml run resume`** · `--json` Print the result as JSON.

**`cineyml generate`** · `--dry-run` Resolve inputs and check the budget without contacting the provider or starting synthesis. `--json` Print the result as JSON.

**`cineyml cut list`** · `--json` Print the result as JSON. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml cut status`** · `--json` Print the result as JSON. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml audio export`** · `--approved` Use an approved cut. `--profile` Choose a mastering profile. Normalization is off by default. `--checks` Choose a named check set. Use none to suppress configured checks. `--only` Run just this quality check. Repeat for more. `--all` Run all quality checks. `--strict` Return an error on failed or unavailable checks. `--advisory` Report findings without failing the operation. `--cut` Choose a working cut by ID. Defaults to main.

**`cineyml render`** · `--animatic` Create a separate preview using draft images and temporary audio. `--variant` Choose a named canvas and framing. Default project choice. `--all-variants` Render all declared formats separately. Report partial failures and exit nonzero. `--cache` Cache sections in the output directory and reuse valid sections when rendering again or resuming. `--chunk-frames` Set the number of frames per cached section. Enables caching. Default 250. `--jobs` Render 1 to 32 sections in parallel. Enables caching. Default 1. `--verify-cache` Compare cached pixels and audio samples with a fresh sequential render before encoding. Requires extra disk space. `--subtitles` Burn captions into the picture using the project font. Omit this option for a clean picture. `--shot` Render one shot including overlapping images and audio. `--scene` Render a continuous passage of a scene. `--sequence` Render a continuous passage of a sequence. `--range` Specify times in the full cut as seconds, frame numbers such as 50f or timecode HH:MM:SS:FF. The end is exclusive. `--passage` Select a scene or sequence passage, counting from 1. Required for repeated passages. `--scale` Scale a separate preview by a factor above 0 and up to 1. Both dimensions must be whole pixels. Use 0.5 to halve each dimension. `--preview` Write a separate fast review at half scale, CRF 30, ultrafast and AAC 96k by default. `--encode-profile` Choose a named MP4 profile for this invocation. `--crf` Constant quality 0 to 51. Lower is better, zero is lossless H.264. `--video-bitrate` Average video rate in bits/s or k or M. Replaces inherited CRF. `--maxrate` Cap the video rate with a matching buffer size. `--bufsize` VBV buffer in bits or k or M. Requires --maxrate. `--no-vbv` Clear inherited video buffer constraints. `--preset` libx264 speed from ultrafast to veryslow. `--audio-bitrate` AAC bitrate in bits/s or k or M. `--video-codec` MP4 video codec. Currently libx264. `--audio-codec` MP4 audio codec. Currently aac. `--dry-run` Resolve dimensions and settings without encoding or publishing. `--json` Print the effective settings, target, time window and frame count as JSON. `--profile` Choose a mastering profile. Normalization is off by default. `--checks` Choose a named check set. Use none to suppress configured checks. `--only` Run just this quality check. Repeat for more. `--all` Run all quality checks. `--strict` Return an error on failed or unavailable checks. `--advisory` Report findings without failing the operation. `--solo` With --animatic, listen only to this track or group. Repeat to combine selections. `--mute` With --animatic, mute this track or group. Repeat as needed. Muting takes precedence over --solo. `--approved` Render a frozen cut and verify its original media. Incompatible with --animatic. `--cut` Choose a working cut by ID. Defaults to main. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml subtitles export`** · `--cut` Choose a working cut. Defaults to main. `--approved` Use an approved cut.

**`cineyml storyboard`** · `--shot` Show only this shot, its direction and the surrounding continuity states. `--html` Write a self-contained HTML storyboard with thumbnails to the output directory. `--json` Print the shots as JSON. `--layout` With --html, choose auto (default, responsive), desktop (wide shot index) or mobile (one column with touch navigation). Each layout has its own output file. `--cut` Choose a working cut by ID. Defaults to main. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml doctor`** · `--json` Print a JSON report with English keys.

**`cineyml validate`** · `--full` Check the size and SHA-256 digest of every registered candidate. `--cut` Choose a working cut by ID. Defaults to main. `--json` Report validated scene and shot counts in JSON. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml screenplay list`** · `--json` Print scenes as JSON.

**`cineyml cut approve`** · `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml sheet list`** · `--state` Choose a character state. Default base. `--shot` Use effective scene and shot states. `--cut` Choose the working cut for --shot. Default main. `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml sheet show`** · `--state` Choose a character state. Default base. `--view` Choose one declared panel. Requires --sheet on subject show. `--draft` Use the selected draft explicitly. `--revision` Pin a numbered sheet revision. `--shot` Use effective scene and shot states. `--cut` Choose the working cut for --shot. Default main. `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml sheet check`** · `--state` Choose a character state. Default base. `--view` Choose one declared panel. Requires --sheet on subject show. `--draft` Use the selected draft explicitly. `--revision` Pin a numbered sheet revision. `--shot` Use effective scene and shot states. `--cut` Choose the working cut for --shot. Default main. `--four` Also require four standard body or face views. `--tolerance` Maximum relative span difference, default 0.05. `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml sheet compare`** · `--state` Choose a character state. Default base. `--shot` Use effective scene and shot states. `--cut` Choose the working cut for --shot. Default main. `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml sheet export`** · `--state` Choose a character state. Default base. `--view` Choose one declared panel. Requires --sheet on subject show. `--draft` Use the selected draft explicitly. `--revision` Pin a numbered sheet revision. `--shot` Use effective scene and shot states. `--cut` Choose the working cut for --shot. Default main. `--output` New HTML file in the output directory. Default study-SHEET-LAYOUT.html. `--layout` desktop (default) or mobile. `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml sheet set`** · `--state` Choose a character state. Default base. `--file` Project YAML mapping or - for stdin. `--view` Patch only this panel. `--dry-run` Validate and print the proposed change without saving. `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml sheet select`** · `--state` Choose a character state. Default base. `--revision` Existing revision number. `--dry-run` Validate and print the proposed change without saving. `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml sheet approve`** · `--state` Choose a character state. Default base. `--dry-run` Validate and print the proposed change without saving. `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml variant list`** · `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml variant add`** · `--width` Even canvas width. `--height` Even canvas height. `--fit` Use cover (default) or contain. `--background` Six RGB hex digits for contain. `--profile` Default encoding profile for this format. `--default` Use this format for unqualified renders. `--dry-run` Validate the diff without saving it. `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml variant show`** · `--cut` Choose a cut. Default main. `--resolved` Resolve the full input, provenance and local frame zero. `--draft` Inspect selected previews instead of approved alternatives. `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml variant frame`** · `--shot` Target a shot definition. For comparison, give its occurrence ID. `--occurrence` Target only a named occurrence instead of --shot. `--dry-run` Validate the diff without saving it. `--rect` Static oriented rectangle. Default normalized units. `--units` Use pixels or normalized units with --rect. `--focus` Normalized focus pair. Clamped to the image. `--at` Append or update a local point, e.g. 24f. Omit for a static focus. `--zoom` Cover zoom from 1 to 32. `--easing` Arrival interpolation. Default linear. `--alternate` Frame a new revision of the selected alternate. `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml variant source`** · `--shot` Target a shot definition. For comparison, give its occurrence ID. `--occurrence` Target only a named occurrence instead of --shot. `--dry-run` Validate the diff without saving it. `--media` Portable media ID. `--asset` Visual asset ID. Defaults to its approved candidate. `--candidate` Specific asset candidate. `--start` Video source offset in seconds. `--policy` Reject short videos (trim) or freeze the last frame (hold). `--audio` Use this take's embedded audio instead of the original video audio. `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml variant select`** · `--shot` Target a shot definition. For comparison, give its occurrence ID. `--occurrence` Target only a named occurrence instead of --shot. `--dry-run` Validate the diff without saving it. `--revision` One-based saved take number. `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml variant approve`** · `--shot` Target a shot definition. For comparison, give its occurrence ID. `--occurrence` Target only a named occurrence instead of --shot. `--dry-run` Validate the diff without saving it. `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml variant reset`** · `--shot` Target a shot definition. For comparison, give its occurrence ID. `--occurrence` Target only a named occurrence instead of --shot. `--dry-run` Validate the diff without saving it. `--inherit-source` Keep saved framing and alternate history. Inherit the parent source. `--original` Use the original shot even if its parent has a replacement. `--remove` Delete the override and its local history. `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml variant compare`** · `--cut` Choose a cut. Default main. `--shot` Target a shot definition. For comparison, give its occurrence ID. `--variants` Comma-separated formats. Default all. `--frame` Zero-based local frame. Default 0. `--time` Local time in seconds, instead of --frame. `--guides` Show safe margins over the previews. `--draft` Use selected drafts. `--output` New HTML path under the output directory. `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml review`** · `--cut` Choose a working cut. Default main. `--approved` Choose a recorded approval instead of a working cut. `--cuts` Compare equivalent cuts at different rates. Comma-separated, in output order. `--variant` Choose one named format. Default project choice. `--variants` Comma-separated formats, up to four. `--animatic` Read full animatics instead of full films. `--sequence` Limit to a sequence. `--scene` Limit to a scene. `--shot` Limit to a single shot occurrence. `--passage` One-based scene or sequence passage. `--range` Absolute start and exclusive end as seconds, Nf or timecodes. `--samples` first,middle,last (default), a subset or none. Named events alone default to none. `--events` Comma-separated event, cue, cut, transition or all. `--event` Sample only matching event names by default. Repeat to combine. `--offsets` Offsets around markers in frames. Default -1,0,1. Use --offsets=-1,0,1. `--limit` Maximum distinct samples, 1 to 2000. Default 600. `--size` Thumbnail long edge, 64 to 1280. Default 480. `--frames-dir` Write selected unique JPEGs to a new directory under the output folder. `--html` Write a new offline HTML viewer with embedded samples. `--output` New HTML path under the output directory. Default review-CUT-KIND.html. `--layout` Viewer layout, desktop (default) or mobile. `--originals` Include available full sources with crop outlines in HTML. No downloads. `--guides` Start the HTML viewer with safe margins enabled. `--json` Print stable JSON instead of the terminal summary. `--analysis-cache` Reuse verified facts (auto), renew them (refresh) or bypass disk (off). `--cache-stats` Print probe counts to stderr or wrap JSON in result and analysis_cache.

**`cineyml cache analysis stats`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml cache analysis clear`** · `--media` Limit removal to one media digest, including aliases. Default all. `--dry-run` List counts without deleting any entries. `--json` Print stable JSON instead of the terminal summary.

**`cineyml cache analysis prune`** · `--max-size` Target in bytes, KiB, MiB or GiB. `--dry-run` List counts without deleting any entries. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media note list`** · `--media` Restrict to notes on this source. `--scope` Exact scope (whole, picture or audio). Default all. `--frame` Zero-based source frame. Includes full-source notes. Excludes --time. `--time` Exact source seconds. Includes full-source notes. Excludes --frame. `--category` Exact category. `--status` Filter open or resolved notes. `--priority` Exact priority. `--tag` Match one tag. `--text` Case-insensitive substring in note text. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media note search`** · `--media` Restrict to notes on this source. `--scope` Exact scope (whole, picture or audio). Default all. `--frame` Zero-based source frame. Includes full-source notes. Excludes --time. `--time` Exact source seconds. Includes full-source notes. Excludes --frame. `--category` Exact category. `--status` Filter open or resolved notes. `--priority` Exact priority. `--tag` Match one tag. `--text` Case-insensitive substring in note text. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media note backlinks`** · `--media` Restrict to notes on this source. `--scope` Exact scope (whole, picture or audio). Default all. `--frame` Zero-based source frame. Includes full-source notes. Excludes --time. `--time` Exact source seconds. Includes full-source notes. Excludes --frame. `--category` Exact category. `--status` Filter open or resolved notes. `--priority` Exact priority. `--tag` Match one tag. `--text` Case-insensitive substring in note text. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media note add`** · `--file` Read a UTF-8 YAML mapping from a project file or - for stdin. `--dry-run` Validate and print the proposed change without saving. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media note show`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml media note update`** · `--file` Read a UTF-8 YAML mapping from a project file or - for stdin. `--dry-run` Validate and print the proposed change without saving. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media note resolve`** · `--dry-run` Validate and print the proposed change without saving. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media note reopen`** · `--dry-run` Validate and print the proposed change without saving. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media note remove`** · `--dry-run` Validate and print the proposed change without saving. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media origin attach`** · `--file` Read a UTF-8 YAML mapping from a project file or - for stdin. `--run` Use an existing project run. Choose exactly one of --run and --file. `--replace` Replace an existing manual record only. `--dry-run` Validate and print the proposed change without saving. `--json` Print stable JSON instead of the terminal summary.

**`cineyml media origin show`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml media origin inputs`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml media origin results`** · `--json` Print stable JSON instead of the terminal summary.

**`cineyml media origin draft`** · `--json` Print stable JSON instead of the terminal summary.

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
cineyml server setup studio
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

Start in a new project with a configured media library. Writing the story needs no generation account. For the last two commands, first import a video as media ID `take`, for example with `cineyml media import ../take.mp4 --id take`.

```sh
printf 'One traveller.\nOne unexpected departure.\n' | cineyml edit set film --field synopsis --file -
echo 'title: Encounter' | cineyml edit set act a --file -
echo '{title: Discovery, act: a}' | cineyml edit set sequence discovery --file -
echo '{heading: Cave, sequence: discovery}' | cineyml edit set scene cave --file -
echo 'summary: A shadow crosses the mouth of the cave.' | cineyml edit set beat shadow --scene cave --file -
echo 'content: [{type: action, beat: shadow, text: The traveller turns.}]' | cineyml edit set scene cave --file -
cineyml edit get scene cave --json
echo '{scene: cave, beats: [shadow], source: {media: take}}' | cineyml edit set shot pass --timeline timeline/cave/exit.yml --file -
cineyml edit get shot pass --cut main --json
```

Use `film` without an ID for `title`, `logline`, `synopsis`, `treatment` or `tone`. Other levels take a stable ID. Optional levels can be skipped. Use `character` to define a speaker, `scene.content` for ordered action and dialogue, and `--scene` to identify a beat’s parent. Use `prompt` to manage [local prompt references](#prompt-references). The film title in the screenplay is independent of the project name.

`--file` reads a project-relative UTF-8 YAML mapping, or stdin with `-`. With `--field`, the entire input becomes one literal string. Omitted fields survive. A supplied list or nested mapping replaces the entire previous value. Use YAML `null` to remove an optional field. Standalone `--before` or `--after` moves an existing entry within its file. Moving a numbered scene updates scene numbers. For example, `cineyml edit set scene exit --after cave` changes the screenplay. `cineyml edit set shot close --before wide` changes the cut. For shots use `--cut` to search a particular working cut, default `main`. Shared definitions affect every referencing cut. `--timeline` selects a linked file or adds a new YAML file below `timeline/` with an include at the end of the selected cut.

The editor checks affected documents and working cuts, including references and Git exclusions. Invalid changes fail before publication. Split a shared YAML list or mapping into independent copies before editing it. Unrelated aliases and comments can stay in the document. Use `--dry-run` to inspect the proposed entry, previous values, files and any new order. Remove that option to save. Both commands print JSON, indented by default and compact with `--json`. They do not render, call a provider, approve assets or commit changes.

### Project layout

A film has six levels of detail. The film description, optional acts and sequences, scenes and optional beats lead to **shots**, the renderable units. The screenplay defines story order. The timeline defines edit order. New films use `cineyml_version: "2.0"`. Use the [migration guide](#migrate-a-11-film) for version 1.1.

```text
cineyml.yml            Project identity, file paths and render settings
screenplay.yml          Story, characters, scenes and dialogue
timeline.yml            Main edit
timeline/               Optional scene parts
assets/manifest.yml     Media ID dictionary, descriptions, candidates and approvals
.cineyml/cache/         Replaceable local copies of verified originals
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
| `cineyml asset import <asset-id> <file>` | Register a new candidate. In format 2.0 the bytes go to SSH storage. Select and approve the candidate separately. |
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

These common forms cover cut selection and timing. For encoding, mastering, optional checks, dry runs and JSON see the [per-command options](#options-by-command) or run `cineyml render --help`.

```text
cineyml render [--cut <cut-id> | --approved <cut-id>] [--animatic] [--shot <id> | --scene <id> | --sequence <id> | --range <start> <end>] [--passage <n>] [--scale <factor>] [--solo <name>] [--mute <name>] [--subtitles <language>] [--cache] [--chunk-frames <frames>] [--jobs <workers>] [--verify-cache]
```

```text
cineyml storyboard [--shot <id>] [--json | --html]
cineyml render [--animatic] [--shot <id> | --scene <id> | --sequence <id> | --range <start> <end>] [--passage <n>] [--scale <factor>]
cineyml storyboard [--cut <cut-id>] [--shot <id>] [--json | --html]
cineyml storyboard [--cut <cut-id>] [--shot <id>] --html --layout <auto|desktop|mobile>
cineyml render [--cut <cut-id> | --approved <cut-id>] [--animatic] [--shot <id> | --scene <id> | --sequence <id> | --range <start> <end>] [--passage <n>] [--scale <factor>]
```

`cineyml storyboard` follows the edit, including dialogue, direction, neighbors and missing media. Use `--json` for a `shots` array or `--html` to write a self-contained offline board with embedded JPEGs to `output/film.storyboard.html`. The first frame of the selected source range represents a video. `--shot` selects one occurrence. Missing pictures and unknown durations remain visible. Status values include `open`, `direct`, `preview` and `approved`.

The storyboard shares the [concept layouts](#read-the-film-offline). Use `--layout` with `--html` only. The default `auto` adapts to the window. Run `cineyml storyboard --html --layout desktop` for a shot index with images beside their notes on wide screens. Run `cineyml storyboard --html --layout mobile` for a single column with large links to the previous shot, the index and the next shot. With the default film name these create `output/film.storyboard-desktop.html` and `output/film.storyboard-mobile.html`. Each uses its own receipt. A new export replaces only an unchanged storyboard belonging to the same cut and layout.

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

Choose at most one range selector. Without one you get the entire cut. Basic section outputs add `.section` and legacy scaled outputs add `.small` before the extension. Named profiles, portable scaled renders, preview and encoding overrides get distinct output names. Read `target` in the JSON report. Repeating an output type replaces only a verified file owned by the project. Preserve the hidden `.film.mp4.cineyml.json` receipt. The render report includes frame and sample boundaries. A short excerpt may still need other shots for transitions and sound.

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

Use `ambience` for a looping bed, `sfx` for timed sounds and `video_audio: true` for embedded audio. A J-cut brings sound in before the picture. An L-cut extends ambience after the picture ends. Positive X and Y offsets move right and down. Visible gaps are black. In format 2.0, use a media ID for direct sources and an asset ID for versioned candidates.

### Perspective for stills and video

Use a **homography** to turn a flat picture in space. Start with an illustration in the animatic, then swap in the live take. Both follow the same path. A homography keeps straight lines straight. The surface has no thickness and cannot reveal the back of an object.

#### Tilt a storyboard panel

In this example, `cave` is a scene and `panel-art` is an image in the media library. The right edge recedes as the panel turns. The panel holds its final pose for one second.

```yaml
timeline:
  - id: panel
    scene: cave
    source: {media: panel-art}
    duration: 3
    homography:
      fill: "101820"
      keyframes:
        - time: 0
          pose: {}
        - time: 2
          pose: {yaw: 30, roll: -4, x: -0.05, scale: 0.8}
```

```sh
cineyml render --animatic --shot panel
cineyml render --animatic --preview --shot panel --scale 0.5
cineyml inspect homography --shot panel --frame 12 --json
```

The shot clock starts at output frame zero. Trimming a source, changing its playback rate or rendering part of a shot keeps the same projection at each local frame. Keyframe times can be seconds, `{frame: 24}` or a quoted timecode such as `"00:00:01:00"`. Times must increase and stay within the shot, including its end. The first and last values hold outside the keyframe interval. The only interpolation is `linear` (default). CineYML interpolates each corner or each pose parameter, then computes the matrix. Each pose starts from the defaults. Angles follow the numbers as written, so a roll from 0 to 360 makes one full turn.

| Pose field | Unit and default | Effect of increasing the value |
| --- | --- | --- |
| `pivot` | `[0.5, 0.5]`, both coordinates from 0 to 1 | Moves the rotation center right and down. |
| `scale` | Positive factor, default 1 | Enlarges the surface around the pivot. |
| `pitch` | Degrees, default 0 | Tilts the bottom edge away. |
| `yaw` | Degrees, default 0 | Turns the right edge away. |
| `roll` | Degrees, default 0 | Rotates clockwise in the image plane. |
| `distance` | Positive camera distance in canvas widths, default 2 | Reduces perspective foreshortening. |
| `x`, `y` | Fractions of canvas width and height, default 0 | Shifts the result right or down. Negative values move left or up. |

The order is scale, pitch, yaw, roll, perspective projection around the pivot, then translation. Rotation uses square pixels and the canvas aspect ratio. Pitch and yaw must each stay strictly between −90° and 90°. A point receding by `z` canvas widths scales by `distance / (distance + z)`. Keep the whole plane in front of the camera.

#### Replace the still with video

Use a video ID with at least three seconds of footage and embedded audio. This patch changes the source and keeps the homography. Review the JSON before running the write command. To use a registered candidate instead, supply `source: {asset: panel-takes}` and follow the usual preview and approval rules.

```sh
echo '{source: {media: take}, video_audio: true}' | cineyml edit set shot panel --file - --dry-run --json
echo '{source: {media: take}, video_audio: true}' | cineyml edit set shot panel --file -
cineyml edit get shot panel --json
cineyml render --shot panel
```

Motion inside the clip continues. The transform leaves the frame count and audio timing intact. The working edit, approved snapshots, source packages and render cache retain their own transform settings. An edit invalidates affected image sections. Use `homography: null` in a patch to remove the transform.

#### Pin an image to four corners

For a fixed display, put this mapping on the shot. Use **one** of `corners`, `pose` or `keyframes`. All keys in one move must use the same form.

```yaml
homography:
  corners: [[0.08, 0.06], [0.92, 0.20], [0.92, 0.80], [0.08, 0.94]]
  fill: "000000"
```

The four destination points correspond to the source **top left, top right, bottom right, bottom left**. Coordinates run from 0 to 1 across the canvas, right and down. Pixel `(i, j)` has center `((i + 0.5) / width, (j + 0.5) / height)`. Points can extend beyond the canvas. CineYML clips the result and fills uncovered pixels with the quoted six-digit RGB color (default black). The identity corners are `[[0,0],[1,0],[1,1],[0,1]]`. The rendering tests allow two output pixels for sampling and codec rounding.

To animate the pin, replace the static mapping in one edit.

```sh
cineyml edit set shot panel --file - <<'YAML'
homography:
  interpolation: linear
  keyframes:
    - time: 0
      corners: [[0, 0], [1, 0], [1, 1], [0, 1]]
    - time: 2
      corners: [[0.08, 0.06], [0.92, 0.20], [0.92, 0.80], [0.08, 0.94]]
YAML
```

The main picture is color corrected, fitted and cropped before pan, zoom and shake. The homography then projects that picture. For a transparent insert, use the same mapping **without** `fill` on an entry in `tracks.video`. The coordinates refer to the layer's own width and height. Layer effects, opacity and masks move with the projected layer. Its clock continues across shot boundaries. CineYML places the layers, applies the sequence and shot effects and blends the two independently projected sides of a transition. Final grading and screen-space titles follow. FFmpeg handles the projection in the existing 4:4:4 pipeline. No OpenCV installation is required for this feature.

#### Inspect a projection without rendering

```text
cineyml inspect homography (--shot ID | --layer ID) [--frame N] [--all-frames] [--cut ID | --approved ID] [--json]
```

Use a shot occurrence or a visible video layer with a homography. Frame 0 is its first visible frame. The working cut defaults to `main` and uses preview candidates when specified. Use `--approved main` to read the frozen edit with the durations of its approved takes. The command reports normalized corners and the source-to-destination 3×3 matrix before screen overlays. Multiply the matrix by the column `[x, y, 1]` and divide the first two results by the third. The JSON report includes the local time, dimensions, frame count and number of checked frames. No output file is created.

```sh
cineyml inspect homography --shot panel --frame 24 --all-frames
cineyml inspect homography --layer display --cut alternate --json
cineyml inspect homography --shot panel --approved main --json
```

A normal read checks the authored keys and the requested frame. CineYML also detects folds between linearly moving corners. Use `--all-frames` to check every frame of a move before encoding. The command still prints just one matrix. An invalid ID, out-of-range frame, crossing edges, near-singular plane or camera crossing returns a nonzero exit status. With `--json`, a projection error is a JSON object on stderr. A real encode checks the geometry it needs before publishing its output.

### Motion and edit boundaries

Optional Ubuntu packages for analysis are installed with `sudo apt install python3-opencv python3-numpy`. The analysis worker tries the active Python environment and then `/usr/bin/python3` in isolated mode. The normal renderer and project editor do not require these packages.

```text
cineyml inspect motion [VIDEO] [--shot ID] [--cut ID] [--region X Y W H] [--first N] [--end N] [--freeze N] [--expect DIRECTION] [--json]
cineyml inspect join LEFT RIGHT [--json]
```

Run `cineyml inspect motion --shot pass --json` to measure the preview source for a shot occurrence. To compare takes, pass a video media ID as well. This overrides the source without changing the shot. Use `--cut` with `--shot` to choose another working cut. CLI options override the optional shot block below.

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

### Dense screen motion

```bash
cineyml inspect motion take --grid 100 100 --first 0 --end 3 --jsonl
cineyml inspect motion take --grid 16 9 --crop 0 0 640 360 --end 2
```

A fixed grid measures many directions at once. Set `inspection: {grid: [100, 100], first: 0, end: 3}` on a shot or override it on the CLI. Columns come first. Grid mode processes native source frames with OpenCV DIS or a Farneback fallback for small frames. The crop is fixed in source pixels. It cannot be combined with a tracked region. The maximum is one cell per pixel. Three frames yield two fields. Use small ranges and `--jsonl` for large grids. For example, a row such as `←2 ·0 ? →3` distinguishes leftward movement, stillness, insufficient evidence and faster rightward movement. The legend gives the pixel ranges. Start with a coarse grid and request finer analysis only where the directions disagree.

Read from top left in row order. Each cell reports horizontal and vertical displacement, magnitude in pixels per frame pair, speed per second when timing allows, direction, support, spread and validity. Text shows arrows and speed classes. A dot means measured stillness. A question mark means insufficient evidence. Opposite movements in different cells remain distinct. A field measures screen motion, including camera movement. It does not identify a particular object or measure its speed in km/h.

### Reference material across story levels

Use an ordered `references` list of media links on the film, an act, sequence, scene, beat or shot. The same fields work on bible entries, their states and prompts. Links document creative intent and never add a shot, mix a sound or send a file to a provider. The following commands assume the media IDs already exist.

```bash
echo '{references: [{kind: frame, media: take, frame: 0, purpose: Match the lighting}]}' | cineyml edit set scene cave --file -
cineyml edit get shot pass --include-ancestors --json
cineyml edit get scene cave --resolve-references --json
```

A film, act, sequence, scene, beat, shot or prompt can reuse a whole bible entry with `{kind: bible, entry: ship}` or add a state with `{kind: bible, entry: ship, state: flying}`. Resolution inserts entry references followed by state references at the position of the link. Inspect `cineyml edit get prompt flight --resolve-references --json` after changing the shared reference. A text-only entry remains visible in resolved references. A link describes the intention and leaves the active state for the shot unchanged. Replace a list with `[]` to clear it.

To inspect all six levels together, continue the [terminal example](#writing-a-film-from-the-terminal) in a test film. Each edit below replaces that level’s reference list. The one source frame serves six different purposes, so the contextual result contains six rows in story order. Repeated links share the original file.

```sh
echo '{references: [{kind: frame, media: take, frame: 0, purpose: Palette}]}' | cineyml edit set film --file -
echo '{references: [{kind: frame, media: take, frame: 0, purpose: Mood}]}' | cineyml edit set act a --file -
echo '{references: [{kind: frame, media: take, frame: 0, purpose: Direction}]}' | cineyml edit set sequence discovery --file -
echo '{references: [{kind: frame, media: take, frame: 0, purpose: Setting}]}' | cineyml edit set scene cave --file -
echo '{references: [{kind: frame, media: take, frame: 0, purpose: Shadow}]}' | cineyml edit set beat shadow --scene cave --file -
echo '{references: [{kind: frame, media: take, frame: 0, purpose: Framing}]}' | cineyml edit set shot pass --timeline timeline/cave/exit.yml --file -
cineyml edit get shot pass --include-ancestors --json
```

### Film bible and direction

A physical object such as a helmet is a `prop`. A cave is a `location`. Use `vehicle` for a ship, `costume` for a suit and `character` for a person. Keep identity stable and choose a state for a scene or individual shot. The CLI creates and binds a bible on the first write.

```bash
echo '{kind: prop, description: Flight helmet, states: {sealed: {description: Visor closed}}}' | cineyml edit set bible helmet --file -
echo '{kind: location, description: Lava cave, states: {dark: {description: Only a faint glow}}}' | cineyml edit set bible cave-mouth --file -
echo '{states: {helmet: sealed, cave-mouth: dark}}' | cineyml edit set scene cave --file -
echo '{references: [{kind: bible, entry: helmet, state: sealed, purpose: Match the visor}]}' | cineyml edit set beat shadow --scene cave --file -
cineyml edit get shot pass --include-ancestors --json
```


For a hand-written bible, add `bible: bible/index.yml` under `files` in `cineyml.yml`. An entry can live inline or in a separate project-relative YAML file. In the station sample, the same character wears a damaged coat at the station and an intact one in a flashback.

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
    source: {media: rain}
    duration: 3
    events: {flash: 0.6}
tracks:
  video:
    - {id: inset, media: window, at: 1, duration: 2, width: 320, height: 180, x: 20, y: 30, opacity: 0.8, rank: 1}
  audio:
    - id: score
      group: music
      clips: [{media: theme, duration: 3, loop: true}]
      volume: [{time: 0, value: 0}, {time: 1, value: 0.6}]
    - id: speech
      group: dialogue
      clips: [{media: line, at: 1}]
    - id: thunder
      group: effects
      pan: [{time: 1, value: -1}, {time: 2, value: 1}]
      clips:
        - media: thunder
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
      lut: {media: look, input: bt709, output: bt709, intensity: 0.7}
  look: {color: {temperature: 6300}}
  grain: {strength: 5, seed: 42}
  titles:
    - {text: "The station", at: 0, duration: 2, font: typeface, size: 44, color: "FFFFFF", fade_in: 0.3}
  subtitles:
    de:
      - {text: "Der Zug kommt.", at: 0.2, duration: 1.6, font: typeface}
    en:
      - {text: "Here comes the train.", at: 0.2, duration: 1.6, font: typeface}
```

Set `profile` on a shot or overlay and `finish.output` on the cut. Use `bt709` (default), `smpte170m` or `{file: profiles/source.yml}` pointing to project YAML with one `profile` field. `color` can set `exposure` in stops, `temperature` in kelvin, `contrast` and `saturation` as factors. CineYML converts into BT.709, corrects the source, applies framing and motion, then combines layers. Add `mask: {media: matte, start: 0, invert: false, softness: 2}` to a video layer. White reveals the layer. The mask multiplies existing alpha and opacity. Softness is in pixels.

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

Any prompt type can carry ordered references without a production profile or credentials. Import each source first, for example with `cineyml media import ../sky.png --id sky`. The first `edit set prompt` in a new project creates and binds `generation.yml`. The following example assumes a video with at least 25 frames and the named media IDs.

```sh
cineyml edit set prompt flight --file - <<'YAML'
type: video
text: Follow the craft as it accelerates to the left.
negative_text: No pause at the end.
references:
  - {kind: image, media: sky, purpose: Match the warm light}
  - {kind: image, media: hull, purpose: Preserve the silhouette}
  - {kind: frame, media: take, frame: 24, purpose: Match the sparks}
  - {kind: video, media: take, purpose: Follow the pan}
  - {kind: audio, media: cue, purpose: Time the flyby}
  - {kind: file, media: notes, purpose: Art direction}
YAML
cineyml prompt show flight --json
```

Use `asset: sky` in place of `media` for the approved asset, or add `candidate: cand-example` to identify a particular take. A frame uses either an integer `frame` or a source `timecode` such as `"00:00:00:12"`. Errors identify the prompt and zero-based reference index. Replace the `references` list to add, reorder or remove links, or use `references: []` to clear it. Links never embed, upload, run or commit the referenced files. They are distinct from approved job `inputs`. `prompt show` includes the ordered links in both output modes.

### Local programs and keyframes

Keep the program in its own file. Reuse it with fixed values or keyframes in `generation.yml`. Csound, POV-Ray and Blender share a clock that starts at frame zero of the **job**. Moving the finished candidate in the timeline does not rerun its program. Use `cineyml edit get job ID --json` to see the authored values and `cineyml job parameters ID --frame 12 --json` to read the values at one instant without executing code.

Install the optional visual tools on the machine that generates images. Csound has its own installation instructions below.

```bash
sudo apt install --no-install-recommends povray blender bubblewrap
```

The example uses a format 2.0 film at 24 fps. Add `generation: generation.yml` to `files` in `cineyml.yml` if absent. Declare the outputs in the existing `assets` list in `assets/manifest.yml` and keep any existing media dictionary.

```yaml
assets:
  - {id: flyby, kind: video, description: Flight study, candidates: []}
  - {id: pose, kind: image, description: Open wings, candidates: []}
  - {id: engine, kind: sound, description: Engine test, candidates: []}
```

Use the following production document with your own three source files. Keep only the programs, routes and jobs you use. Each program name is local to a route.

```yaml
profiles:
  default:
    routes:
      video.render:
        adapter: local
        programs:
          ship:
            renderer: blender
            file: programs/ship.py
            model: ship-model
            controls:
              Wing: {min: 0, max: 90}
              Light: {default: 0.6}
      image.render:
        adapter: local
        programs:
          study: {renderer: povray, file: programs/study.pov}
      sound.synthesize:
        adapter: csound
        programs:
          drive: {file: programs/drive.csd, controls: {Power: {min: 0, max: 1}}}
jobs:
  - id: flight
    operation: video.render
    target_asset: flyby
    content: {program: ship}
    requirements: {width: 1920, height: 1080, duration_seconds: 2}
    candidate_count: 1
    parameters:
      Wing:
        interpolation: smooth
        keyframes: [{frame: 0, value: 0}, {time: 1, value: 90}]
  - id: poster
    operation: image.render
    target_asset: pose
    content: {program: study, frame: 24}
    candidate_count: 1
    parameters: {Wing: 90}
  - id: power
    operation: sound.synthesize
    target_asset: engine
    content: {program: drive}
    requirements: {duration_seconds: 2}
    candidate_count: 1
    parameters:
      Power:
        interpolation: smooth
        keyframes: [{frame: 0, value: 0}, {timecode: "00:00:01:00", value: 1}]
```

**Reading and editing controls.** Use numeric constants or a list of 1 to 4,096 keyframes. Each keyframe contains a numeric `value` and exactly one of `frame` (nonnegative integer), `time` (seconds) or `timecode` (quoted HH:MM:SS:FF). Times must increase. The endpoint values extend in both directions. Interpolation is `linear` by default, `hold` for a step at the next keyframe or `smooth` for a cubic ease with zero endpoint slopes. Parameter names use ASCII letters, digits and underscores, starting with a letter. Reserve `CY_`, `clock`, `frame_number`, `take` and `duration_seconds`. Optional `controls` restrict the names and specify inclusive bounds. A declared control without a default needs a value on every job.

```sh
cineyml job parameters flight --frame 12 --json
cineyml job parameters power --time 0.5 --json
cineyml job parameters flight --timecode 00:00:00:12
echo '{parameters: {Wing: 45, Light: 0.8}}' | cineyml edit set job flight --file - --dry-run
cineyml generate flight --dry-run --json
cineyml generate flight
cineyml asset show flyby
```

The first two queries return `Wing: 45` and `Power: 0.5` at 24 fps. Remove the edit's `--dry-run` to replace the entire parameter map. Validate changes before generation. The final `generate` command executes the program and imports a new candidate. Select and approve it separately. The run log records source content, checksums, parameters and renderer version.

**Blender.** Import a model using `cineyml media import ../ship.blend --id ship-model`. Use a model, a project-relative Python script or both. The adapter opens the model with automatic script execution disabled, sets scene custom properties by parameter name and evaluates native frame 1 for job frame 0. The optional external script defines `configure(scene, ctx)`. It receives `values`, `time` in seconds, `frame`, `fps`, `take` starting at 1, `width` and `height`. For a ship with an object named Wing, `programs/ship.py` could contain the following.

```python
import math

def configure(scene, ctx):
    scene.render.engine = "CYCLES"
    scene.objects["Wing"].rotation_euler.z = math.radians(ctx["values"]["Wing"])
```

Use a camera and a scene suitable for background rendering. Cycles uses the CPU. Input files are staged beside `model.blend`. For example, `resources: {hull.png: hull-texture}` makes the registered original available as `//hull.png`. Use `includes: {rig.py: programs/rig.py}` for additional Python source files. See the [Blender command-line options](https://docs.blender.org/manual/en/latest/advanced/command_line/arguments.html).

**POV-Ray.** Each frame receives numeric declarations named after the parameters, plus `CY_Frame`, `CY_Time`, `CY_Fps` and `CY_Take`. The built-in [clock](https://wiki.povray.org/content/Reference:Animation_Options) receives job time in seconds. Use `includes: {ship.inc: programs/ship.inc}` to stage a source include for `#include "ship.inc"`. Choose parameter names that are valid POV-Ray identifiers. A small standalone `programs/study.pov` for testing the angle is shown below.

```pov
#version 3.7;
global_settings { assumed_gamma 1.0 }
camera { location <0, 0, -6> look_at 0 }
light_source { <-3, 5, -4> color rgb 1 }
box { <0, -0.1, -0.1>, <1.7, 0.1, 0.1> rotate z*Wing pigment { color rgb <1, 0.45, 0.12> } }
```

**Csound 7.** Existing scalar parameters remain available as orchestra and score macros. Place `#include "cineyml.inc"` before the instruments in your external `.csd` to use keyframes. For example, read `kPower CineYML_Power` inside the instrument. The generated control opcode accepts both fixed and animated values. It reads [absolute control cycles](https://csound.com/docs/manual/timek.html) throughout the job. A later instrument starts at the current position in the curve. Csound resolves intermediate values at the control rate, independently of the video frame rate. A time-based value is a control signal and cannot be used as a constant score macro.

**Outputs and trust.** An image job produces one PNG at the selected `content.frame` (default 0). Video jobs produce silent H.264 MP4 files at the project rate. Use a duration giving a whole number of frames. A two-second job at 24 fps renders frames 0 through 47. Mix sound in the film. Dimensions default to the project size. Set width and height together from 16 to 16,384 pixels, using even sizes for video. Each visual take is limited to 100,000 frames and one hour. Allow space for intermediate PNGs. Use `CINEYML_SCRATCH` to move temporary work.

Review external programs before executing them, including after importing an archive. Only run code you trust. The visual adapters use bubblewrap with an isolated network namespace, a read-only input directory and a temporary output directory. They do not inherit login credentials. Missing tools, unsafe paths, conflicting declarations and invalid frames stop generation. A dry run checks the request without executing the program. The [source archive](#archive-and-restore-a-film) carries declared scripts, includes, models and resources. Install compatible renderers on the destination machine.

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

### Film subjects and Kling Elements

Give a recurring figure, creature, place, vehicle, costume, prop or effect one identity in the film bible. A screenplay scene describes an action. A subject of kind `location` describes its setting. The Kling adapter can turn a location into a Scene element, or a vehicle into an Item. Your screenplay keeps its own names.

The following format 2.0 example assumes approved image assets `ship-front` and `ship-side`. These can also be image references by media ID. The first different image becomes the cover. State references follow the base references.

```sh
cineyml edit set bible ship --file - <<'YAML'
kind: vehicle
description: Living ship with ribbed amber skin
references:
  - {kind: image, asset: ship-front}
  - {kind: image, asset: ship-side}
states:
  resting: {description: Wings folded}
  flying: {description: Wings open under white lightning}
YAML
cineyml edit set prompt flight --file - <<'YAML'
type: video
text: Follow the ship as it crosses the ravine from right to left.
subjects: [{entry: ship, state: flying}]
YAML
cineyml subject list
cineyml subject show ship --state flying --json
cineyml subject status --prompt flight --history --json
cineyml subject sync --prompt flight --dry-run --json
```

A prompt can name several subjects. Use `character`, `creature`, `location`, `prop`, `vehicle`, `costume` or `effect` in the bible. Only `entry` and optional `state` belong in each prompt subject. Ordinary prompt `references` stay available for research. The `subjects` field actively requests visual continuity and can send media during a generation order.

**Keep accounts separate.** A binding lives under `$XDG_CONFIG_HOME/cineyml/subjects` (default `~/.config/cineyml/subjects`). It is private to the user, project ID, provider, access method, account alias, subject, state and version. Keep this directory outside the project. Bindings stay out of the film, concept HTML and source archive. A changed description, media identity or approval can make the current binding stale. Older versions remain available when the matching film version returns. Status and history are local snapshots. A second workstation can bind an existing element or create one from the same sources.

**Use an existing element** with the [official Kling app CLI](https://kling.ai/app/mcp/guide). Sign in separately, verify the account, then use a different local alias for each login. `--account` does not switch the signed-in user. Substitute the element ID returned by the library.

```sh
cineyml kling app account --submit
cineyml kling element list --submit --json
cineyml kling element show 42 --submit --json
cineyml subject bind ship --state flying --external-id 42 --account studio --submit
cineyml subject status ship --state flying --account studio --history
```

**Create a missing version** with `subject sync`. The default is an offline plan. Only add `--submit` when you intend to contact the provider and accept possible charges. Use one entry, the subjects of a prompt or, without a selector, every base entry and state. An unavailable subject blocks batch creation. Existing bindings are reused. After an uncertain submission, check the library and bind the result manually. A project budget blocks direct creation.

```sh
cineyml kling app tool_list --submit --json
cineyml subject sync ship --state flying --account studio --name Glider --tag Items --dry-run
cineyml subject sync ship --state flying --account studio --name Glider --tag Items --submit
cineyml subject sync --prompt flight --account studio --dry-run
```

Supply two to four distinct images. If you have more views, use `cineyml subject sync ship --state flying --image front-view --image side-view --dry-run` with the media IDs from `subject show`. The first image is the cover. For a video subject, explicitly pass `--video MEDIA` with a referenced video ID. Check the provider's rules for voice capture and consent before using video. App tags come from the live catalog. Use `--name`, `--tag` or `--description` on a single subject to override provider metadata at creation. These fields leave the film identity intact.

**Count the slots before generating.** Check `cineyml kling app who_am_i --submit` for current models, types and limits. This example previews one app order with an explicit combined limit.

```sh
echo '{"model":"kling-video-v4_0","aspect_ratio":"16:9","prompt":{"$prompt":"flight"}}' |
  cineyml kling app omni_ref_video --account studio --data - --max-references 7 --dry-run --json
```

Inspect `subject_plan` for each method, image and element counts, other inputs and total. With the two views above, one current element replaces two image inputs and occupies one element slot. An element still counts toward the combined limit. Use `--subject-mode elements` to require bindings, `images` to require image references or `text` for descriptions alone. The default `auto` tries elements, then images, then text as the route permits. CineYML rejects overfilled requests without trimming sources. Adjust the method or the subject selection and preview again.

CineYML plans app Elements on `omni_ref_video` with `kling-video-v4_0` and `kling-video-v4_0_flash`. Its offline safeguards allow up to 10 subject images, 7 elements including up to 3 video elements and 15 combined inputs on these routes. Lower the limits using `--max-references` and `--max-elements`. Zero elements disables element resolution. The saved image count deduplicates shared originals. For another Omni model, explicitly supply a positive element limit only after confirming support. Actual limits can be stricter. Model access and the [app CLI](https://www.npmjs.com/package/@klingai/cli-global) depend on your account. On submission CineYML checks the bound app ID, name and type before reusing it.

**Developer accounts** are independent. Use `--provider kling --via api --account studio` with the corresponding developer token. Use `--page` to locate an existing element for `subject bind`. For [developer element creation](https://kling.ai/document-api/api/video/3-0-omni/elements), choose a name of at most 20 characters and a description of at most 100. Use a character for a video element. Repeat the same sync with `--submit` to query a pending task. Only a successful result provides the reusable element ID.

```sh
cineyml subject sync ship --state flying --via api --account studio --dry-run
cineyml subject status ship --state flying --via api --account studio --json
```

For a managed job with the corresponding developer route, set `prompt: flight` and optionally `subject_mode: elements` on the job in `generation.yml`. Check `cineyml generate JOB-ID --dry-run --json` first. The managed `kling-3.0-omni` route supports Elements. The managed `kling-4.5-preview` route uses text for subjects in automatic mode, alongside any explicit start and end frames. Managed jobs keep a version fingerprint in the run log. The adapter supplies the actual subject IDs at submission.

**Direct app maintenance** uses `cineyml kling app TOOL --data -` with JSON. For `element_create`, provide `name`, `description`, `tag` and either `cover` with a `secondary` array of one to three approved image asset IDs or one `video` asset ID. The optional `voice` is an approved MP3 asset ID. For `element_update`, supply `id` and changed fields, keeping the cover. To remove an existing voice, use an empty string. For `element_delete`, send only `id`. Live updates and deletions require both `--submit` and `--confirm ACCOUNT:ID`. They affect the provider library and can affect other films. Prefer a new version for a different design.

```sh
echo '{"name":"Glider","description":"Amber ship","tag":"Items","cover":"ship-front","secondary":["ship-side"]}' |
  cineyml kling app element_create --data - --dry-run
echo '{"id":"42","name":"Glider"}' | cineyml kling app element_update --data - --dry-run
echo '{"id":"42"}' | cineyml kling app element_delete --data - --dry-run
```

### Reusable Kling elements

The earlier managed alias workflow below remains available independently. Choose either a prompt with subjects or an explicit job element list for each order.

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

The tests also need `fonts-dejavu-core`, `bubblewrap`, `strace` `blender`, `povray` and the Csound 7 executable on `PATH`. CI installs an independent OpenTimelineIO reader in a separate Python 3.13 environment for the interchange tests. The CineYML CLI itself runs on Python 3.14 and writes OTIO JSON without requiring that reader.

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

The [native SpecRoad project](spec/specroad.json) is the source of truth. The [specification](spec/generated/CineYML.html) and [implementation plan](spec/generated/CineYML-Implementierungsplan.html) are German offline documents. Open them from the source distribution or download them together from the release. The [plan source](spec/spec/implementation-plans/SR-IPLAN-5T0GDQNMT2P47DQMRC8V8W6BEH.md) lists acceptance criteria, dependencies and the implementation milestones through 3.3. See the [SpecRoad guide](spec/README.md) and [contributor instructions](AGENTS.md).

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
cineyml inspect sync VIDEO AUDIO [--window-ms N] [--silence-db DB] [--delay-ms N] [--tolerance-ms N] [--json]
```

Use media IDs in format 2.0 and project-relative paths in legacy projects. The audio argument can be a video with sound. Use the same ID twice for a clip with its original sound. The analysis uses the first audio stream decoded at 48 kHz stereo. NumPy measures non-overlapping windows of 50 ms by default. Choose 10–1000 ms with `--window-ms`. The quiet threshold defaults to −60 dBFS and accepts integers from −119 to 0 with `--silence-db`. The two commands print text or compact JSON with `--json`. Neither writes media.

`sound` reports RMS and peak dBFS, right minus left in dB, dominant frequency and the spectral energy fractions below 200 Hz and from 6 kHz. A positive channel difference means the right channel is louder. The level floor is −120 dBFS. An attack marks a rise of at least 10 dB between adjacent windows that ends above the quiet threshold. An attack within the first window cannot be detected this way.

`inspect sync` detects mean brightness changes of at least 35 code values and tests each against the audio attack times. Both sources start at zero. Picture timing uses presentation timestamps with a nominal-rate fallback. Audio times are the starts of measurement windows. A hard cut can look like lightning and any sharp attack can count as a sound. This measures timing only.

```bash
cineyml inspect sync take cue --window-ms 10 --delay-ms 50 --tolerance-ms 10 --json
```

For a flash at 250 ms, a delay of +50 ms and a tolerance of 10 ms, any attack from 290 through 310 ms counts. A negative delay expects an earlier sound. By default the delay is zero and tolerance is half the analysis window. The report includes `coincident`, `coincident_attacks_ms`, the target and the residual error for each event. A single attack may fall inside several windows. The command never assigns sounds to specific objects or shifts the edit. Use an audio clip's event offset to change timing.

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

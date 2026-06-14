# CineYML

CineYML is a YAML-based cinematic animatic renderer built on top of MoviePy.

Create animatics, storyboards, previs videos and cinematic prototypes using YAML instead of editing timelines manually.

## Features

### Media Sources

- Images (`.png`, `.jpg`, `.jpeg`, `.webp`)
- Videos (`.mp4`, `.mov`, `.mkv`, `.avi`, `.webm`)
- Automatic fit-to-frame
- Automatic center crop
- Placeholder clips for missing assets
- Strict validation mode

### Camera Motion

#### Keyframe Motion

```yaml
motion:
  keyframes:
    - time: 0
      zoom: 1.0
      x: 0
      y: 0

    - time: 5
      zoom: 1.5
      x: 100
      y: 50
```

#### Legacy Motion

```yaml
motion:
  zoom_start: 1.0
  zoom_speed: -0.05
  zoom_min: 1.0
  zoom_max: 2.0

  anchor_x: 0.5
  anchor_y: 0.5

  move_x_start: 0
  move_x_speed: 10

  move_y_start: 0
  move_y_speed: 0
```

Supported:

- Zoom in
- Zoom out
- Pan
- Camera drift
- Anchor points
- Keyframe interpolation

### Camera Shake

```yaml
shake:
  start: 2.0
  duration: 1.5
  strength: 6
  fps: 25
  seed: 1234
```

### Audio

#### Ambience

```yaml
ambience:
  - file: wind.wav
    volume: 0.5
    loop: true
```

#### Sound Effects

```yaml
sfx:
  - file: hit.wav
    at: 2.5
    volume: 0.8
```

Supported:

- Multiple ambience tracks
- Multiple SFX tracks
- Looping
- Volume control
- Fade in
- Fade out

### L-Cuts

```yaml
l_cut:
  duration: 2.0
```

### J-Cuts

```yaml
j_cut:
  file: next_scene.wav
  before: 1.0
```

### Audio Transitions

```yaml
audio_transition:
  type: crossfade
  duration: 1.0
```

Supported:

- fade_in
- fade_out
- crossfade

### Visual Transitions

```yaml
transition:
  type: crossfade
  duration: 1.0
```

Supported:

- cut
- crossfade
- fade_to_black
- fade_from_black
- fade_to_white
- fade_from_white
- dip_to_black
- dip_to_white

## Requirements

### Python

- Python 3.10 or newer

### FFmpeg

FFmpeg must be available in PATH.

Verify installation:

```bash
ffmpeg -version
```

### Install Dependencies

Using requirements.txt:

```bash
pip install -r requirements.txt
```

Or manually:

```bash
pip install moviepy numpy pillow pyyaml
```

Example requirements.txt:

```text
moviepy
numpy
pillow
pyyaml
```

## Getting Started

Clone the repository:

```bash
git clone https://github.com/cdoehn/cineyml.git
cd cineyml
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Generate the example assets:

```bash
python example/build_example.py
```

Render the example project:

```bash
./render.sh example/demo.yml
```

## Example Project

Generate all demo assets:

```bash
python example/build_example.py
```

The script generates:

```text
example/assets/images/
example/assets/audio/
example/assets/videos/
```

Then render:

```bash
./render.sh example/demo.yml
```

## LUFS Analyzer

CineYML includes a helper tool for measuring:

- Duration
- Integrated Loudness (LUFS)
- Peak Level

Usage:

```bash
./lufs.sh example/assets/audio
```

Example output:

```text
FILE                                     DURATION   LUFS       PEAK
wind.wav                                 6.0        -32.1      -7.3
ambience.wav                             8.0        -28.5      -5.1
```

## Project Structure

```text
cineyml/
├── cineyml.py
├── render.sh
├── lufs.sh
├── requirements.txt
├── LICENSE
├── README.md
├── example/
│   ├── demo.yml
│   ├── build_example.py
│   └── assets/
└── projects/
```

## Minimal YAML Example

```yaml
project:
  output: output/demo.mp4
  width: 1920
  height: 1080
  fps: 25

timeline:
  - scene: 1
    source: image.png
    duration: 5
```

See `example/demo.yml` for a complete example.

## License

MIT License

See the LICENSE file for details.

## Acknowledgements

Parts of this project were developed with the assistance of AI tools.

# AI Karaoke

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Try%20in%20Browser-72f3ff?style=flat)](https://lout33.github.io/ai-karaoke/)
[![License: MIT](https://img.shields.io/badge/License-MIT-ffe36e.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-38bdf8.svg)](server.py)
[![Zero Node](https://img.shields.io/badge/Dependencies-Zero%20Node-4ade80.svg)](#quick-start)

**An agent-first, zero-Node, local-first AI karaoke creator.** Turn any song file or media URL into a live dual-stem browser player (`http://127.0.0.1:8097/`), word-synced MP4 videos (**16:9 Stage**, **Practice**, and **9:16 Vertical** via Pillow + FFmpeg), and enhanced `.lrc` / `.srt` / `.ass` files — with zero `npm install`, zero cloud lock-in, and strict copyright boundaries.

**[▶ Try the Live Interactive Browser Demo](https://lout33.github.io/ai-karaoke/)** *(plays the built-in original track **Every Prompt** with live Guide Vocal mixing, 0.75×/0.85×/1.0× speed, Stage/Practice views, line looping, or drag-and-drop any local song folder)*

![AI Karaoke Interactive Browser Player — Stage & Practice Controls](docs/player-preview.png)

<details>
<summary>Offline MP4 Exports — 16:9 Stage &amp; Practice Views</summary>

![AI Karaoke Stage Export — Smooth Word Sweep & Next-Line Preview](docs/stage-preview.png)

![AI Karaoke Practice Export — Stanza View](docs/practice-preview.png)

</details>

---

## Quick Start

### Option 1: Paste into your AI Agent (Instant Setup)

Copy and paste this into **Claude Code, Antigravity, Codex, Cursor, or any coding agent**:

```text
Clone https://github.com/lout33/ai-karaoke.git (if not already present), run `python3 scripts/ai_karaoke.py doctor`, and read `AGENTS.md`.

When I give you a song title or media link to make a karaoke version of:
1. Search for accurate official lyrics (or ask me for them) and save them locally under `songs/<slug>/lyrics.txt` (gitignored).
2. Run `python3 scripts/ai_karaoke.py create "<url-or-file>" --slug "<slug>" --lyrics "songs/<slug>/lyrics.txt"`.
3. Check the alignment output (`sequenceSimilarity` and `firstLyricStartSec`), edit `lyrics.txt` and run `python3 scripts/ai_karaoke.py align "<slug>"` (~1s) if needed, then start `python3 server.py --open` (`http://127.0.0.1:8097/`) or render MP4s (`python3 scripts/ai_karaoke.py render <slug>`).

Confirm when http://127.0.0.1:8097/ is running and ask which song we're making first.
```

### Option 2: Run Manually (Zero Node, Zero Build Step)

Requires **Python 3.10+**, **`ffmpeg` / `ffprobe`**, and at least one local stem + Whisper backend (`python3 scripts/ai_karaoke.py doctor` checks everything).

```sh
git clone https://github.com/lout33/ai-karaoke.git
cd ai-karaoke
python3 scripts/ai_karaoke.py doctor
```

Create a karaoke track from a URL or local audio file:

```sh
# With authoritative lyrics (recommended for highest word-sync accuracy)
python3 scripts/ai_karaoke.py create "https://www.youtube.com/watch?v=..." \
  --slug my-song \
  --lyrics path/to/lyrics.txt

# Or URL / local audio only (auto-transcribes vocals and generates editable lyrics.txt)
python3 scripts/ai_karaoke.py create ./my-song.mp3 --slug my-song
```

Re-align in ~1 second after editing `songs/my-song/lyrics.txt` (no re-downloading or re-splitting stems):

```sh
python3 scripts/ai_karaoke.py align my-song
```

Start the local dual-stem browser player (`http://127.0.0.1:8097/`), or double-click [`AI-Karaoke.command`](AI-Karaoke.command) on macOS:

```sh
python3 server.py --open
```

Or export offline MP4 videos directly via **Pillow + FFmpeg** (no Chromium or Node required):

```sh
python3 scripts/ai_karaoke.py render my-song --layout stage --aspect 16:9
python3 scripts/ai_karaoke.py render my-song --layout practice --guide-vocals 0.25 --speed 0.85
python3 scripts/ai_karaoke.py render my-song --aspect 9:16
```

---

## Features

- **Unified Local + Browser Player ([`docs/index.html`](docs/index.html) & [`server.py`](server.py)):**
  - Automatically lists every track under `songs/` alongside the built-in demo, with HTTP `206` byte-range audio seeking and live disk-reload detection when your agent creates or re-aligns a song.
  - Live **Guide Vocal slider (`0%–100%`)** mixing `instrumental.mp3` + `vocals.mp3` in sync, **`0.75× / 0.85× / 1.0×`** pitch-preserved speed, **Stage** vs. **Practice** (stanza) layout, **Loop Line (`L`)**, **Skip Intro**, **Fullscreen (`F`)**, and smooth-sweep vs. snap highlighting.
  - Works offline on GitHub Pages too — drag and drop any `manifest.json` + audio stems from `songs/<slug>/`.
- **Fast Offline MP4 & Subtitle Export ([`scripts/render.py`](scripts/render.py) & [`scripts/align.py`](scripts/align.py)):**
  - Renders 16:9 Stage, Stanza Practice, or 9:16 Vertical MP4s straight through Pillow + `ffmpeg` pipes (~5× faster than browser capture, zero headless Chromium).
  - Writes standard **`karaoke.lrc`** (enhanced word timestamps), **`karaoke.srt`**, and **`karaoke.ass`** (`\kf` karaoke sweep tags).

---

## How the Pipeline Works

1. **Audio & Stem Separation (`scripts/stems.py`):** Splits the track into `instrumental.mp3` + `vocals.mp3` first so Whisper hears clean singing without drums or bass masking consonants.
2. **Isolated-Vocal Transcription (`scripts/align.py`):** Runs Whisper (`condition_on_previous_text=False`) on the vocal stem for word-level timestamps without chorus repetition loops.
3. **Authoritative Lyric Alignment:** Matches your clean `lyrics.txt` lines and stanza breaks against Whisper timestamps via accent-normalized `SequenceMatcher` with long-gap outlier clamping.
4. **Vocal RMS Envelope Snapping (`scripts/align.py`):** Extracts a 10 ms RMS energy envelope from `vocals.mp3` via `ffmpeg` and snaps word boundaries onto real vocal attacks and decays.

---

## Pluggable Backends

| Stage | Auto-Detected Options |
| --- | --- |
| **Stem Separation** | `logic-stems` (macOS Logic Pro CoreML GPU) → `demucs` → `audio-separator` → `--stems none` |
| **Word Timing** | `mlx-whisper` (Apple Silicon via `uv`) → `faster-whisper` → `openai-whisper` → `GROQ_API_KEY` |
| **MP4 Video Export** | Pillow (`PIL` or `uv --with pillow`) + `ffmpeg` (`libx264` + `aac`) |

Run `python3 scripts/ai_karaoke.py doctor` to see what your machine already has installed.

---

## Development & Tests

```sh
python3 -B -m unittest scripts/test_pipeline.py -v
```

## Copyright & Local Media Boundary

`songs/` and `out/` are gitignored by design so downloaded tracks, separated stems, rendered videos, and third-party lyrics stay strictly on your machine. Only source code and the original demo track (**Every Prompt**, under [`docs/demo/every-prompt/`](docs/demo/every-prompt/)) are tracked in Git. Use only with audio and lyrics you own or are authorized to process.

## License

[MIT](LICENSE) — Copyright (c) 2026 Luis (`lout33`)

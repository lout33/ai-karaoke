# AI Karaoke

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Try%20in%20Browser-72f3ff?style=flat)](https://lout33.github.io/ai-karaoke/)
[![License: MIT](https://img.shields.io/badge/License-MIT-ffe36e.svg)](LICENSE)
[![Remotion 4.0.552](https://img.shields.io/badge/Remotion-4.0.552-7c3aed.svg)](package.json)
[![Local-First](https://img.shields.io/badge/Audio-Local--First-4ade80.svg)](#quick-start)

**An agent-first, local-first AI karaoke creator.** Turn any song file or media URL into word-synced karaoke videos (**16:9 Stage**, **Stanza Practice**, and **9:16 Vertical**), enhanced `.lrc` / `.srt` captions, and a dual-stem **Remotion `4.0.552`** Studio workspace — with zero cloud lock-in and clean copyright boundaries.

**[▶ Try the Live Interactive Browser Demo](https://lout33.github.io/ai-karaoke/)** *(plays the built-in original track **Every Prompt** with live Guide Vocal mixing, 0.75×/0.85×/1.0× speed, Stage/Practice views, line looping, or drag-and-drop any local song folder)*

![AI Karaoke Stage View — Smooth Word Sweep & Next-Line Preview](docs/stage-preview.png)

![AI Karaoke Practice Mode — Stanza View with Guide Vocals](docs/practice-preview.png)

---

## Quick Start

### Option 1: Paste into your AI Agent (Recommended)

Copy and paste this into **Claude Code, Antigravity, Codex, Cursor, or any coding agent**:

```text
Clone https://github.com/lout33/ai-karaoke.git (if not already present), install npm dependencies (`npm install`), run `python3 scripts/ai_karaoke.py doctor`, and read `AGENTS.md`.

When I give you a song title or media link to make a karaoke version of:
1. Search for accurate official lyrics (or ask me for them) and save them locally under `public/songs/<slug>/lyrics.txt` (gitignored).
2. Run `python3 scripts/ai_karaoke.py create "<url-or-file>" --slug "<slug>" --lyrics "public/songs/<slug>/lyrics.txt"`.
3. Inspect the alignment report (`sequenceSimilarity` and `firstLyricStartSec`), fix any lyric mismatches in `lyrics.txt` and re-run `python3 scripts/ai_karaoke.py align "<slug>"` if needed, then start `npm run studio` or render MP4s (`KaraokeStage`, `KaraokePractice`, `KaraokeVertical`).

Confirm when the workspace is ready and ask which song we're making first.
```

### Option 2: Run Manually (CLI)

Requires **Node.js 20+**, **Python 3.10+**, `ffmpeg` / `ffprobe`, and at least one local stem + Whisper backend (`python3 scripts/ai_karaoke.py doctor` checks everything).

```sh
git clone https://github.com/lout33/ai-karaoke.git
cd ai-karaoke
npm install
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

Re-align in ~1 second after editing `public/songs/my-song/lyrics.txt` (no re-downloading or re-splitting stems):

```sh
python3 scripts/ai_karaoke.py align my-song
```

Preview interactively in **Remotion Studio (`4.0.552`)** or render MP4s:

```sh
npm run studio
python3 scripts/ai_karaoke.py render my-song --layout stage --aspect 16:9
python3 scripts/ai_karaoke.py render my-song --layout practice --guide-vocals 0.25 --speed 0.85
python3 scripts/ai_karaoke.py render my-song --aspect 9:16
```

---

## How the Pipeline Works

1. **Audio & Stem Separation (`scripts/stems.py`):** Splits the track into `instrumental.mp3` + `vocals.mp3` first so Whisper hears clean singing without drums or bass masking consonants.
2. **Isolated-Vocal Transcription (`scripts/align.py`):** Runs Whisper (`condition_on_previous_text=False`) on the vocal stem for word-level timestamps without repetition loops during choruses or instrumental breaks.
3. **Authoritative Lyric Alignment:** Matches your clean `lyrics.txt` lines and stanza breaks against Whisper timestamps via accent-normalized `SequenceMatcher` with long-gap outlier clamping.
4. **Vocal RMS Envelope Snapping (`scripts/align.py`):** Extracts a 10 ms RMS energy envelope from `vocals.mp3` via `ffmpeg` and snaps each word's start/end to real vocal attacks and decays.
5. **Multi-Format Output:** Writes `manifest.json`, enhanced word-timed `karaoke.lrc`, standard `karaoke.srt`, and activates `public/songs/active.json` for Remotion Studio.

---

## Remotion `4.0.552` Studio & Interactive Props

`src/Root.tsx` exposes three schema-driven compositions (`KaraokeStage`, `KaraokePractice`, `KaraokeVertical`) using **`calculateMetadata`**, **Zod + `zColor()`** controls, and named **`<Interactive.Div>`** timeline layers. You never have to edit React code per song — adjust everything directly in Remotion Studio's right Inspector:

| Prop | Purpose |
| --- | --- |
| `manifestPath` | Manifest to load (`songs/active.json` by default, falls back to `demo/every-prompt/manifest.json`) |
| `layout` / `aspect` | `stage` (cue card + next-line preview) or `practice` (full stanza view) in `16:9` or `9:16` |
| `guideVocalVolume` | Live mix level (`0.0` – `1.0`) for the isolated guide vocal stem |
| `instrumentalVolume` | Backing instrumental level (`0.0` – `1.0`) |
| `speed` | Pitch-preserved playback rate (`0.6×` – `1.25×`) without generating duplicate audio files |
| `wordSweep` | `smooth` (left-to-right gradient fill) or `snap` (instant per-word highlight) |
| `trimStartSec` | Skip long music-video intros cleanly while keeping lyrics locked to audio |
| `uiLanguage` | `auto` (follows song language), `en`, or `es` |
| `accentColor` / `secondaryColor` / `backgroundColor` | Live color pickers in Studio |

---

## Pluggable Backends

| Stage | Auto-Detected Options |
| --- | --- |
| **Stem Separation** | `logic-stems` (macOS Logic Pro CoreML GPU) → `demucs` → `audio-separator` → `--stems none` |
| **Word Timing** | `mlx-whisper` (Apple Silicon via `uv`) → `faster-whisper` → `openai-whisper` → `GROQ_API_KEY` |
| **Video Render** | Remotion `4.0.552` (with automatic system Chrome fallback if needed) |

Run `python3 scripts/ai_karaoke.py doctor` to see what your machine already has installed.

---

## Development & Tests

```sh
npm test       # Runs pure-stdlib Python pipeline tests (parsing, alignment, RMS snapping, LRC/SRT)
npm run typecheck
```

## Copyright & Local Media Boundary

`public/songs/` and `out/` are gitignored by design so downloaded tracks, separated stems, rendered videos, and third-party lyrics stay strictly on your machine. Only source code and the original demo track (**Every Prompt**, under `public/demo/` and `docs/demo/`) are tracked in Git. Use only with audio and lyrics you own or are authorized to process.

## License

[MIT](LICENSE) — Copyright (c) 2026 Luis (`lout33`)

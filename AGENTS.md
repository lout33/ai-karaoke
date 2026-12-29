# AI Karaoke — Agent Instructions

Zero-dependency, local-first AI karaoke workspace. Turn any song file or media URL into a dual-stem browser player (`server.py`), word-synced MP4 videos (`16:9` Stage, `Practice`, and `9:16` Vertical via Pillow + FFmpeg), and `.lrc` / `.srt` / `.ass` files.

## Standard Agent Flow (URL or File -> Karaoke)

When a user says *"make a karaoke version of `<YouTube URL or audio file>`"*:

1. **Check available backends:**
   ```sh
   python3 scripts/ai_karaoke.py doctor
   ```
   - Core tools: `ffmpeg`, `ffprobe`, `yt-dlp` (for URLs), `uv` / `pillow` (for offline MP4 render).
   - Stem separation priority: `logic-stems` (macOS) → `demucs` → `audio-separator` → `--stems none`.
   - Whisper priority: `mlx-whisper` (Apple Silicon via `uv`) → `faster-whisper` → `whisper` → `GROQ_API_KEY`.

2. **Fetch clean lyrics first (recommended when user gave a URL without a lyrics file):**
   - Look up official lyrics for `<Artist> - <Title>` via web search (do not guess song lyrics from memory).
   - Save clean stanza-separated lines to `songs/<slug>/lyrics.txt` (gitignored). Separate stanzas with blank lines or `[Verse]` / `[Chorus]` tags.
   - If reliable lyrics are unavailable online, omit `--lyrics` — `create` generates `songs/<slug>/lyrics.txt` automatically from the isolated vocal stem so you or the user can review/edit it afterward.

3. **Run the one-command pipeline:**
   ```sh
   python3 scripts/ai_karaoke.py create "<url-or-file>" \
     --slug "<slug>" \
     --lyrics "songs/<slug>/lyrics.txt"
   ```
   This downloads audio, splits `instrumental.mp3` + `vocals.mp3`, transcribes `vocals.mp3` with word timestamps (`condition_on_previous_text=False`), aligns against `lyrics.txt`, snaps boundaries to the vocal stem RMS envelope, writes `manifest.json`, `karaoke.lrc`, `karaoke.srt`, `karaoke.ass`, and activates the song in `songs/active.json`.

4. **Verify & iterate in ~1 second (without re-downloading or re-splitting):**
   - Inspect the JSON summary printed by `create`:
     - `alignment.sequenceSimilarity`: ideally `>= 0.75` (if lower, inspect `lyrics.txt` for missing chorus repeats or spoken intro lines not present in the audio, edit `songs/<slug>/lyrics.txt`, and run `python3 scripts/ai_karaoke.py align <slug>`).
     - `firstLyricStartSec`: if the video has a long intro, let the user know (the browser player automatically shows a `Skip intro` button, and `render` accepts `--trim-start <sec>`).

5. **Sing live or export MP4:**
   - Start the local browser app (if not already running):
     ```sh
     python3 server.py --open
     ```
     Serves `http://127.0.0.1:8097/` with automatic song switching (`songs/` + built-in demo), live Guide Vocal mix (`0–100%`), `0.75× / 0.85× / 1.0×` speed, Stage/Practice views, Line Loop (`L`), Fullscreen (`F`), and automatic reload detection when `songs/` changes on disk.
   - Export offline MP4s (`Pillow` + `ffmpeg`, no Node/Chromium required):
     ```sh
     python3 scripts/ai_karaoke.py render <slug> --layout stage --aspect 16:9
     python3 scripts/ai_karaoke.py render <slug> --layout practice --guide-vocals 0.25 --speed 0.85
     python3 scripts/ai_karaoke.py render <slug> --aspect 9:16
     ```

## Copyright & Git Hygiene

- `songs/` and `out/` are strictly **gitignored**.
- NEVER commit downloaded audio files, separated stems, rendered videos, or copyrighted song lyrics to Git.
- Only `docs/demo/every-prompt/` (original demo assets) and source code belong in version control.

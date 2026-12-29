# AI Karaoke — Agent Instructions

Turn any song (YouTube URL or local audio file) into a word-synced karaoke video and practice track using local tools + Remotion `4.0.552`.

## Standard Agent Flow (URL -> Karaoke)

When a user says *"make a karaoke version of <YouTube URL or file>"*:

1. **Check available backends:**
   ```sh
   python3 scripts/ai_karaoke.py doctor
   ```
   - Needs `ffmpeg`, `ffprobe`, `node`, `npx`, and `yt-dlp` (for URLs).
   - Stem separation priority: `logic-stems` (macOS) → `demucs` → `audio-separator` → `--stems none`.
   - Whisper priority: `mlx-whisper` (Apple Silicon via `uv`) → `faster-whisper` → `whisper` → `GROQ_API_KEY`.

2. **Fetch clean lyrics first (recommended when user gave a URL without a lyrics file):**
   - Look up official lyrics for `<Artist> - <Title>` via web search (do not guess song lyrics from memory).
   - Save clean stanza-separated lines to `public/songs/<slug>/lyrics.txt` (gitignored). Separate stanzas with blank lines or `[Verse]` / `[Chorus]` tags.
   - If reliable lyrics are unavailable online, skip `--lyrics` — `create` generates `public/songs/<slug>/lyrics.txt` automatically from the isolated vocal stem so you or the user can review/edit it afterward.

3. **Run the one-command pipeline:**
   ```sh
   python3 scripts/ai_karaoke.py create "<url-or-file>" \
     --slug "<slug>" \
     --lyrics "public/songs/<slug>/lyrics.txt"
   ```
   This downloads audio, splits `instrumental.mp3` + `vocals.mp3`, transcribes `vocals.mp3` with word timestamps, aligns against `lyrics.txt`, snaps boundaries to the vocal stem RMS envelope, writes `manifest.json`, `karaoke.lrc`, `karaoke.srt`, and activates the song in `public/songs/active.json`.

4. **Verify & iterate in ~1 second (without re-downloading or re-splitting):**
   - Check the JSON summary printed by `create`:
     - `alignment.sequenceSimilarity`: ideally `>= 0.75` (if lower, inspect `lyrics.txt` for missing chorus repeats or spoken intro lines that aren't in the audio, edit `public/songs/<slug>/lyrics.txt`, and run `python3 scripts/ai_karaoke.py align <slug>`).
     - `firstLyricStartSec`: if the video has a long cinematic intro, let the user know or set `trimStartSec` in Remotion Studio / `--trim-start`.

5. **Preview or render:**
   - Preview live: `npm run studio` (opens `KaraokeStage`, `KaraokePractice`, and `KaraokeVertical` with live right-Inspector controls for `guideVocalVolume`, `speed`, `wordSweep`, `trimStartSec`, `uiLanguage`, and colors).
   - Render MP4:
     ```sh
     python3 scripts/ai_karaoke.py render <slug> --layout stage --aspect 16:9
     python3 scripts/ai_karaoke.py render <slug> --layout practice --guide-vocals 0.25 --speed 0.85
     python3 scripts/ai_karaoke.py render <slug> --aspect 9:16
     ```

## Copyright & Git Hygiene

- `public/songs/` and `out/` are strictly **gitignored**.
- NEVER commit third-party audio files, separated stems, or copyrighted song lyrics to Git.
- Only `public/demo/every-prompt/` (original demo assets) and source code belong in version control.

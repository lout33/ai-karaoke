#!/usr/bin/env python3
"""Agent-first CLI for creating, aligning, managing, and rendering ai-karaoke tracks."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
PUBLIC_DIR = PROJECT_ROOT / "public"
SONGS_DIR = PUBLIC_DIR / "songs"
ACTIVE_JSON = SONGS_DIR / "active.json"
OUT_DIR = PROJECT_ROOT / "out"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from align import (  # noqa: E402
    align_words,
    build_lines_from_transcript,
    build_lines_payload,
    detect_whisper_engines,
    extract_timed_words,
    load_vocal_envelope,
    media_duration,
    read_lyrics_with_stanzas,
    refine_word_timings_with_envelope,
    transcribe_vocals,
    write_lrc,
    write_lyrics_txt,
    write_srt,
)
from stems import detect_stem_engines, encode_audio, separate_stems  # noqa: E402

TITLE_NOISE_RE = re.compile(
    r"\s*[\(\[]\s*(?:official\s*(?:music\s*)?video|videoclip\s*oficial|video\s*oficial|"
    r"official\s*audio|audio\s*oficial|lyric\s*video|lyrics?|visualizer|hd|4k)[^\)\]]*[\)\]]",
    re.IGNORECASE,
)


def slugify(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    ascii_text = "".join(c for c in decomposed if not unicodedata.combining(c))
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    return slug or "song"


def is_url(value: str) -> bool:
    return value.startswith("http://") or value.startswith("https://")


def clean_track_metadata(raw_title: str, raw_uploader: str = "") -> tuple[str, str]:
    cleaned = TITLE_NOISE_RE.sub("", raw_title).strip(" -–—|")
    if " - " in cleaned:
        artist_part, title_part = cleaned.split(" - ", 1)
        return title_part.strip(), artist_part.strip()
    return cleaned or raw_title, raw_uploader.strip()


def fetch_url_metadata(url: str) -> dict[str, Any]:
    completed = subprocess.run(
        ["yt-dlp", "--no-warnings", "--dump-json", "--no-download", url],
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(f"yt-dlp metadata lookup failed: {detail[-500:]}")
    return json.loads(completed.stdout)


def download_url_audio(url: str, song_dir: Path) -> Path:
    for existing in sorted(song_dir.glob("source.*")):
        if existing.is_file() and existing.stat().st_size > 10_000:
            return existing
    out_tpl = str(song_dir / "source.%(ext)s")
    completed = subprocess.run(
        ["yt-dlp", "--no-warnings", "-x", "--audio-format", "wav", "-o", out_tpl, url],
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(f"yt-dlp audio download failed: {detail[-600:]}")
    downloaded = sorted(song_dir.glob("source.*"))
    if not downloaded:
        raise RuntimeError("yt-dlp completed but no source audio file was written.")
    return downloaded[0]


def set_active_song(manifest_rel_path: str, manifest: dict[str, Any]) -> None:
    SONGS_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "manifestPath": manifest_rel_path,
        "slug": manifest["slug"],
        "title": manifest["title"],
        "artist": manifest.get("artist", ""),
    }
    ACTIVE_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _existing_stem(song_dir: Path, stem_name: str) -> Path | None:
    for ext in ("mp3", "wav", "m4a", "flac"):
        candidate = song_dir / f"{stem_name}.{ext}"
        if candidate.is_file() and candidate.stat().st_size > 10_000:
            return candidate
    return None


def _finalize_manifest(
    *,
    slug: str,
    title: str,
    artist: str,
    source_url: str,
    language: str,
    duration: float,
    instrumental_path: Path,
    vocals_path: Path | None,
    raw_transcript: dict[str, Any],
    lyrics_path: Path | None,
    song_dir: Path,
    refine: bool,
    whisper_engine: str,
    stem_engine: str,
) -> dict[str, Any]:
    transcript_words = extract_timed_words(raw_transcript)
    if not transcript_words:
        raise RuntimeError("Whisper produced zero timed words from the audio.")

    if lyrics_path is not None:
        source_lines, paragraph_starts = read_lyrics_with_stanzas(lyrics_path)
        authoritative = [word for line in source_lines for word in line]
        if not authoritative:
            raise RuntimeError(f"No readable lyric words found in {lyrics_path}")
        aligned_words, similarity = align_words(authoritative, transcript_words)
        lyrics_source = str(lyrics_path)
    else:
        source_lines, paragraph_starts = build_lines_from_transcript(transcript_words)
        authoritative = [word for line in source_lines for word in line]
        aligned_words = transcript_words[: len(authoritative)]
        similarity = 1.0
        auto_lyrics = song_dir / "lyrics.txt"
        write_lyrics_txt(source_lines, paragraph_starts, auto_lyrics)
        lyrics_source = "whisper-auto"

    lines_payload = build_lines_payload(source_lines, aligned_words)
    refine_stats: dict[str, Any] | None = None
    if refine and vocals_path and vocals_path.is_file():
        rms = load_vocal_envelope(vocals_path)
        lines_payload, refine_stats = refine_word_timings_with_envelope(lines_payload, rms, duration)

    detected_lang = language if language != "auto" else str(raw_transcript.get("language") or "auto")
    manifest = {
        "version": 1,
        "slug": slug,
        "title": title,
        "artist": artist,
        "sourceUrl": source_url,
        "language": detected_lang,
        "duration": round(duration, 3),
        "instrumentalFile": instrumental_path.relative_to(PUBLIC_DIR).as_posix(),
        "vocalsFile": vocals_path.relative_to(PUBLIC_DIR).as_posix() if vocals_path else None,
        "paragraphStarts": paragraph_starts,
        "lyrics": lines_payload,
        "alignment": {
            "authoritativeWords": len(authoritative),
            "transcribedWords": len(transcript_words),
            "sequenceSimilarity": round(similarity, 4),
            "lyricsSource": lyrics_source,
            "stemEngine": stem_engine,
            "whisperEngine": whisper_engine,
            "wordTimingRefine": refine_stats,
        },
    }

    manifest_path = song_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_lrc(manifest, song_dir / "karaoke.lrc")
    write_srt(manifest, song_dir / "karaoke.srt")
    return manifest


def cmd_doctor(args: argparse.Namespace) -> int:
    report = {
        "tools": {
            "ffmpeg": shutil.which("ffmpeg"),
            "ffprobe": shutil.which("ffprobe"),
            "yt-dlp": shutil.which("yt-dlp"),
            "node": shutil.which("node"),
            "npx": shutil.which("npx"),
            "uv": shutil.which("uv"),
        },
        "stemEngines": detect_stem_engines(),
        "whisperEngines": detect_whisper_engines(),
    }
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print("Tools:")
        for k, v in report["tools"].items():
            print(f"  {k:10s}: {v or 'MISSING'}")
        print("Stem engines:")
        for k, v in report["stemEngines"].items():
            print(f"  {k:16s}: {v or 'not found'}")
        print("Whisper engines:")
        for k, v in report["whisperEngines"].items():
            print(f"  {k:18s}: {v}")
    missing_core = [k for k in ("ffmpeg", "ffprobe", "node", "npx") if not report["tools"][k]]
    return 1 if missing_core else 0


def cmd_create(args: argparse.Namespace) -> int:
    t0 = time.monotonic()
    timings: dict[str, float] = {}

    source_url = args.source if is_url(args.source) else ""
    meta: dict[str, Any] = {}
    if source_url:
        t_meta = time.monotonic()
        meta = fetch_url_metadata(source_url)
        timings["metadataSec"] = round(time.monotonic() - t_meta, 2)
        inferred_title, inferred_artist = clean_track_metadata(
            str(meta.get("title") or "Untitled"),
            str(meta.get("artist") or meta.get("creator") or meta.get("uploader") or ""),
        )
    else:
        source_path = Path(args.source).expanduser().resolve()
        if not source_path.is_file():
            raise FileNotFoundError(f"Local audio file not found: {source_path}")
        inferred_title, inferred_artist = clean_track_metadata(source_path.stem)

    title = args.title or inferred_title
    artist = args.artist if args.artist is not None else inferred_artist
    slug = args.slug or slugify(title)
    lang = args.lang
    if lang == "auto" and isinstance(meta.get("language"), str) and len(meta["language"]) == 2:
        lang = meta["language"].lower()

    song_dir = SONGS_DIR / slug
    song_dir.mkdir(parents=True, exist_ok=True)

    lyrics_path: Path | None = None
    if args.lyrics:
        src_lyrics = Path(args.lyrics).expanduser().resolve()
        if not src_lyrics.is_file():
            raise FileNotFoundError(f"Lyrics file not found: {src_lyrics}")
        dst_lyrics = (song_dir / "lyrics.txt").resolve()
        if src_lyrics != dst_lyrics:
            dst_lyrics.write_text(src_lyrics.read_text(encoding="utf-8"), encoding="utf-8")
        lyrics_path = dst_lyrics

    if args.instrumental:
        t_stems = time.monotonic()
        inst_src = Path(args.instrumental).expanduser().resolve()
        instrumental_path = encode_audio(inst_src, song_dir / f"instrumental.{args.format}", fmt=args.format)
        vocals_path = (
            encode_audio(Path(args.vocals).expanduser().resolve(), song_dir / f"vocals.{args.format}", fmt=args.format)
            if args.vocals
            else None
        )
        stem_engine_used = "provided"
        timings["stemsSec"] = round(time.monotonic() - t_stems, 2)
    else:
        existing_inst = None if args.force_stems else _existing_stem(song_dir, "instrumental")
        existing_voc = None if args.force_stems else _existing_stem(song_dir, "vocals")
        if existing_inst and (args.stems == "none" or existing_voc):
            instrumental_path = existing_inst
            vocals_path = existing_voc
            stem_engine_used = "cached"
        else:
            if source_url:
                t_dl = time.monotonic()
                audio_input = download_url_audio(source_url, song_dir)
                timings["downloadSec"] = round(time.monotonic() - t_dl, 2)
            else:
                audio_input = Path(args.source).expanduser().resolve()

            t_stems = time.monotonic()
            instrumental_path, vocals_path, stem_engine_used = separate_stems(
                audio_input,
                song_dir,
                engine=args.stems,
                fmt=args.format,
            )
            timings["stemsSec"] = round(time.monotonic() - t_stems, 2)

    raw_output = song_dir / "transcript.raw.json"
    if raw_output.is_file() and not args.force_transcribe:
        raw_transcript = json.loads(raw_output.read_text(encoding="utf-8"))
        whisper_engine_used = "cached"
    else:
        t_wh = time.monotonic()
        transcribe_target = vocals_path if vocals_path and vocals_path.is_file() else instrumental_path
        prompt_hint = args.prompt or (
            f"Song lyrics for {title} by {artist}." if artist else f"Song lyrics for {title}."
        )
        raw_transcript, whisper_engine_used = transcribe_vocals(
            transcribe_target,
            raw_output=raw_output,
            engine=args.whisper,
            lang=lang,
            model=args.model,
            prompt=prompt_hint,
        )
        timings["whisperSec"] = round(time.monotonic() - t_wh, 2)

    duration = media_duration(instrumental_path)
    t_align = time.monotonic()
    manifest = _finalize_manifest(
        slug=slug,
        title=title,
        artist=artist,
        source_url=source_url,
        language=lang,
        duration=duration,
        instrumental_path=instrumental_path,
        vocals_path=vocals_path,
        raw_transcript=raw_transcript,
        lyrics_path=lyrics_path,
        song_dir=song_dir,
        refine=not args.no_refine,
        whisper_engine=whisper_engine_used,
        stem_engine=stem_engine_used,
    )
    timings["alignSec"] = round(time.monotonic() - t_align, 2)
    timings["totalSec"] = round(time.monotonic() - t0, 2)

    manifest_rel = f"songs/{slug}/manifest.json"
    if not args.no_activate:
        set_active_song(manifest_rel, manifest)

    first_start = manifest["lyrics"][0]["start"] if manifest["lyrics"] else 0.0
    summary = {
        "slug": slug,
        "title": title,
        "artist": artist,
        "language": manifest["language"],
        "durationSec": manifest["duration"],
        "firstLyricStartSec": first_start,
        "lines": len(manifest["lyrics"]),
        "stanzas": len(manifest["paragraphStarts"]),
        "manifestPath": manifest_rel,
        "activated": not args.no_activate,
        "alignment": manifest["alignment"],
        "timings": timings,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_align(args: argparse.Namespace) -> int:
    song_dir = SONGS_DIR / args.slug
    manifest_path = song_dir / "manifest.json"
    raw_output = song_dir / "transcript.raw.json"
    if not raw_output.is_file():
        raise FileNotFoundError(f"Missing cached transcript at {raw_output}. Run `create` first.")

    existing = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    raw_transcript = json.loads(raw_output.read_text(encoding="utf-8"))
    lyrics_path = Path(args.lyrics).expanduser().resolve() if args.lyrics else (song_dir / "lyrics.txt")
    if not lyrics_path.is_file():
        raise FileNotFoundError(f"Lyrics file not found: {lyrics_path}")
    dst_lyrics = (song_dir / "lyrics.txt").resolve()
    if lyrics_path != dst_lyrics:
        dst_lyrics.write_text(lyrics_path.read_text(encoding="utf-8"), encoding="utf-8")

    instrumental_path = _existing_stem(song_dir, "instrumental")
    if not instrumental_path:
        raise FileNotFoundError(f"Missing instrumental stem in {song_dir}")
    vocals_path = _existing_stem(song_dir, "vocals")
    duration = float(existing.get("duration") or media_duration(instrumental_path))

    manifest = _finalize_manifest(
        slug=args.slug,
        title=args.title or existing.get("title") or args.slug,
        artist=args.artist if args.artist is not None else existing.get("artist", ""),
        source_url=existing.get("sourceUrl", ""),
        language=args.lang or existing.get("language", "auto"),
        duration=duration,
        instrumental_path=instrumental_path,
        vocals_path=vocals_path,
        raw_transcript=raw_transcript,
        lyrics_path=dst_lyrics,
        song_dir=song_dir,
        refine=not args.no_refine,
        whisper_engine=existing.get("alignment", {}).get("whisperEngine", "cached"),
        stem_engine=existing.get("alignment", {}).get("stemEngine", "cached"),
    )
    if not args.no_activate:
        set_active_song(f"songs/{args.slug}/manifest.json", manifest)

    print(
        json.dumps(
            {
                "slug": args.slug,
                "lines": len(manifest["lyrics"]),
                "stanzas": len(manifest["paragraphStarts"]),
                "firstLyricStartSec": manifest["lyrics"][0]["start"] if manifest["lyrics"] else 0.0,
                "alignment": manifest["alignment"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_list(_: argparse.Namespace) -> int:
    active_slug = None
    if ACTIVE_JSON.is_file():
        active_slug = json.loads(ACTIVE_JSON.read_text(encoding="utf-8")).get("slug")
    if not SONGS_DIR.is_dir():
        print("No local songs in public/songs/ yet. Built-in demo: demo/every-prompt/manifest.json")
        return 0
    found = False
    for manifest_file in sorted(SONGS_DIR.glob("*/manifest.json")):
        found = True
        data = json.loads(manifest_file.read_text(encoding="utf-8"))
        marker = "*" if data.get("slug") == active_slug else " "
        print(
            f"{marker} {data.get('slug'):20s} | {data.get('title')} "
            f"({data.get('artist') or 'unknown'}) | {data.get('duration')}s | {len(data.get('lyrics', []))} lines"
        )
    if not found:
        print("No local songs in public/songs/ yet.")
    return 0


def cmd_use(args: argparse.Namespace) -> int:
    if args.slug == "demo":
        demo_manifest = PUBLIC_DIR / "demo" / "every-prompt" / "manifest.json"
        if not demo_manifest.is_file():
            raise FileNotFoundError(f"Demo manifest not found: {demo_manifest}")
        data = json.loads(demo_manifest.read_text(encoding="utf-8"))
        set_active_song("demo/every-prompt/manifest.json", data)
        print("Active song set to built-in demo: Every Prompt")
        return 0

    manifest_file = SONGS_DIR / args.slug / "manifest.json"
    if not manifest_file.is_file():
        raise FileNotFoundError(f"Song not found: {manifest_file}")
    data = json.loads(manifest_file.read_text(encoding="utf-8"))
    set_active_song(f"songs/{args.slug}/manifest.json", data)
    print(f"Active song set to: {data.get('title')} ({args.slug})")
    return 0


def _find_system_chrome() -> str | None:
    candidates = [
        Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
        Path("/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    for name in ("google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return None


def cmd_render(args: argparse.Namespace) -> int:
    manifest_rel = (
        "demo/every-prompt/manifest.json" if args.slug == "demo" else f"songs/{args.slug}/manifest.json"
    )
    if not (PUBLIC_DIR / manifest_rel).is_file():
        raise FileNotFoundError(f"Manifest not found: {PUBLIC_DIR / manifest_rel}")

    if args.aspect == "9:16":
        comp_id = "KaraokeVertical"
    elif args.layout == "practice":
        comp_id = "KaraokePractice"
    else:
        comp_id = "KaraokeStage"

    out_path = Path(args.out) if args.out else OUT_DIR / f"{args.slug}-{args.layout}-{args.aspect.replace(':', 'x')}.mp4"
    if not out_path.is_absolute():
        out_path = PROJECT_ROOT / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)

    props = {
        "manifestPath": manifest_rel,
        "layout": args.layout,
        "aspect": args.aspect,
        "guideVocalVolume": args.guide_vocals,
        "speed": args.speed,
        "trimStartSec": args.trim_start,
        "wordSweep": args.word_sweep,
        "uiLanguage": args.lang,
    }
    base_cmd = [
        "npx",
        "remotion",
        "render",
        "src/index.ts",
        comp_id,
        str(out_path),
        f"--props={json.dumps(props)}",
    ]
    if args.frames:
        base_cmd.append(f"--frames={args.frames}")

    cmd = list(base_cmd)
    if args.browser_executable:
        cmd.append(f"--browser-executable={args.browser_executable}")
        cmd.append(f"--chrome-mode={args.chrome_mode or 'chrome-for-testing'}")
    elif args.chrome_mode:
        cmd.append(f"--chrome-mode={args.chrome_mode}")

    completed = subprocess.run(cmd, cwd=PROJECT_ROOT)
    if completed.returncode != 0 and not args.browser_executable:
        system_chrome = _find_system_chrome()
        if system_chrome:
            print(
                f"Default Remotion browser failed (exit {completed.returncode}); "
                f"retrying with system browser: {system_chrome}",
                file=sys.stderr,
            )
            retry_cmd = list(base_cmd) + [
                f"--browser-executable={system_chrome}",
                f"--chrome-mode={args.chrome_mode or 'chrome-for-testing'}",
            ]
            completed = subprocess.run(retry_cmd, cwd=PROJECT_ROOT)

    return completed.returncode


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ai_karaoke", description="AI Karaoke Creator CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Check installed audio, stem, Whisper, and Remotion tools")
    p_doc.add_argument("--json", action="store_true")
    p_doc.set_defaults(func=cmd_doctor)

    p_create = sub.add_parser("create", help="Create a karaoke track from a YouTube URL or local audio file")
    p_create.add_argument("source", help="YouTube/media URL or local audio file path")
    p_create.add_argument("--slug", help="Output folder slug under public/songs/")
    p_create.add_argument("--title", help="Display song title")
    p_create.add_argument("--artist", default=None, help="Display artist name")
    p_create.add_argument("--lang", default="auto", help="Language code (auto, en, es, ...)")
    p_create.add_argument("--lyrics", help="Path to authoritative lyrics text file")
    p_create.add_argument("--instrumental", help="Skip stem separation by providing instrumental audio")
    p_create.add_argument("--vocals", help="Optional isolated vocal stem matching --instrumental")
    p_create.add_argument("--stems", default="auto", choices=["auto", "logic", "demucs", "audio-separator", "none"])
    p_create.add_argument("--whisper", default="auto", choices=["auto", "mlx", "faster-whisper", "whisper", "groq"])
    p_create.add_argument("--model", default=None, help="Override Whisper model name or snapshot path")
    p_create.add_argument("--prompt", default=None, help="Optional initial prompt hint for Whisper")
    p_create.add_argument("--format", default="mp3", choices=["mp3", "wav"])
    p_create.add_argument("--no-refine", action="store_true", help="Skip vocal RMS onset/offset refinement")
    p_create.add_argument("--no-activate", action="store_true", help="Do not update public/songs/active.json")
    p_create.add_argument("--force-stems", action="store_true")
    p_create.add_argument("--force-transcribe", action="store_true")
    p_create.set_defaults(func=cmd_create)

    p_align = sub.add_parser("align", help="Re-align updated lyrics.txt without re-splitting or re-transcribing")
    p_align.add_argument("slug")
    p_align.add_argument("--lyrics", help="Optional updated lyrics file to copy over lyrics.txt")
    p_align.add_argument("--title", help="Override song title")
    p_align.add_argument("--artist", default=None, help="Override artist name")
    p_align.add_argument("--lang", default=None, help="Override language code")
    p_align.add_argument("--no-refine", action="store_true")
    p_align.add_argument("--no-activate", action="store_true")
    p_align.set_defaults(func=cmd_align)

    p_list = sub.add_parser("list", help="List generated songs in public/songs/")
    p_list.set_defaults(func=cmd_list)

    p_use = sub.add_parser("use", help="Set the active song loaded by default in Remotion Studio")
    p_use.add_argument("slug", help="Song slug under public/songs/ (or 'demo')")
    p_use.set_defaults(func=cmd_use)

    p_render = sub.add_parser("render", help="Render a karaoke video with Remotion")
    p_render.add_argument("slug", help="Song slug under public/songs/ (or 'demo')")
    p_render.add_argument("--layout", default="stage", choices=["stage", "practice"])
    p_render.add_argument("--aspect", default="16:9", choices=["16:9", "9:16"])
    p_render.add_argument("--guide-vocals", type=float, default=0.0)
    p_render.add_argument("--speed", type=float, default=1.0)
    p_render.add_argument("--trim-start", type=float, default=0.0)
    p_render.add_argument("--word-sweep", default="smooth", choices=["smooth", "snap"])
    p_render.add_argument("--lang", default="auto", choices=["auto", "en", "es"])
    p_render.add_argument("--frames", default=None, help="Frame range e.g. 0-450")
    p_render.add_argument("--out", default=None, help="Output MP4 path")
    p_render.add_argument("--browser-executable", default=None, help="Custom Chrome/Chromium executable path")
    p_render.add_argument("--chrome-mode", default=None, help="Remotion --chrome-mode override")
    p_render.set_defaults(func=cmd_render)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())

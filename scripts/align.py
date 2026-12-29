#!/usr/bin/env python3
"""Transcription, authoritative lyric alignment, vocal RMS snapping, and caption export."""

from __future__ import annotations

import array
import difflib
import importlib.util
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SR = 16000
HOP = 160  # 10 ms RMS envelope frames
SNAP_WINDOW = 0.25
MIN_WORD = 0.06
GAP_PAD = 0.10
LAST_PAD = 0.12

WORD_RE = re.compile(r"\S+")
SECTION_TAG_RE = re.compile(r"^\[[^\]]+\]$")
TRAILING_CONNECTORS = {
    "a",
    "al",
    "and",
    "con",
    "de",
    "del",
    "e",
    "el",
    "en",
    "for",
    "in",
    "la",
    "las",
    "los",
    "mi",
    "my",
    "o",
    "of",
    "or",
    "para",
    "por",
    "que",
    "si",
    "su",
    "te",
    "the",
    "to",
    "tu",
    "un",
    "una",
    "y",
    "you",
    "your",
}


@dataclass
class TimedWord:
    text: str
    start: float
    end: float


def normalize_word(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    return "".join(char for char in without_marks if char.isalnum())


def media_duration(path: Path) -> float:
    completed = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return float(completed.stdout.strip())


def find_cached_mlx_model() -> str:
    hub_dir = (
        Path.home()
        / ".cache"
        / "huggingface"
        / "hub"
        / "models--mlx-community--whisper-large-v3-turbo"
        / "snapshots"
    )
    if hub_dir.is_dir():
        snapshots = sorted(p for p in hub_dir.iterdir() if p.is_dir() and (p / "config.json").is_file())
        if snapshots:
            return str(snapshots[-1])
    return "mlx-community/whisper-large-v3-turbo"


def detect_whisper_engines() -> dict[str, Any]:
    is_apple_silicon = platform.system() == "Darwin" and platform.machine() == "arm64"
    has_mlx_native = importlib.util.find_spec("mlx_whisper") is not None
    has_uv = shutil.which("uv") is not None
    return {
        "mlx": (is_apple_silicon and (has_mlx_native or has_uv)),
        "mlx_cached_model": find_cached_mlx_model(),
        "faster_whisper": importlib.util.find_spec("faster_whisper") is not None,
        "whisper": shutil.which("whisper") is not None or importlib.util.find_spec("whisper") is not None,
        "groq": bool(os.environ.get("GROQ_API_KEY")),
    }


def _transcribe_with_mlx(
    audio_path: Path,
    lang: str,
    model: str | None,
    prompt: str | None,
) -> dict[str, Any]:
    model_ref = model or find_cached_mlx_model()
    inline = (
        "import json, sys, mlx_whisper\n"
        "audio, model_ref, lang, prompt = sys.argv[1:5]\n"
        "kw = {'path_or_hf_repo': model_ref, 'task': 'transcribe', 'word_timestamps': True, "
        "'condition_on_previous_text': False, 'hallucination_silence_threshold': 1.5, 'verbose': False}\n"
        "if lang != 'auto': kw['language'] = lang\n"
        "if prompt: kw['initial_prompt'] = prompt\n"
        "res = mlx_whisper.transcribe(audio, **kw)\n"
        "print(json.dumps(res, ensure_ascii=False))\n"
    )
    args = [str(audio_path), model_ref, lang, prompt or ""]
    if importlib.util.find_spec("mlx_whisper") is not None:
        cmd = [sys.executable, "-c", inline, *args]
    else:
        uv_bin = shutil.which("uv")
        if not uv_bin:
            raise RuntimeError("Neither mlx_whisper nor `uv` is installed.")
        cmd = [uv_bin, "run", "--python", "3.12", "--with", "mlx-whisper", "python", "-c", inline, *args]

    completed = subprocess.run(cmd, text=True, capture_output=True)
    if completed.returncode != 0 and "--python" in cmd:
        uv_bin = cmd[0]
        cmd_fallback = [uv_bin, "run", "--with", "mlx-whisper", "python", "-c", inline, *args]
        completed = subprocess.run(cmd_fallback, text=True, capture_output=True)
    if completed.returncode != 0:
        raise RuntimeError(f"mlx-whisper failed: {(completed.stderr or completed.stdout).strip()[-600:]}")
    return json.loads(completed.stdout)


def _transcribe_with_faster_whisper(
    audio_path: Path,
    lang: str,
    model: str | None,
    prompt: str | None,
) -> dict[str, Any]:
    inline = (
        "import json, sys\n"
        "from faster_whisper import WhisperModel\n"
        "audio, model_name, lang, prompt = sys.argv[1:5]\n"
        "wm = WhisperModel(model_name, device='auto', compute_type='int8')\n"
        "kw = {'word_timestamps': True, 'condition_on_previous_text': False}\n"
        "if lang != 'auto': kw['language'] = lang\n"
        "if prompt: kw['initial_prompt'] = prompt\n"
        "segs, info = wm.transcribe(audio, **kw)\n"
        "out = {'language': info.language, 'segments': []}\n"
        "for s in segs:\n"
        "  out['segments'].append({'start': s.start, 'end': s.end, 'text': s.text, "
        "'words': [{'word': w.word, 'start': w.start, 'end': w.end} for w in (s.words or [])]})\n"
        "print(json.dumps(out, ensure_ascii=False))\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", inline, str(audio_path), model or "large-v3-turbo", lang, prompt or ""],
        text=True,
        capture_output=True,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"faster-whisper failed: {(completed.stderr or completed.stdout).strip()[-600:]}")
    return json.loads(completed.stdout)


def _transcribe_with_openai_whisper(audio_path: Path, lang: str, model: str | None) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="ai_karaoke_whisper_") as tmp:
        cmd = [
            "whisper",
            str(audio_path),
            "--model",
            model or "turbo",
            "--output_format",
            "json",
            "--word_timestamps",
            "True",
            "--output_dir",
            tmp,
        ]
        if lang != "auto":
            cmd += ["--language", lang]
        completed = subprocess.run(cmd, text=True, capture_output=True)
        if completed.returncode != 0:
            raise RuntimeError(f"whisper CLI failed: {(completed.stderr or completed.stdout).strip()[-600:]}")
        json_files = list(Path(tmp).glob("*.json"))
        if not json_files:
            raise RuntimeError("whisper CLI produced no JSON output.")
        return json.loads(json_files[0].read_text(encoding="utf-8"))


def _transcribe_with_groq(audio_path: Path, lang: str, prompt: str | None) -> dict[str, Any]:
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not set.")

    with tempfile.TemporaryDirectory(prefix="ai_karaoke_groq_") as tmp:
        upload_path = Path(tmp) / "audio.mp3"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(audio_path), "-ac", "1", "-b:a", "64k", str(upload_path)],
            check=True,
            capture_output=True,
        )
        boundary = "----AIKaraokeBoundary7MA4YWxkTrZu0gW"
        parts: list[bytes] = []

        def add_field(name: str, value: str) -> None:
            parts.append(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode("utf-8")
            )

        add_field("model", "whisper-large-v3-turbo")
        add_field("response_format", "verbose_json")
        add_field("timestamp_granularities[]", "word")
        add_field("timestamp_granularities[]", "segment")
        if lang != "auto":
            add_field("language", lang)
        if prompt:
            add_field("prompt", prompt)

        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"audio.mp3\"\r\n"
            f"Content-Type: audio/mpeg\r\n\r\n".encode("utf-8")
            + upload_path.read_bytes()
            + f"\r\n--{boundary}--\r\n".encode("utf-8")
        )
        body = b"".join(parts)
        req = urllib.request.Request(
            "https://api.groq.com/openai/v1/audio/transcriptions",
            data=body,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"Groq transcription failed ({exc.code}): {exc.read().decode('utf-8', 'ignore')[:400]}")


def transcribe_vocals(
    audio_path: Path,
    raw_output: Path,
    engine: str = "auto",
    lang: str = "auto",
    model: str | None = None,
    prompt: str | None = None,
) -> tuple[dict[str, Any], str]:
    engines = detect_whisper_engines()
    selected = engine
    if selected == "auto":
        if engines["mlx"]:
            selected = "mlx"
        elif engines["faster_whisper"]:
            selected = "faster-whisper"
        elif engines["whisper"]:
            selected = "whisper"
        elif engines["groq"]:
            selected = "groq"
        else:
            raise RuntimeError(
                "No Whisper transcription backend available. Install `mlx-whisper` (Apple Silicon), "
                "`faster-whisper`, `openai-whisper`, or set `GROQ_API_KEY`."
            )

    if selected == "mlx":
        result = _transcribe_with_mlx(audio_path, lang=lang, model=model, prompt=prompt)
    elif selected == "faster-whisper":
        result = _transcribe_with_faster_whisper(audio_path, lang=lang, model=model, prompt=prompt)
    elif selected == "whisper":
        result = _transcribe_with_openai_whisper(audio_path, lang=lang, model=model)
    elif selected == "groq":
        result = _transcribe_with_groq(audio_path, lang=lang, prompt=prompt)
    else:
        raise ValueError(f"Unsupported whisper engine: {selected}")

    raw_output.parent.mkdir(parents=True, exist_ok=True)
    raw_output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result, selected


def extract_timed_words(result: dict[str, Any]) -> list[TimedWord]:
    words: list[TimedWord] = []
    if isinstance(result.get("words"), list) and result["words"]:
        for item in result["words"]:
            text = str(item.get("word", "")).strip()
            if text:
                words.append(TimedWord(text=text, start=float(item.get("start", 0)), end=float(item.get("end", 0))))
        return words

    for segment in result.get("segments", []):
        seg_words = segment.get("words") or []
        if seg_words:
            for item in seg_words:
                text = str(item.get("word", "")).strip()
                if text:
                    words.append(
                        TimedWord(
                            text=text,
                            start=float(item.get("start", segment.get("start", 0))),
                            end=float(item.get("end", segment.get("end", 0))),
                        )
                    )
        else:
            tokens = WORD_RE.findall(str(segment.get("text", "")))
            if tokens:
                for tw in distribute_words(tokens, float(segment.get("start", 0)), float(segment.get("end", 0))):
                    words.append(tw)
    return words


def _wrap_overlong_line(words: list[str], max_words: int = 12) -> list[list[str]]:
    if len(words) <= max_words:
        return [words]
    chunks: list[list[str]] = []
    current: list[str] = []
    for index, word in enumerate(words):
        current.append(word)
        remaining = len(words) - index - 1
        punct_break = bool(re.search(r"[,.;?!]$", word)) and len(current) >= 4 and remaining >= 2
        length_break = len(current) >= max_words and remaining >= 2
        if punct_break or length_break:
            chunks.append(current)
            current = []
    if current:
        chunks.append(current)
    return chunks


def read_lyrics_with_stanzas(path: Path) -> tuple[list[list[str]], list[int]]:
    lines: list[list[str]] = []
    paragraph_starts: list[int] = [0]
    raw_lines = path.read_text(encoding="utf-8").splitlines()
    in_frontmatter = False
    start_new_stanza = False

    for index, raw_line in enumerate(raw_lines):
        line = raw_line.strip()
        if line == "---":
            if index == 0 or in_frontmatter:
                in_frontmatter = not in_frontmatter
                continue
            start_new_stanza = True
            continue
        if in_frontmatter:
            continue
        if not line:
            if lines:
                start_new_stanza = True
            continue
        if line.startswith("#") or line.startswith("http://") or line.startswith("https://"):
            continue
        if SECTION_TAG_RE.match(line):
            if lines:
                start_new_stanza = True
            continue

        words = WORD_RE.findall(line)
        if not words:
            continue
        if start_new_stanza and lines and paragraph_starts[-1] != len(lines):
            paragraph_starts.append(len(lines))
        start_new_stanza = False
        for chunk in _wrap_overlong_line(words):
            lines.append(chunk)

    if not lines:
        return [], []
    return lines, paragraph_starts


def build_lines_from_transcript(words: list[TimedWord]) -> tuple[list[list[str]], list[int]]:
    """Group timed words into balanced singable lines and stanza starts without widows."""
    if not words:
        return [], []

    lines: list[list[str]] = []
    paragraph_starts: list[int] = [0]
    current: list[TimedWord] = []
    lines_since_stanza = 0

    def flush(next_gap: float = 0.0) -> None:
        nonlocal current, lines_since_stanza
        if not current:
            return
        lines.append([w.text for w in current])
        lines_since_stanza += 1
        current = []
        if next_gap >= 3.5 or lines_since_stanza >= 4:
            paragraph_starts.append(len(lines))
            lines_since_stanza = 0

    for idx, word in enumerate(words):
        current.append(word)
        next_word = words[idx + 1] if idx + 1 < len(words) else None
        gap = (next_word.start - word.end) if next_word else 0.0
        char_len = sum(len(w.text) for w in current) + max(0, len(current) - 1)
        norm = normalize_word(word.text)
        has_sentence_end = bool(re.search(r"[.?!]$", word.text))
        has_clause_punct = bool(re.search(r"[,;:]$", word.text))

        if next_word is None:
            flush(0.0)
            continue

        # Long musical gap always starts a fresh line / stanza
        if gap >= 0.55 and len(current) >= 2:
            flush(gap)
            continue

        # Sentence boundary
        if has_sentence_end and len(current) >= 3:
            flush(gap)
            continue

        # Comma/clause boundary if not leaving a single dangling word before a pause
        if has_clause_punct and len(current) >= 5 and gap >= 0.15:
            flush(gap)
            continue

        # Length limit without breaking right after a trailing connector word
        if (len(current) >= 8 or char_len >= 46) and norm not in TRAILING_CONNECTORS:
            flush(gap)
            continue

        if len(current) >= 10 or char_len >= 56:
            flush(gap)

    if current:
        flush(0.0)

    if paragraph_starts and paragraph_starts[-1] >= len(lines):
        paragraph_starts.pop()

    # Merge tiny 1-word trailing lines back into previous line if short enough
    merged: list[list[str]] = []
    idx_map: dict[int, int] = {}
    for i, line in enumerate(lines):
        if len(line) == 1 and merged and len(merged[-1]) <= 8:
            merged[-1].extend(line)
            idx_map[i] = len(merged) - 1
        else:
            idx_map[i] = len(merged)
            merged.append(line)

    fixed_starts = sorted({idx_map.get(s, 0) for s in paragraph_starts if s < len(lines)})
    if not fixed_starts or fixed_starts[0] != 0:
        fixed_starts.insert(0, 0)
    return merged, fixed_starts


def distribute_words(authoritative: list[str], start: float, end: float) -> list[TimedWord]:
    if not authoritative:
        return []
    duration = max(0.06, end - start)
    weights = [max(1, len(normalize_word(word))) for word in authoritative]
    total_weight = sum(weights)
    cursor = start
    output: list[TimedWord] = []
    for index, word in enumerate(authoritative):
        word_end = end if index == len(authoritative) - 1 else cursor + duration * weights[index] / total_weight
        output.append(TimedWord(text=word, start=round(cursor, 3), end=round(max(cursor + 0.03, word_end), 3)))
        cursor = word_end
    return output


def align_words(authoritative: list[str], transcript: list[TimedWord]) -> tuple[list[TimedWord], float]:
    """Align authoritative lyric words to Whisper word timestamps with long-gap outlier clamping."""
    if not authoritative:
        return [], 1.0
    if not transcript:
        return distribute_words(authoritative, 0.0, max(1.0, len(authoritative) * 0.4)), 0.0

    authoritative_norm = [normalize_word(word) for word in authoritative]
    transcript_norm = [normalize_word(word.text) for word in transcript]
    matcher = difflib.SequenceMatcher(None, transcript_norm, authoritative_norm, autojunk=False)
    aligned: list[TimedWord | None] = [None] * len(authoritative)

    for tag, src_start, src_end, dst_start, dst_end in matcher.get_opcodes():
        source = transcript[src_start:src_end]
        target = authoritative[dst_start:dst_end]

        if tag == "equal":
            for offset, word in enumerate(target):
                timing = source[offset]
                aligned[dst_start + offset] = TimedWord(word, timing.start, max(timing.start + 0.03, timing.end))
            continue

        if tag == "delete":
            continue

        prev_item = next((item for item in reversed(aligned[:dst_start]) if item is not None), None)
        next_src = transcript[src_end] if src_end < len(transcript) else (transcript[src_start] if src_start < len(transcript) else None)
        max_span = max(0.8, len(target) * 0.65)

        if source:
            span_start = source[0].start
            span_end = source[-1].end
            source_cap = max(16.0, max(len(source), len(target)) * 2.5)
            if span_end - span_start > source_cap:
                span_end = span_start + source_cap
        else:
            if prev_item and next_src:
                span_start = prev_item.end + 0.04
                span_end = min(next_src.start - 0.04, span_start + max_span)
                if span_end <= span_start + 0.06:
                    span_start = max(prev_item.end, next_src.start - max_span)
                    span_end = next_src.start
            elif prev_item:
                span_start = prev_item.end + 0.05
                span_end = span_start + max(0.35, len(target) * 0.35)
            elif next_src:
                span_end = max(0.35, next_src.start - 0.04)
                span_start = max(0.0, span_end - min(max_span, len(target) * 0.38))
            else:
                span_start = 0.0
                span_end = max(0.35, len(target) * 0.38)

        replacement = distribute_words(target, span_start, max(span_start + 0.06, span_end))
        for offset, timing in enumerate(replacement):
            aligned[dst_start + offset] = timing

    for index, item in enumerate(aligned):
        if item is not None:
            continue
        prev_item = next((v for v in reversed(aligned[:index]) if v is not None), None)
        next_item = next((v for v in aligned[index + 1 :] if v is not None), None)
        start = prev_item.end if prev_item else (max(0.0, next_item.start - 0.3) if next_item else 0.0)
        end = next_item.start if next_item and next_item.start > start + 0.04 else start + 0.25
        aligned[index] = TimedWord(authoritative[index], round(start, 3), round(max(start + 0.03, end), 3))

    resolved = [item for item in aligned if item is not None]
    for idx in range(len(resolved)):
        if idx > 0 and resolved[idx].start < resolved[idx - 1].start:
            resolved[idx].start = resolved[idx - 1].end
        if resolved[idx].end < resolved[idx].start + 0.03:
            resolved[idx].end = round(resolved[idx].start + 0.03, 3)

    return resolved, matcher.ratio()


def load_vocal_envelope(path: Path) -> list[float]:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
        check=True,
        capture_output=True,
    ).stdout
    samples = array.array("h")
    samples.frombytes(raw[: len(raw) - (len(raw) % 2)])
    count = len(samples) // HOP
    rms: list[float] = []
    for frame_idx in range(count):
        base = frame_idx * HOP
        chunk = samples[base : base + HOP]
        mean_sq = sum(s * s for s in chunk) / (HOP * 32768.0 * 32768.0)
        rms.append(math.sqrt(mean_sq))
    return rms


def _snap_start(rms: list[float], t: float) -> float:
    if len(rms) < 4:
        return t
    f0 = max(0, int(round((t - SNAP_WINDOW) * SR / HOP)))
    f1 = min(len(rms) - 2, int(round((t + SNAP_WINDOW) * SR / HOP)))
    if f1 <= f0:
        return t
    best_idx = f0
    best_diff = -1.0
    for i in range(f0, f1):
        diff = rms[i + 1] - rms[i]
        if diff > best_diff:
            best_diff = diff
            best_idx = i + 1
    return best_idx * HOP / SR


def _snap_end(rms: list[float], t: float) -> float:
    if len(rms) < 4:
        return t
    f0 = max(0, int(round((t - SNAP_WINDOW) * SR / HOP)))
    f1 = min(len(rms) - 2, int(round((t + SNAP_WINDOW) * SR / HOP)))
    if f1 <= f0:
        return t
    best_idx = f1
    best_diff = 1.0
    for i in range(f0, f1):
        diff = rms[i + 1] - rms[i]
        if diff < best_diff:
            best_diff = diff
            best_idx = i + 1
    return best_idx * HOP / SR


def _trim_silent_tail(rms: list[float], start: float, end: float) -> float:
    if len(rms) < 4 or end - start <= 0.45:
        return end
    i0 = max(0, int(round(start * SR / HOP)))
    i1 = min(len(rms), int(round(end * SR / HOP)))
    if i1 - i0 < 10:
        return end
    peak = max(rms[i0:i1])
    if peak <= 1e-4:
        return end
    thresh = peak * 0.12
    last_voiced = i0
    for idx in range(i1 - 1, i0 - 1, -1):
        if rms[idx] >= thresh:
            last_voiced = idx
            break
    voiced_end = (last_voiced + 6) * HOP / SR
    if end - voiced_end > 0.35 and voiced_end >= start + MIN_WORD:
        return voiced_end
    return end


def refine_word_timings_with_envelope(
    lines: list[dict[str, Any]],
    rms: list[float],
    duration: float,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    flat = [word for line in lines for word in line["words"]]
    n = len(flat)
    if n == 0 or len(rms) < 4:
        return lines, {"starts": 0, "ends": 0, "startShift": 0.0, "endShift": 0.0}

    raw_starts = [float(w["start"]) for w in flat]
    raw_ends = [float(w["end"]) for w in flat]
    starts: list[float] = []
    ends: list[float] = []
    start_shift = 0.0
    end_shift = 0.0

    for w in flat:
        s = _snap_start(rms, float(w["start"]))
        e = _snap_end(rms, float(w["end"]))
        e = _trim_silent_tail(rms, s, max(s + MIN_WORD, e))
        start_shift += abs(s - float(w["start"]))
        end_shift += abs(e - float(w["end"]))
        starts.append(s)
        ends.append(e)

    for i in range(n):
        if i > 0:
            starts[i] = max(starts[i], ends[i - 1] + 0.005)
        ends[i] = max(ends[i], starts[i] + MIN_WORD)
        next_start = starts[i + 1] if i + 1 < n else duration
        if i + 1 < n:
            ends[i] = min(ends[i], next_start - 0.005)
            if next_start - ends[i] > 0.15:
                ends[i] = min(ends[i] + GAP_PAD, next_start - 0.04)
        else:
            ends[i] = min(ends[i] + LAST_PAD, duration - 0.05)
        ends[i] = max(ends[i], starts[i] + MIN_WORD)

    stats = {
        "starts": sum(1 for i in range(n) if abs(starts[i] - raw_starts[i]) > 0.015),
        "ends": sum(1 for i in range(n) if abs(ends[i] - raw_ends[i]) > 0.015),
        "startShift": round(start_shift / n, 3),
        "endShift": round(end_shift / n, 3),
    }

    for i, w in enumerate(flat):
        w["start"] = round(starts[i], 3)
        w["end"] = round(ends[i], 3)

    return rebuild_line_bounds(lines), stats


def rebuild_line_bounds(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rebuilt: list[dict[str, Any]] = []
    for line in lines:
        words = line["words"]
        if not words:
            continue
        start = float(words[0]["start"])
        end = float(words[-1]["end"])
        rebuilt.append(
            {
                "text": " ".join(w["text"] for w in words),
                "start": round(start, 3),
                "end": round(end, 3),
                "displayStart": round(max(0.0, start - 0.55), 3),
                "displayEnd": round(end + 1.1, 3),
                "words": words,
            }
        )
    for idx, line in enumerate(rebuilt[:-1]):
        next_line = rebuilt[idx + 1]
        line["displayEnd"] = round(
            max(line["end"] + 0.15, min(line["displayEnd"], next_line["start"] - 0.08)),
            3,
        )
    return rebuilt


def build_lines_payload(source_lines: list[list[str]], aligned: list[TimedWord]) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    cursor = 0
    for source_line in source_lines:
        words = aligned[cursor : cursor + len(source_line)]
        cursor += len(source_line)
        if not words:
            continue
        lines.append(
            {
                "text": " ".join(source_line),
                "start": round(words[0].start, 3),
                "end": round(words[-1].end, 3),
                "displayStart": round(max(0.0, words[0].start - 0.55), 3),
                "displayEnd": round(words[-1].end + 1.1, 3),
                "words": [{"text": w.text, "start": round(w.start, 3), "end": round(w.end, 3)} for w in words],
            }
        )
    return rebuild_line_bounds(lines)


def write_lyrics_txt(lines: list[list[str]], paragraph_starts: list[int], path: Path) -> None:
    stanza_set = set(paragraph_starts)
    chunks: list[str] = []
    for idx, line in enumerate(lines):
        if idx > 0 and idx in stanza_set:
            chunks.append("")
        chunks.append(" ".join(line))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(chunks) + "\n", encoding="utf-8")


def _fmt_lrc_ts(seconds: float) -> str:
    seconds = max(0.0, seconds)
    minutes = int(seconds // 60)
    rem = seconds - minutes * 60
    return f"{minutes:02d}:{rem:05.2f}"


def write_lrc(manifest: dict[str, Any], path: Path) -> None:
    rows = [f"[ti:{manifest.get('title', '')}]"]
    if manifest.get("artist"):
        rows.append(f"[ar:{manifest['artist']}]")
    for line in manifest.get("lyrics", []):
        line_ts = _fmt_lrc_ts(float(line["start"]))
        word_parts = " ".join(f"<{_fmt_lrc_ts(float(w['start']))}> {w['text']}" for w in line.get("words", []))
        rows.append(f"[{line_ts}]{word_parts}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def _fmt_srt_ts(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(ms_total, 3600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def write_srt(manifest: dict[str, Any], path: Path) -> None:
    blocks: list[str] = []
    for idx, line in enumerate(manifest.get("lyrics", []), start=1):
        blocks.append(f"{idx}\n{_fmt_srt_ts(float(line['start']))} --> {_fmt_srt_ts(float(line['end']))}\n{line['text']}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")


def _fmt_ass_ts(seconds: float) -> str:
    cs_total = max(0, int(round(seconds * 100)))
    hours, rem = divmod(cs_total, 360_000)
    minutes, rem = divmod(rem, 6_000)
    secs, cs = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def _escape_ass(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def write_ass(manifest: dict[str, Any], path: Path) -> None:
    title = _escape_ass(str(manifest.get("title") or "AI Karaoke"))
    header = (
        "[Script Info]\n"
        f"Title: {title}\n"
        "ScriptType: v4.00+\n"
        "PlayResX: 1920\n"
        "PlayResY: 1080\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Karaoke,Arial,74,&H006EE3FF,&H66FFFFFF,&H00110907,&H80000000,"
        "-1,0,0,0,100,100,0,0,1,3,0,5,120,120,80,1\n"
        "Style: NextLine,Arial,40,&HB8FFFFFF,&HB8FFFFFF,&H00110907,&H80000000,"
        "0,0,0,0,100,100,0,0,1,2,0,2,120,120,140,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = manifest.get("lyrics", [])
    events: list[str] = []
    for idx, line in enumerate(lines):
        start_s = float(line["start"])
        end_s = max(start_s + 0.1, float(line["end"]))
        display_start = max(0.0, start_s - 0.5)
        lead_cs = max(0, int(round((start_s - display_start) * 100)))
        parts = [f"{{\\kf{lead_cs}}}"] if lead_cs > 0 else []
        words = line.get("words", [])
        for w_idx, w in enumerate(words):
            dur_cs = max(2, int(round((float(w["end"]) - float(w["start"])) * 100)))
            space = " " if w_idx < len(words) - 1 else ""
            parts.append(f"{{\\kf{dur_cs}}}{_escape_ass(str(w['text']))}{space}")
        events.append(
            f"Dialogue: 1,{_fmt_ass_ts(display_start)},{_fmt_ass_ts(end_s)},Karaoke,,0,0,0,,{''.join(parts)}"
        )
        if idx + 1 < len(lines):
            next_line = lines[idx + 1]
            events.append(
                f"Dialogue: 0,{_fmt_ass_ts(display_start)},{_fmt_ass_ts(end_s)},NextLine,,0,0,0,,Next: {_escape_ass(str(next_line['text']))}"
            )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")

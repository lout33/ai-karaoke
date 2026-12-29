#!/usr/bin/env python3
"""Pluggable vocal / instrumental stem separation for ai-karaoke."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def _find_logic_stems() -> str | None:
    found = shutil.which("logic-stems")
    if found:
        return found
    candidate = Path.home() / ".local" / "bin" / "logic-stems"
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return None


def detect_stem_engines() -> dict[str, str | None]:
    return {
        "logic": _find_logic_stems(),
        "demucs": shutil.which("demucs"),
        "audio-separator": shutil.which("audio-separator"),
        "ace": shutil.which("acestudio-cli"),
    }


def _run(cmd: list[str]) -> None:
    completed = subprocess.run(cmd, text=True, capture_output=True)
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(f"Command failed ({' '.join(cmd[:3])}): {detail[-600:]}")


def encode_audio(src: Path, dst: Path, fmt: str = "mp3") -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.resolve() == dst.resolve():
        return dst
    if src.suffix.lower() == f".{fmt}" and fmt == "mp3":
        shutil.copy2(src, dst)
        return dst
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src)]
    if fmt == "mp3":
        cmd += ["-c:a", "libmp3lame", "-b:a", "320k"]
    else:
        cmd += ["-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2"]
    cmd.append(str(dst))
    _run(cmd)
    return dst


def _pick_stem_file(files: list[Path], names: tuple[str, ...]) -> Path | None:
    for target in names:
        for path in files:
            stem = path.stem.casefold()
            if stem == target or stem.endswith(f"_{target}") or stem.endswith(f"-{target}") or f"({target})" in stem:
                return path
    for target in names:
        for path in files:
            if target in path.stem.casefold():
                return path
    return None


def separate_stems(
    audio_path: Path,
    out_dir: Path,
    engine: str = "auto",
    fmt: str = "mp3",
) -> tuple[Path, Path | None, str]:
    """Separate audio into instrumental and vocal stems inside out_dir."""
    if not audio_path.is_file():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    out_dir.mkdir(parents=True, exist_ok=True)
    ext = "mp3" if fmt == "mp3" else "wav"
    instrumental_out = out_dir / f"instrumental.{ext}"
    vocals_out = out_dir / f"vocals.{ext}"

    engines = detect_stem_engines()
    selected = engine
    if selected == "auto":
        if engines["logic"]:
            selected = "logic"
        elif engines["demucs"]:
            selected = "demucs"
        elif engines["audio-separator"]:
            selected = "audio-separator"
        else:
            raise RuntimeError(
                "No stem separation backend found (checked logic-stems, demucs, audio-separator). "
                "Install demucs (`pip install demucs` or `uv tool install demucs`), pass `--stems none`, "
                "or supply pre-split tracks with `--instrumental` and `--vocals`."
            )

    if selected == "none":
        encode_audio(audio_path, instrumental_out, fmt=fmt)
        return instrumental_out, None, "none"

    with tempfile.TemporaryDirectory(prefix="ai_karaoke_stems_") as tmp:
        tmp_dir = Path(tmp)
        if selected == "logic":
            logic_bin = engines["logic"]
            if not logic_bin:
                raise RuntimeError("`logic-stems` not found at ~/.local/bin/logic-stems or PATH.")
            _run(
                [
                    logic_bin,
                    str(audio_path),
                    "-o",
                    str(tmp_dir),
                    "--stems",
                    "vocals,instrumental",
                    "--format",
                    fmt,
                ]
            )
        elif selected == "demucs":
            demucs_bin = engines["demucs"]
            if not demucs_bin:
                raise RuntimeError("`demucs` not found on PATH.")
            _run([demucs_bin, "--two-stems", "vocals", "-o", str(tmp_dir), str(audio_path)])
        elif selected == "audio-separator":
            sep_bin = engines["audio-separator"]
            if not sep_bin:
                raise RuntimeError("`audio-separator` not found on PATH.")
            _run([sep_bin, str(audio_path), "--output_dir", str(tmp_dir)])
        else:
            raise ValueError(f"Unsupported stem engine: {selected}")

        candidates = sorted(
            p for p in tmp_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".wav", ".mp3", ".flac", ".m4a"}
        )
        vocals_src = _pick_stem_file(candidates, ("vocals", "vocal"))
        inst_src = _pick_stem_file(candidates, ("instrumental", "no_vocals", "accompaniment", "other", "music"))

        if not vocals_src or not inst_src:
            names = [p.name for p in candidates]
            raise RuntimeError(f"Stem splitter `{selected}` did not emit expected vocals/instrumental files: {names}")

        encode_audio(inst_src, instrumental_out, fmt=fmt)
        encode_audio(vocals_src, vocals_out, fmt=fmt)

    return instrumental_out, vocals_out, selected

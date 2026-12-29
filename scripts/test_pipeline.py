#!/usr/bin/env python3
"""Unit tests for ai-karaoke lyrics parsing, alignment, RMS refinement, and exports."""

from __future__ import annotations

import math
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from align import (  # noqa: E402
    TimedWord,
    align_words,
    build_lines_from_transcript,
    build_lines_payload,
    load_vocal_envelope,
    read_lyrics_with_stanzas,
    refine_word_timings_with_envelope,
    write_lrc,
    write_srt,
)


class PipelineTests(unittest.TestCase):
    def test_read_lyrics_with_stanzas_ignores_tags_and_tracks_breaks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lyrics.txt"
            path.write_text(
                "---\ntitle: Demo\n---\n# Header ignored\n\n[Verse 1]\nLine one here\nLine two here\n\n[Chorus]\nLine three chorus\nLine four chorus\n",
                encoding="utf-8",
            )
            lines, starts = read_lyrics_with_stanzas(path)
            self.assertEqual(len(lines), 4)
            self.assertEqual(starts, [0, 2])
            self.assertEqual(lines[0], ["Line", "one", "here"])
            self.assertEqual(lines[2], ["Line", "three", "chorus"])

    def test_align_clamps_long_instrumental_gap(self) -> None:
        transcript = [
            TimedWord("hello", 1.0, 1.4),
            TimedWord("world", 1.4, 1.9),
            TimedWord("goodbye", 30.0, 30.6),
        ]
        authoritative = ["hello", "world", "missing", "word", "goodbye"]
        aligned, ratio = align_words(authoritative, transcript)
        self.assertGreater(ratio, 0.7)
        self.assertEqual(len(aligned), 5)
        # Inserted missing words should stay near "world" rather than stretching 28 seconds
        self.assertLess(aligned[3].end, 5.0)
        self.assertEqual(aligned[4].start, 30.0)

    def test_auto_line_builder_avoids_widows(self) -> None:
        words = [
            TimedWord(w, i * 0.35, i * 0.35 + 0.3)
            for i, w in enumerate(
                ["Every", "thought", "you", "make", "and", "every", "prompt", "you", "paste."]
            )
        ]
        lines, starts = build_lines_from_transcript(words)
        self.assertEqual(starts, [0])
        self.assertTrue(all(len(line) >= 2 for line in lines))

    def test_rms_refinement_snaps_to_synthetic_vocal_pulse(self) -> None:
        # Build a 4-second 16kHz WAV with silence [0..1.0), strong tone [1.0..1.6), silence [1.6..4.0)
        sr = 16000
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "vocals.wav"
            samples: list[int] = []
            for i in range(sr * 4):
                t = i / sr
                val = int(18000 * math.sin(2 * math.pi * 220 * t)) if 1.0 <= t < 1.6 else 0
                samples.append(val)
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(struct.pack("<" + "h" * len(samples), *samples))

            rms = load_vocal_envelope(wav_path)
            lines = build_lines_payload([["canta"]], [TimedWord("canta", 0.85, 1.85)])
            refined, stats = refine_word_timings_with_envelope(lines, rms, 4.0)
            word = refined[0]["words"][0]
            self.assertAlmostEqual(word["start"], 1.0, delta=0.06)
            self.assertGreaterEqual(word["end"], 1.58)
            self.assertLessEqual(word["end"], 1.75)
            self.assertGreaterEqual(stats["starts"], 1)

    def test_lrc_and_srt_writers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest = {
                "title": "Test Song",
                "artist": "Test Artist",
                "lyrics": [
                    {
                        "text": "Hola mundo",
                        "start": 1.25,
                        "end": 2.75,
                        "words": [
                            {"text": "Hola", "start": 1.25, "end": 1.9},
                            {"text": "mundo", "start": 1.9, "end": 2.75},
                        ],
                    }
                ],
            }
            lrc = Path(tmp) / "out.lrc"
            srt = Path(tmp) / "out.srt"
            write_lrc(manifest, lrc)
            write_srt(manifest, srt)
            lrc_text = lrc.read_text(encoding="utf-8")
            srt_text = srt.read_text(encoding="utf-8")
            self.assertIn("[00:01.25]<00:01.25> Hola <00:01.90> mundo", lrc_text)
            self.assertIn("00:00:01,250 --> 00:00:02,750\nHola mundo", srt_text)


if __name__ == "__main__":
    unittest.main()

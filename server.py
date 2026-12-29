#!/usr/bin/env python3
"""Zero-dependency local HTTP server for AI Karaoke (byte-range audio + live song library)."""

from __future__ import annotations

import argparse
import hashlib
import http.server
import json
import mimetypes
import re
import socketserver
import threading
import webbrowser
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

PROJECT_ROOT = Path(__file__).resolve().parent
RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")

mimetypes.add_type("application/json", ".json")
mimetypes.add_type("audio/mpeg", ".mp3")
mimetypes.add_type("audio/wav", ".wav")
mimetypes.add_type("audio/mp4", ".m4a")


def _safe_resolve(base_dir: Path, rel_path: str) -> Path | None:
    clean = unquote(rel_path).lstrip("/")
    if not clean:
        return None
    target = (base_dir / clean).resolve()
    base_resolved = base_dir.resolve()
    if target == base_resolved or base_resolved in target.parents:
        return target
    return None


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def build_songs_payload(root: Path = PROJECT_ROOT) -> dict[str, Any]:
    songs_dir = root / "songs"
    demo_manifest = root / "docs" / "demo" / "every-prompt" / "manifest.json"
    active_file = songs_dir / "active.json"

    active_data = _read_json(active_file) if active_file.is_file() else None
    active_slug = str(active_data.get("slug") or "") if active_data else ""

    items: list[dict[str, Any]] = []
    if songs_dir.is_dir():
        manifests = sorted(
            songs_dir.glob("*/manifest.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for mpath in manifests:
            data = _read_json(mpath)
            if not data or not isinstance(data.get("lyrics"), list):
                continue
            slug = str(data.get("slug") or mpath.parent.name)
            items.append(
                {
                    "slug": slug,
                    "title": str(data.get("title") or slug),
                    "artist": str(data.get("artist") or ""),
                    "language": str(data.get("language") or "auto"),
                    "duration": float(data.get("duration") or 0),
                    "lines": len(data.get("lyrics") or []),
                    "stanzas": len(data.get("paragraphStarts") or []),
                    "manifestPath": f"songs/{mpath.parent.name}/manifest.json",
                    "hasVocals": bool(data.get("vocalsFile")),
                    "isDemo": False,
                }
            )

    if demo_manifest.is_file():
        demo = _read_json(demo_manifest)
        if demo and isinstance(demo.get("lyrics"), list):
            items.append(
                {
                    "slug": "every-prompt",
                    "title": str(demo.get("title") or "Every Prompt"),
                    "artist": str(demo.get("artist") or ""),
                    "language": str(demo.get("language") or "en"),
                    "duration": float(demo.get("duration") or 0),
                    "lines": len(demo.get("lyrics") or []),
                    "stanzas": len(demo.get("paragraphStarts") or []),
                    "manifestPath": "demo/every-prompt/manifest.json",
                    "hasVocals": bool(demo.get("vocalsFile")),
                    "isDemo": True,
                }
            )

    valid_slugs = {item["slug"] for item in items}
    if active_slug not in valid_slugs:
        active_slug = items[0]["slug"] if items else ""

    return {"activeSlug": active_slug, "songs": items}


def compute_library_revision(root: Path = PROJECT_ROOT) -> dict[str, str]:
    songs_dir = root / "songs"
    active_file = songs_dir / "active.json"
    active_data = _read_json(active_file) if active_file.is_file() else None
    active_slug = str(active_data.get("slug") or "") if active_data else ""

    digest = hashlib.sha256()
    if active_file.is_file():
        st = active_file.stat()
        digest.update(f"active:{st.st_mtime_ns}:{st.st_size};".encode("utf-8"))
    if songs_dir.is_dir():
        for mpath in sorted(songs_dir.glob("*/manifest.json")):
            st = mpath.stat()
            digest.update(f"{mpath.parent.name}:{st.st_mtime_ns}:{st.st_size};".encode("utf-8"))
    return {"activeSlug": active_slug, "rev": digest.hexdigest()[:16]}


def set_active_slug(slug: str, root: Path = PROJECT_ROOT) -> dict[str, Any]:
    payload = build_songs_payload(root)
    target_slug = "every-prompt" if slug == "demo" else slug
    match = next((item for item in payload["songs"] if item["slug"] == target_slug), None)
    if not match:
        raise KeyError(f"Unknown song slug: {slug}")

    songs_dir = root / "songs"
    songs_dir.mkdir(parents=True, exist_ok=True)
    active_payload = {
        "manifestPath": match["manifestPath"],
        "slug": match["slug"],
        "title": match["title"],
        "artist": match["artist"],
    }
    (songs_dir / "active.json").write_text(
        json.dumps(active_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return active_payload


class KaraokeRequestHandler(http.server.BaseHTTPRequestHandler):
    server_version = "AIKaraokeHTTP/2.0"

    @property
    def project_root(self) -> Path:
        return getattr(self.server, "project_root", PROJECT_ROOT)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_json(self, data: Any, status: int = 200) -> None:
        raw = (json.dumps(data, ensure_ascii=False) + "\n").encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _serve_file(self, path: Path) -> None:
        if not path.is_file():
            self.send_error(404, "File not found")
            return

        file_size = path.stat().st_size
        ctype, _ = mimetypes.guess_type(str(path))
        if not ctype:
            ctype = "application/octet-stream"

        range_header = self.headers.get("Range")
        start = 0
        end = file_size - 1
        status = 200

        if range_header and file_size > 0:
            match = RANGE_RE.match(range_header.strip())
            if not match:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.end_headers()
                return
            raw_start, raw_end = match.groups()
            if raw_start == "" and raw_end == "":
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.end_headers()
                return
            if raw_start == "":
                suffix = int(raw_end)
                start = max(0, file_size - suffix)
                end = file_size - 1
            else:
                start = int(raw_start)
                end = int(raw_end) if raw_end else file_size - 1
            if start >= file_size or end < start:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.end_headers()
                return
            end = min(end, file_size - 1)
            status = 206

        length = 0 if file_size == 0 else (end - start + 1)
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-cache")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.end_headers()

        if self.command == "HEAD" or length == 0:
            return

        try:
            with path.open("rb") as fh:
                fh.seek(start)
                remaining = length
                chunk_size = 64 * 1024
                while remaining > 0:
                    data = fh.read(min(chunk_size, remaining))
                    if not data:
                        break
                    self.wfile.write(data)
                    remaining -= len(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _resolve_static(self, req_path: str) -> Path | None:
        if req_path in {"/", "/index.html"}:
            return self.project_root / "docs" / "index.html"
        if req_path.startswith("/songs/"):
            return _safe_resolve(self.project_root / "songs", req_path[len("/songs/") :])
        return _safe_resolve(self.project_root / "docs", req_path.lstrip("/"))

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        req_path = parsed.path

        if req_path == "/api/songs":
            self._send_json(build_songs_payload(self.project_root))
            return
        if req_path == "/api/version":
            self._send_json(compute_library_revision(self.project_root))
            return

        target = self._resolve_static(req_path)
        if not target or not target.is_file():
            self.send_error(404, "Not found")
            return
        self._serve_file(target)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path != "/api/active":
            self.send_error(404, "Not found")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(min(length, 64 * 1024))
            body = json.loads(raw.decode("utf-8"))
            slug = str(body.get("slug") or "").strip()
            if not slug:
                self._send_json({"error": "Missing slug"}, status=400)
                return
            active = set_active_slug(slug, self.project_root)
            rev_info = compute_library_revision(self.project_root)
            self._send_json({**active, **rev_info}, status=200)
        except KeyError as exc:
            self._send_json({"error": str(exc)}, status=404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=400)


class ThreadedKaraokeServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], root: Path = PROJECT_ROOT) -> None:
        self.project_root = root
        super().__init__(server_address, KaraokeRequestHandler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run local AI Karaoke browser app")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8097)
    parser.add_argument("--open", action="store_true", help="Open browser automatically")
    args = parser.parse_args(argv)

    server = ThreadedKaraokeServer((args.host, args.port), root=PROJECT_ROOT)
    url = f"http://{args.host}:{server.server_address[1]}/"
    print(f"AI Karaoke server running at {url}", flush=True)
    if args.open:
        threading.Timer(0.35, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

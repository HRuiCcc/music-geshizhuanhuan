"""music-geshizhuanhuan 网页版服务端（仅监听本机 127.0.0.1）。

API:
  GET  /api/health                健康检查
  POST /api/decode                上传并解密（multipart: file + format + embed_cover + ekey）
  GET  /api/cover/<id>            封面预览
  GET  /api/download/<id>         下载单个结果
  GET  /api/zip?ids=a,b,c         批量打包下载
  POST /api/clear                 清空结果缓存
"""
from __future__ import annotations

import io
import json
import shutil
import tempfile
import threading
import time
import uuid
import zipfile
from pathlib import Path

from flask import Flask, jsonify, request, send_file

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from music_unlock.batch import process_one, BatchOptions, DecodeOptions  # noqa: E402
from music_unlock.formats import supported_extensions  # noqa: E402
from music_unlock.transcode import TARGETS  # noqa: E402

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024 * 1024  # 单文件 1GB

STORE_DIR = Path(tempfile.gettempdir()) / "music-geshizhuanhuan-web"
STORE_DIR.mkdir(parents=True, exist_ok=True)

_lock = threading.Lock()
_results: dict[str, dict] = {}


def _store_put(meta: dict) -> str:
    rid = uuid.uuid4().hex[:12]
    with _lock:
        _results[rid] = meta
    return rid


def _store_get(rid: str) -> dict | None:
    with _lock:
        return _results.get(rid)


def _cleanup_expired(ttl_sec: int = 24 * 3600) -> None:
    cutoff = time.time() - ttl_sec
    with _lock:
        stale = [k for k, v in _results.items() if v.get("created", 0) < cutoff]
        for k in stale:
            path = _results.pop(k).get("path")
            if path:
                Path(path).unlink(missing_ok=True)


@app.get("/")
def index():
    return send_file(Path(__file__).parent / "static" / "index.html")


@app.get("/api/health")
def health():
    return jsonify({"ok": True, "formats": sorted(supported_extensions()), "targets": list(TARGETS)})


@app.post("/api/decode")
def decode():
    _cleanup_expired()
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return jsonify({"ok": False, "error": "缺少文件"}), 400

    format_target = (request.form.get("format") or "").strip() or None
    if format_target not in TARGETS:
        format_target = None
    embed_cover = request.form.get("embed_cover", "1") != "0"
    ekey = (request.form.get("ekey") or "").strip() or None

    original_name = Path(upload.filename).name
    safe_stem = "".join(c if c not in '\\/:*?"<>|' else "_" for c in Path(original_name).stem) or "audio"

    work = STORE_DIR / uuid.uuid4().hex
    work.mkdir(parents=True, exist_ok=True)
    src = work / f"in{Path(original_name).suffix}"
    upload.save(src)

    opts = BatchOptions(
        output_dir=work,
        target=format_target,
        embed_cover=embed_cover,
        force=True,
        decode=DecodeOptions(ekey=ekey),
    )
    outcome = process_one(src, opts)

    if outcome.status != "ok" or outcome.output is None:
        shutil.rmtree(work, ignore_errors=True)
        return jsonify({"ok": False, "error": outcome.note or "解码失败", "name": original_name})

    out_path = outcome.output
    # 解码/转码后的容器（从输出扩展名推断）
    container = out_path.suffix.lstrip(".") or "bin"
    rid = _store_put(
        {
            "id": "",
            "path": str(out_path),
            "name": original_name,
            "output_name": f"{safe_stem}.{container}",
            "container": container,
            "size": out_path.stat().st_size,
            "source": outcome.source,
            "has_cover": False,
            "tags": {},
            "created": time.time(),
        }
    )
    meta = _store_get(rid)
    meta["id"] = rid
    meta["has_cover"] = _extract_cover(out_path, container) is not None
    # 尝试读回标签（embed 已写入文件内）
    try:
        if container == "mp3":
            from mutagen.id3 import ID3

            tags = ID3(out_path)
            meta["tags"] = {
                "title": str(tags.get("TIT2")),
                "artist": str(tags.get("TPE1")),
                "album": str(tags.get("TALB")),
            }
        elif container == "flac":
            from mutagen.flac import FLAC

            f = FLAC(out_path)
            meta["tags"] = {k: f.get(k, [None])[0] for k in ("title", "artist", "album") if f.get(k)}
        elif container == "m4a":
            from mutagen.mp4 import MP4

            f = MP4(out_path)
            mapping = {"\xa9nam": "title", "\xa9ART": "artist", "\xa9alb": "album"}
            meta["tags"] = {v: (f.get(k) or [None])[0] for k, v in mapping.items() if f.get(k)}
    except Exception:
        pass
    meta["tags"] = {k: str(v) for k, v in (meta.get("tags") or {}).items() if v}
    return jsonify({"ok": True, "result": meta})


def _extract_cover(path: Path, container: str) -> bytes | None:
    """从输出音频文件里读回内嵌封面。"""
    try:
        if container == "mp3":
            from mutagen.id3 import ID3

            tags = ID3(path)
            for key in tags.keys():
                if key.startswith("APIC"):
                    return bytes(tags[key].data)
        elif container == "flac":
            from mutagen.flac import FLAC

            pics = FLAC(path).pictures
            if pics:
                return bytes(pics[0].data)
        elif container == "m4a":
            from mutagen.mp4 import MP4

            covr = MP4(path).get("covr") or []
            if covr:
                return bytes(covr[0])
    except Exception:
        pass
    return None


@app.get("/api/cover/<rid>")
def cover(rid: str):
    meta = _store_get(rid)
    if not meta:
        return jsonify({"ok": False, "error": "不存在"}), 404
    path = Path(meta["path"])
    data = _extract_cover(path, meta.get("container", "bin")) if path.exists() else None
    if not data:
        return jsonify({"ok": False, "error": "无封面"}), 404
    mime = "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"
    return send_file(io.BytesIO(data), mimetype=mime)


@app.get("/api/download/<rid>")
def download(rid: str):
    meta = _store_get(rid)
    if not meta:
        return jsonify({"ok": False, "error": "不存在"}), 404
    path = Path(meta["path"])
    if not path.exists():
        return jsonify({"ok": False, "error": "文件已过期"}), 410
    return send_file(path, as_attachment=True, download_name=meta.get("output_name", path.name))


@app.get("/api/zip")
def zip_batch():
    ids = [i for i in (request.args.get("ids") or "").split(",") if i]
    if not ids:
        return jsonify({"ok": False, "error": "未选择文件"}), 400
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for rid in ids:
            meta = _store_get(rid)
            if not meta:
                continue
            path = Path(meta["path"])
            if path.exists():
                zf.write(path, arcname=meta.get("output_name", path.name))
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name="unlocked.zip", mimetype="application/zip")


@app.post("/api/clear")
def clear():
    with _lock:
        for meta in _results.values():
            work_dir = Path(meta["path"]).parent
            shutil.rmtree(work_dir, ignore_errors=True)
        _results.clear()
    return jsonify({"ok": True})


def _port_taken(host: str, port: int) -> bool:
    """端口上是否已经有东西在监听。"""
    import socket

    try:
        with socket.create_connection((host, port), timeout=0.4):
            return True
    except OSError:
        return False


def _our_service_running(url: str) -> bool:
    """端口上跑的是不是本项目的服务（用来兜住「重复双击 run.bat」）。"""
    import urllib.request

    try:
        with urllib.request.urlopen(f"{url}/api/health", timeout=0.8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return bool(data.get("ok")) and "formats" in data and "targets" in data
    except Exception:
        return False


def _open_browser(url: str) -> None:
    import webbrowser

    try:
        webbrowser.open(url)
    except Exception:
        pass


def main():
    import argparse

    parser = argparse.ArgumentParser(description="music-geshizhuanhuan 网页版")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8686)
    parser.add_argument("--no-browser", action="store_true",
                        help="启动后不自动打开浏览器")
    args = parser.parse_args()
    url = f"http://{args.host}:{args.port}"

    # 重复双击 run.bat：已经开着一个就直接把浏览器切过去，不再报端口占用
    if _port_taken(args.host, args.port):
        if _our_service_running(url):
            print(f"转换服务已经在这台电脑上运行了: {url}")
            print("直接切到浏览器里用就行；想再开一个请换端口，例如 --port 8687。")
            if not args.no_browser:
                _open_browser(url)
            return 0
        print(f"[错误] 端口 {args.port} 被别的程序占用了。")
        print(f"换一个端口再启动，例如: --port 8687  （Windows: run.bat web --port 8687）")
        return 1

    print(f"music-geshizhuanhuan 网页版已启动: {url}")
    print("仅监听本机；文件在你的电脑上本地解密，不会上传到任何服务器。")
    print("转换过程中请不要关闭这个窗口；按 Ctrl+C 或直接关窗口 = 停止服务。")
    if not args.no_browser:
        threading.Timer(0.8, _open_browser, args=(url,)).start()
    try:
        app.run(host=args.host, port=args.port, debug=False, threaded=True)
    except KeyboardInterrupt:
        print("\n服务已停止。")
    except OSError as exc:
        print(f"\n[错误] 服务启动失败: {exc}")
        print(f"多半是端口 {args.port} 被占用，换一个试试: --port {args.port + 1}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

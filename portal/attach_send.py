# -*- coding: utf-8 -*-
"""Upload order attachments to Telegram using their native media viewers."""
from __future__ import annotations

import json
import mimetypes
import os
import urllib.error
import urllib.request
import uuid
from pathlib import Path

MAX_UPLOAD = 20 * 1024 * 1024
MAX_PHOTO = 10 * 1024 * 1024


def _name(item: dict) -> str:
    return os.path.basename(str(item.get("name") or item.get("path") or "file")).replace("\r", "_").replace("\n", "_")[:180]


def _size(item: dict) -> int:
    try:
        return int(item.get("size") or Path(str(item.get("path") or "")).stat().st_size)
    except Exception:
        return 0


def media_kind(item: dict) -> str:
    """Telegram method family, preferring safe formats accepted by its media API."""
    name = _name(item).lower()
    ext = Path(name).suffix
    mime = str(item.get("mime_type") or mimetypes.guess_type(name)[0] or "").lower()
    size = _size(item)
    if ext == ".gif" or mime == "image/gif":
        return "animation"
    if ext in {".jpg", ".jpeg", ".png"} or mime in {"image/jpeg", "image/png"}:
        return "photo" if not size or size <= MAX_PHOTO else "document"
    if ext in {".mp3", ".m4a"} or mime in {"audio/mpeg", "audio/mp3", "audio/mp4", "audio/x-m4a"}:
        return "audio"
    if ext == ".mp4" or mime == "video/mp4":
        return "video"
    return "document"


def group_attachments(attachments: list[dict]) -> list[tuple[str, list[dict]]]:
    """Group same-type media for Telegram albums, keeping first-seen type order."""
    groups: dict[str, list[dict]] = {}
    order: list[str] = []
    for item in attachments or []:
        if not isinstance(item, dict) or not item.get("path"):
            continue
        kind = media_kind(item)
        if kind not in groups:
            groups[kind] = []
            order.append(kind)
        groups[kind].append(item)
    return [(kind, groups[kind]) for kind in order]


def _multipart(token: str, method: str, fields: dict, files: list[tuple[str, dict]]) -> bool:
    boundary = "----HermesJobLock" + uuid.uuid4().hex
    chunks: list[bytes] = []
    for key, value in fields.items():
        chunks.append((f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n").encode("utf-8"))
    for field, item in files:
        path = str(item["path"])
        data = Path(path).read_bytes()
        name = _name(item).replace('"', "_")
        mime = str(item.get("mime_type") or mimetypes.guess_type(name)[0] or "application/octet-stream")
        chunks.append((f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{name}\"\r\nContent-Type: {mime}\r\n\r\n").encode("utf-8"))
        chunks.append(data + b"\r\n")
    chunks.append((f"--{boundary}--\r\n").encode("ascii"))
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/{method}",
        data=b"".join(chunks),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return bool(json.loads(response.read().decode("utf-8")).get("ok"))
    except urllib.error.HTTPError as exc:
        print("attachment upload HTTP status:", exc.code)
        if 400 <= exc.code < 500 and exc.code not in (408, 429):
            return False
        # 502/503 — шлюз не принял запрос: повторить безопасно (файл не ушёл).
        # 504 — шлюз-таймаут: запрос мог дойти, повтор дал бы дубль.
        if exc.code in (502, 503):
            return "retry"
        return None
    except Exception as exc:
        # A timeout may have happened after Telegram accepted the upload: do not retry blindly.
        print("attachment upload uncertain:", type(exc).__name__)
        return None


def послать_вложения(token: str, chat, attachments: list[dict]) -> dict:
    """Send each local order file as a previewable Telegram media message below the card.

    Возвращает `local_paths` для файлов, которые НЕ удалось отправить: агент
    продолжает работу по локальному пути, а заказчик видит честный отчёт.
    """
    sent = failed = 0
    local_paths: list[dict] = []
    methods={"photo":"sendPhoto","video":"sendVideo","audio":"sendAudio",
             "animation":"sendAnimation","document":"sendDocument"}
    for kind, items in group_attachments(attachments):
        for item in items:
            try:
                size=Path(str(item["path"])).stat().st_size
            except Exception:
                size=0
            if size<=0 or size>MAX_UPLOAD:
                failed+=1
                # Файл есть на диске — агент работает по пути, без Telegram.
                if item.get("path"):
                    local_paths.append({"name": _name(item), "path": item["path"],
                                        "size": size, "reason": "слишком велик для Telegram"
                                        if size > MAX_UPLOAD else "пуст/недоступен"})
                continue
            item.setdefault("size",size)
            result=_multipart(token,methods[kind],
                {"chat_id":str(chat),"caption":str(item.get("caption") or ("📎 "+_name(item)))[:900]},[(kind,item)])
            if result is True:
                sent+=1
                continue
            # 502/503 — шлюз Telegram не принял запрос. Файл не ушёл, повторяем
            # один раз тем же методом: иначе вложение просто теряется.
            if result=="retry":
                retry=_multipart(token,methods[kind],
                    {"chat_id":str(chat),"caption":str(item.get("caption") or ("📎 "+_name(item)))[:900]},[(kind,item)])
                if retry is True:
                    sent+=1
                    continue
            # A definite 4xx rejection means the media method refused the format; retry
            # once as a document. A timeout/5xx is ambiguous and is never retried blindly.
            if result is False and kind!="document":
                fallback=_multipart(token,"sendDocument",
                    {"chat_id":str(chat),"caption":str(item.get("caption") or ("📎 "+_name(item)))[:900]},[("document",item)])
                if fallback is True:
                    sent+=1
                    continue
            failed+=1
            if item.get("path"):
                local_paths.append({"name": _name(item), "path": item["path"],
                                    "size": size, "reason": "Telegram не принял файл"})
    return {"sent":sent,"failed":failed,"total":sent+failed,
            "local_paths":local_paths}


def послать_файл(token, chat, path, подпись=""):
    """Backward-compatible one-file uploader with native media selection."""
    item = {"path": path, "name": os.path.basename(path)}
    if подпись:
        item["caption"] = подпись
    return bool(послать_вложения(token, chat, [item])["sent"])

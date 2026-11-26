"""Per-marketplace response modes, stored separately from search exchange flags."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

SETTINGS_PATH = Path(__file__).with_name("mll_settings.json")
MODES = frozenset({"off", "test", "live"})
#: Глобальный предохранитель. 17.11: владелец включил Live у Workzilla, а
#: надпись осталась «Общий предохранитель BID_MODE: test» — потому что
#: `bids.BID_MODE` читался только из env при импорте и из UI не выставлялся.
#: Теперь он живёт в настройках портала и читается в рантайме.
GLOBAL_KEY = "responses_global_mode"
GLOBAL_MODES = frozenset({"off", "test", "live"})
#: AUTO — «откликаться автоматически, не дожидаясь клика по каждой карточке».
#: Он не подменяет режим: в Test так же заполняется форма без отправки, в Live
#: так же требуется общий BID_MODE=live. AUTO лишь снимает ручной шаг выбора.
DEFAULTS = {
    "workzilla": {"mode": "test", "auto": False},
    "kwork": {"mode": "off", "auto": False},
    "fl": {"mode": "off", "auto": False},
    "insolvo": {"mode": "off", "auto": False},
    "freelance_ru": {"mode": "off", "auto": False},
    "profi_ru": {"mode": "off", "auto": False},
}


def _document(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("portal settings file is unreadable") from exc
    if not isinstance(value, dict):
        raise ValueError("portal settings must be a JSON object")
    return value


def _normalize(value: Any) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {source: dict(config) for source, config in DEFAULTS.items()}
    if not isinstance(value, dict):
        return result
    for source in result:
        config = value.get(source)
        if not isinstance(config, dict):
            continue
        mode = config.get("mode")
        if mode not in MODES or (source != "workzilla" and mode != "off"):
            mode = "off"
        result[source]["mode"] = mode
        result[source]["auto"] = bool(config.get("auto", False)) if source == "workzilla" else False
    return result


def load_settings(path: str | Path | None = None) -> dict[str, dict[str, Any]]:
    document = _document(Path(path) if path is not None else SETTINGS_PATH)
    return _normalize(document.get("responses"))


def global_mode(path: str | Path | None = None, env: dict | None = None) -> str:
    """Действующий глобальный предохранитель: off | test | live.

    Приоритет: настройка портала → переменная окружения → `test`.
    Настройка выигрывает у env, потому что владелец меняет её руками в UI и
    ожидает, что именно она действует (17.11: «поставил Live, а написано
    test»). Переменная остаётся аварийным рубильником для деплоя.
    """
    document = _document(Path(path) if path is not None else SETTINGS_PATH)
    value = document.get(GLOBAL_KEY)
    if isinstance(value, str) and value.strip().lower() in GLOBAL_MODES:
        return value.strip().lower()
    if env is None:
        env = os.environ
    fallback = str(env.get("FABRA_BID_MODE") or "test").strip().lower()
    return fallback if fallback in GLOBAL_MODES else "test"


def set_global_mode(mode: str, path: str | Path | None = None,
                    confirm_live: bool = False) -> str:
    """Записывает глобальный предохранитель.

    Переход в live требует явного подтверждения: сам по себе выбор «Live» у
    биржи не должен поднимать глобальный предохранитель — иначе любая
    accidentally включённая галочка начинает реально отправлять отклики.
    """
    значение = str(mode or "").strip().lower()
    if значение not in GLOBAL_MODES:
        raise ValueError("unsupported global bid mode")
    if значение == "live" and not confirm_live:
        raise ValueError("live requires explicit confirmation")

    target = Path(path) if path is not None else SETTINGS_PATH
    document = _document(target)
    document = dict(document)
    document[GLOBAL_KEY] = значение
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(document, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
    return значение


def save_settings(payload: dict[str, Any], path: str | Path | None = None) -> dict[str, dict[str, Any]]:
    if not isinstance(payload, dict):
        raise ValueError("responses must be an object")
    incoming = payload.get("responses", payload)
    if not isinstance(incoming, dict):
        raise ValueError("responses must be an object")
    unknown_sources = set(incoming) - set(DEFAULTS)
    if unknown_sources:
        raise ValueError("unsupported response source")

    target = Path(path) if path is not None else SETTINGS_PATH
    document = _document(target)
    current = _normalize(document.get("responses"))
    for source, config in incoming.items():
        if not isinstance(config, dict) or set(config) - {"mode", "auto"}:
            raise ValueError("each response source must contain only mode and auto")
        if "mode" in config:
            mode = config.get("mode")
            if mode not in MODES:
                raise ValueError("unsupported response mode")
            if source != "workzilla" and mode != "off":
                raise ValueError("response integration is not connected for this source")
            current[source]["mode"] = mode
        if "auto" in config:
            auto = config.get("auto")
            if not isinstance(auto, bool):
                raise ValueError("auto must be a boolean")
            if source != "workzilla" and auto:
                raise ValueError("response integration is not connected for this source")
            current[source]["auto"] = auto
        # AUTO без включённого режима не имеет смысла: выключенная биржа
        # не должна «сама» включиться.
        if current[source]["mode"] == "off":
            current[source]["auto"] = False

    document["responses"] = current
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(document, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
    return current

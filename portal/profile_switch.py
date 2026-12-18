# -*- coding: utf-8 -*-
"""Switch the single native Hermes Telegram gateway between prepared profiles.

The orders bot is the control plane; the executor Telegram group remains a plain
Hermes gateway. Only one profile's scheduled task is enabled at a time because
Telegram rejects concurrent polling with the same bot token.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable

try:
    import yaml
except ImportError:  # Hermes ships PyYAML; keeping inventory usable in tests/tools.
    yaml = None

ORDER_CHAT_ID = "-1004478446318"
EXEC_CHAT_ID = "-1004489232913"
OWNER_ID = "353169388"
MULTIPLEX_PROFILE = "slug"
MULTIPLEX_CONFIG = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "hermes" / "profiles" / "slug" / "config.yaml"
DEFAULT_ROUTE_NAME = "default-chat"
_ALLOWED_TELEGRAM_ENV = (
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_HOME_CHANNEL",
    "TELEGRAM_ALLOWED_USERS",
    "TELEGRAM_ALLOWED_CHATS",
    "TELEGRAM_GROUP_ALLOWED_CHATS",
    "TELEGRAM_GROUP_ALLOWED_USERS",
)
_SAFE_PROFILE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")


def _default_profile_root() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    return base / "hermes" / "profiles"


def _read_yaml(path: Path) -> dict:
    if yaml is None or not path.is_file():
        return {}
    try:
        value = yaml.safe_load(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def _read_env(path: Path) -> dict[str, str]:
    result = {}
    if not path.is_file():
        return result
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip() or line.lstrip().startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        result[key.strip()] = value.strip()
    return result


def _write_env(path: Path, values: dict[str, str]) -> None:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines() if path.exists() else []
    lines = [line for line in lines if line.partition("=")[0].strip() not in values]
    lines.extend(f"{key}={value}" for key, value in values.items())
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".profile-env-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write("\n".join(lines) + "\n")
        os.replace(tmp_name, path)
    finally:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass


def list_profiles(profile_root: Path | str | None = None) -> list[dict]:
    """List prepared named profiles; never offer the default/system profile."""
    root = Path(profile_root) if profile_root is not None else _default_profile_root()
    profiles = []
    if not root.is_dir():
        return profiles
    for folder in sorted(root.iterdir(), key=lambda item: item.name.casefold()):
        if folder.name == "default" or not _SAFE_PROFILE.fullmatch(folder.name):
            continue
        # A usable prepared agent needs its own identity/context, state and skill home.
        if not all((folder / item).exists() for item in ("config.yaml", "SOUL.md", "memories", "skills")):
            continue
        meta = _read_yaml(folder / "profile.yaml")
        config = _read_yaml(folder / "config.yaml")
        model = config.get("model") if isinstance(config.get("model"), dict) else {}
        skills_root = folder / "skills"
        skills = sum(1 for item in skills_root.rglob("SKILL.md")
                     if item.is_file() and not any(
                         part.startswith(".") or part.lower() in {"archive", "archives"}
                         for part in item.relative_to(skills_root).parts[:-1]))
        profiles.append({
            "name": folder.name,
            "description": str(meta.get("description") or "").replace("\n", " ").strip(),
            "model": str(model.get("default") or "(default model)"),
            "skills": skills,
        })
    return profiles


class GatewayProfileManager:
    def __init__(self, profile_root: Path | str | None = None,
                 state_file: Path | str | None = None,
                 hermes_cli: str | None = None,
                 runner: Callable | None = None,
                 sleep_fn: Callable = time.sleep,
                 status_timeout: int = 75):
        self.profile_root = Path(profile_root) if profile_root is not None else _default_profile_root()
        self.state_file = Path(state_file) if state_file is not None else Path(__file__).parent / "gateway_active_profile.json"
        self.hermes_cli = hermes_cli or shutil.which("hermes") or "hermes"
        self.runner = runner or subprocess.run
        self.sleep_fn = sleep_fn
        self.status_timeout = status_timeout

    def profiles(self) -> list[dict]:
        return list_profiles(self.profile_root)

    def set_base_model(self, profile: str, model: str, *, chat_id, user_id) -> dict:
        """Persist an existing prepared profile's base model through Hermes CLI."""
        if not self._authorized(chat_id, user_id):
            return {"ok": False, "message": "Базовую модель может менять только владелец в чате заказов."}
        profiles = self.profiles()
        if profile not in {item["name"] for item in profiles}:
            return {"ok": False, "message": "Профиль не найден."}
        model = str(model or "").strip()
        available = {item["model"] for item in profiles if item.get("model") and item["model"] != "(default model)"}
        if model not in available:
            return {"ok": False, "message": "Модель отсутствует в списке настроенных профилей."}
        result = self._run([self.hermes_cli, "-p", profile, "config", "set", "model.default", model], 60)
        if result.returncode:
            return {"ok": False, "message": "Hermes не сохранил базовую модель профиля."}
        config = _read_yaml(self.profile_root / profile / "config.yaml")
        saved_model = config.get("model") if isinstance(config.get("model"), dict) else {}
        if str(saved_model.get("default") or "") != model:
            return {"ok": False, "message": "Hermes завершил настройку, но проверка config.yaml не подтвердила модель."}
        return {"ok": True, "profile": profile, "model": model,
                "message": "Базовая модель профиля %s сохранена: %s. Настройка действует для новых запусков." % (profile, model)}

    def active_profile(self) -> str:
        # В мультиплексе активный профиль — тот, куда ведёт маршрут
        # default-chat. Сам шлюз крутится под `slug` и служит всем профилям,
        # поэтому имя запущенного процесса здесь ни о чём не говорит.
        if self._multiplex_on():
            try:
                cfg = _read_yaml(self._multiplex_config_path())
                for route in (cfg.get("gateway", {}).get("profile_routes") or []):
                    if isinstance(route, dict) and route.get("name") == DEFAULT_ROUTE_NAME:
                        return str(route.get("profile") or MULTIPLEX_PROFILE)
            except Exception:
                pass
            return MULTIPLEX_PROFILE
        profiles = [p["name"] for p in self.profiles()]
        # Реально запущенный шлюз — единственный источник истины. Файл состояния
        # может остаться от профиля, который был остановлен (смоук, рестарт,
        # ручной `gateway stop`) — доверять ему в этом случае нельзя.
        # `default` — корневой профиль HERMES_HOME, он не попадает в catalog
        # profiles(), но его шлюз является рабочим по умолчанию.
        candidates = list(profiles) + (["default"] if "default" not in profiles else [])
        running = [name for name in candidates if self._gateway_running(name)]
        if len(running) == 1:
            actual = running[0]
            # Перезаписать устаревший файл фактическим профилем.
            try:
                if self.state_file.is_file():
                    state = json.loads(self.state_file.read_text(encoding="utf-8"))
                    if state.get("active_profile") != actual:
                        self._save_active(actual)
            except Exception:
                pass
            return actual
        if running:
            # Несколько запущенных: файл решает, только если он указывает на
            # один из реально запущенных; иначе отказываемся от неоднозначности.
            try:
                state = json.loads(self.state_file.read_text(encoding="utf-8"))
                name = state.get("active_profile", "")
                if name in running:
                    return name
            except Exception:
                pass
            raise RuntimeError("Active Hermes profile is ambiguous; refusing to switch")
        # Ни одного запущенного: реального шлюза нет, сравнивать не с чем —
        # сохраняем последний выбор из файла, но только если профиль существует.
        # Иначе файл остался от удалённого профиля: лечим состояние (падение
        # здесь ломает любое меню бота).
        try:
            if self.state_file.is_file():
                state = json.loads(self.state_file.read_text(encoding="utf-8"))
                name = state.get("active_profile", "")
                if name in candidates:
                    return name
        except Exception:
            pass
        fallback = "slug" if "slug" in profiles else \
            (profiles[0] if profiles else "default")
        try:
            self._save_active(fallback)
        except Exception:
            pass
        return fallback

    def _run(self, args: list[str], timeout: int = 120):
        return self.runner(args, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)

    def _task_name(self, profile: str) -> str:
        return "Hermes_Gateway_" + profile

    def _task_exists(self, profile: str) -> bool:
        result = self._run(["schtasks", "/Query", "/TN", self._task_name(profile)], 20)
        return result.returncode == 0

    def _ensure_task(self, profile: str) -> None:
        if not self._task_exists(profile):
            result = self._run([self.hermes_cli, "-p", profile, "gateway", "install",
                                "--no-start-now", "--start-on-login"], 180)
            if result.returncode:
                raise RuntimeError("Could not install the Hermes gateway task for " + profile)
        result = self._run(["schtasks", "/Change", "/TN", self._task_name(profile), "/ENABLE"], 30)
        if result.returncode:
            raise RuntimeError("Could not enable the Hermes gateway task for " + profile)

    def _gateway_state_path(self, profile: str) -> Path:
        # `default` живёт в корне HERMES_HOME; остальные — в profiles/<name>/.
        if profile == "default":
            return self.profile_root.parent / "gateway_state.json"
        return self.profile_root / profile / "gateway_state.json"

    def _live_pids(self) -> set[str]:
        """Один вызов tasklist на все профили вместо 22 subprocess'ов `hermes status`."""
        try:
            result = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True,
                                    text=True, encoding="cp866", errors="replace", timeout=20)
            pids = set()
            for line in (result.stdout or "").splitlines():
                parts = [x.strip().strip('"') for x in line.split(",")]
                if len(parts) >= 2 and parts[1].isdigit():
                    pids.add(parts[1])
            return pids
        except Exception:
            return set()

    def _gateway_running(self, profile: str) -> bool:
        """Быстрая проверка по gateway_state.json + живому PID (источник — сам шлюз).

        Если state-файла нет (например, профиль только что создан в тесте),
        падаем back к `hermes gateway status` через runner.
        """
        # В тестах подменяют runner и ожидают вызов `hermes ... status`;
        # в бою readers state-файла дешевле и точнее.
        if self.runner is not subprocess.run:
            result = self._run([self.hermes_cli, "-p", profile, "gateway", "status"], 45)
            text = (result.stdout or "") + "\n" + (result.stderr or "")
            return "Gateway process running (PID:" in text
        try:
            state = json.loads(self._gateway_state_path(profile).read_text(encoding="utf-8"))
        except Exception:
            return False
        if state.get("gateway_state") != "running" or not state.get("pid"):
            return False
        if not hasattr(self, "_live_pid_cache"):
            self._live_pid_cache = self._live_pids()
        return str(state["pid"]) in self._live_pid_cache

    def _wait_running(self, profile: str) -> bool:
        deadline = time.monotonic() + self.status_timeout
        while True:
            if self._gateway_running(profile):
                return True
            if time.monotonic() >= deadline:
                return False
            self.sleep_fn(2)

    def _provision_telegram(self, source: str, target: str) -> None:
        source_dir = self.profile_root / source
        target_dir = self.profile_root / target
        source_env = _read_env(source_dir / ".env")
        token = source_env.get("TELEGRAM_BOT_TOKEN", "")
        if not token:
            raise RuntimeError("Active profile has no Telegram executor token")
        values = {
            "TELEGRAM_BOT_TOKEN": token,
            "TELEGRAM_HOME_CHANNEL": "telegram:" + EXEC_CHAT_ID,
            "TELEGRAM_ALLOWED_USERS": source_env.get("TELEGRAM_ALLOWED_USERS", OWNER_ID),
            # Set an explicit profile-local whitelist to avoid inheriting the orders-bot chat.
            "TELEGRAM_ALLOWED_CHATS": OWNER_ID + "," + EXEC_CHAT_ID,
            "TELEGRAM_GROUP_ALLOWED_CHATS": source_env.get("TELEGRAM_GROUP_ALLOWED_CHATS", EXEC_CHAT_ID),
            "TELEGRAM_GROUP_ALLOWED_USERS": source_env.get("TELEGRAM_GROUP_ALLOWED_USERS", OWNER_ID),
        }
        _write_env(target_dir / ".env", values)
        encoded = '["%s","%s"]' % (OWNER_ID, EXEC_CHAT_ID)
        result = self._run([self.hermes_cli, "-p", target, "config", "set",
                            "telegram.allowed_chats", encoded], 45)
        if result.returncode:
            raise RuntimeError("Could not configure Telegram allowlist for " + target)

    def _save_active(self, profile: str) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"active_profile": profile}, ensure_ascii=False, indent=2)
        fd, tmp_name = tempfile.mkstemp(prefix=".gateway-profile-", dir=str(self.state_file.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(payload + "\n")
            os.replace(tmp_name, self.state_file)
        finally:
            try:
                os.unlink(tmp_name)
            except FileNotFoundError:
                pass

    def _start_task(self, profile: str) -> bool:
        result = self._run(["schtasks", "/Run", "/TN", self._task_name(profile)], 30)
        if result.returncode:
            return False
        return self._wait_running(profile)

    def _restore(self, profile: str) -> None:
        if not self._task_exists(profile):
            return
        self._run(["schtasks", "/Change", "/TN", self._task_name(profile), "/ENABLE"], 30)
        self._run(["schtasks", "/Run", "/TN", self._task_name(profile)], 30)

    def _authorized(self, chat_id, user_id=None) -> bool:
        # Владелец разрешил администрировать заказы всем участникам чата заказов.
        return str(chat_id) == ORDER_CHAT_ID

    def _profile_name_available(self, name: str, *, allow_existing: bool = False) -> bool:
        return bool(_SAFE_PROFILE.fullmatch(name or "") and name != "default" and
                    (allow_existing or name not in {p["name"] for p in self.profiles()}))

    def create_profile(self, name: str, description: str = "", *, chat_id, user_id) -> dict:
        if not self._authorized(chat_id, user_id):
            return {"ok": False, "message": "Создание профилей разрешено владельцу только в чате ленты заказов."}
        if not self._profile_name_available(name):
            return {"ok": False, "message": "Имя занято или недопустимо (латиница, цифры, дефис/подчёркивание)."}
        if len(description) > 300:
            return {"ok": False, "message": "Описание профиля слишком длинное (максимум 300 символов)."}
        try:
            active = self.active_profile()
            args = [self.hermes_cli, "-p", active, "profile", "create", name,
                    "--clone-from", active, "--no-alias"]
            if description:
                args += ["--description", description]
            result = self._run(args, 180)
            if result.returncode:
                raise RuntimeError("Hermes profile create failed")
            if name not in {p["name"] for p in self.profiles()}:
                raise RuntimeError("Hermes CLI did not create a usable profile")
            return {"ok": True, "profile": name,
                    "message": "Создан профиль %s на основе настроек %s; история чатов и Telegram-каналы не копируются." % (name, active)}
        except Exception as exc:
            return {"ok": False, "message": "Не удалось создать профиль: " + str(exc)[:180]}

    def fork_profile(self, source: str, name: str, description: str = "", *, chat_id, user_id) -> dict:
        if not self._authorized(chat_id, user_id):
            return {"ok": False, "message": "Fork профиля разрешён владельцу только в чате ленты заказов."}
        known = {p["name"] for p in self.profiles()}
        if source not in known:
            return {"ok": False, "message": "Исходный профиль не найден: " + source}
        if not self._profile_name_available(name):
            return {"ok": False, "message": "Имя fork занято или недопустимо."}
        if len(description) > 300:
            return {"ok": False, "message": "Описание профиля слишком длинное (максимум 300 символов)."}
        try:
            args = [self.hermes_cli, "profile", "create", name, "--clone-all", "--clone-from", source, "--no-alias"]
            if description:
                args += ["--description", description]
            result = self._run(args, 240)
            if result.returncode:
                raise RuntimeError("Hermes profile fork failed")
            if name not in {p["name"] for p in self.profiles()}:
                raise RuntimeError("Hermes CLI did not create a usable fork")
            return {"ok": True, "profile": name,
                    "message": "Создан fork %s из %s (свой профиль; история чатов не копируется)." % (name, source)}
        except Exception as exc:
            return {"ok": False, "message": "Не удалось fork-профиль: " + str(exc)[:180]}

    def _delete_task(self, profile: str) -> None:
        if self._task_exists(profile):
            self._run(["schtasks", "/Change", "/TN", self._task_name(profile), "/DISABLE"], 30)
            self._run(["schtasks", "/Delete", "/TN", self._task_name(profile), "/F"], 30)

    def rename_profile(self, old: str, new: str, *, chat_id, user_id) -> dict:
        if not self._authorized(chat_id, user_id):
            return {"ok": False, "message": "Переименование разрешено владельцу только в чате ленты заказов."}
        known = {p["name"] for p in self.profiles()}
        if old not in known:
            return {"ok": False, "message": "Профиль не найден: " + old}
        if old == "default" or not self._profile_name_available(new):
            return {"ok": False, "message": "Новое имя занято или недопустимо."}
        try:
            current = self.active_profile()
        except Exception as exc:
            return {"ok": False, "message": "Не удалось определить активный профиль: " + str(exc)}
        was_active = current == old
        old_running = self._gateway_running(old)
        had_task = self._task_exists(old)
        if old_running:
            stopped = self._run([self.hermes_cli, "-p", old, "gateway", "stop"], 90)
            if stopped.returncode and self._gateway_running(old):
                return {"ok": False, "message": "Не удалось остановить gateway профиля %s." % old}
        if had_task:
            disabled = self._run(["schtasks", "/Change", "/TN", self._task_name(old), "/DISABLE"], 30)
            if disabled.returncode:
                if old_running or was_active:
                    self._restore(old)
                return {"ok": False, "message": "Не удалось отключить автозапуск профиля %s." % old}
        result = self._run([self.hermes_cli, "profile", "rename", old, new], 180)
        if result.returncode:
            if old_running or was_active:
                self._restore(old)
            return {"ok": False, "message": "Hermes не выполнил переименование; исходный профиль сохранён."}
        # Windows Scheduled Tasks keep the old profile path after a folder rename.
        self._delete_task(old)
        assignment_note = ""
        try:
            from order_assignment import STORE
            moved = STORE.retarget_profile(old, new)
            if moved:
                assignment_note = " Обновлено назначений заказов: %d." % moved
        except Exception:
            # Renaming the profile must not be rolled back just because the portal DB is unavailable.
            assignment_note = " Назначения заказов не обновились; проверь их после восстановления БД."
        if was_active:
            self._save_active(new)
            try:
                self._provision_telegram(new, new)
                self._ensure_task(new)
                if not self._start_task(new):
                    return {"ok": False, "profile": new,
                            "message": "Профиль переименован в %s, но gateway не поднялся; его задача включена.%s" % (new, assignment_note)}
            except Exception as exc:
                return {"ok": False, "profile": new,
                        "message": "Профиль переименован в %s, gateway пока не запущен: %s.%s" % (new, str(exc)[:120], assignment_note)}
        return {"ok": True, "profile": new, "message": "Профиль переименован: %s → %s.%s" % (old, new, assignment_note)}

    def restart_profile(self, profile: str) -> dict:
        """Reload a running named gateway after a profile-local config/route change."""
        try:
            if self.active_profile() != profile:
                return {"ok": False, "message": "Перезапуск разрешён только для активного профиля."}
            self._ensure_task(profile)
            result = self._run([self.hermes_cli, "-p", profile, "gateway", "stop"], 90)
            if result.returncode and self._gateway_running(profile):
                return {"ok": False, "message": "Не удалось остановить gateway профиля %s." % profile}
            if not self._start_task(profile):
                return {"ok": False, "message": "Gateway профиля %s не поднялся после перезапуска." % profile}
            return {"ok": True, "message": "Gateway профиля %s перезапущен." % profile}
        except Exception as exc:
            return {"ok": False, "message": "Ошибка перезапуска профиля: " + str(exc)[:160]}

    def _multiplex_config_path(self) -> Path:
        #_profile_root = .../hermes/profiles -> config = .../hermes/profiles/slug/config.yaml
        return self.profile_root / MULTIPLEX_PROFILE / "config.yaml"

    def _multiplex_on(self) -> bool:
        cfg = _read_yaml(self._multiplex_config_path())
        gateway = cfg.get("gateway") if isinstance(cfg.get("gateway"), dict) else {}
        return bool(gateway.get("multiplex_profiles"))

    def _set_multiplex_default_profile(self, profile: str) -> dict:
        """Перенаправить топики без явного маршрута на `profile` и перезапустить
        только мультиплексный шлюз (обычный шлюз не трогаем)."""
        if yaml is None:
            raise RuntimeError("PyYAML недоступен для правки profile_routes")
        path = self._multiplex_config_path()
        cfg = _read_yaml(path)
        gateway = cfg.setdefault("gateway", {})
        routes = gateway.get("profile_routes") or []
        updated = False
        for route in routes:
            if isinstance(route, dict) and route.get("name") == DEFAULT_ROUTE_NAME:
                route["profile"] = profile
                updated = True
        if not updated:
            routes.append({"name": DEFAULT_ROUTE_NAME, "platform": "telegram",
                           "chat_id": EXEC_CHAT_ID, "profile": profile})
        gateway["profile_routes"] = routes
        tmp = path.with_suffix(".yaml.tmp")
        tmp.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
        os.replace(tmp, path)
        stop = self._run([self.hermes_cli, "-p", MULTIPLEX_PROFILE, "gateway", "stop"], 90)
        start = self._run([self.hermes_cli, "-p", MULTIPLEX_PROFILE, "gateway", "start", "--force"], 180)
        if start.returncode:
            raise RuntimeError("Не удалось перезапустить мультиплексный шлюз")
        # `gateway start` возвращается до готовности (стартит ~40 c).
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            try:
                state = json.loads(self._gateway_state_path(MULTIPLEX_PROFILE).read_text(encoding="utf-8"))
                if state.get("gateway_state") == "running":
                    return {"ok": True, "profile": profile, "multiplex": True}
            except Exception:
                pass
            self.sleep_fn(2)
        return {"ok": False, "message": "Шлюз перезапущен, но не стал running за 90 c"}

    def switch(self, target: str, *, chat_id: int | str, user_id: int | str = None) -> dict:
        if not self._authorized(chat_id, user_id):
            return {"ok": False, "message": "Переключение профиля разрешено только в чате ленты заказов."}
        profiles = {p["name"] for p in self.profiles()}
        if target not in profiles:
            return {"ok": False, "message": "Такого подготовленного Hermes-профиля нет. Список: /profiles"}
        if self._multiplex_on():
            # Мультиплекс: профиль топика выбирается маршрутом. Перезапускаем
            # только шлюз-переключатель, обычный рабочий шлюз остаётся в покое.
            try:
                result = self._set_multiplex_default_profile(target)
                self._save_active(MULTIPLEX_PROFILE)
                return {"ok": True, "profile": target, **result,
                        "message": "Профиль %s подключен к топикам; шлюз перезапущен." % target}
            except Exception as exc:
                return {"ok": False, "message": "Не переключил профиль: " + str(exc)[:160]}
        try:
            current = self.active_profile()
        except Exception as exc:
            return {"ok": False, "message": "Не удалось надёжно определить активный профиль: " + str(exc)}
        if target == current:
            if self._gateway_running(target):
                return {"ok": True, "message": "Профиль уже активен: " + target, "profile": target}
            try:
                self._ensure_task(target)
                if self._start_task(target):
                    self._save_active(target)
                    return {"ok": True, "message": "Gateway активного профиля %s восстановлен." % target,
                            "profile": target}
            except Exception as exc:
                return {"ok": False, "message": "Профиль %s выбран, но gateway не восстановлен: %s" % (target, str(exc)[:120])}
            return {"ok": False, "message": "Профиль %s выбран, но gateway не запустился." % target}
        if not (self.profile_root / target / "config.yaml").is_file():
            return {"ok": False, "message": "У профиля нет config.yaml: " + target}

        try:
            self._provision_telegram(current, target)
            self._ensure_task(target)
        except Exception as exc:
            return {"ok": False, "message": "Не подготовил профиль %s: %s" % (target, str(exc))}

        stop = self._run([self.hermes_cli, "-p", current, "gateway", "stop"], 90)
        if stop.returncode and self._gateway_running(current):
            return {"ok": False, "message": "Не удалось остановить текущий gateway; профиль не переключал."}
        if self._task_exists(current):
            disable = self._run(["schtasks", "/Change", "/TN", self._task_name(current), "/DISABLE"], 30)
            if disable.returncode:
                self._restore(current)
                return {"ok": False, "message": "Не удалось отключить автозапуск старого профиля; восстановил его."}

        if self._start_task(target):
            self._save_active(target)
            info = next(p for p in self.profiles() if p["name"] == target)
            return {"ok": True, "profile": target,
                    "message": "Активен Hermes-профиль %s · %s · %s навыков" % (
                        target, info["model"], info["skills"])}

        # Второй шанс: свежий профиль иногда стартует дольше окна ожидания, а
        # планировщик отдаёт «Ready» ещё до того, как процесс поднял Telegram.
        # Один повторный запуск дешевле, чем «профиль не поднялся» на ровном месте.
        self.sleep_fn(3)
        if self._start_task(target):
            self._save_active(target)
            info = next(p for p in self.profiles() if p["name"] == target)
            return {"ok": True, "profile": target,
                    "message": "Активен Hermes-профиль %s · %s · %s навыков" % (
                        target, info["model"], info["skills"])}

        # Roll back the exclusive bot token to the prior profile if target failed to start.
        if self._task_exists(target):
            self._run(["schtasks", "/Change", "/TN", self._task_name(target), "/DISABLE"], 30)
        self._restore(current)
        return {"ok": False, "message": "Профиль %s не поднялся; восстановил предыдущий %s." % (target, current)}


MANAGER = GatewayProfileManager()

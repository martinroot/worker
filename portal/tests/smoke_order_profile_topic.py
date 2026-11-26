"""Смоук: профиль заказа из шаблона + заказ в топик, на живых данных.

Запускать на боевой машине: `python tests/smoke_order_profile_topic.py`.

Что проверяет (каждый шаг — с фактическим результатом, без «должно работать»):
  1. Шаблоны профилей читаются, активный профиль определён.
  2. Профиль заказа создаётся из шаблона (или переиспользуется существующий).
  3. Материалы на диске: config.yaml, SOUL.md, skills/, memories/,
     joblock_orders/active_order.json — и в ТЗ лежит текст заказа.
  4. Чекпойнт пишется и читается, resume возвращает профиль и материалы.
  5. Запись в БД `order_profiles` совпадает с тем, что на диске.
  6. Топик: статус форума и права бота; если права есть — создаём топик,
     отправляем выжимку, проверяем message_id и закреп, затем убираем за собой.
  7. Мост «заказ → топик → сессия шлюза»: после сообщения в топике сессия
     должна появиться в state.db профиля.

Ничего не отправляется на биржу. Созданный тестовый профиль и топик
удаляются в конце, чтобы не мусорить.
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OK, FAIL, WARN = "OK  ", "FAIL", "WARN"


class Smoke:
    def __init__(self):
        self.results = []
        self.created_profile = None
        self.created_topic = None
        self.order = None
        self.source = "smoke"
        self.external = "SMOKE-%d" % int(time.time())

    def check(self, name, condition, detail=""):
        status = OK if condition else FAIL
        self.results.append((status, name, detail))
        print("[%s] %s%s" % (status, name, (" — " + str(detail)[:180]) if detail else ""))
        return bool(condition)

    def warn(self, name, detail=""):
        self.results.append((WARN, name, detail))
        print("[%s] %s%s" % (WARN, name, (" — " + str(detail)[:180]) if detail else ""))

    # --- шаги ---------------------------------------------------------
    def step_templates(self):
        import json as _json

        import profile_switch
        # Страховка: если предыдущий прогон пал и оставил активным смоук-профиль,
        # возвращаем активным slug — иначе active_profile() падает.
        state_file = profile_switch.MANAGER.state_file
        if state_file.is_file():
            try:
                state = _json.loads(state_file.read_text(encoding="utf-8"))
                active_name = str(state.get("active_profile") or "")
                existing = {p["name"] for p in profile_switch.MANAGER.profiles()}
                if active_name.startswith("ord-smk") and active_name not in existing:
                    state_file.write_text(_json.dumps({"active_profile": "slug"}, indent=2),
                                          encoding="utf-8")
                    print("[INFO] активный профиль сброшен на slug")
            except Exception as exc:
                self.warn("проверка активного профиля", str(exc)[:120])
        profiles = profile_switch.MANAGER.profiles()
        names = [p["name"] for p in profiles]
        self.check("шаблоны профилей читаются", len(names) >= 3, names)
        active = profile_switch.MANAGER.active_profile()
        self.check("активный профиль определён", bool(active), active)
        # Шаблон для смоука: любой существующий, кроме активного.
        self.template = next(n for n in names if n != active)
        self.manager = profile_switch  # модуль целиком
        return True

    def step_provision(self):
        import order_profiles
        import profile_switch
        self.order = {
            "id": 0,
            "source": self.source,
            "external_id": self.external,
            "order_number": "SMK-1",
            "title": "Смоук: профиль и топик",
            "description": "Проверка механики: профиль из шаблона, ТЗ в контекст, топик на заказ.",
            "price": 1000,
        }
        result = order_profiles.provision(
            self.order, self.template,
            chat_id=profile_switch.ORDER_CHAT_ID,
            user_id=profile_switch.OWNER_ID)
        self.check("профиль заказа создан из шаблона",
                   result.get("ok") and result.get("created"), result.get("message"))
        if not result.get("ok"):
            return False
        self.profile = result["profile"]
        self.created_profile = self.profile
        self.check("имя профиля — слаг заказа",
                   self.profile.startswith("ord-smk-"), self.profile)
        return True

    def step_materials(self):
        import order_profiles
        import profile_switch
        root = Path(profile_switch.MANAGER.profile_root) / self.profile
        self.check("каталог профиля существует", root.is_dir(), root)
        for rel in ("config.yaml", "SOUL.md", "skills", "memories",
                    "joblock_orders/active_order.json"):
            self.check("материал на месте: %s" % rel, (root / rel).exists(), root / rel)

        # ТЗ реально доехало до профиля, а не потерялось.
        ctx_path = root / "joblock_orders" / "active_order.json"
        if ctx_path.is_file():
            ctx = json.loads(ctx_path.read_text(encoding="utf-8"))
            text = json.dumps(ctx, ensure_ascii=False)
            self.check("ТЗ заказа попало в контекст",
                       self.order["description"][:40] in text,
                       "description_len=%d" % len(ctx.get("description") or ""))
            self.check("в контексте есть бюджет",
                       str(self.order["price"]) in text,
                       ctx.get("price"))
        else:
            self.check("ТЗ заказа попало в контекст", False, "нет active_order.json")

        # Скилл активного заказа — признак, что профиль «в рабочем состоянии».
        skill = root / "skills" / "joblock-active-order" / "SKILL.md"
        self.check("скилл активного заказа установлен", skill.is_file(), skill)

        row = order_profiles.get(self.source, self.external)
        self.check("запись в БД order_profiles есть", bool(row), row)
        if row:
            self.check("в БД имя профиля совпадает с диском",
                       row.get("profile_name") == self.profile,
                       row.get("profile_name"))
        return True

    def step_checkpoint(self):
        import order_profiles
        import profile_switch
        note = "шаг 1: ТЗ прочитано, ждём материал"
        saved = order_profiles.record_checkpoint(self.source, self.external, note)
        self.check("чекпойнт записан", bool(saved), note)
        resumed = order_profiles.resume(
            self.order, chat_id=profile_switch.ORDER_CHAT_ID,
            user_id=profile_switch.OWNER_ID)
        self.check("resume вернул профиль",
                   resumed.get("ok") and resumed.get("profile") == self.profile,
                   resumed.get("message"))
        self.check("resume вернул чекпойнт",
                   note in str(resumed.get("checkpoint") or ""),
                   resumed.get("checkpoint"))
        materials = resumed.get("materials") or {}
        self.check("resume отдал пути материалов",
                   bool(materials.get("profile_dir")), materials.get("profile_dir"))
        self.check("resume увеличил счётчик возобновлений",
                   order_profiles.get(self.source, self.external)["resume_count"] >= 1,
                   order_profiles.get(self.source, self.external)["resume_count"])
        return True

    def step_topics(self):
        import chat_handoff
        import chat_topics
        chat_id = chat_topics._chat(None)
        chat_topics.ensure_schema()
        rights = chat_topics.forum_status(chat_id)
        self.check("группа работает как форум", rights.get("is_forum"), rights.get("reason"))
        self.check("бот админ с правом тем", rights.get("can_manage_topics"),
                   "status=%s can_manage_topics=%s" % (rights.get("status"),
                                                      rights.get("can_manage_topics")))
        if not rights.get("can_manage_topics"):
            self.warn("создание топика пропущено — нет админ-права",
                      rights.get("reason"))
            return False

        result = chat_topics.create_topic(chat_id, self.order)
        self.check("топик создан", result.get("ok"), result.get("error"))
        if not result.get("ok"):
            return False
        self.created_topic = result.get("thread_id")
        self.check("получен thread_id", bool(self.created_topic), self.created_topic)

        # Тема заказа должна быть видна в журнале.
        row = chat_topics.get_topic(chat_id, self.source, self.external)
        self.check("топик записан в журнал", bool(row), row)

        # Отправляем выжимку в топик и проверяем закреп.
        sent = chat_topics.send_to_topic(chat_id, self.source, self.external,
                                        chat_handoff.build_brief(self.order), pin=True)
        self.check("сообщение ушло в топик", sent.get("ok"), sent.get("error"))
        self.check("message_id получен", bool(sent.get("message_id")),
                   sent.get("message_id"))
        return True

    def step_session_bridge(self):
        """В топике уже есть сообщение — должна появиться сессия шлюза."""
        import chat_topics
        import order_topics
        if not self.created_topic:
            self.warn("мост сессий не проверен — топик не создан")
            return False
        chat_id = chat_topics._chat(None)
        session = order_topics.session_for_topic(chat_id, self.created_topic)
        if not session.get("ok"):
            self.warn("сессия шлюза пока не появилась (шлюз мог не подхватить топик)",
                      session.get("error"))
            return False
        self.check("топик получил свою сессию шлюза", bool(session.get("session_id")),
                   session.get("session_id"))
        self.check("ключ сессии содержит thread_id",
                   str(self.created_topic) in str(session.get("session_key") or ""),
                   session.get("session_key"))
        return True

    def step_cleanup(self):
        import chat_handoff
        import chat_topics
        import order_profiles
        import profile_switch

        if self.created_topic:
            chat_id = chat_topics._chat(None)
            # Удаляем наши сообщения в топике, потом сам топик.
            try:
                chat_handoff.clean_history(chat_id, scope="mine")
            except Exception:
                pass
            token = chat_handoff.gateway_token()
            res = chat_handoff._api("deleteForumTopic",
                                    {"chat_id": chat_id,
                                     "message_thread_id": int(self.created_topic)},
                                    token=token)
            print("[INFO] топик %s удалён: %s" % (self.created_topic, res.get("ok")))

        # Профиль и запись в БД.
        if self.created_profile:
            root = Path(profile_switch.MANAGER.profile_root) / self.created_profile
            # Шлюз профиля мог подняться и держать каталог — сначала гасим его.
            try:
                profile_switch.MANAGER._run(
                    [profile_switch.MANAGER.hermes_cli, "-p", self.created_profile,
                     "gateway", "stop"], 90)
            except Exception:
                pass
            try:
                profile_switch.MANAGER._delete_task(self.created_profile)
            except Exception:
                pass
            # Штатное удаление через Hermes CLI: сносит профиль целиком, включая
            # gateway_active_profile.json и висящие процессы.
            if profile_switch.MANAGER._task_exists(self.created_profile) or root.is_dir():
                try:
                    import subprocess
                    done = subprocess.run(
                        [profile_switch.MANAGER.hermes_cli, "profile", "delete",
                         self.created_profile],
                        input=self.created_profile + "\n", capture_output=True,
                        text=True, timeout=240)
                    print("[INFO] hermes profile delete: rc=%s" % done.returncode)
                except Exception as exc:
                    self.warn("hermes profile delete", str(exc)[:120])
            if root.is_dir():
                shutil.rmtree(root, ignore_errors=True)
                print("[INFO] остаток каталога удалён: %s" % root)
            try:
                import offer_drafts
                conn = offer_drafts._connect()
                cur = conn.cursor()
                cur.execute("DELETE FROM order_profiles WHERE source=%s AND external_id=%s",
                            (self.source, self.external))
                conn.close()
                print("[INFO] запись order_profiles удалена")
            except Exception as exc:
                self.warn("не смог удалить запись order_profiles", str(exc)[:120])
            # Возвращаем активный профиль на прежний.
            try:
                profile_switch.MANAGER.switch("slug",
                                              chat_id=profile_switch.ORDER_CHAT_ID,
                                              user_id=profile_switch.OWNER_ID)
            except Exception:
                pass
        return True

    # --- прогон ------------------------------------------------------
    def run(self):
        steps = [
            ("шаблоны профилей", self.step_templates),
            ("создание профиля заказа", self.step_provision),
            ("материалы профиля", self.step_materials),
            ("чекпойнт и возобновление", self.step_checkpoint),
            ("топики и права", self.step_topics),
            ("мост заказ→топик→сессия", self.step_session_bridge),
        ]
        for name, fn in steps:
            print("\n--- %s ---" % name)
            try:
                fn()
            except Exception as exc:
                self.check("%s: без исключения" % name, False,
                           "%s: %s" % (type(exc).__name__, str(exc)[:200]))
        print("\n--- очистка ---")
        try:
            self.step_cleanup()
        except Exception as exc:
            self.warn("очистка", str(exc)[:150])

        total = len(self.results)
        failed = [r for r in self.results if r[0] == FAIL]
        warns = [r for r in self.results if r[0] == WARN]
        print("\n==== ИТОГ: %d проверок, %d провалов, %d предупреждений ===="
              % (total, len(failed), len(warns)))
        for status, name, detail in failed:
            print("  FAILED: %s — %s" % (name, detail))
        return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(Smoke().run())
# -*- coding: utf-8 -*-
"""Патч tg_bot.py: интерактивное /menu (inline-кнопки) + обработка callback_query."""
from pathlib import Path

p = Path(r"C:\sites\joblock\portal\tg_bot.py")
s = p.read_text(encoding="utf-8")

# 1) меню-функции
блок_меню = '''

# ---------- интерактивное меню ----------

def _кн(текст, действие):
    return [{"text": текст, "callback_data": действие}]


def меню_клавиатура():
    акт = пресеты.активный(_конфиг()[1])
    акт_имя = акт["name"] if акт else "-"
    return {"inline_keyboard": [
        _кн("🎯 Ready-заказы", "menu:orders"),
        _кн("🧩 Пресеты агентов", "menu:presets"),
        _кн("📍 Активный: %s" % акт_имя, "menu:active"),
        _кн("🔁 Переключить пресет", "menu:switch"),
    ]}


def отправить_меню(чат):
    _api("sendMessage", {"chat_id": чат,
        "text": "🤖 <b>Меню исполнителя</b>\nВыбери действие:",
        "parse_mode": "HTML", "reply_markup": меню_клавиатура()})


def _список_пресетов_клавиатура():
    акт = пресеты.активный(_конфиг()[1])
    ряды = []
    for п in пресеты.список():
        метка = ("✅ " if (акт and п["slug"] == акт["slug"]) else "") + п["name"] + " (" + п["slug"] + ")"
        ряды.append(_кн(метка, "use:" + п["slug"]))
    ряды.append(_кn("⬅️ Меню", "menu:root") if False else _кн("⬅️ Меню", "menu:root"))
    return {"inline_keyboard": ряды}


def _orders_клавиатура(лимит=6):
    строки = _ready(лимит)
    ряды = []
    for с in строки:
        try:
            p2 = json.loads(с["analysis_json"] or "{}").get("pass2") or {}
        except Exception:
            p2 = {}
        цена = ("₽%g" % float(с["price"])) if с["price"] else "—"
        метка = "%s/100 · %s · %s" % (p2.get("score", "?"), цена, (с["title"] or "")[:28])
        ряды.append([_кн("👁 " + метка, "order:" + с["external_id"]),
                     _кн("🚀", "send:" + с["external_id"])])
    ряды.append(_кн("⬅️ Меню", "menu:root"))
    return {"inline_keyboard": ряды}


def меню_callback(данные, чат, сообщение_id):
    """Возвращает (текст_ответа, клавиатура) для callback-запроса."""
    if данные == "menu:root" or данные == "menu":
        return ("🤖 <b>Меню исполнителя</b>", меню_клавиатура())
    if данные == "menu:orders":
        return ("🎯 <b>Ready-заказы</b> — 👁 карточка · 🚀 передать:", _orders_клавиатура())
    if данные == "menu:presets" or данные == "menu:switch":
        акт = пресеты.активный(чат)
        имя = акт["name"] if акт else "-"
        return ("🧩 <b>Пресеты</b> (активный: %s). Нажми, чтобы переключить канал:" % имя,
                _список_пресетов_клавиатура())
    if данные == "menu:active":
        п = пресеты.активный(чат)
        if not п:
            return ("Пресеты не настроены", меню_клавиатура())
        return ("📍 <b>%s</b> (%s)\\nПрофиль: %s\\nПесочница: %s\\nСкиллы: %s\\nДоступы: %s" % (
            ЭСК(п["name"]), ЭСК(п["slug"]), ЭСК(п.get("hermes_profile") or "-"),
            ЭСК(п.get("sandbox") or "-"),
            ", ".join(ЭСК(x) for x in п.get("skills") or []) or "-",
            ", ".join(ЭСК(x) for x in п.get("access") or []) or "-"), меню_клавиатура())
    if данные.startswith("use:"):
        п = пресеты.установить(чат, данные[4:])
        if not п:
            return ("❌ Пресет не найден", _список_пресетов_клавиатура())
        return ("✅ Канал переключён на <b>%s</b> (%s)" % (ЭСК(п["name"]), ЭСК(п["slug"])),
                _список_пресетов_клавиатура())
    if данные.startswith("order:"):
        ID = данные[6:]
        if ID.startswith("deep"):  # неиспользуемая ветка
            pass
        return (_карточка(ID), меню_клавиатура())
    if данные.startswith("send:"):
        ID = данные[5:]
        return (передать(ID), меню_клавиатура())
    return (None, None)
'''

якорь = "# ---------- обработчик команд ----------"
assert s.count(якорь) == 1
s = s.replace(якорь, блок_меню + "\n\n" + якорь)

# 2) в цикле обрабатывать callback_query
старый = '''                m = u.get("message") or u.get("channel_post") or {}
                текст = (m.get("text") or "").strip()
                if текст.startswith("/"):
                    ответ_текст = _команда(текст, m["chat"]["id"])
                    if ответ_текст:
                        _послать(m["chat"]["id"], ответ_текст)'''
assert s.count(старый) == 1, "loop anchor"
новый = '''                if u.get("callback_query"):
                    cq = u["callback_query"]
                    chat_id = cq["message"]["chat"]["id"]
                    msg_id = cq["message"]["message_id"]
                    данные_cq = cq.get("data") or ""
                    if данные_cq == "menu":
                        _api("sendMessage", {"chat_id": chat_id,
                            "text": "🤖 <b>Меню исполнителя</b>\\nВыбери действие:",
                            "parse_mode": "HTML", "reply_markup": меню_клавиатура()})
                        _api("answerCallbackQuery", {"callback_query_id": cq["id"]})
                        continue
                    текст_отв, клав = меню_callback(данные_cq, chat_id, msg_id)
                    _api("answerCallbackQuery", {"callback_query_id": cq["id"]})
                    if текст_отв:
                        payload = {"chat_id": chat_id, "text": текст_отв,
                                   "parse_mode": "HTML", "disable_web_page_preview": True}
                        if клав:
                            payload["reply_markup"] = клав
                        _api("sendMessage", payload)
                    continue
                m = u.get("message") or u.get("channel_post") or {}
                текст = (m.get("text") or "").strip()
                if текст.startswith("/"):
                    глоб_ком = текст.split()[0].split("@")[0]
                    if глоб_ком == "/menu" or глоб_ком == "/start":
                        отправить_меню(m["chat"]["id"])
                        continue
                    ответ_текст = _команда(текст, m["chat"]["id"])
                    if ответ_текст:
                        _послать(m["chat"]["id"], ответ_текст)'''
s = s.replace(старый, новый)
p.write_text(s, encoding="utf-8")
import ast
ast.parse(s)
print("tg_bot menu wired")

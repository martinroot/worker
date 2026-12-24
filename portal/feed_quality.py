# -*- coding: utf-8 -*-
"""Lightweight quality gate for the fast raw feed.

Junk stays in the database for analytics but is not published to Telegram.
"""
from __future__ import annotations

MARKERS = (
    ("яндекс_аккаунты", (
        "аккаунт яндекс", "яндекс аккаунт", "войти в аккаунт яндекс", "вход в яндекс",
        "авторизация яндекс", "яндекс плюс", "яндекс почта", "яндекс id", "яндекс паспорт",
    )),
    ("отзывы_карты", (
        "яндекс карт", "яндекс.карт", "yandex maps", "google maps", "гугл карт",
        "гугл.карт", "2гис", "2 гис", "отзыв на картах", "отзывы на картах",
        "отзыв в картах", "отзывы в картах",
    )),
    ("телефон_звонок", (
        "звонок", "по телефону", "с телефона", "iphone", "android", "айфон",
        "sym ", "sim-", "нужен телефон",
    )),
    ("личный_аккаунт", (
        "личн аккаунт", "своего аккаунта", "мужского аккаунта", "женского аккаунта",
        "не нулевой", "аккаунт реальный", "своего профиля",
    )),
    ("накрутка_рейтинг", (
        "накрут", "подниму рейтинг", "новичкам", "5 звезд", "пять звезд",
        "лайк", "просмотр", "активност", "поставь 5",
    )),
    ("физ_видео", (
        "видео отзыв", "снять", "съемк", "камер", "в кадре", "снегоход",
        "физическ", "личн presence",
    )),
    ("карты_платежи", (
        "оформить карту", "банковск карту", "дебетов", "оплат через",
        "перевод", "дроп", "карту озон",
    )),
    ("иностранное", ("эмират", "дубай", "auto.ae", "opensooq", "haraj")),
    ("чужой_маркетплейс", (
        "авито", "ozon", "wildberries", "wb_", "2гис", "google play", "гуглплей",
        "юла", "профи", "kinopoisk",
    )),
    ("установки", (
        "установить", "установка приложен", "qr-код", "qr код", "скачать приложен",
        "apk", "тест приложен",
    )),
    ("доходности", ("доход для ип", "заработок на", "пассивный доход", "заработать от")),
    ("банковские_карты_покупки", (
        "оформить карту", "заказать карту", "карту альфа", "альфабанк", "апельсиновую карту",
        "совершить покупку", "потратить 100", "покупка на 100", "задание для всех",
    )),
    ("яндекс_активность", (
        "проложите маршрут", "проложить маршрут", "поактивничать", "активность на картах",
        "обязательно положительный", "положительный текстовый отзыв", "перейдите по ссылке и",
    )),
    ("подписки_промо", (
        "подписаться", "промокод", "бесплатно на 45 дней", "только рф", "авторизоваться",
        "зарегестрироваться", "по номеру телефона",
    )),
    ("выкупы", ("выкуп", "пустышка", "прошедшие отзывы", "оплата за отзывы")),
    ("мусорная_формулировка", (
        "простое задание", "легкое задание", "очень простая задача", "просто работа",
        "без подробностей", "оплата по факту",
    )),
)


СТОП_СЛОВА = {"на", "в", "во", "и", "с", "со", "по", "для", "от", "до", "написать", "оставить"}


def _токены(text: str) -> set:
    words = "".join(ch.lower() if ch.isalnum() or ch == "-" else " "
                    for ch in str(text or "")).split()
    return {w for w in words if len(w) >= 3 and w not in СТОП_СЛОВА}


def _похоже(a: dict, b: dict) -> float:
    ta = _токены(str(a.get("title") or "") + " " + str(a.get("description") or ""))
    tb = _токены(str(b.get("title") or "") + " " + str(b.get("description") or ""))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def по_примерам(card: dict, good: list = None, bad: list = None) -> tuple[bool, str]:
    """Feedback labels beat static markers: bad blocks, good allows."""
    for sample in bad or []:
        if _похоже(card, sample) >= 0.5:
            return False, "feedback_bad"
    for sample in good or []:
        if _похоже(card, sample) >= 0.5:
            return True, "feedback_good"
    return True, ""


def оценка(card: dict, good: list = None, bad: list = None) -> tuple[bool, str]:
    if good is None or bad is None:
        try:
            import feed_feedback
            g, b = feed_feedback.примеры()
        except Exception:
            g, b = [], []
        good = g if good is None else good
        bad = b if bad is None else bad
    ok, reason = по_примерам(card, good, bad)
    if reason == "feedback_bad":
        return False, reason
    text = " ".join(str(card.get(k) or "") for k in ("title", "description")).lower()
    for marker_reason, keys in MARKERS:
        if any(k in text for k in keys):
            if reason == "feedback_good":
                return True, "feedback_good"
            return False, marker_reason
    return (True, reason or "")

from pathlib import Path
p=Path(r'C:\sites\joblock\portal\mll_filter.py')
s=p.read_text(encoding='utf-8')
start=s.index('def build_batch_prompt(')
end=s.index('def прогон_батч(',start)
new=r'''def build_batch_prompt(карточки: list, чёрный: str, белый: str) -> str:
    """Pass 1 is a hard out-of-scope gate; the positive list is never an allow-list."""
    lines=[]
    for i, card in enumerate(карточки):
        lines.append("[%d] id=%s price=%s\n%s" % (
            i,card["external_id"],card.get("price") or "-",
            (card.get("description") or card.get("title") or "")[:1500]))
    return (
        "Фильтр явных запретов для фриланс-заказов.\n"
        "ОТКАЗ (junk) только когда описание явно просит действие из чёрного списка: "
        + чёрный + ".\n"
        "Белый список — примеры, а не закрытый перечень: " + белый + ".\n"
        "Не отправляй в junk только потому, что услуга не перечислена в белом списке; "
        "если это цифровая работа с результатом, оставь ok для отдельной оценки Pass 2.\n"
        "Доступ к клиентскому аккаунту/системе самого заказчика — обычная предпосылка разработки и настройки. "
        "Необходимость доступа сама по себе не основание для junk; если нужны логин, права или материалы, "
        "поставь ok, чтобы Pass 2 записал вопрос заказчику.\n"
        "Отклоняй только если заказ явно просит продажу/передачу аккаунтов, массовые/фейковые аккаунты, "
        "несанкционированный доступ или обход бана/верификации, фейковые отзывы/накрутку, спам, "
        "мошенничество или другое явно незаконное действие. Не выводи нарушение только из слова «аккаунт».\n"
        'Ответ: JSON-массив строго [{"id":"<id из карточки>","v":"ok"|"junk","why":"до 10 слов"}]\n'
        "Ничего кроме массива.\n\nЗАКАЗЫ:\n" + "\n\n".join(lines)
    )


'''
s=s[:start]+new+s[end:]
start=s.index('    lines = []',s.index('def прогон_батч('))
end=s.index('    тело = {',start)
s=s[:start] + '    промпт = build_batch_prompt(карточки, м["чёрный"], м["белый"])\n' + s[end:]
p.write_text(s,encoding='utf-8')
print('mll1 prompt builder installed')

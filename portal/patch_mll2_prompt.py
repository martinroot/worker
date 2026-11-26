from pathlib import Path
p=Path(r'C:\sites\joblock\portal\mll2.py')
s=p.read_text(encoding='utf-8')
start=s.index('def оценить_батч(')
body=s.index('    тело = {',start)
new=r'''def build_score_prompt(карточки: list, min_score: int) -> str:
    lines=[]
    for i, card in enumerate(карточки):
        lines.append("[%d] id=%s price=%s ₽\n%s" % (
            i,card["external_id"],card.get("price") or "-",
            (card.get("description") or card.get("title") or "")[:4000]))
    return ("Оцени агентскую исполнимость. Если цифровой результат выполним после уточнения, "
            "не снижай score только из-за отсутствия материалов, доступов, бюджета и деталей; "
            "перенеси недостающее в questions. Профильная задача с отсутствующими доступами — не reject. "
            "Откажи только при принципиально неагентской/запрещённой работе или требовании незаконных действий. "
            "Клиентский аккаунт с разрешённым доступом не является причиной отказа. "
            "Критерий ready: score >= %d.\n\nЗАКАЗЫ:\n%s" %
            (int(min_score),"\n\n".join(lines)))


def оценить_батч(карточки: list, модель: str = None) -> dict:
    """Один вызов на пакет white-заказов."""
    м = настройки()
    модель = модель or м["model"]
    вход, вых = ЦЕНА.get(модель, (0.12, 0.50))
    промпт = build_score_prompt(карточки, int(м["min_score"]))
'''
p.write_text(s[:start]+new+s[body:],encoding='utf-8')
print('mll2 score prompt builder installed')

"""Final remap of 20 Kwork cards into low-friction, automatable categories."""
import json
from pathlib import Path

BASE = Path('C:/Users/Administrator/browser-automation')
payload = json.loads((BASE/'kwork-edit-payload.json').read_text(encoding='utf-8'))
plan = json.loads((BASE/'kwork-edit-plan.json').read_text(encoding='utf-8'))

# idx -> (title, plan-index providing root/cat/type, stack, portfolio, price, days, volume)
specs = {
 4: ("Тексты для сайта: статьи и SEO", 18, "GPT 6 Astra, Claude Fable 5.1, Perplexity", "", 1000, 3, 3000),
 5: ("Озвучка текста: профессиональные голоса", 15, "Eleven Labs, Whisper Voices", "https://apimedia.live/portfolio/voice/", 1000, 2, 1),
 6: ("Музыка для ролика: авторский трек", 17, "Suno V6, Mureka AI, Lyria 3", "https://apimedia.live/portfolio/music/", 1500, 3, 1),
 7: ("Нейрофотосессия и ИИ-иллюстрации", 19, "Nano Banana 2 Pro, Seedream 5 Pro, GPT Image 2.5", "https://apimedia.live/portfolio/image/", 1500, 3, 5),
 8: ("Парсер открытых данных в таблицу без персональных", 8, "Python, gpt-6-luna, deepseek-v4.1-flash", "", 1500, 3, 1),
 9: ("ИИ-видео по ТЗ: рекламный ролик", 12, "Seedance, Kling AI, Google Veo 3.1", "https://apimedia.live/portfolio/video/", 2500, 4, 1),
 10: ("Ролики для соцсетей: вертикальный монтаж", 13, "Seedance, Kling AI, Runway Aleph", "https://apimedia.live/portfolio/video/", 2000, 3, 3),
 11: ("Проморолик товара: сценарий и видео", 14, "Google Veo 3.1, Sora 2, HeyGen", "https://apimedia.live/portfolio/video/", 3000, 5, 1),
 12: ("Посты для соцсетей: контент-план и тексты", 16, "GPT 6 Astra, Claude Fable 5.1, Gemini", "", 1000, 3, 10),
 13: ("Логотип нейросетью: знак и концепция", 19, "Recraft V4, Ideogram Vector 1.0, GPT Image 2.5", "https://apimedia.live/portfolio/image/", 1500, 3, 3),
 14: ("Презентация и инфографика под ключ", 19, "GPT Image 2.5, Seedream 5 Pro, Gemini", "https://apimedia.live/portfolio/image/", 1500, 3, 1),
 15: ("Обработка звука и выделение из видео", 15, "Eleven Labs, Whisper Voices", "https://apimedia.live/portfolio/voice/", 1000, 2, 1),
 16: ("Карточки товаров и описания", 18, "GPT 6 Astra, Claude Fable 5.1, YandexGPT", "", 1000, 3, 10),
 17: ("ИИ-иллюстрации и концепт-арт", 19, "Seedream 5 Pro, Midjourney 8.2, GPT Image 2.5", "https://apimedia.live/portfolio/image/", 1500, 3, 5),
 18: ("SEO-тексты и статьи", 18, "GPT 6 Astra, Claude Fable 5.1, Perplexity", "", 1000, 3, 3000),
 19: ("Нейроаватары и портреты", 19, "Nano Banana 2 Pro, Seedream 5 Pro, GPT Image 2.5", "https://apimedia.live/portfolio/image/face/", 1500, 3, 5),
}

for idx, (title, plan_idx, stack, portfolio, price, days, volume) in specs.items():
    ref = plan[plan_idx]
    p = payload[idx]
    p['title'] = title
    p['root'] = ref['root']
    p['cat'] = ref['cat']
    p['type'] = ref['type']
    if idx == 12:
        tel = next((o for o in ref['available'] if o.get('t') == 'Telegram'), None)
        if tel: p['type'] = {'v': tel['v'], 't': tel['t']}
    elif idx == 13:
        t = next((o for o in ref['available'] if 'ИИ-логотипы' in o.get('t','')), None)
        if t: p['type'] = t
    elif idx == 14:
        t = next((o for o in ref['available'] if 'ИИ-логотипы' in o.get('t','')), None)
        if t: p['type'] = t
    elif idx == 17:
        t = next((o for o in ref['available'] if 'ИИ-иллюстрации' in o.get('t','')), None)
        if t: p['type'] = t
    elif idx == 19:
        t = next((o for o in ref['available'] if 'аватары' in o.get('t','')), None)
        if t: p['type'] = t
    p['price'] = price
    p['days'] = days
    p['volume'] = volume
    p['description'] = (
        f"<p>{title}. Работаю с {stack}. Это готовый агентский автоматизированный комбайн, "
        "а не разовая услуга.</p>"
        "<ul><li>Разбираюсь в задаче и уточняю входные материалы до старта.</li>"
        "<li>Готовлю результат под вашу аудиторию и формат площадки.</li>"
        "<li>Показываю черновик, вношу правки и отдаю финальные файлы.</li></ul>"
        + (f"<p>Примеры: {portfolio}</p>" if portfolio else "")
    )
    p['instruction'] = (
        "<p>Для работы нужны полные исходные материалы:</p>"
        "<ol><li>ТЗ, references и пример желаемого результата.</li>"
        "<li>Доступы к сайту, таблице или аккаунтам, если они требуются.</li>"
        "<li>Брендбук, логотип и медиа — для дизайна, видео и аудио.</li>"
        "<li>Формат файлов и сроки.</li></ol>"
        "<p>Если чего-то не хватает — сначала задаю вопросы, а не догадываюсь.</p>"
    )

out = BASE/'kwork-edit-payload.json'
out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
print('CARDS', len(payload))
for i, p in enumerate(payload):
    print(i, p['id'], p['title'][:55], 'root', p['root'], 'cat', p['cat'], 'type', (p['type'] or {}).get('t', '-'))

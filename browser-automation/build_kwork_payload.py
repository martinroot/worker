"""Build the Kwork edit payload from the 20-topic plan and the 40-card snapshot."""
import json
from pathlib import Path

BASE = Path('C:/Users/Administrator/browser-automation')
plan = json.loads((BASE/'kwork-edit-plan.json').read_text(encoding='utf-8'))
cards = json.loads((BASE/'kwork-own-state.json').read_text(encoding='utf-8'))['cards']

# Prefer the first 20 own cards — this retires the two banned/rejected ones too.
ids = [c['id'] for c in cards[:20]]

# (title, stack, portfolio, price_value, days, volume, bullets)
topics = [
 ('SEO аудит сайта: технический отчёт и план работ',
  'GPT 6 Astra, Perplexity, Claude Fable 5.1', '', 1000, 3, 1,
  ['Проверка индексации, robots, sitemap, каноникалов и дублей.',
   'Скорость, Core Web Vitals, мобильная версия, ошибки консоли.',
   'Отчёт с приоритетами и готовым планом работ на 2 недели.']),
 ('Внутренняя оптимизация: мета, заголовки, структура',
  'GPT 6 Astra, Claude Fable 5.1, YandexGPT', '', 1000, 3, 1,
  ['Мета-заголовки и описания под запросы, без переспама.',
   'Структура H1-H3, внутренняя перелинковка, атрибуты изображений.',
   'Результат — таблица «было/стало» и файл для внедрения.']),
 ('Семантическое ядро: сбор и кластеризация запросов',
  'Perplexity, GPT 6 Astra, YandexGPT', '', 1000, 3, 1,
  ['Сбор запросов по теме и конкурентам, чистка мусора.',
   'Кластеризация по интентам, частотность и конкурентность.',
   'Готовая таблица с grouped queries и рекомендациями по страницам.']),
 ('Настройка Метрики и счётчиков, отчёты',
  'GPT 6 Astra, Claude Fable 5.1, Gemini', '', 1000, 2, 1,
  ['Установлю Яндекс.Метрику/GA4, цели, события и фильтры.',
   'Настрою дашборды по заявкам, источникам и воронке.',
   'Передам инструкцию по дальнейшему использованию отчётов.']),
 ('Лендинг под ключ: адаптив, форма, аналитика',
  'gpt-6-luna, claude-opus-5.5, deepseek-v4.1-flash', '', 2500, 5, 1,
  ['Вёрстка по вашему макету или ТЗ, адаптив под все экраны.',
   'Рабочая форма заявки, 처리 в таблицу/мессенджер, цели аналитики.',
   'Отдаю исходники, инструкцию по запуску и 3 правки в срок.']),
 ('Верстка по макету: адаптив и кроссбраузер',
  'gpt-6-luna, deepseek-v4.1-flash, glm-5.3-flash', '', 1500, 3, 1,
  ['Аккуратная HTML/CSS-верстка по Figma/PSD/скрину.',
   'Адаптив, кросс-браузерность, доступные интерактивные элементы.',
   'Передаю готовый архив и описание структуры файлов.']),
 ('Доработка сайта: блок, форма, интеграция API',
  'hy4-flash, gpt-6-luna, claude-opus-5.5', '', 1000, 3, 1,
  ['Добавлю блок, форму или интеграцию без поломки текущей верстки.',
   'Работаю с WordPress,_BITRIX, OpenCart, чистым HTML/PHP/JS.',
   'Покажу результат на вашем сайте и передам изменения.']),
 ('Исправление ошибок на сайте: баги, консоль, CRM',
  'hy4-flash, claude-opus-5.5, gpt-6-luna', '', 1000, 2, 1,
  ['Разбираюсь в ошибках JS/PHP, белом экране, кривой верстке.',
   'Проверяю консоль, логи и интеграции с CRM/платежами.',
   'Исправляю и объясняю причину каждой ошибки.']),
 ('Парсер открытых данных в таблицу без персональных данных',
  'Python, gpt-6-luna, deepseek-v4.1-flash', '', 1500, 3, 1,
  ['Собираю только открытые данные с разрешённых сайтов/API.',
   'Выгружаю в Google Sheets/Excel/CSV, обход блокировок не делаю.',
   'НЕ беру персональные данные и запрещённые площадки — это требование Kwork.']),
 ('Бот в Телеграм: меню, кнопки, рассылка',
  'python-telegram-bot, gpt-6-luna, claude-opus-5.5', '', 2000, 4, 1,
  ['Меню, inline-кнопки, сценарий диалога, рассылка по базе.',
   'Подключу вебхуки/поллинг, обработку команд и логирование.',
   'Передам код, инструкцию по запуску и токен-настройки.']),
 ('ИИ-агент для автоматизации бизнес-процессов',
  'gpt-6-luna, kimi-k3.1-pro, hy4-flash', '', 3000, 5, 1,
  ['Соберу агента: приём заявок → обработка → таблица → уведомление.',
   'Пропишу сценарий, инструменты, проверки и обработку ошибок.',
   'Это готовый автоматизированный комбайн, не разовый скрипт.']),
 ('Скрипт автоматизации: API, таблицы, мессенджеры',
  'deepseek-v4.1-flash, glm-5.3-flash, gpt-6-luna', '', 1500, 3, 1,
  ['Свяжу API, Google Sheets/Excel и Telegram/WhatsApp/Email.',
   'Сделаю повторяемый сценарий с логами и уведомлениями.',
   'Потребуется доступы и пример данных — без них не начинаю.']),
 ('ИИ-видео по ТЗ: рекламный ролик',
  'Seedance, Kling AI, Google Veo 3.1',
  'https://apimedia.live/portfolio/video/', 2500, 4, 1,
  ['Готовлю сценарий и промпты под вашу задачу и аудиторию.',
   'Генерирую видео, подбираю подачу и выдерживаю цельную композицию.',
   'Примеры работ: https://apimedia.live/portfolio/video/ads/']),
 ('Ролики для соцсетей: вертикальный монтаж',
  'Seedance, Kling AI, Runway Aleph',
  'https://apimedia.live/portfolio/video/', 2000, 3, 3,
  ['Портретный формат 9:16, динамичный монтаж, субтитры.',
   'Сценарий, генерация, склейка и финальный рендер.',
   'Примеры: https://apimedia.live/portfolio/video/ads/']),
 ('Проморолик товара: сценарий и видео',
  'Google Veo 3.1, Sora 2, HeyGen',
  'https://apimedia.live/portfolio/video/', 3000, 5, 1,
  ['Пишу сценарий с акцентом на выгоду и цельный визуальный ряд.',
   'Генерация, монтаж, титры, лёгкий звуковой дизайн.',
   'Портфолио: https://apimedia.live/portfolio/video/ads/']),
 ('Озвучка текста: профессиональные голоса',
  'Eleven Labs, Whisper Voices',
  'https://apimedia.live/portfolio/voice/', 1000, 2, 1,
  ['Подберу голос под тон ролика: дружелюбный, деловой, эмоциональный.',
   'Чищу текст, расставляю паузы и ударения, отдаю WAV/MP3.',
   'Примеры: https://apimedia.live/portfolio/voice/']),
 ('Посты для соцсетей: контент-план и тексты',
  'GPT 6 Astra, Claude Fable 5.1, Gemini', '', 1000, 3, 10,
  ['Контент-план на 2 недели с темами и целями каждого поста.',
   'Тексты под Telegram, VK, TikTok и Дзен с живым голосом бренда.',
   'Учитываю ваш тон, аудиторию и запрещённые темы.']),
 ('Музыка для ролика: авторский трек',
  'Suno V6, Mureka AI, Lyria 3',
  'https://apimedia.live/portfolio/music/', 1500, 3, 1,
  ['Напишу музыку под настроение ролика, без прав третьих лиц.',
   'Сделаю версию под монтаж: интро, кульминация, финал.',
   'Примеры: https://apimedia.live/portfolio/music/']),
 ('Тексты для сайта: статьи и SEO',
  'GPT 6 Astra, Claude Fable 5.1, Perplexity', '', 1000, 3, 3000,
  ['Статья или SEO-текст под запрос, с фактами и структурой.',
   'Проверяю уникальность, читаемость и соответствие интенту.',
   'Отдаю готовый текст и краткую заметку логики.']),
 ('Нейрофотосессия и ИИ-иллюстрации для продукта',
  'Nano Banana 2 Pro, Seedream 5 Pro, GPT Image 2.5',
  'https://apimedia.live/portfolio/image/', 1500, 3, 5,
  ['Готовлю визуал под задачу: портрет, товар, концепт или реклама.',
   'Добиваюсь цельной композиции и единого стиля серии.',
   'Примеры: https://apimedia.live/portfolio/image/ads/ и https://apimedia.live/portfolio/image/fashion/']),
]

payload = []
for idx, (sid, (title, stack, portfolio, price, days, volume, bullets)) in enumerate(zip(ids, topics)):
    spec = plan[idx]
    if idx == 16:  # social posts -> Telegram instead of Youtube
        for o in spec['available']:
            if o.get('t') == 'Telegram':
                spec['type'] = {'v': o['v'], 't': o['t']}
    text = f'<p>{title}. Работаю с {stack}. Это готовый агентский автоматизированный комбайн, а не разовая услуга.</p><ul>' + ''.join(f'<li>{b}</li>' for b in bullets) + '</ul>'
    if portfolio:
        text += f'<p>Портфолио: {portfolio}</p>'
    instr = (
        '<p>Чтобы выполнить заказ, мне потребуется 100% исходных материалов:</p>'
        '<ol><li>ТЗ или пример желаемого результата, references и запреты.</li>'
        '<li>Доступы к сайту/таблице/аккаунтам, если они нужны.</li>'
        '<li>Брендбук, логотип, шрифты и медиа — для дизайна и видео.</li>'
        '<li>Уточнение по срокам и формату файлов.</li></ol>'
        '<p>Если материалов не хватает, я задам вопросы до начала работы, а не буду догадываться.</p>'
    )
    payload.append({
        'id': sid, 'title': title, 'root': spec['root'], 'cat': spec['cat'],
        'type': spec['type'], 'volume': volume, 'price': price, 'days': days,
        'description': text, 'instruction': instr,
    })

# Two IT subrubrics (site creation / markup) demand 5 portfolio works on Kwork.
# Repurpose them into website-setup/speed services in the same root category.
overrides = {
    4: ("Настройка сайта: CMS, модули и интеграции", "11", "38", "Настройка сайта"),
    5: ("Ускорение сайта: PageSpeed и оптимизация", "11", "38", "Ускорение сайта"),
}
for idx, (new_title, root, cat, type_name) in overrides.items():
    payload[idx]["title"] = new_title
    payload[idx]["root"] = root
    payload[idx]["cat"] = cat
    opts = (plan[idx].get("available") or []) + (plan[6].get("available") or [])
    hit = next((o for o in opts if o.get("t") == type_name), None)
    if hit:
        payload[idx]["type"] = {"v": hit["v"], "t": hit["t"]}
    payload[idx]["description"] = (
        f"<p>{new_title}. Работаю с gpt-6-luna, hy4-flash и claude-opus-5.5. "
        "Это готовый агентский автоматизированный комбайн, а не разовая услуга.</p>"
        "<ul><li>Наведу порядок в CMS, плагинах и интеграциях.</li>"
        "<li>Проверю консоль, логи и скорость загрузки.</li>"
        "<li>Передам готовый сайт и краткую инструкцию.</li></ul>"
    )

out = BASE/'kwork-edit-payload.json'
out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
print('CARDS', len(payload), 'BYTES', out.stat().st_size)
for p in payload:
    print(p['id'], p['title'][:58], 'root', p['root'], 'cat', p['cat'], 'type', (p['type'] or {}).get('t', '-'))

"""
Воркер-демон: бесконечный цикл обработки заказов.

Каждые N секунд смотрит в orders на new/running/failed (со статусом, который
можно повторить), берёт следующий и исполняет через движок. Так шлюз
замыкается сам: заказ упал с биржи в БД — воркер его забрал, прогнал,
вернул статус, нарисовал в дашборде. Без человека.

Стратегия параллельности: лёгкая. Машина слабая (2 vCPU), поэтому заказы
идут по одному в процессе, но воркер легко масштабируется (задать больше
экземпляров). Прогресс и статусы пишем в state.json + tasks портала.

  python portal/worker.py            — воркер
  python portal/worker.py --once     — один проход (для теста/кера)
"""
from __future__ import annotations
import sys, time, traceback
import engine as E
from runner import run_order, report_task
from refresh import send_waiting

POLL_S = float(sys.argv[sys.argv.index('--poll') + 1]) if '--poll' in sys.argv else 15.0
ONCE = '--once' in sys.argv
# статусы, которые воркер обязан попробовать исполнить повторно
# (needinfo/blocked не перезапускаем — они ждут человека/данные;
# failed тоже НЕ перезапускаем автоматически — иначе упавший из-за
# внешней причины заказ (битый API-ключ, слетевший сервис) стоит первым
# по id и голодает всю очередь; повтор — ручной сброс в 'queued' после
# устранения причины)
RETRY = ('new', 'queued', 'running')
# как часто прогонять раздачу уточняющих вопросов заказчикам (needinfo):
# слишком часто — молотит msg.ts/Chrome, редко — вопросы копятся.
CLARIFY_EVERY_S = 180.0


def claim_next():
    """Берёт один заказ на исполнение. Возвращает number или None."""
    c = E.db()
    c.autocommit(False)
    try:
        with c.cursor() as cur:
            cur.execute("""
                SELECT number FROM orders
                WHERE status IN ('new','queued','running')
                ORDER BY id LIMIT 1 FOR UPDATE""")
            row = cur.fetchone()
            if row:
                cur.execute("UPDATE orders SET status='queued' WHERE number=%s", (row['number'],))
            c.commit()
            return row['number'] if row else None
    finally:
        c.close()


def loop():
    checked = 0
    last_clarify = 0.0
    while True:
        try:
            # раздача уточняющих вопросов заказчикам (needinfo). Раньше этот
            # цикл никто не запускал — вопросы копились и заказчик не получал
            # спрос, заказ висел. Троттлинг, чтобы не молотить msg.ts/Chrome.
            if time.time() - last_clarify >= CLARIFY_EVERY_S:
                try:
                    r = send_waiting()
                    if r.get('sent'):
                        print(f"[{E.now()}] раздал уточнений: {r}", flush=True)
                except Exception as ce:
                    print(f"[{E.now()}] сбой send_waiting: {ce}", flush=True)
                last_clarify = time.time()

            number = claim_next()
            if number:
                print(f'[{E.now()}] взял {number}', flush=True)
                run_order(number)
            else:
                checked += 1
                if checked % int(600 / POLL_S) == 0:  # лог раз в ~10 мин
                    print(f'[{E.now()}] свободен (проверок: {checked})', flush=True)
        except Exception as ex:
            print(f'[{E.now()}] сбой воркера: {ex}\n{traceback.format_exc()}', flush=True)
            report_task('', 'сбой воркера: %s' % ex, 'failed', 0, '')
        if ONCE:
            break
        time.sleep(POLL_S)


if __name__ == '__main__':
    print(f'[{E.now()}] воркер запущен, опрос раз в {POLL_S:.0f}с', flush=True)
    loop()
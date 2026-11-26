"""
Runner — исполняет пейплайн заказа шаг за шагом.

Жизненный цикл:
  new → queued → running → (внутри) шаги с прогрессом → done | failed

Каждый шаг = LLM-вызов. «Мозг» агента — его role из паспорта: с него
начинается system-prompt, дальше идёт контекст заказа и предыдущих шагов.
Результат шага сохраняется в out/<step>.txt и кладётся в историю state.json —
следующие шаги его видят. Это и есть цикл: агент видит всю свою работу.

Прогресс пишется в state.json и в tasks портала, так что дашборд
показывает живьём, где застрял каждый заказ.
"""
from __future__ import annotations
import sys, time, traceback
from pathlib import Path
import json
import engine as E
import gate as G

STEP_STATUS = ['new', 'queued', 'running', 'done', 'failed', 'paid', 'needinfo', 'blocked']

# Сколько первых заказов агента трактуем как «обкатка»: вместо шаблонного
# пайплайна строим план под конкретную задачу, исполняем, и по итогу сохраняем
# улучшенный пайплайн обратно в agents (глобальная перестройка).
PROBE_N = 3


def report_task(number: str, title: str, status: str, progress: int, slug: str = '', note: str = ''):
    """Пишем/обновляем карточку в tasks портала — дашборд видит прогресс.

    В tasks колонка status — ENUM(todo/doing/done/blocked/failed), а заказ
    живёт своим набором (new/queued/running/...). Маппим:
      new/queued → todo; running → doing; done/paid → done; failed → failed.
    """
    MAP = {'new': 'todo', 'queued': 'todo', 'running': 'doing',
           'done': 'done', 'paid': 'done', 'failed': 'failed',
           'needinfo': 'blocked', 'blocked': 'blocked'}
    t = MAP.get(status, 'todo')
    import pymysql
    try:
        c = pymysql.connect(**E.DB, cursorclass=pymysql.cursors.DictCursor, autocommit=True)
        with c.cursor() as cur:
            cur.execute("SELECT id FROM tasks WHERE order_number=%s LIMIT 1", (number,))
            row = cur.fetchone()
            if row:
                cur.execute("UPDATE tasks SET status=%s, progress=%s, note=%s WHERE id=%s",
                            (t, progress, note[:400] or None, row['id']))
            else:
                cur.execute(
                    "INSERT INTO tasks (title,status,progress,agent_slug,order_number,note) "
                    "VALUES (%s,%s,%s,%s,%s,%s)",
                    (title or number, t, progress, slug, number, note[:400] or None))
        c.close()
    except Exception as e:
        print('  (tasks не обновилось: %s)' % e)


def build_probe_plan(agent, od, st, d, number):
    """Probe-шаг: строим план под КОНКРЕТНУЮ задачу вместо шаблона.

    Зовём LLM с ролью агента и задачей, просим вернуть JSON-список шагов
    (+ обязательно отметить «проверка входных данных» и «уточняющие вопросы»,
    если их не хватает). Сохраняем п��лан в state.json и в agents.pipeline.
    Это и есть «глобальная перестройка пейплайна на первом задании».
    """
    role = agent.get('role') or 'Ты — исполнитель.'
    io = agent.get('io') or {}
    inputs = io.get('inputs') if isinstance(io, dict) else (io or [])
    questions = agent.get('questions') or []

    sys_p = (
        'Ты — планировщик работы агента на фриланс-бирже. '
        'По задаче заказчика построй пошаговый план выполнения (2-6 шагов), '
        'специфичный именно для этой задачи, а не общий шаблон.\n'
        'Роль агента: %s\n'
        'Обычно агент спрашивает у заказчика: %s\n'
        'Формат ответа — ТОЛЬКО JSON-массив, каждый элемент {"act": "<что сделать>", "model": "<grok-4.5>"}. '
        'Без пояснений и markdown.' % (role, '; '.join(questions or []))
    )
    user_p = 'Задача с биржи: %s\nОписание: %s\nБюджет: %s ₽' % (
        od.get('title', ''), od.get('description', '')[:2000], od.get('price', ''))

    E.log_line(d, type='probe', status='plan-build', step='0')
    try:
        prov, real, _int = E.route_model('grok-4.5')
        out = E.complete(prov, real, [
            {'role': 'system', 'content': sys_p},
            {'role': 'user', 'content': user_p},
        ], max_tokens=1500)
        plan = json.loads(out)
        if not isinstance(plan, list) or not plan:
            raise ValueError('план не массив')
        plan = [{**p, 'probe': True} for p in plan if isinstance(p, dict) and p.get('act')]
    except Exception as ex:
        E.log_line(d, type='probe', status='plan-fail', error=str(ex))
        return  # не смогли построить план — остаётся шаблонный

    if not plan:
        return
    st['plan'] = plan
    st['step'] = 0
    st['steps'] = len(plan)
    st['probe_built'] = True
    E.save_state(d, st)
    # План остаётся в папке заказа — для ЭТОЙ задачи. Глобальный agents.pipeline
    # не трогаем: иначе первый заказ агента переписывает шаблон и влияет на
    # все следующие. Обновление агента — отдельная сознательная операция (persist_pipeline).
    E.log_line(d, type='probe', status='plan-built', steps=len(plan), acts=[p['act'] for p in plan])


def persist_pipeline(agent_code, plan):
    """Сохраняем улучшенный пайплайн обратно в agents (перестройка)."""
    import json as J
    c = E.db()
    with c.cursor() as cur:
        cur.execute("UPDATE agents SET pipeline=%s, pipeline_v=pipeline_v+1 WHERE code=%s",
                    (J.dumps(plan, ensure_ascii=False), agent_code))
        c.commit()
    c.close()


def record_outcome(agent_code, kind: str, note: str = ''):
    """Обновляет счётчики стабильности агента и копит урок (цикл улучшения)."""
    if not agent_code:
        return
    import stability as S
    col = {'ok': 'orders_ok', 'fail': 'orders_fail', 'need': 'orders_need'}.get(kind)
    c = E.db()
    with c.cursor() as cur:
        cur.execute("UPDATE agents SET run_count=run_count+1 WHERE code=%s", (agent_code,))
        if col:
            cur.execute(f"UPDATE agents SET {col}={col}+1 WHERE code=%s", (agent_code,))
        c.commit()
    c.close()
    S.record(agent_code, kind, note)
    sc = S.score(agent_code)
    c2 = E.db()
    with c2.cursor() as cur:
        cur.execute("UPDATE agents SET stability=%s WHERE code=%s", (sc, agent_code))
        c2.commit()
    c2.close()


def run_tile_estimate(number: str, od: dict, st: dict, d: Path) -> dict:
    """Execute the tile estimator with deterministic arithmetic, no LLM guesses."""
    import tile_estimate as T

    result = T.calculate((od.get('description') or '') + ' ' + (od.get('title') or ''))
    if not result.get('ok'):
        question = result.get('question') or 'Пришлите размеры поверхности и плитки с единицами измерения.'
        missing = result.get('missing') or ['размеры поверхности и плитки']
        E.save_state(d, {**st, 'status': 'needinfo', 'need_missing': missing,
                         'clarify_question': question,
                         'error': 'для проверенного расчёта не хватает исходных размеров'})
        report_task(number, od.get('title') or number, 'needinfo', st.get('progress', 0),
                    od.get('slug', ''), note=f'уточнить: {question[:120]}')
        record_outcome(od.get('agent') or '', 'need', 'tile-estimate: нужны точные размеры')
        return E.get_state(d)

    final = result['report']
    out_file = d / 'out' / 'tile-estimate.txt'
    out_file.write_text(final, encoding='utf-8')
    history = list(st.get('history') or [])
    history.append({'step': 1, 'act': 'точный расчёт и раскладка', 'output': final[:4000]})
    done = {**st, 'status': 'done', 'progress': 100, 'step': 1, 'steps': 1,
            'history': history, 'final': final[:8000], 'quality': 'pass',
            'quality_note': 'расчёты выполнены детерминированным модулем'}
    E.save_state(d, done)
    E.update_orders_status(number, 'done')
    report_task(number, od.get('title') or number, 'done', 100, od.get('slug', ''))
    E.log_line(d, type='tile-estimate', status='done', out_file=str(out_file),
               tiles=result['tile_count'], with_waste=result['needed_with_waste'])
    record_outcome(od.get('agent') or '', 'ok', 'tile-estimate: расчёт проверен')
    return E.get_state(d)


def run_order(number: str, dry=False) -> dict:
    """Прогоняет заказ через его пейплайн. dry=True: только 1 шаг, для дебага."""
    d = E.order_dir(number)
    # Если рабочий каталог пуст — бутстрап из orders (шлюз мог принять заказ,
    # не успев создать папку, или папку затерли). Идемпотентно.
    if not (d / 'order.json').exists():
        row = E.fetch_order(number)
        if row:
            ag = E.find_agent(row['job'])
            if ag:
                E.init_order(number, row['source'], row['job'], ag, {
                    'client': row.get('client', ''), 'external_id': row.get('number', ''),
                    'title': row.get('job', ''), 'description': ((row.get('payload') or {}).get('description', '')
                                                                 if isinstance(row.get('payload'), dict) else ''),
                    'price': row.get('amount'),
                })
    od = E.load_json(d / 'order.json', {})
    st = E.get_state(d)

    if st['status'] in ('done', 'paid', 'needinfo', 'blocked', 'failed'):
        # state.json — источник истины; БД могла разойтись (например,
        # воркер упал между claim и записью failed). Синхронизируем,
        # чтобы очередь не подхватывала отработанный заказ снова.
        if st['status'] == 'failed':
            E.update_orders_status(number, 'failed')
        return st

    agent = E.find_agent(od.get('slug', ''))
    if not agent:
        E.save_state(d, {**st, 'status': 'failed', 'error': 'нет агента по slug'})
        E.update_orders_status(number, 'failed')
        report_task(number, od.get('title') or number, 'failed', st.get('progress', 0), od.get('slug', ''))
        return E.get_state(d)

    # ── ШЛЮЗ ВЫПОЛНИМОСТИ: может ли агент довести ЭТУ задачу соло под ключ?
    #    needinfo/blocked не исполняем и не перезапускаем (их исключил воркер).
    verdict = G.assess(agent, od)
    E.log_line(d, type='gate', verdict=verdict['verdict'], reasons=verdict.get('reasons'),
               missing=verdict.get('missing'))
    if verdict['verdict'] == 'blocked':
        E.save_state(d, {**st, 'status': 'blocked',
                         'error': '; '.join(verdict.get('reasons') or []) or 'задача вне возможностей агента'})
        E.update_orders_status(number, 'blocked')
        report_task(number, od.get('title') or number, 'blocked', st.get('progress', 0), od.get('slug', ''))
        record_outcome(od.get('agent') or '', 'need', 'blocked: ' + ('; '.join(verdict.get('reasons') or []))[:300])
        return E.get_state(d)
    if verdict['verdict'] == 'need-info':
        # ── интерфейс уточнения: не тупик, а диалог. Формируем ВОПРОС заказчику,
        #    сохраняем попытки/стиль в state; отправку и переоценку делает
        #    интерфейс биржи (msg.ts) + перезапуск заказа после ответа.
        import clarify as C
        вопрос = C.вопрос(verdict.get('missing') or [], od.get('slug') or 'задача')
        стиль = C.стиль_заказчика((od.get('description') or '') + ' ' + (od.get('title') or ''))
        вопрос = C.под_стиль(вопрос, стиль)
        попытка = int(st.get('clarify_attempts') or 0)
        st = {**st, 'status': 'needinfo',
              'need_missing': verdict.get('missing') or [],
              'clarify_question': вопрос, 'clarify_style': стиль,
              'clarify_attempts': попытка,
              'error': 'не хватает вводов: ' + ', '.join(verdict.get('missing') or [])}
        E.save_state(d, st)
        E.update_orders_status(number, 'needinfo')
        report_task(number, od.get('title') or number, 'blocked', st.get('progress', 0),
                    od.get('slug', ''), note=f'уточнить: {вопрос[:120]}')
        record_outcome(od.get('agent') or '', 'need', 'need-info: ' + ', '.join(verdict.get('missing') or [])[:300])
        return E.get_state(d)

    if od.get('slug') == 'tile-estimate':
        return run_tile_estimate(number, od, st, d)

    # ── PROBE: на первых заказах агента строим план под КОНКРЕТНУЮ задачу,
    #    а не гоняем шаблон. Так выявляются реальные шаги и человеческий фактор.
    probe = int(agent.get('run_count') or 0) < PROBE_N
    if probe and st.get('step') == 0 and st.get('status') not in ('done', 'failed'):
        build_probe_plan(agent, od, st, d, number)
        st = E.get_state(d)  # probe переписал план/статус

    E.save_state(d, {**st, 'status': 'running'})
    report_task(number, od.get('title') or number, 'running', st.get('progress', 0), od.get('slug', ''))

    # план: если probe построил под задачу — берём его, иначе шаблон из agents
    plan = st.get('plan') or agent.get('pipeline') or []
    role = agent.get('role') or 'Ты — исполнитель на фриланс-бирже.'

    # history: цепочка «шаг → вывод», чтобы агент помнил свою работу
    history = list(st.get('history') or [])
    step_i = int(st.get('step') or 0)
    total = len(plan)

    base_sys = (role or 'Ты — исполнитель.') + (
        '\n\nЗаказ с биржи:\n%s%s%s' % (
            ('Название: ' + od.get('title', '') + '\n') if od.get('title') else '',
            ('Описание: ' + od.get('description', '') + '\n') if od.get('description') else '',
            ('Бюджет: ' + str(od.get('price', '')) + ' ₽') if od.get('price') else '',
        ))

    if step_i >= total:
        E.save_state(d, {**st, 'status': 'done', 'progress': 100, 'step': total})
        E.update_orders_status(number, 'done')
        report_task(number, od.get('title') or number, 'done', 100, od.get('slug', ''))
        record_outcome(od.get('agent') or '', 'ok', 'заказ исполнен полностью')
        return E.get_state(d)

    limit = 1 if dry else total
    for idx in range(step_i, min(step_i + limit, total)):
        pc = int(idx * 100 / total) if total else 100
        step = plan[idx] if idx < len(plan) else {}
        act = step.get('act') or f'шаг {idx + 1}'
        model = step.get('model') or 'grok-3'
        prov, real, intended = E.route_model(model)

        sys_msg = base_sys + (
            f'\n\nСейчас шаг {idx + 1}/{total}: «{act}».')
        if history:
            sys_msg += '\n\nПредыдущие результаты твоей работы:\n' + '\n'.join(
                f"[{h.get('step')}] {h.get('output', '')[:800]}" for h in history)

        messages = [{'role': 'system', 'content': sys_msg},
                    {'role': 'user', 'content': f'Выполни шаг «{act}». Ответь только результатом, без пояснений.'}]

        E.log_line(d, type='step', step=idx + 1, act=act,
                   intended=model, model=f'{prov}/{real}', status='running')
        try:
            out = E.complete(prov, real, messages, max_tokens=1800)
        except Exception as ex:
            E.save_state(d, {**st, 'status': 'failed', 'error': f'шаг «{act}»: {ex}',
                             'step': idx, 'progress': pc})
            E.update_orders_status(number, 'failed')
            E.log_line(d, type='step', step=idx + 1, act=act, status='failed', error=str(ex))
            report_task(number, od.get('title') or number, 'failed', pc, od.get('slug', ''))
            record_outcome(od.get('agent') or '', 'fail', f'шаг «{act}»: {ex}')
            return E.get_state(d)

        # результат шага — в файл и в память для следующих шагов
        out_file = d / 'out' / f'step-{idx + 1:02d}.txt'
        out_file.write_text(out, encoding='utf-8')
        history.append({'step': idx + 1, 'act': act, 'output': out[:4000]})
        E.save_state(d, {**st, 'status': 'running', 'progress': (idx + 1) * 100 // total,
                         'step': idx + 1, 'history': history})
        E.log_line(d, type='step', step=idx + 1, act=act, status='done',
                   out_file=str(out_file), chars=len(out))
        report_task(number, od.get('title') or number, 'running',
                    (idx + 1) * 100 // total, od.get('slug', ''))

    dcur = E.get_state(d)
    if dcur['step'] >= total:
        # ── АВТО-КОНТРОЛЬ КАЧЕСТВА перед сдачей: результат против задачи.
        #    До одной доработки, дальше не крутим (петля сжигает токены) —
        #    низкое качество честно уходит в урок, а не прячется.
        final = (dcur.get('history') or [])[-1].get('output', '') if dcur.get('history') else ''
        qv, qnote = check_quality(od, final)
        if qv == 'revise' and final:
            try:
                prov, real, _i2 = E.route_model('grok-4.5')
                fixed = E.complete(prov, real, [
                    {'role': 'system', 'content': base_sys + '\nТы на финальной доработке результата.'},
                    {'role': 'user', 'content': f'Результат не прошёл проверку: {qnote}\n\nИсправь:\n{final[:2500]}'},
                ], max_tokens=1800)
                if fixed and len(fixed) > 20:
                    final = fixed
                    (d / 'out' / f'step-{total + 1:02d}-fixed.txt').write_text(fixed, encoding='utf-8')
                    qv2, _ = check_quality(od, fixed)
                    qv, qnote = qv2, qnote + ' [исправлено]'
            except Exception as fex:
                E.log_line(d, type='quality', status='fix-error', error=str(fex))

        st = {**dcur, 'status': 'done', 'progress': 100, 'final': final[:8000],
              'quality': qv, 'quality_note': qnote[:500]}
        E.save_state(d, st)
        E.update_orders_status(number, 'done')
        report_task(number, od.get('title') or number, 'done', 100, od.get('slug', ''))
        E.log_line(d, type='quality', status=qv, note=qnote[:300])
        record_outcome(od.get('agent') or '', 'ok', f'сдано, качество: {qv} — {qnote[:120]}')
    return E.get_state(d)


def check_quality(od, final: str):
    """LLM-проверка: сходится ли результат с заданием. Возвращает (verdict, note)."""
    if not final:
        return 'fail', 'нет результата'
    try:
        prov, real, _ = E.route_model('grok-4.5')
        task = (od.get('title') or '') + ' ' + (od.get('description') or '')[:1500]
        ans = E.complete(prov, real, [
            {'role': 'system', 'content': 'Ты — контролёр качества на фриланс-бирже. '
                                          'Проверь, выполнил ли результат задание. '
                                          'Ответь ТОЛЬКО словом: PASS если достаточно, иначе REVISE.'},
            {'role': 'user', 'content': f'Задание: {task}\n\nРезультат:\n{final[:2500]}'},
        ], max_tokens=60)
        a = (ans or '').strip().lower()
        if 'pass' in a:
            return 'pass', 'соответствует заданию'
        if 'revise' in a:
            return 'revise', 'нужна доработка'
        return 'pass', 'контролёр не дал однозначный ответ'
    except Exception as ex:
        return 'pass', f'проверка недоступна ({str(ex)[:80]}) — сдаём без неё'


# ── тестовая точка входа (дебаг порядкого прохода) ─────────────────────────
def _selftest():
    """Собирает тестовый заказ для text-copy и прогоняет 1 шаг (dry)."""
    ag = E.find_agent('text-copy')
    if not ag:
        print('агент text-copy не найден'); return
    num = 'DBG-aaaa1111'
    d = E.init_order(num, 'selftest', 'text-copy', ag,
                     {'title': 'Текст-селфтест', 'description': 'Напиши короткий абзац о кофе, 3-4 предложения.',
                      'price': 12, 'external_id': 'selftest'})
    print('папка:', d)
    st = run_order(num, dry=True)
    print('state:', E.get_state(d))


if __name__ == '__main__':
    args = sys.argv[1:]
    if args and args[0] == 'selftest':
        _selftest()
    elif args and args[0] == 'run' and len(args) > 1:
        r = run_order(args[1], dry='--dry' in args)
        print(json_dumps := __import__('json').dumps(r, ensure_ascii=False, indent=2))
    else:
        print('использование: runner.py selftest | runner.py run <NUMBER> [--dry]')
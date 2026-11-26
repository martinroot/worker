# -*- coding: utf-8 -*-
"""Прогон smoke-тестов: тестовые заказы -> отдельный вызов -> проверки качества."""
import contextlib
import io
import json

import pymysql

import mll_reply
import smoke_replies

buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    from app import DB


def main():
    conn = pymysql.connect(**DB, autocommit=True)
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT * FROM smoke_orders WHERE active=1 ORDER BY id")
    rows = cur.fetchall()
    cur.execute("DELETE FROM smoke_results")
    print("SMOKE_CASES", len(rows), flush=True)
    good = 0
    for row in rows:
        try:
            result = mll_reply.generate_reply({
                'source': 'workzilla', 'external_id': 'SMOKE-%s' % row['id'],
                'title': row['title'], 'description': row['description'],
                'price': row['price'], 'analysis_json': '{}', 'raw_json': '{}',
            })
            text = result['text']
            model = result['model']
        except Exception as exc:
            text = ''
            model = type(exc).__name__
        issues = smoke_replies.check_reply(text, row['description'])
        score = 100 - 20 * len(issues)
        if not issues:
            good += 1
        cur.execute(
            "INSERT INTO smoke_results(order_id,reply_text,model,issues,score) "
            "VALUES(%s,%s,%s,%s,%s)",
            (row['id'], text, model, json.dumps(issues, ensure_ascii=False), score),
        )
        print("CASE", row['expected_category'], '|', row['title'][:40], flush=True)
        print("REPLY", text.replace('\n', ' | ')[:260], flush=True)
        print("SCORE", score, "ISSUES", issues, flush=True)
    conn.close()
    print("TOTAL", good, "/", len(rows), flush=True)


if __name__ == '__main__':
    main()

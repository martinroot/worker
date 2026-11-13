"""Isolated DEBUG-stage bridge from /portal/log to JobLock Control's dispatcher."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path

CONTROL_ROOT = Path(r"C:\sites\joblock\control-v3")
CONTROL_DATA = CONTROL_ROOT / "data"
REGISTRY = Path(r"C:\Users\Administrator\browser-automation\reviews\data\registry.db")
MODE = Path(r"C:\Users\Administrator\browser-automation\reviews\data\mode.json")
PAUSE = Path(r"C:\Users\Administrator\browser-automation\reviews\data\pause.json")
SCENARIO_NAME = "review-status-chat"
SNAPSHOT_SCENARIO = "isolated-record-snapshot"
STAGE_ID = "read_status_chat"
SNAPSHOT_STAGE_ID = "record_snapshot"
ALLOWED_SYSTEMS = {"joblock", "reviews", "intake"}


class IsolatedControl:
    def __init__(self, dispatcher=None, *, registry_path=REGISTRY, mode_path=MODE,
                 pause_path=PAUSE, control_root=CONTROL_ROOT, data_root=CONTROL_DATA):
        self._dispatcher = dispatcher
        self.registry_path = Path(registry_path)
        self.mode_path = Path(mode_path)
        self.pause_path = Path(pause_path)
        self.control_root = Path(control_root)
        self.data_root = Path(data_root)

    def dispatcher(self):
        if self._dispatcher is None:
            sys.path.insert(0, str(self.control_root))
            from joblock.dispatcher import Dispatcher
            self._dispatcher = Dispatcher(self.data_root)
        return self._dispatcher

    def stages(self, system='', kind='', key=''):
        stages = [{"id": SNAPSHOT_STAGE_ID, "label": "Снимок выбранной записи · только чтение",
                   "mode": "DEBUG", "external_effects": False}]
        if system and kind and key:
            record = self._legacy_record(system, kind, key)
            target = str(record['data'].get('target') or '')
            if (system == 'reviews' and kind == 'flow' and record.get('source') == 'workzilla'
                    and re.fullmatch(r"\d{6,10}", target)):
                stages.append({"id": STAGE_ID, "label": "Статус + чат Workzilla · только чтение",
                               "mode": "DEBUG", "external_effects": False})
        return stages

    def record(self, system, kind, key):
        return self._legacy_record(system, kind, key)

    def summary(self):
        return self.dispatcher().legacy_summary()

    def list_records(self, system='', kind='', status='', offset=0, limit=50):
        return self.dispatcher().legacy_records(system=system, kind=kind, status=status,
                                                offset=offset, limit=limit)

    def sync_snapshot(self):
        sys.path.insert(0, str(self.control_root))
        from joblock.legacy_sync import fetch_legacy_records
        records = fetch_legacy_records()
        return self.dispatcher().sync_legacy(records)

    def _legacy_record(self, system, kind, key):
        if system not in ALLOWED_SYSTEMS:
            raise ValueError("Unsupported source system")
        if not isinstance(kind, str) or not 1 <= len(kind) <= 64:
            raise ValueError("record kind is required")
        if not isinstance(key, str) or not 1 <= len(key) <= 191:
            raise ValueError("record key is required")
        with self.dispatcher().store.transaction() as db:
            row = db.execute('SELECT system,kind,record_key,source,status,updated_at,document '
                             'FROM legacy_records WHERE system=? AND kind=? AND record_key=?',
                             (system,kind,key)).fetchone()
        if row is None:
            raise ValueError("Record is absent from the current dispatcher snapshot; sync first")
        result = dict(row)
        result['data'] = json.loads(result.pop('document'))
        return result

    def _assert_safe_mode(self):
        try:
            mode = json.loads(self.mode_path.read_text(encoding="utf-8"))
            pause = json.loads(self.pause_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise ValueError("Не удалось проверить режим/паузу review-контура") from exc
        if mode.get("режим") != "chat":
            raise ValueError("Для изолированного чтения выберите режим chat")
        if not pause.get("вкл"):
            raise ValueError("Сначала включите паузу автоматического review-контура")

    def _order(self, target, limit=1):
        if not isinstance(target, str) or not re.fullmatch(r"\d{6,10}", target):
            raise ValueError("Выберите числовой ID заказа Workzilla")
        uri = f"file:{self.registry_path.resolve().as_posix()}?mode=ro"
        con = sqlite3.connect(uri, uri=True, timeout=5)
        con.row_factory = sqlite3.Row
        try:
            cols = {r["name"] for r in con.execute("PRAGMA table_info(flow)")}
            wanted = ("target", "number", "source", "service", "state", "verdict",
                      "exchange_status", "updated_at", "status_note")
            selected = [name for name in wanted if name in cols]
            if "target" not in selected or "source" not in selected:
                raise ValueError("Review registry schema is not supported")
            order = con.execute(f"SELECT {','.join(selected)} FROM flow WHERE target=? LIMIT 1", (target,)).fetchone()
            if order is None or order["source"] != "workzilla":
                raise ValueError("Заказ Workzilla не найден в review-реестре")
            return {key: (order[key] if order[key] is not None else "") for key in selected}
        finally:
            con.close()

    def list_orders(self, limit=200):
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
            raise ValueError("limit must be 1..200")
        uri = f"file:{self.registry_path.resolve().as_posix()}?mode=ro"
        con = sqlite3.connect(uri, uri=True, timeout=5)
        con.row_factory = sqlite3.Row
        try:
            cols = {r["name"] for r in con.execute("PRAGMA table_info(flow)")}
            wanted = ("target", "number", "source", "service", "state", "verdict", "reason", "waiting_reason",
                      "exchange_status", "exchange_error", "published_count", "updated_at")
            selected = [name for name in wanted if name in cols]
            if not {"target", "source"}.issubset(selected):
                raise ValueError("Review registry schema is not supported")
            order_by = "updated_at DESC" if "updated_at" in cols else "rowid DESC"
            rows = con.execute(f"SELECT {','.join(selected)} FROM flow WHERE source='workzilla' ORDER BY {order_by} LIMIT ?",
                               (limit * 3,)).fetchall()
            result = [{k: (r[k] if r[k] is not None else "") for k in selected}
                      for r in rows if str(r["target"] or "").isdigit()][:limit]
            return result
        finally:
            con.close()

    def switch_mode(self, mode, target='', *, confirm=False):
        """Switch the legacy phase only through its sole writer (mode.py)."""
        if confirm is not True:
            raise ValueError("Explicit confirmation is required to switch the live phase")
        if mode not in {'search','chat','execute','submit'}:
            raise ValueError("Unknown phase")
        if mode == 'search':
            target = ''
        else:
            if not isinstance(target, str) or not re.fullmatch(r"\d{6,10}", target):
                raise ValueError("Choose a numeric Workzilla order before switching this phase")
            self._order(target)
        script = self.mode_path.parent.parent / 'mode.py'
        args = [sys.executable, str(script), 'переключить', mode]
        if target:
            args.append(target)
        env = dict(__import__('os').environ)
        env['PYTHONUTF8'] = '1'
        env['PYTHONIOENCODING'] = 'utf-8'
        proc = subprocess.run(args, cwd=str(script.parent), capture_output=True, text=True,
                              encoding='utf-8', errors='replace', timeout=180, env=env)
        if proc.returncode != 0:
            raise ValueError("mode.py failed: " + ((proc.stderr or proc.stdout or '')[:500]))
        updated = json.loads(self.mode_path.read_text(encoding='utf-8'))
        expected_focus = target if mode != 'search' else ''
        if updated.get('режим') != mode or str(updated.get('фокус') or '') != expected_focus:
            raise RuntimeError("mode.py returned but mode.json did not match; inspect current mode")
        return {'mode':mode,'focus':expected_focus,'output':(proc.stdout or '')[:1200]}

    def start(self, target, stage=STAGE_ID, event_id=None):
        """Backward-compatible entrypoint for the focused Workzilla review."""
        if stage != STAGE_ID:
            raise ValueError("Этап пока не подключён")
        self._assert_safe_mode()
        self._order(target)
        scenario = json.loads((self.control_root / "scenarios" / f"{SCENARIO_NAME}.json").read_text(encoding="utf-8"))
        key = event_id or uuid.uuid4().hex
        if not isinstance(key, str) or not 1 <= len(key) <= 200:
            raise ValueError("Invalid idempotency key")
        return self.dispatcher().start(f"review:{target}:{stage}", scenario, {"target":target}, mode="manual_live", event_id=key)

    def start_record(self, system, kind, key, stage=SNAPSHOT_STAGE_ID, event_id=None):
        record = self._legacy_record(system, kind, key)
        if stage == SNAPSHOT_STAGE_ID:
            scenario_name = SNAPSHOT_SCENARIO
            inputs = {'system':system,'kind':kind,'key':key}
        elif stage == STAGE_ID:
            if system != 'reviews' or kind != 'flow' or record.get('source') != 'workzilla':
                raise ValueError("Статус/чат этап доступен только для review-flow Workzilla")
            self._assert_safe_mode()
            target = str(record['data'].get('target') or '')
            if not re.fullmatch(r"\d{6,10}", target):
                raise ValueError("В выбранной записи отсутствует Workzilla target")
            inputs = {'target':target,'system':system,'kind':kind,'key':key}
            scenario_name = SCENARIO_NAME
        else:
            raise ValueError("Этап не подключён")
        scenario_path = self.control_root / "scenarios" / f"{scenario_name}.json"
        scenario = json.loads(scenario_path.read_text(encoding="utf-8"))
        digest = hashlib.sha256(f'{system}\\0{kind}\\0{key}\\0{stage}'.encode('utf-8')).hexdigest()[:24]
        order_id = f"iso:{system}:{kind}:{digest}"
        request_id = event_id or uuid.uuid4().hex
        if not isinstance(request_id, str) or not 1 <= len(request_id) <= 200:
            raise ValueError("Invalid idempotency key")
        return self.dispatcher().start(order_id, scenario, inputs, mode="manual_live", event_id=request_id)

    def step(self, run_id, event_id=None):
        d = self.dispatcher()
        run = d.store.read(run_id)
        scenario_name = run.get("scenario", {}).get("name")
        if run.get("mode") not in {"debug", "manual_live"} or scenario_name not in {SCENARIO_NAME, SNAPSHOT_SCENARIO}:
            raise ValueError("Один шаг разрешён только для изолированного DEBUG-запуска")
        steps = run.get("scenario", {}).get("steps", [])
        if len(steps) != 1 or run.get("steps", [{}])[0].get("id") != steps[0].get("id"):
            raise ValueError("Запуск не соответствует доступному изолированному этапу")
        if scenario_name == SCENARIO_NAME:
            self._assert_safe_mode()
            inp = run.get('initial_input', {})
            if inp.get('system') and inp.get('kind') and inp.get('key'):
                record = self._legacy_record(inp.get('system'), inp.get('kind'), inp.get('key'))
                if record.get('source') != 'workzilla' or str(record['data'].get('target') or '') != str(inp.get('target') or ''):
                    raise ValueError("Selected review record changed; create a new isolated run")
            else:
                self._order(str(inp.get('target') or ''))
        key = event_id or uuid.uuid4().hex
        return d.dispatch(run_id, "step", {}, key)

    def trace(self, run_id):
        run = self.dispatcher().store.read(run_id)
        if run.get("mode") not in {"debug", "manual_live"} or run.get("scenario", {}).get("name") not in {SCENARIO_NAME, SNAPSHOT_SCENARIO}:
            raise ValueError("Isolated run not found")
        return self.dispatcher().trace(run_id)

    def runs(self):
        return [{"id": r["id"], "order_id": r["order_id"], "target": r.get('initial_input',{}).get('target'),
                 "system": r.get('initial_input',{}).get('system'), "kind": r.get('initial_input',{}).get('kind'),
                 "record_key": r.get('initial_input',{}).get('key'), "status": r["status"],
                 "mode": r["mode"], "cursor": r["cursor"], "steps": len(r["steps"]),
                 "created": r["created"], "reason": r["reason"]}
                for r in self.dispatcher().store.list()
                if r.get("mode") in {"debug", "manual_live"} and r.get("scenario", {}).get("name") in {SCENARIO_NAME, SNAPSHOT_SCENARIO}]


_control = None


def get_control():
    global _control
    if _control is None:
        _control = IsolatedControl()
    return _control

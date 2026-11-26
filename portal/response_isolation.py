"""Фаза отклика: полный стоп всех воркеров перед работой в браузере.

Парсер, detail-collector и чат-монитор не должны работать, пока открыта
вкладка заказа. Один `mode.py переключить` останавливает не все дерево —
здесь добиваем всё, что осталось, и проверяем результат.
"""
import subprocess
import time


РАБОЧИЕ = (
    "parser.ts", "wz-detail.ts", "watch-chat.ts", "watch-orders.ts",
    "wz-demand.ts", "fl-demand.ts", "kwork-demand.ts", "profi-demand.ts",
    "insolvo-demand.ts", "task_status.ts", "response.ts",
)
# hold.ts/serve.ts держат видимый Chrome с CDP — это НЕ контент-воркеры.
# Их убийство закрывает окно с авторизацией и ломает сам отклик (24.11).
ИСКЛЮЧЕНИЯ = ("app.py", "chrome.exe", "python.exe -m", "prompt_fixer", "hold.ts", "serve.ts")


def список_процессов() -> list:
    """Командные строки всех процессов (pid, cmd) через WMI."""
    ps = (
        "Get-CimInstance Win32_Process | ForEach-Object { "
        "'{0}\\t{1}' -f $_.ProcessId, $_.CommandLine }"
    )
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True, text=True, timeout=60)
    out = []
    for line in (r.stdout or "").splitlines():
        if "\t" not in line:
            continue
        pid, cmd = line.split("\t", 1)
        if pid.isdigit():
            out.append({"pid": int(pid), "cmd": cmd})
    return out


def активные_воркеры(procs: list) -> list:
    return [p for p in (procs or [])
            if any(m in str(p.get("cmd") or "") for m in РАБОЧИЕ)
            and not any(x in str(p.get("cmd") or "") for x in ИСКЛЮЧЕНИЯ)]


def _убить(pid: int) -> None:
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Stop-Process -Id %d -Force -ErrorAction SilentlyContinue" % int(pid)],
                   capture_output=True, timeout=30)


def остановить_всё() -> dict:
    """Убить все воркеры и подтвердить, что после паузы ничего не осталось."""
    kills = 0
    for _ in range(3):
        active = активные_воркеры(список_процессов())
        if not active:
            break
        for p in active:
            try:
                _убить(p["pid"])
                kills += 1
            except Exception:
                pass
        time.sleep(1)
    осталось = активные_воркеры(список_процессов())
    return {"остановлено": kills, "осталось": [p["cmd"][:80] for p in осталось],
            "готово": not осталось}

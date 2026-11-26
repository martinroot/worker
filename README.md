# JobLock / Worker

> **Repository policy:** every fix to the portal, connectors, browser scripts,
> docs or skills is committed to this repo (`martinroot/worker`, branch `main`)
> in the same turn it is made. The live directories
> `C:\sites\joblock\portal` and `C:\Users\Administrator\browser-automation`
> are working copies; **this repository is the source of truth**. See
> `docs/CONTRIBUTING.md`.

**JobLock** is a freelance-automation platform: it collects job feeds from multiple
freelance exchanges into one standardized order base, tracks their statuses, and
drives a single sequential work cycle — search, client chat, execution.

## How it works

```
Exchanges (Workzilla, Insolvo, Kwork, FL.ru, Sandbox)
        │  connectors (visible-Chrome scrapers, one per exchange)
        ▼
POST /api/ingest ──►  Standardized order base (MariaDB)
        │             orders + market_projects, idempotent hash numbers
        ▼
Portal (FastAPI, :8701) ──► order feed with status filters, collectors log,
                             sandbox preview, per-exchange activity settings
        ▲
Cycle engine (sequential, single writer) ──► search (60 s) → chat (300 s) → execute
```

### Principles

- **One state at a time.** The system is either *searching* for orders,
  *talking* to clients, or *executing* one focused order — never in parallel.
  Every mode switch (with its trigger) is logged to a sequential journal.
- **Standardized base, dumb connectors.** Each exchange has a thin connector
  whose only job is to normalize feed cards into the common schema
  (`source`, `external_id`, `title`, `description`, `price`, `url`) and POST
  them to the portal. Everything else — classification, statuses, assignment —
  lives centrally in the portal.
- **Idempotent orders.** Every order gets a hash number derived from
  `source:external_id`, so re-feeding never duplicates.
- **Visible browser.** Scraping runs against a real, visible Chrome instance
  over CDP (:9222), so a human can watch and intervene at any time.

## Components

| Path | What it is |
|---|---|
| `portal/app.py` | FastAPI portal: order feed, API, pages |
| `portal/cycle.py` | Sequential cycle engine (search/chat/execute) |
| `portal/status_machine.py` | Canonical order statuses + transitions |
| `portal/ingest.py` | Card ingestion: agent picking, sandbox routing |
| `portal/collector_log.py`, `collector_page.py` | Collectors log page + API |
| `portal/settings_page.py` | Per-exchange activity toggles |
| `portal/sandbox_page.py` | Sandbox demo-orders preview |
| `connectors/*.ts` | Exchange feed connectors (Bun + Playwright over CDP) |

## Statuses

`new → active → waiting → done → closed`, plus `failed` / `blocked`.
Transitions are validated by the status machine; the UI filters the feed by
canonical status with live counters.

## Running

The portal is kept alive by a Windows Scheduled Task (`JobLock-Portal`).

```bash
python portal/app.py        # portal on :8701
bun connectors/wz-demand.ts # Workzilla feed snapshot → /api/ingest
bun connectors/fl-demand.ts # FL.ru feed snapshot → /api/ingest
```

Configuration lives in `portal/mll_settings.json` (model, exchange toggles).
Database credentials are read from the `JOBLOCK_DB_PASSWORD` environment
variable — never committed.

## Current state

- Workzilla / Insolvo / Sandbox connectors are live and feeding the base.
- FL.ru connector recently added (large-ticket orders).
- Search-cycle ticks every 60 s; chat/execute modes are staged behind it.

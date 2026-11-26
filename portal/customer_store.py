"""Normalized, source-qualified marketplace customer storage."""
from __future__ import annotations

import copy
import json
import re
import threading
from datetime import datetime
from urllib.parse import urlsplit, urlunsplit


_ALLOWED_HOSTS = {
    "workzilla": {"client.work-zilla.com", "work-zilla.com"},
    "kwork": {"kwork.ru", "www.kwork.ru"},
    "fl": {"fl.ru", "www.fl.ru"},
    "insolvo": {"insolvo.com", "client.insolvo.com"},
    "freelance_ru": {"freelance.ru", "www.freelance.ru"},
    "profi_ru": {"profi.ru", "www.profi.ru"},
}
_SCHEMA_READY = False
_SCHEMA_LOCK = threading.Lock()


def _safe_profile_url(source: str, value) -> str:
    try:
        parsed = urlsplit(str(value or ""))
        host = (parsed.hostname or "").lower()
        if (parsed.scheme != "https" or host not in _ALLOWED_HOSTS.get(source, set())
                or parsed.username or parsed.password):
            return ""
        return urlunsplit(("https", host, parsed.path[:700], "", ""))
    except Exception:
        return ""


def _safe_public_name(value) -> str | None:
    text = str(value or "").strip()
    if not text or len(text) > 191 or "\x00" in text:
        return None
    if re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", text):
        return None
    if re.search(r"(?:\+?\d[\d ()-]{7,}\d)", text):
        return None
    return text


def _parse_registered_at(value):
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()[:32]
    for candidate in (text, text.replace("Z", "+00:00")):
        try:
            parsed = datetime.fromisoformat(candidate)
            return parsed.replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    return None


def normalize_customer_profile(source: str, profile) -> dict | None:
    """Allowlist public account attributes; identity requires a stable source ID."""
    source = str(source or "").strip().lower()
    if source not in _ALLOWED_HOSTS or not isinstance(profile, dict):
        return None
    source_id = str(profile.get("external_customer_id") or profile.get("source_customer_id") or "").strip()
    if not source_id or len(source_id) > 191 or "\x00" in source_id:
        return None
    result = {"source_customer_id": source_id}
    profile_url = _safe_profile_url(source, profile.get("profile_url"))
    if profile_url:
        result["profile_url"] = profile_url
    public_name = _safe_public_name(profile.get("public_name"))
    if public_name:
        result["public_name"] = public_name

    rating = profile.get("rating")
    if isinstance(rating, (int, float)) and not isinstance(rating, bool) and 0 <= rating <= 5:
        result["rating"] = round(float(rating), 2)
    for key in ("review_count", "completed_count", "projects_posted"):
        value = profile.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 2_147_483_647:
            result[key] = value
    hire_rate = profile.get("hire_rate_percent")
    if isinstance(hire_rate, (int, float)) and not isinstance(hire_rate, bool) and 0 <= hire_rate <= 100:
        result["hire_rate_percent"] = round(float(hire_rate), 2)
    verified = profile.get("verified")
    if isinstance(verified, bool):
        result["verified"] = verified
    registered = _parse_registered_at(profile.get("registered_at"))
    if registered:
        result["registered_at"] = registered

    risk = profile.get("customer_risk_score")
    confidence = str(profile.get("risk_confidence") or "unknown")
    if risk is not None:
        if isinstance(risk, bool) or not isinstance(risk, int) or not 1 <= risk <= 10:
            raise ValueError("customer_risk_score must be null or an integer from 1 to 10")
        if confidence not in {"low", "medium", "high"}:
            raise ValueError("risk_confidence must be low, medium, or high when score is known")
        result["customer_risk_score"] = risk
        result["risk_confidence"] = confidence
        reasons = profile.get("risk_reasons") or profile.get("customer_risk_reasons") or []
        result["risk_reasons"] = [str(reason)[:64] for reason in reasons[:6]
                                  if isinstance(reason, str) and re.fullmatch(r"[a-z0-9_]{1,64}", reason)]
    else:
        result["customer_risk_score"] = None
        result["risk_confidence"] = "unknown"
        result["risk_reasons"] = []
    return result


def _connect():
    import pymysql
    from app import DB
    config = copy.copy(DB)
    config.setdefault("cursorclass", pymysql.cursors.DictCursor)
    return pymysql.connect(**config, autocommit=False)


def init_db(connection=None) -> None:
    """Create the additive customer tables once; never alter existing order rows."""
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    with _SCHEMA_LOCK:
        if _SCHEMA_READY:
            return
        conn = connection or _connect()
        close = connection is None
        try:
            cur = conn.cursor()
            cur.execute(
                "CREATE TABLE IF NOT EXISTS marketplace_customers ("
                " id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,"
                " source VARCHAR(64) NOT NULL, source_customer_id VARCHAR(191) NOT NULL,"
                " profile_url VARCHAR(700) NOT NULL DEFAULT '', public_name VARCHAR(191) NULL,"
                " rating DECIMAL(5,2) NULL, review_count INT UNSIGNED NULL, completed_count INT UNSIGNED NULL,"
                " projects_posted INT UNSIGNED NULL, hire_rate_percent DECIMAL(5,2) NULL,"
                " verified TINYINT(1) NULL, registered_at DATETIME NULL,"
                " customer_risk_score TINYINT UNSIGNED NULL, risk_confidence VARCHAR(16) NOT NULL DEFAULT 'unknown',"
                " risk_reasons LONGTEXT NULL, profile_json LONGTEXT NULL,"
                " first_seen_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                " last_seen_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,"
                " PRIMARY KEY (id), UNIQUE KEY uq_marketplace_customer (source,source_customer_id),"
                " KEY ix_customer_risk (customer_risk_score)"
                ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci"
            )
            cur.execute(
                "CREATE TABLE IF NOT EXISTS market_project_customers ("
                " market_project_id BIGINT NOT NULL, customer_id BIGINT UNSIGNED NOT NULL,"
                " PRIMARY KEY (market_project_id,customer_id), UNIQUE KEY uq_project_primary_customer (market_project_id),"
                " KEY ix_mpc_customer (customer_id),"
                " CONSTRAINT fk_mpc_project FOREIGN KEY (market_project_id) REFERENCES market_projects(id) ON DELETE CASCADE,"
                " CONSTRAINT fk_mpc_customer FOREIGN KEY (customer_id) REFERENCES marketplace_customers(id) ON DELETE CASCADE"
                ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci"
            )
            conn.commit()
            _SCHEMA_READY = True
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        finally:
            if close:
                conn.close()


def _row_id(row):
    if not row:
        return None
    if isinstance(row, dict):
        return row.get("id")
    return row[0]


def store_for_project(source: str, external_id: str, profile) -> int | None:
    """Upsert one marketplace account and idempotently associate its project."""
    normalized = normalize_customer_profile(source, profile)
    if not normalized:
        return None
    init_db()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO marketplace_customers "
            "(source,source_customer_id,profile_url,public_name,rating,review_count,completed_count,projects_posted,hire_rate_percent,verified,registered_at,"
            "customer_risk_score,risk_confidence,risk_reasons,profile_json) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            "ON DUPLICATE KEY UPDATE "
            "profile_url=IF(VALUES(profile_url)<>'',VALUES(profile_url),profile_url),"
            "public_name=COALESCE(VALUES(public_name),public_name),rating=COALESCE(VALUES(rating),rating),"
            "review_count=COALESCE(VALUES(review_count),review_count),completed_count=COALESCE(VALUES(completed_count),completed_count),"
            "projects_posted=COALESCE(VALUES(projects_posted),projects_posted),hire_rate_percent=COALESCE(VALUES(hire_rate_percent),hire_rate_percent),"
            "verified=COALESCE(VALUES(verified),verified),registered_at=COALESCE(VALUES(registered_at),registered_at),"
            "customer_risk_score=COALESCE(VALUES(customer_risk_score),customer_risk_score),"
            "risk_confidence=IF(VALUES(customer_risk_score) IS NULL,risk_confidence,VALUES(risk_confidence)),"
            "risk_reasons=IF(VALUES(customer_risk_score) IS NULL,risk_reasons,VALUES(risk_reasons)),"
            "profile_json=VALUES(profile_json),last_seen_at=CURRENT_TIMESTAMP",
            (source, normalized["source_customer_id"], normalized.get("profile_url", ""),
             normalized.get("public_name"), normalized.get("rating"), normalized.get("review_count"),
             normalized.get("completed_count"), normalized.get("projects_posted"), normalized.get("hire_rate_percent"),
             normalized.get("verified"), normalized.get("registered_at"),
             normalized.get("customer_risk_score"), normalized.get("risk_confidence", "unknown"),
             json.dumps(normalized.get("risk_reasons") or [], ensure_ascii=False),
             json.dumps(normalized, ensure_ascii=False)),
        )
        cur.execute(
            "SELECT id FROM marketplace_customers WHERE source=%s AND source_customer_id=%s LIMIT 1",
            (source, normalized["source_customer_id"]),
        )
        customer_id = _row_id(cur.fetchone())
        if customer_id is None:
            raise RuntimeError("customer upsert did not return an id")
        cur.execute("SELECT id FROM market_projects WHERE source=%s AND external_id=%s LIMIT 1",
                    (source, str(external_id or "")[:191]))
        project_id = _row_id(cur.fetchone())
        if project_id is not None:
            cur.execute(
                "INSERT INTO market_project_customers (market_project_id,customer_id) VALUES (%s,%s) "
                "ON DUPLICATE KEY UPDATE customer_id=VALUES(customer_id)",
                (project_id, customer_id),
            )
        conn.commit()
        return int(customer_id)
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()


def update_project_risk(project_id: int, score, confidence: str, reasons: list[str]) -> bool:
    """Update the linked marketplace account's latest evidence-based score."""
    if score is None:
        return False
    if isinstance(score, bool) or not isinstance(score, int) or not 1 <= score <= 10:
        raise ValueError("customer_risk_score must be null or an integer from 1 to 10")
    if confidence not in {"low", "medium", "high"}:
        raise ValueError("risk_confidence must be low, medium, or high")
    safe_reasons = [str(reason)[:64] for reason in (reasons or [])[:6]
                    if isinstance(reason, str) and re.fullmatch(r"[a-z0-9_]{1,64}", reason)]
    init_db()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "UPDATE marketplace_customers c JOIN market_project_customers p ON p.customer_id=c.id "
            "SET c.customer_risk_score=%s,c.risk_confidence=%s,c.risk_reasons=%s "
            "WHERE p.market_project_id=%s",
            (score, confidence, json.dumps(safe_reasons, ensure_ascii=False), int(project_id)),
        )
        conn.commit()
        return cur.rowcount > 0
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()

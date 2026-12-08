"""Fast, PostgreSQL-backed web API for CoPhieu.

The Streamlit application remains available for compatibility, while this
module serves a lightweight web UI. Read endpoints use a per-thread database
connection and small caches so opening the dashboard does not reconnect to
Railway PostgreSQL for every query or load the full screener table.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

import psycopg
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from data.db import connect


ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
load_dotenv(ROOT / ".env")

app = FastAPI(title="CoPhieu Web API", version="2.0.0")
app.add_middleware(GZipMiddleware, minimum_size=700)
app.mount("/assets", StaticFiles(directory=WEB_DIR), name="assets")

SNAPSHOT_TTL_SECONDS = float(os.getenv("WEB_SNAPSHOT_TTL_SECONDS", "5"))
MAX_PAGE_SIZE = 100
DEFAULT_PAPER_CASH = 100_000_000.0

_snapshot_lock = threading.Lock()
_snapshot: dict[str, Any] | None = None
_snapshot_loaded_at = 0.0
_summary_lock = threading.Lock()
_summary_cache: dict[str, Any] | None = None
_summary_loaded_at = 0.0
_details_lock = threading.Lock()
_details_cache: dict[str, Any] | None = None
_details_loaded_at = 0.0
_db_local = threading.local()


class DcaPreviewRequest(BaseModel):
    current_quantity: int = Field(ge=0)
    current_average_price: float = Field(gt=0)
    buy_quantity: int = Field(gt=0)
    buy_price: float = Field(gt=0)
    fee_rate: float = Field(default=0.0015, ge=0, le=0.1)


class PaperOrderRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=12)
    side: str
    quantity: int = Field(gt=0, le=10_000_000)
    price: float = Field(gt=0)

    @field_validator("symbol")
    @classmethod
    def clean_symbol(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("side")
    @classmethod
    def clean_side(cls, value: str) -> str:
        value = value.strip().upper()
        if value not in {"BUY", "SELL"}:
            raise ValueError("side must be BUY or SELL")
        return value


class UserBuyRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=12)
    quantity: int = Field(gt=0, le=10_000_000)
    price: float = Field(gt=0)
    fee_rate: float = Field(default=0.0015, ge=0, le=0.1)
    note: str = Field(default="", max_length=500)


class UserSellRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=12)
    quantity: int = Field(gt=0, le=10_000_000)
    price: float = Field(gt=0)
    note: str = Field(default="", max_length=500)


class UserAdjustRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=12)
    quantity: int = Field(ge=0, le=10_000_000)
    average_price: float = Field(gt=0)
    note: str = Field(default="Điều chỉnh từ web", max_length=500)


class WatchlistRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=12)
    notes: str = Field(default="", max_length=500)


class BacktestRequest(BaseModel):
    capital: float = Field(default=100_000_000, gt=0, le=10_000_000_000)
    holding_period: int = Field(default=10, ge=5, le=60)
    score_threshold: float = Field(default=55, ge=0, le=100)


def _as_number(value: Any, default: float = 0.0) -> float:
    try:
        return float(value) if value is not None else default
    except (TypeError, ValueError):
        return default


def _jsonable(value: Any) -> Any:
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if hasattr(value, "as_integer_ratio") and not isinstance(value, (int, float)):
        try:
            return float(value)
        except (TypeError, ValueError):
            pass
    return value


def _decode_json(value: Any, fallback: Any) -> Any:
    if value is None or value == "":
        return fallback
    if isinstance(value, (list, dict)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError, json.JSONDecodeError):
        return fallback


def _connection() -> psycopg.Connection:
    """Reuse one PostgreSQL connection per worker thread and reconnect once."""
    conn = getattr(_db_local, "connection", None)
    if conn is None or conn.closed:
        conn = connect()
        conn.autocommit = True
        _db_local.connection = conn
    return conn


def _drop_connection() -> None:
    conn = getattr(_db_local, "connection", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
    _db_local.connection = None


def _query(
    sql: str,
    params: tuple[Any, ...] = (),
    *,
    optional: bool = False,
    attempts: int = 2,
) -> list[dict[str, Any]]:
    """Run a read query and return JSON-friendly dictionaries."""
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            conn = _connection()
            with conn.cursor() as cursor:
                cursor.execute(sql, params)
                columns = [item.name for item in cursor.description] if cursor.description else []
                return [
                    {column: _jsonable(value) for column, value in zip(columns, row)}
                    for row in cursor.fetchall()
                ]
        except (psycopg.Error, OSError) as exc:
            last_error = exc
            _drop_connection()
            if attempt + 1 < attempts:
                continue
    if optional:
        return []
    raise HTTPException(status_code=503, detail=f"PostgreSQL unavailable: {last_error}") from last_error


def _execute(sql: str, params: tuple[Any, ...] = ()) -> None:
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            conn = _connection()
            with conn.cursor() as cursor:
                cursor.execute(sql, params)
            return
        except (psycopg.Error, OSError) as exc:
            last_error = exc
            _drop_connection()
            if attempt == 0:
                continue
    raise HTTPException(status_code=503, detail=f"PostgreSQL unavailable: {last_error}") from last_error


def _rows_to_scan(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for row in rows:
        row["positive_factors"] = _decode_json(row.get("positive_factors"), [])
        row["risk_factors"] = _decode_json(row.get("risk_factors"), [])
        row["news_catalysts"] = _decode_json(row.get("news_catalysts"), [])
    return rows


def _paper_balance() -> dict[str, Any]:
    rows = _query(
        """
        SELECT
            COALESCE((
                SELECT SUM(quantity * current_price)
                FROM paper_positions
                WHERE quantity > 0
            ), 0) AS portfolio_value,
            COALESCE((
                SELECT SUM(
                    CASE
                        WHEN UPPER(side) = 'BUY' THEN quantity * price * 1.001
                        WHEN UPPER(side) = 'SELL' THEN -quantity * price * 0.998
                        ELSE 0
                    END
                )
                FROM paper_orders
                WHERE status = 'FILLED'
            ), 0) AS net_cash_spent
        """,
        optional=True,
    )
    balance_row = rows[0] if rows else {}
    portfolio_value = _as_number(balance_row.get("portfolio_value"))
    net_cash_spent = _as_number(balance_row.get("net_cash_spent"))
    cash = DEFAULT_PAPER_CASH - net_cash_spent
    return {
        "cash": round(max(0.0, cash), 2),
        "portfolio_value": round(portfolio_value, 2),
        "total_equity": round(cash + portfolio_value, 2),
        "currency": "VND",
        "mode": "PAPER",
    }


def _paper_positions() -> list[dict[str, Any]]:
    rows = _query(
        """
        SELECT symbol, quantity, avg_buy_price, current_price, updated_at
        FROM paper_positions WHERE quantity > 0 ORDER BY updated_at DESC, symbol
        """,
        optional=True,
    )
    result = []
    for row in rows:
        average_price = _as_number(row.get("avg_buy_price"))
        current_price = _as_number(row.get("current_price"), average_price)
        quantity = int(row.get("quantity") or 0)
        pnl = (current_price - average_price) * quantity
        result.append({
            **row,
            "quantity": quantity,
            "avg_buy_price": average_price,
            "current_price": current_price,
            "market_value": quantity * current_price,
            "unrealized_pnl": pnl,
            "unrealized_pnl_pct": ((current_price - average_price) / average_price * 100) if average_price else 0.0,
        })
    return result


def _user_positions() -> list[dict[str, Any]]:
    rows = _query(
        """
        SELECT p.id, p.symbol, p.quantity, p.avg_buy_price, p.note, p.created_at, p.updated_at,
               market.current_price
        FROM user_positions p
        LEFT JOIN LATERAL (
            SELECT r.close_price AS current_price
            FROM scan_results r
            JOIN scan_runs s ON s.run_id = r.run_id
            WHERE r.symbol = p.symbol AND r.close_price > 0
            ORDER BY s.is_synthetic ASC, s.timestamp DESC
            LIMIT 1
        ) market ON TRUE
        WHERE p.quantity > 0
        ORDER BY p.updated_at DESC, p.symbol
        """,
        optional=True,
    )
    result = []
    for row in rows:
        average_price = _as_number(row.get("avg_buy_price"))
        current_price = _as_number(row.get("current_price"), average_price)
        quantity = int(row.get("quantity") or 0)
        pnl = (current_price - average_price) * quantity
        result.append({
            **row,
            "quantity": quantity,
            "avg_buy_price": average_price,
            "current_price": current_price,
            "market_value": quantity * current_price,
            "unrealized_pnl": pnl,
            "unrealized_pnl_pct": ((current_price - average_price) / average_price * 100) if average_price else 0.0,
        })
    return result


def _tracked(limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
    return _query(
        """
        SELECT id, symbol, recommendation_date, entry_price, current_price,
               return_pct, days_tracked, stop_loss, take_profit_1, take_profit_2,
               rule_score, status, outcome, positive_factors, risk_factors,
               closed_date, post_mortem_reason, lesson_learned
        FROM tracked_recommendations
        WHERE status = 'DANG_THEO_DOI'
        ORDER BY rule_score DESC NULLS LAST, recommendation_date DESC
        LIMIT %s OFFSET %s
        """,
        (limit, offset),
        optional=True,
    )


def _latest_run() -> dict[str, Any] | None:
    rows = _query(
        """
        SELECT run_id, timestamp, symbols_count, provider_type, is_synthetic
        FROM scan_runs ORDER BY is_synthetic ASC, timestamp DESC LIMIT 1
        """,
        optional=True,
    )
    return rows[0] if rows else None


def _dashboard_counts() -> dict[str, int]:
    rows = _query(
        """
        SELECT
            (SELECT COUNT(*) FROM tracked_recommendations WHERE status = 'DANG_THEO_DOI') AS tracked_count,
            (SELECT COUNT(*) FROM paper_positions WHERE quantity > 0) AS paper_count,
            (SELECT COUNT(*) FROM user_positions WHERE quantity > 0) AS user_count
        """,
        optional=True,
    )
    row = rows[0] if rows else {}
    return {
        "tracked": int(row.get("tracked_count") or 0),
        "paper_positions": int(row.get("paper_count") or 0),
        "user_positions": int(row.get("user_count") or 0),
    }


def _load_dashboard_summary() -> dict[str, Any]:
    run_rows = _query(
        """
        SELECT s.run_id, s.timestamp, s.symbols_count, s.provider_type, s.is_synthetic,
               COUNT(r.id) AS stored_symbols_count
        FROM scan_runs s
        LEFT JOIN scan_results r ON r.run_id = s.run_id
        GROUP BY s.run_id, s.timestamp, s.symbols_count, s.provider_type, s.is_synthetic
        ORDER BY s.is_synthetic ASC, s.timestamp DESC
        LIMIT 1
        """,
        optional=True,
    )
    run = run_rows[0] if run_rows else None
    run_id = run.get("run_id") if run else None
    scan_rows: list[dict[str, Any]] = []
    scan_count = 0
    if run_id:
        scan_count = int(run.get("stored_symbols_count") or 0)
        scan_rows = _query(
            """
            SELECT symbol, exchange, close_price, price_change, avg_volume_20d,
                   trend, rs_index, rsi, volume_ratio, breakout_status,
                   rule_score, category, risk_level, positive_factors,
                   risk_factors, news_sentiment, news_catalysts, data_timestamp
            FROM scan_results
            WHERE run_id = %s AND rule_score >= 65 AND avg_volume_20d >= 50000
              AND COALESCE(category, '') NOT LIKE '%%Thanh khoản kém%%'
            ORDER BY rule_score DESC NULLS LAST, avg_volume_20d DESC NULLS LAST
            LIMIT 3
            """,
            (run_id,),
            optional=True,
        )
        scan_rows = _rows_to_scan(scan_rows)

    scan_date = str(run.get("timestamp", ""))[:10] if run else None
    today = dt.datetime.now().strftime("%Y-%m-%d")
    return {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "scan": {
            "run_id": run_id,
            "timestamp": run.get("timestamp") if run else None,
            "date": scan_date,
            "is_current_date": scan_date == today,
            "symbols_count": scan_count,
            "provider_type": run.get("provider_type") if run else None,
            "is_synthetic": bool(run.get("is_synthetic")) if run else False,
        },
        "top3": scan_rows,
        "counts": _dashboard_counts(),
        "paper_balance": _paper_balance(),
    }


def _load_dashboard_details() -> dict[str, Any]:
    return {
        "tracked": _tracked(),
        "paper_positions": _paper_positions(),
        "user_positions": _user_positions(),
    }


def _load_snapshot() -> dict[str, Any]:
    return {**_load_dashboard_summary(), **_load_dashboard_details()}


def get_snapshot(force: bool = False) -> dict[str, Any]:
    global _snapshot, _snapshot_loaded_at
    now = time.monotonic()
    if not force and _snapshot is not None and now - _snapshot_loaded_at < SNAPSHOT_TTL_SECONDS:
        return _snapshot
    with _snapshot_lock:
        now = time.monotonic()
        if force or _snapshot is None or now - _snapshot_loaded_at >= SNAPSHOT_TTL_SECONDS:
            _snapshot = _load_snapshot()
            _snapshot_loaded_at = time.monotonic()
        return _snapshot


def get_dashboard_summary(force: bool = False) -> dict[str, Any]:
    global _summary_cache, _summary_loaded_at
    now = time.monotonic()
    if not force and _summary_cache is not None and now - _summary_loaded_at < SNAPSHOT_TTL_SECONDS:
        return _summary_cache
    with _summary_lock:
        now = time.monotonic()
        if force or _summary_cache is None or now - _summary_loaded_at >= SNAPSHOT_TTL_SECONDS:
            _summary_cache = _load_dashboard_summary()
            _summary_loaded_at = time.monotonic()
        return _summary_cache


def get_dashboard_details(force: bool = False) -> dict[str, Any]:
    global _details_cache, _details_loaded_at
    now = time.monotonic()
    if not force and _details_cache is not None and now - _details_loaded_at < SNAPSHOT_TTL_SECONDS:
        return _details_cache
    with _details_lock:
        now = time.monotonic()
        if force or _details_cache is None or now - _details_loaded_at >= SNAPSHOT_TTL_SECONDS:
            _details_cache = _load_dashboard_details()
            _details_loaded_at = time.monotonic()
        return _details_cache


def invalidate_snapshot() -> None:
    global _snapshot_loaded_at, _summary_loaded_at, _details_loaded_at
    _snapshot_loaded_at = 0.0
    _summary_loaded_at = 0.0
    _details_loaded_at = 0.0


@app.get("/api/health")
def health() -> dict[str, Any]:
    started = time.monotonic()
    _query("SELECT 1 AS ok", attempts=2)
    return {"status": "ok", "database": "ok", "latency_ms": round((time.monotonic() - started) * 1000)}


@app.get("/api/status")
def status() -> dict[str, Any]:
    from automation.session_manager import MarketSessionManager

    info = MarketSessionManager.get_session_info()
    return {"server_time": dt.datetime.now(dt.timezone.utc).isoformat(), "session": info}


@app.get("/api/dashboard")
def dashboard(refresh: bool = False) -> dict[str, Any]:
    return get_snapshot(force=refresh)


@app.get("/api/dashboard/summary")
def dashboard_summary(refresh: bool = False) -> dict[str, Any]:
    return get_dashboard_summary(force=refresh)


@app.get("/api/dashboard/details")
def dashboard_details(refresh: bool = False) -> dict[str, Any]:
    return get_dashboard_details(force=refresh)


@app.get("/api/positions")
def positions() -> dict[str, Any]:
    snapshot = get_snapshot()
    return {"user": snapshot["user_positions"], "paper": snapshot["paper_positions"], "balance": snapshot["paper_balance"]}


@app.get("/api/tracked")
def tracked() -> dict[str, Any]:
    return {"items": _tracked()}


@app.post("/api/dca/preview")
def dca_preview(payload: DcaPreviewRequest) -> dict[str, float | int]:
    new_quantity = payload.current_quantity + payload.buy_quantity
    added_cost = payload.buy_quantity * payload.buy_price * (1 + payload.fee_rate)
    total_cost = payload.current_quantity * payload.current_average_price + added_cost
    new_average_price = total_cost / new_quantity
    return {
        "new_quantity": new_quantity,
        "new_average_price": round(new_average_price / 10) * 10,
        "added_cost": round(added_cost, 2),
    }


@app.get("/api/scan")
def scan(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=MAX_PAGE_SIZE),
    exchange: str = "",
    category: str = "",
    min_score: float = Query(default=0, ge=0, le=100),
    sort_by: str = "rule_score",
    descending: bool = True,
) -> dict[str, Any]:
    allowed_sort = {"rule_score", "price_change", "volume_ratio", "rsi", "close_price", "avg_volume_20d"}
    sort_column = sort_by if sort_by in allowed_sort else "rule_score"
    run = _latest_run()
    if not run:
        return {"items": [], "page": page, "page_size": page_size, "total": 0, "run": None}
    where = ["run_id = %s", "rule_score >= %s"]
    params: list[Any] = [run["run_id"], min_score]
    if exchange and exchange != "ALL":
        where.append("exchange = %s")
        params.append(exchange)
    if category and category != "ALL":
        where.append("category = %s")
        params.append(category)
    where_sql = " AND ".join(where)
    total_rows = _query(f"SELECT COUNT(*) AS total FROM scan_results WHERE {where_sql}", tuple(params), optional=True)
    total = int(total_rows[0]["total"]) if total_rows else 0
    filter_rows = _query(
        "SELECT DISTINCT exchange, category FROM scan_results WHERE run_id = %s ORDER BY exchange, category",
        (run["run_id"],),
        optional=True,
    )
    direction = "DESC" if descending else "ASC"
    offset = (page - 1) * page_size
    rows = _query(
        f"""
        SELECT symbol, exchange, close_price, price_change, avg_volume_20d, avg_value_20d,
               trend, rs_index, rsi, volume_ratio, breakout_status, rule_score, category,
               risk_level, positive_factors, risk_factors, news_sentiment, news_catalysts,
               ai_prob_5d, ai_prob_10d, ai_prob_20d, data_timestamp
        FROM scan_results WHERE {where_sql}
        ORDER BY {sort_column} {direction} NULLS LAST, symbol ASC
        LIMIT %s OFFSET %s
        """,
        tuple(params + [page_size, offset]),
        optional=True,
    )
    return {
        "items": _rows_to_scan(rows),
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size if total else 0,
        "run": run,
        "filters": {
            "exchanges": sorted({str(row.get("exchange")) for row in filter_rows if row.get("exchange")}),
            "categories": sorted({str(row.get("category")) for row in filter_rows if row.get("category")}),
        },
    }


@app.get("/api/trade-plans")
def trade_plans(page: int = Query(default=1, ge=1), page_size: int = Query(default=10, ge=1, le=MAX_PAGE_SIZE)) -> dict[str, Any]:
    offset = (page - 1) * page_size
    rows = _query(
        """
        SELECT plan_id, created_at, symbol, decision, entry_price, stop_loss,
               take_profit_1, take_profit_2, quantity, position_value, risk_amount,
               holding_period_sessions, execution_mode, reason, invalidates_if, scan_run_id
        FROM trade_plans ORDER BY created_at DESC, symbol LIMIT %s OFFSET %s
        """,
        (page_size, offset),
        optional=True,
    )
    count = _query("SELECT COUNT(*) AS total FROM trade_plans", optional=True)
    total = int(count[0]["total"]) if count else 0
    return {"items": rows, "page": page, "page_size": page_size, "total": total, "pages": (total + page_size - 1) // page_size if total else 0}


@app.get("/api/learning")
def learning(
    active_page: int = Query(default=1, ge=1),
    completed_page: int = Query(default=1, ge=1),
    events_page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=MAX_PAGE_SIZE),
    limit: int | None = Query(default=None, ge=1, le=MAX_PAGE_SIZE),
) -> dict[str, Any]:
    if limit is not None:
        page_size = limit
    metrics_rows = _query(
        """
        SELECT COUNT(*) AS total,
               COUNT(*) FILTER (WHERE outcome LIKE 'THANG%%') AS wins,
               COUNT(*) FILTER (WHERE outcome LIKE 'THUA%%') AS losses,
               COALESCE(AVG(return_pct) FILTER (WHERE outcome LIKE 'THANG%%'), 0) AS avg_win_pct,
               COALESCE(AVG(return_pct) FILTER (WHERE outcome LIKE 'THUA%%'), 0) AS avg_loss_pct,
               COALESCE(SUM(return_pct) FILTER (WHERE outcome LIKE 'THANG%%'), 0) AS total_wins,
               COALESCE(SUM(return_pct) FILTER (WHERE outcome LIKE 'THUA%%'), 0) AS total_losses,
               COALESCE(AVG(days_tracked), 0) AS avg_days
        FROM tracked_recommendations WHERE status != 'DANG_THEO_DOI'
        """,
        optional=True,
    )
    row = metrics_rows[0] if metrics_rows else {}
    total = int(row.get("total") or 0)
    wins = int(row.get("wins") or 0)
    losses = int(row.get("losses") or 0)
    total_wins = _as_number(row.get("total_wins"))
    total_losses = abs(_as_number(row.get("total_losses")))
    metrics = {
        "total_closed_trades": total,
        "wins": wins,
        "losses": losses,
        "win_rate_pct": round(wins / total * 100, 1) if total else 0.0,
        "avg_win_pct": round(_as_number(row.get("avg_win_pct")), 2),
        "avg_loss_pct": round(_as_number(row.get("avg_loss_pct")), 2),
        "profit_factor": round(total_wins / total_losses, 2) if total_losses else (total_wins if total_wins else 0.0),
        "avg_holding_days": round(_as_number(row.get("avg_days")), 1),
    }
    active_count_rows = _query(
        "SELECT COUNT(*) AS total FROM tracked_recommendations WHERE status = 'DANG_THEO_DOI'",
        optional=True,
    )
    completed_count_rows = _query(
        "SELECT COUNT(*) AS total FROM tracked_recommendations WHERE status != 'DANG_THEO_DOI'",
        optional=True,
    )
    events_count_rows = _query("SELECT COUNT(*) AS total FROM tracked_trade_events", optional=True)
    active_total = int(active_count_rows[0]["total"]) if active_count_rows else 0
    completed_total = int(completed_count_rows[0]["total"]) if completed_count_rows else 0
    events_total = int(events_count_rows[0]["total"]) if events_count_rows else 0
    completed = _query(
        """
        SELECT id, symbol, recommendation_date, closed_date, entry_price, current_price,
               return_pct, days_tracked, rule_score, outcome, post_mortem_reason,
               lesson_learned, catalysts
        FROM tracked_recommendations WHERE status != 'DANG_THEO_DOI'
        ORDER BY closed_date DESC NULLS LAST, id DESC LIMIT %s OFFSET %s
        """,
        (page_size, (completed_page - 1) * page_size),
        optional=True,
    )
    active = _tracked(page_size, (active_page - 1) * page_size)
    events = _query(
        """
        SELECT event_id, recommendation_id, symbol, side, event_type, price,
               return_pct, outcome, event_time, reason
        FROM tracked_trade_events ORDER BY event_time DESC, event_id DESC LIMIT %s OFFSET %s
        """,
        (page_size, (events_page - 1) * page_size),
        optional=True,
    )
    weights_path = ROOT / "learning" / "learned_weights.json"
    try:
        weights = json.loads(weights_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        weights = {}
    return {
        "metrics": metrics,
        "active": active,
        "completed": completed,
        "events": events,
        "pagination": {
            "active": {"page": active_page, "page_size": page_size, "total": active_total, "pages": (active_total + page_size - 1) // page_size if active_total else 0},
            "completed": {"page": completed_page, "page_size": page_size, "total": completed_total, "pages": (completed_total + page_size - 1) // page_size if completed_total else 0},
            "events": {"page": events_page, "page_size": page_size, "total": events_total, "pages": (events_total + page_size - 1) // page_size if events_total else 0},
        },
        "factors": [],
        "weights": weights,
        "insights": [
            "Các lệnh đã đóng được đưa vào thống kê thắng/thua trước khi cập nhật trọng số.",
            "Không dùng giá ngoài phiên để tạo giao dịch mới; ngoài phiên chỉ đọc dữ liệu đã lưu.",
            "Ngưỡng SL/TP được ghi nhận theo lệnh paper đã khớp và có order_id đối soát.",
        ],
    }


@app.get("/api/paper/positions")
def paper_positions() -> dict[str, Any]:
    return {"items": _paper_positions(), "balance": _paper_balance()}


@app.get("/api/paper/orders")
def paper_orders(page: int = Query(default=1, ge=1), page_size: int = Query(default=10, ge=1, le=MAX_PAGE_SIZE)) -> dict[str, Any]:
    offset = (page - 1) * page_size
    rows = _query(
        """
        SELECT order_id, symbol, side, quantity, price, status, created_at, updated_at, is_paper
        FROM paper_orders ORDER BY created_at DESC, order_id DESC LIMIT %s OFFSET %s
        """,
        (page_size, offset),
        optional=True,
    )
    count = _query("SELECT COUNT(*) AS total FROM paper_orders", optional=True)
    total = int(count[0]["total"]) if count else 0
    return {"items": rows, "page": page, "page_size": page_size, "total": total, "pages": (total + page_size - 1) // page_size if total else 0}


@app.post("/api/paper/orders")
def create_paper_order(payload: PaperOrderRequest) -> dict[str, Any]:
    if payload.quantity % 100 != 0:
        raise HTTPException(status_code=422, detail="Khối lượng paper phải là bội số của 100 cổ phiếu")
    from broker.paper import PaperBroker

    try:
        result = PaperBroker().place_order(payload.symbol, payload.side, payload.quantity, payload.price)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    invalidate_snapshot()
    return result


@app.get("/api/user/positions")
def user_positions() -> dict[str, Any]:
    return {"items": _user_positions()}


@app.get("/api/user/history")
def user_history(limit: int = Query(default=100, ge=1, le=200)) -> dict[str, Any]:
    rows = _query(
        """
        SELECT id, symbol, side, quantity, price, old_avg_price, new_avg_price,
               realized_pnl, pnl_pct, trade_time, note
        FROM user_trade_history ORDER BY trade_time DESC, id DESC LIMIT %s
        """,
        (limit,),
        optional=True,
    )
    return {"items": rows}


@app.post("/api/user/buy")
def user_buy(payload: UserBuyRequest) -> dict[str, Any]:
    from data.storage import StorageEngine

    try:
        result = StorageEngine().execute_user_buy(payload.symbol, payload.quantity, payload.price, payload.fee_rate, payload.note)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    invalidate_snapshot()
    return result


@app.post("/api/user/sell")
def user_sell(payload: UserSellRequest) -> dict[str, Any]:
    from data.storage import StorageEngine

    try:
        result = StorageEngine().execute_user_sell(payload.symbol, payload.quantity, payload.price, payload.note)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not result.get("success", True):
        raise HTTPException(status_code=400, detail=result.get("error", "Không thể bán vị thế"))
    invalidate_snapshot()
    return result


@app.post("/api/user/adjust")
def user_adjust(payload: UserAdjustRequest) -> dict[str, Any]:
    from data.storage import StorageEngine

    try:
        result = StorageEngine().update_user_position_direct(payload.symbol, payload.quantity, payload.average_price, payload.note)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    invalidate_snapshot()
    return {"status": "ok", "result": result}


@app.get("/api/watchlist")
def watchlist(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=MAX_PAGE_SIZE),
    name: str = "Default",
) -> dict[str, Any]:
    rows = _query(
        "SELECT symbol, added_at, notes FROM watchlists WHERE watchlist_name = %s ORDER BY added_at DESC, symbol LIMIT %s OFFSET %s",
        (name, page_size, (page - 1) * page_size),
        optional=True,
    )
    count = _query("SELECT COUNT(*) AS total FROM watchlists WHERE watchlist_name = %s", (name,), optional=True)
    total = int(count[0]["total"]) if count else 0
    return {"name": name, "items": rows, "page": page, "page_size": page_size, "total": total, "pages": (total + page_size - 1) // page_size if total else 0}


@app.post("/api/watchlist")
def add_watchlist(payload: WatchlistRequest, name: str = "Default") -> dict[str, Any]:
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        _execute(
            """
            INSERT INTO watchlists (watchlist_name, symbol, added_at, notes)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (watchlist_name, symbol) DO UPDATE SET notes = EXCLUDED.notes
            """,
            (name, payload.symbol, now, payload.notes),
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "ok", "symbol": payload.symbol, "name": name}


@app.delete("/api/watchlist/{symbol}")
def remove_watchlist(symbol: str, name: str = "Default") -> dict[str, Any]:
    _execute("DELETE FROM watchlists WHERE watchlist_name = %s AND symbol = %s", (name, symbol.strip().upper()))
    return {"status": "ok", "symbol": symbol.strip().upper(), "name": name}


@app.get("/api/technical/{symbol}")
def technical(symbol: str) -> dict[str, Any]:
    clean = symbol.strip().upper()
    rows = _query(
        """
        SELECT symbol, exchange, close_price, price_change, avg_volume_20d, avg_value_20d,
               trend, rs_index, rsi, volume_ratio, breakout_status, rule_score, category,
               risk_level, positive_factors, risk_factors, news_sentiment, news_catalysts,
               data_timestamp
        FROM scan_results
        WHERE symbol = %s
        ORDER BY data_timestamp DESC NULLS LAST
        LIMIT 1
        """,
        (clean,),
        optional=True,
    )
    if not rows:
        raise HTTPException(status_code=404, detail=f"Chưa có dữ liệu đã lưu cho {clean}")
    return {"item": _rows_to_scan(rows)[0], "source": "PostgreSQL scan_results"}


@app.get("/api/models")
def models() -> dict[str, Any]:
    path = ROOT / "models" / "saved_models" / "registry.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        data = {}
    return {"items": list(data.values()) if isinstance(data, dict) else []}


@app.post("/api/backtest")
def run_backtest(payload: BacktestRequest) -> dict[str, Any]:
    """Run the expensive backtest only after an explicit user action."""
    try:
        from backtest.engine import BacktestEngine
        from data.providers.vnstock_provider import VnstockProvider
        from data.downloader import DataDownloader

        downloader = DataDownloader(provider=VnstockProvider(), use_cache=True)
        stock_dfs = downloader.fetch_universe_data()
        index_df = downloader.fetch_market_index()
        result = BacktestEngine(initial_capital=payload.capital).run_backtest(
            stock_dfs,
            index_df,
            holding_period=payload.holding_period,
            score_threshold=payload.score_threshold,
        )
        return {"metrics": result.get("metrics", {}), "trades": result.get("trades", [])[-100:]}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Backtest thất bại: {exc}") from exc


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")

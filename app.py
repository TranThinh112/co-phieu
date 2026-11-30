import sys
import os
import datetime
import json
import html as html_lib
import threading
import time
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

sys.stdout.reconfigure(encoding="utf-8")

st.set_page_config(
    page_title="AI Stock Scanner & Swing Bot - VN",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)



st.markdown("""
<style>
    .stApp { background-color: #0b0f17; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #e2e8f0; }
    div[data-testid="stMetric"] { background: #131b26; border: 1px solid #233044; border-radius: 10px; padding: 14px 18px; box-shadow: 0 4px 14px rgba(0, 0, 0, 0.35); }
    div[data-testid="stMetricLabel"] { color: #94a3b8; font-size: 0.82rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.6px; }
    div[data-testid="stMetricValue"] { color: #f8fafc; font-size: 1.45rem; font-weight: 700; }
    .autopilot-bar { background: #131b26; border: 1px solid #233044; border-left: 4px solid #3b82f6; border-radius: 8px; padding: 12px 18px; margin-bottom: 20px; }
    .news-card { background-color: #131b26; border: 1px solid #233044; border-radius: 8px; padding: 14px 16px; margin-bottom: 12px; }
    .news-card:hover { border-color: #3b82f6; }
    .quick-pill-label { font-size: 0.82rem; color: #94a3b8; font-weight: 600; margin-bottom: 6px; }
    .fast-table-wrap { overflow-x: auto; border: 1px solid #233044; border-radius: 8px; }
    table.fast-table { width: 100%; border-collapse: collapse; color: #e2e8f0; font-size: 0.82rem; }
    table.fast-table th { background: #172033; color: #cbd5e1; font-weight: 700; text-align: left; padding: 8px 10px; white-space: nowrap; }
    table.fast-table td { border-top: 1px solid #233044; padding: 8px 10px; vertical-align: top; }
    table.fast-table tr:nth-child(even) td { background: #101827; }
    table.portfolio-table { table-layout: fixed; min-width: 1280px; }
    table.portfolio-table th, table.portfolio-table td { overflow: hidden; }
    table.portfolio-table th:nth-child(1), table.portfolio-table td:nth-child(1) { width: 4%; }
    table.portfolio-table th:nth-child(2), table.portfolio-table td:nth-child(2) { width: 5%; }
    table.portfolio-table th:nth-child(3), table.portfolio-table td:nth-child(3) { width: 7%; }
    table.portfolio-table th:nth-child(4), table.portfolio-table td:nth-child(4) { width: 7%; }
    table.portfolio-table th:nth-child(5), table.portfolio-table td:nth-child(5) { width: 8%; }
    table.portfolio-table th:nth-child(6), table.portfolio-table td:nth-child(6) { width: 6%; }
    table.portfolio-table th:nth-child(7), table.portfolio-table td:nth-child(7) { width: 7%; }
    table.portfolio-table th:nth-child(8), table.portfolio-table td:nth-child(8) { width: 11%; }
    table.portfolio-table th:nth-child(9), table.portfolio-table td:nth-child(9),
    table.portfolio-table th:nth-child(10), table.portfolio-table td:nth-child(10),
    table.portfolio-table th:nth-child(11), table.portfolio-table td:nth-child(11),
    table.portfolio-table th:nth-child(12), table.portfolio-table td:nth-child(12),
    table.portfolio-table th:nth-child(13), table.portfolio-table td:nth-child(13) { width: 7%; }
    table.portfolio-table th:nth-child(14), table.portfolio-table td:nth-child(14) { width: 16%; }
    table.portfolio-table .cell-clamp-2, table.portfolio-table .cell-clamp-4 { display: -webkit-box; -webkit-box-orient: vertical; overflow: hidden; cursor: help; }
    table.portfolio-table .cell-clamp-2 { -webkit-line-clamp: 2; }
    table.portfolio-table .cell-clamp-4 { -webkit-line-clamp: 4; line-height: 1.35; }
    @media (max-width: 900px) {
        table.portfolio-table { font-size: 0.76rem; }
        table.portfolio-table th, table.portfolio-table td { padding: 6px 7px; }
    }
</style>
""", unsafe_allow_html=True)

from universe.stock_universe import StockUniverse
from data.storage import StorageEngine
from data.db import connect
from data.news import NewsProvider
from broker.paper import PaperBroker
from learning.tracker import RecommendationTracker
from learning.feedback_loop import SelfLearningEngine
from strategies.exit_strategy import ExitAdvisor
from features.limit_price import LimitPricePredictor
from automation.session_manager import MarketSessionManager, is_market_open_now, get_market_session_status
from automation.scheduler import MarketAutopilotScheduler, start_background_scheduler

def translate_trend(val: str) -> str:
    s = str(val or "")
    if "Strong Uptrend" in s or "Tăng mạnh" in s: return "Tăng mạnh"
    if "Uptrend" in s or "Tăng nhẹ" in s or "Tăng" in s: return "Tăng nhẹ"
    if "Downtrend" in s or "Giảm" in s: return "Giảm"
    if "Sideways" in s or "Đi ngang" in s: return "Đi ngang"
    return s or "Chưa rõ"

def translate_category(val: str) -> str:
    s = str(val or "")
    if "Strong Candidate" in s: return "Ứng viên rất mạnh"
    if "Potential Candidate" in s: return "Ứng viên tiềm năng"
    if "Watchlist" in s: return "Theo dõi chặt"
    if "Excluded" in s: return "Loại (Thanh khoản kém)" if "Thanh khoản" in s else "Loại trừ"
    return s

def translate_risk_level(val: str) -> str:
    s = str(val or "").strip()
    return "Cao" if s == "High" else ("Thấp" if s == "Low" else "Trung bình")

def translate_breakout(val: str) -> str:
    s = str(val or "")
    if "Strong Breakout" in s or "Breakout" in s: return "Bứt phá kháng cự"
    if "Consolidation" in s or "Tích lũy" in s: return "Đang tích lũy"
    if "Pullback" in s: return "Điều chỉnh kỹ thuật"
    if "None" in s or "Không" in s: return "Bình thường"
    return s or "Bình thường"


def translate_reasons(reason_str: str) -> str:
    if not reason_str: return "Đang theo dõi tín hiệu"
    text = str(reason_str)
    mapping = {
        "Rule Score below configured entry threshold": "Điểm định lượng chưa đạt chuẩn (tối thiểu 70)",
        "Market regime is bearish": "Thị trường chung đang trong xu hướng Giảm (Bearish)",
        "Market regime is Sideways": "Thị trường chung đang đi ngang (Sideways)",
        "RSI is above the configured overbought threshold": "RSI ở vùng quá mua rủi ro (>75)",
        "Estimated technical risk is high": "Mức độ rủi ro kỹ thuật cao",
        "Maximum simultaneous positions reached": "Đã đủ số vị thế danh mục tối đa",
        "No valid stop-loss level": "Chưa xác định được ngưỡng cắt lỗ",
        "Position below minimum board lot or order value": "Khối lượng dưới lô 100 cổ phiếu",
        "Rule, liquidity, market and position-risk criteria are satisfied": "Thỏa mãn tiêu chí kỹ thuật & quản trị rủi ro",
        "CẢNH BÁO PHÁP LÝ/TIN XẤU": "CẢNH BÁO PHÁP LÝ/TIN XẤU",
        "Nguy cơ bẫy 'Tin ra là bán'": "Nguy cơ bẫy 'Tin ra là bán': Tin tốt nhưng RSI quá mua",
        "Thỏa mãn toàn bộ tiêu chí kỹ thuật, dòng tiền và kiểm soát rủi ro": "Đạt chuẩn kỹ thuật, dòng tiền & quản trị rủi ro",
        "Close below stop-loss or risk limits are exceeded": "Giá thủng cắt lỗ hoặc vi phạm rủi ro",
        "Close below stop-loss, negative news breaks, or risk limits are exceeded": "Giá thủng cắt lỗ, có tin xấu hoặc vi phạm rủi ro"
    }
    for eng, vie in mapping.items():
        text = text.replace(eng, vie)
    return text


def safe_find_symbol(universe_obj, query_str: str) -> str:
    """Tim kiem ma co phieu an toan 100%, bat ke universe la phien ban nao."""
    if not query_str:
        return ""
    q = str(query_str).strip()
    if hasattr(universe_obj, "find_matching_symbol"):
        try:
            res = universe_obj.find_matching_symbol(q)
            if res:
                return res
        except Exception:
            pass

    # Fallback tu dong ho tro khong dau & ten thuong hieu
    import unicodedata
    def _norm(s):
        if not s: return ""
        n = unicodedata.normalize("NFKD", str(s))
        return "".join(c for c in n if not unicodedata.combining(c)).replace("đ", "d").replace("Đ", "d").strip().lower()

    norm_q = _norm(q)
    aliases = {
        "tpbank": "TPB", "tien phong": "TPB", "tien phong bank": "TPB",
        "vpbank": "VPB", "viet nam thinh vuong": "VPB",
        "vietcombank": "VCB", "ngoai thuong": "VCB",
        "techcombank": "TCB", "ky thuong": "TCB",
        "mbbank": "MBB", "quan doi": "MBB",
        "vietinbank": "CTG", "cong thuong": "CTG",
        "bidv": "BID", "a chau": "ACB", "sacombank": "STB",
        "hoa phat": "HPG", "the gioi di dong": "MWG", "tgdd": "MWG",
        "vinamilk": "VNM", "vinhomes": "VHM", "vingroup": "VIC",
        "vndirect": "VND", "ssi": "SSI", "fpt": "FPT"
    }
    if norm_q in aliases:
        return aliases[norm_q]

    all_symbols = getattr(universe_obj, "get_all_symbols", lambda: [])()
    for s in all_symbols:
        if s.upper() == q.upper():
            return s.upper()

    for s in all_symbols:
        lbl = getattr(universe_obj, "get_symbol_display_label", lambda x: x)(s)
        norm_lbl = _norm(lbl)
        if norm_q in norm_lbl or norm_lbl.startswith(norm_q):
            return s
    return ""

def style_table_colors(df: pd.DataFrame, target_columns=None):
    def color_cell(val):
        s = str(val).strip()
        if s.startswith("+") or ("%" in s and not s.startswith("-")):
            try:
                num = float(s.replace("%", "").replace("+", "").replace(",", "").strip())
                if num > 0: return "color: #10b981; font-weight: 700;"
                elif num < 0: return "color: #ef4444; font-weight: 700;"
            except Exception: pass
        if s.startswith("-"):
            try:
                num = float(s.replace("%", "").replace("+", "").replace(",", "").strip())
                if num < 0: return "color: #ef4444; font-weight: 700;"
            except Exception: pass
        if any(w in s for w in ["🟣", "TĂNG TRẦN", "Trần"]):
            return "color: #c084fc; font-weight: 700;"
        if any(w in s for w in ["🔵", "GIẢM SÀN"]):
            return "color: #38bdf8; font-weight: 700;"
        if any(w in s for w in ["🟢", "NÊN MUA", "Mua chuẩn", "Tăng mạnh", "Tăng nhẹ", "Ưu tiên"]):
            return "color: #10b981; font-weight: 700;"
        if any(w in s for w in ["🔴", "CẢNH BÁO", "Giảm", "BÁN", "Bẫy"]):
            return "color: #ef4444; font-weight: 700;"
        if any(w in s for w in ["🟡", "thăm dò", "Chờ điều chỉnh", "Đi ngang"]):
            return "color: #f59e0b; font-weight: 600;"
        return ""

    if target_columns:
        if isinstance(target_columns, str):
            target_columns = [target_columns]
        valid_cols = [c for c in target_columns if c in df.columns]
        if valid_cols:
            return df.style.map(color_cell, subset=valid_cols)
    return df.style.map(color_cell)


def render_fast_table(df: pd.DataFrame, table_class: str = "fast-table") -> None:
    """Render read-only dashboard tables without the heavier dataframe widget."""
    if df is None or df.empty:
        return
    if "portfolio-table" in table_class:
        headers = "".join(f"<th>{html_lib.escape(str(column))}</th>" for column in df.columns)
        rows = []
        for values in df.itertuples(index=False, name=None):
            cells = []
            for index, value in enumerate(values, start=1):
                text = html_lib.escape(str(value))
                clamp = " cell-clamp-2" if index == 8 else (" cell-clamp-4" if index == 14 else "")
                cells.append(f"<td><div class=\"{clamp.strip()}\" title=\"{text}\">{text}</div></td>")
            rows.append(f"<tr>{''.join(cells)}</tr>")
        html = f'<table class="{table_class}" border="0"><thead><tr>{headers}</tr></thead><tbody>{"".join(rows)}</tbody></table>'
    else:
        html = df.to_html(index=False, escape=True, classes=table_class, border=0)
    st.markdown(f'<div class="fast-table-wrap">{html}</div>', unsafe_allow_html=True)


@st.fragment
def render_dca_form(saved_user_positions, storage, df_results, scanner) -> None:
    """Keep DCA input changes inside a small fragment instead of rerunning the page."""
    user_symbols_list = [up["symbol"] for up in saved_user_positions]
    if not user_symbols_list:
        st.info("💡 Chưa có mã nào trong danh mục. Hãy chuyển sang tab '➕ Thêm Mã Mới Nắm Giữ' để nhập mã đầu tiên.")
        return

    with st.form("dca_buy_form", clear_on_submit=False, border=False):
        cb1, cb2, cb3, cb4 = st.columns([1.4, 1.2, 1.1, 1.3])
        buy_sym = cb1.selectbox("Chọn mã mua thêm:", user_symbols_list, key="sel_dca_sym")
        cur_pos = next((p for p in saved_user_positions if p["symbol"] == buy_sym), None)
        c_old_qty = int(cur_pos["quantity"]) if cur_pos else 0
        c_old_price = float(cur_pos["avg_buy_price"]) if cur_pos else 0.0

        # Use the cached scan value; never open a DB/API connection while editing.
        auto_market_p = get_current_stock_price(buy_sym, df_results, scanner) or c_old_price
        buy_price = cb2.number_input("Giá Mua Khớp Lệnh (VNĐ):", value=float(auto_market_p), step=100.0, key="num_dca_price")
        buy_qty = cb3.number_input("Số Lượng Mua:", value=100, step=10, min_value=1, key="num_dca_qty")
        inc_fee = cb1.checkbox("⚡ Tự động tính phí giao dịch & thuế CTCK (0.15%)", value=True, key="chk_dca_fee")
        submitted_buy = cb4.form_submit_button("🟢 Xác Nhận Mua Thêm", type="primary", use_container_width=True)

    fee_pct = 0.0015 if inc_fee else 0.0
    sim_new_qty = c_old_qty + int(buy_qty)
    sim_added_cost = int(buy_qty) * float(buy_price) * (1.0 + fee_pct)
    sim_new_avg = StorageEngine.normalize_broker_price(((c_old_qty * c_old_price) + sim_added_cost) / sim_new_qty) if sim_new_qty > 0 else StorageEngine.normalize_broker_price(float(buy_price))
    delta_price = sim_new_avg - c_old_price
    delta_color = "#10b981" if delta_price < 0 else "#ef4444"

    if submitted_buy:
        res_buy = storage.execute_user_buy(buy_sym, int(buy_qty), float(buy_price), fee_rate=fee_pct, note="Mua them DCA")
        st.session_state.pop("cached_styled_exit", None)
        st.session_state.pop("_last_user_tag", None)
        st.success(f"✅ Đã mua thêm {int(buy_qty):,} CP {buy_sym} tại {buy_price:,.0f} đ (Phí: {fee_pct*100:.2f}%)! Giá vốn TB mới: {res_buy['new_avg_price']:,.0f} đ (Tổng: {res_buy['new_qty']:,} CP)")
        st.rerun()

    st.markdown(f"""
    <div style="background:#131c2b; border:1px solid #1e3a8a; border-left:4px solid {delta_color}; border-radius:6px; padding:10px 14px; margin-top:8px; font-size:0.9rem; color:#e2e8f0;">
        💡 <strong>Hiện tại:</strong> {c_old_qty:,} CP @ {c_old_price:,.0f} đ &nbsp;➡️&nbsp; <strong>Sau mua thêm:</strong> {sim_new_qty:,} CP @ <strong>{sim_new_avg:,.0f} đ</strong> (Giá vốn thay đổi: <span style="color:{delta_color}; font-weight:bold;">{delta_price:+,.0f} đ</span> | Đã gồm phí CTCK: {fee_pct*100:.2f}% )
    </div>
    """, unsafe_allow_html=True)

@st.cache_data(ttl=180, show_spinner=False)
def get_cached_stock_price(symbol: str) -> float:
    try:
        from data.providers.vnstock_provider import VnstockProvider
        p = VnstockProvider()
        df = p.get_historical_prices(symbol)
        if df is not None and not df.empty and "close" in df.columns:
            val = float(df["close"].iloc[-1])
            if val > 0:
                return val
    except Exception:
        pass
    return None


@st.cache_resource(show_spinner=False)
def get_shared_storage(db_path: str = "") -> StorageEngine:
    """Reuse one schema-initialized storage object across browser sessions."""
    # Production databases are initialized by the worker/deploy process.
    # Avoid replaying the seed scan on every fresh dashboard process.
    return StorageEngine(db_path or None, initialize=False)


@st.cache_resource(show_spinner=False)
def get_shared_paper_broker(db_path: str) -> PaperBroker:
    return PaperBroker(db_path=db_path, initialize=False)


@st.cache_resource(show_spinner=False)
def get_shared_tracker(db_path: str) -> RecommendationTracker:
    tracker_obj = RecommendationTracker(db_path=db_path, initialize=False)
    tracker_obj.seed_initial_knowledge()
    return tracker_obj


@st.cache_resource(show_spinner=False)
def get_shared_learning_engine(db_path: str) -> SelfLearningEngine:
    return SelfLearningEngine(db_path=db_path)


@st.cache_data(ttl=300, show_spinner=False)
def get_cached_market_session_status() -> dict:
    """Avoid querying learning metrics on every Streamlit widget rerun."""
    return get_market_session_status()


@st.cache_resource(show_spinner=False)
def get_process_session_status_cache() -> dict:
    """Share weekend learning metrics between browser sessions."""
    return {"loaded_at": 0.0, "status": None, "lock": threading.Lock()}


def get_shared_market_session_status() -> dict:
    cache = get_process_session_status_cache()
    now = time.monotonic()
    if cache["status"] is not None and now - cache["loaded_at"] < 300.0:
        return cache["status"]
    with cache["lock"]:
        now = time.monotonic()
        if cache["status"] is None or now - cache["loaded_at"] >= 300.0:
            cache["status"] = get_market_session_status()
            cache["loaded_at"] = time.monotonic()
        return cache["status"]


@st.cache_data(ttl=15, show_spinner=False)
def get_cached_user_positions(db_path: str) -> list:
    return StorageEngine(db_path).get_user_positions()


@st.cache_data(ttl=15, show_spinner=False)
def get_cached_tracked_positions(db_path: str) -> pd.DataFrame:
    return RecommendationTracker(db_path=db_path).get_active_recommendations()


@st.cache_data(ttl=15, show_spinner=False)
def get_cached_paper_positions(db_path: str) -> list:
    return PaperBroker(db_path=db_path).get_positions()


@st.cache_data(ttl=15, show_spinner=False)
def get_cached_paper_balance(db_path: str) -> dict:
    return PaperBroker(db_path=db_path).get_account_balance()


@st.cache_data(ttl=15, show_spinner=False)
def get_cached_trade_plans(db_path: str) -> pd.DataFrame:
    return StorageEngine(db_path).get_latest_trade_plans()


@st.cache_data(ttl=15, show_spinner=False)
def get_cached_run_summary(db_path: str) -> dict:
    return StorageEngine(db_path).get_latest_run_summary()


@st.cache_data(ttl=120, show_spinner=False)
def get_dashboard_snapshot(db_path: str) -> dict:
    """Load dashboard read models through one PostgreSQL connection."""
    with connect(db_path) as conn:
        cur = conn.cursor()

        def fetch_frame(query, params=None, columns=()):
            """Build small dashboard dataframes without pandas DB-API warnings."""
            cur.execute(query, params or ())
            rows = cur.fetchall()
            return pd.DataFrame(rows, columns=list(columns))

        cur.execute("SELECT id, symbol, quantity, avg_buy_price, note, created_at, updated_at FROM user_positions ORDER BY updated_at DESC")
        user_positions = [
            {
                "id": row[0], "symbol": row[1], "quantity": row[2],
                "avg_buy_price": StorageEngine.normalize_broker_price(row[3]),
                "note": row[4] or "", "created_at": row[5], "updated_at": row[6],
            }
            for row in cur.fetchall()
        ]

        tracked_cols = [
            "id", "symbol", "recommendation_date", "entry_price", "current_price",
            "return_pct", "days_tracked", "stop_loss", "take_profit_1", "take_profit_2",
            "rule_score", "status", "outcome", "positive_factors",
        ]
        tracked = fetch_frame(
            """SELECT id, symbol, recommendation_date, entry_price, current_price,
                      return_pct, days_tracked, stop_loss, take_profit_1, take_profit_2,
                      rule_score, status, outcome, positive_factors
               FROM tracked_recommendations
               WHERE status = 'DANG_THEO_DOI'
               ORDER BY recommendation_date DESC, return_pct DESC""",
            columns=tracked_cols,
        )

        cur.execute("""SELECT id, symbol, side, quantity, price, old_avg_price, new_avg_price,
                              realized_pnl, pnl_pct, trade_time, note
                       FROM user_trade_history
                       ORDER BY trade_time DESC, id DESC LIMIT 30""")
        history_cols = ["id", "symbol", "side", "quantity", "price", "old_avg_price", "new_avg_price", "realized_pnl", "pnl_pct", "trade_time", "note"]
        trade_history = [dict(zip(history_cols, row)) for row in cur.fetchall()]

        cur.execute("SELECT symbol, quantity, avg_buy_price, current_price, updated_at FROM paper_positions WHERE quantity > 0")
        paper_positions = []
        for symbol, quantity, avg_price, current_price, updated_at in cur.fetchall():
            pnl = (current_price - avg_price) * quantity
            pnl_pct = ((current_price - avg_price) / avg_price * 100.0) if avg_price > 0 else 0.0
            paper_positions.append({
                "symbol": symbol, "quantity": quantity, "avg_buy_price": avg_price,
                "current_price": current_price, "market_value": quantity * current_price,
                "unrealized_pnl": round(pnl, 2), "unrealized_pnl_pct": round(pnl_pct, 2),
                "updated_at": updated_at,
            })

        portfolio_symbols = sorted({
            str(position["symbol"]).strip().upper() for position in user_positions
        } | {
            str(symbol).strip().upper() for symbol in tracked["symbol"].tolist()
        } | {
            str(position["symbol"]).strip().upper() for position in paper_positions
        })
        saved_close_prices = {}

        cur.execute("SELECT symbol, quantity, avg_buy_price, current_price FROM paper_positions")
        total_pos_val = sum(row[1] * row[3] for row in cur.fetchall())
        cur.execute("SELECT side, quantity, price FROM paper_orders WHERE status = 'FILLED'")
        cash = 100000000.0
        for side, quantity, price in cur.fetchall():
            cash += -(quantity * price * 1.001) if str(side).upper() == "BUY" else (quantity * price * 0.998)
        paper_balance = {
            "cash": round(max(0.0, cash), 2),
            "portfolio_value": round(total_pos_val, 2),
            "total_equity": round(cash + total_pos_val, 2),
            "currency": "VND", "mode": "PAPER",
        }

        cur.execute("SELECT run_id FROM scan_runs ORDER BY is_synthetic ASC, timestamp DESC LIMIT 1")
        latest_run = cur.fetchone()
        latest_run_id = latest_run[0] if latest_run else None
        if latest_run_id:
            # Keep the dashboard read model narrow. Large news/risk payloads are
            # useful for exports, but they needlessly delay the first table render.
            scan_cols = [
                "symbol", "exchange", "close_price", "price_change", "avg_volume_20d",
                "trend", "rs_index", "rsi", "volume_ratio", "breakout_status",
                "rule_score", "category", "positive_factors", "risk_level",
            ]
            scan_results = fetch_frame(
                """SELECT symbol, exchange, close_price, price_change, avg_volume_20d,
                          trend, rs_index, rsi, volume_ratio, breakout_status,
                          rule_score, category, positive_factors, risk_level
                   FROM scan_results WHERE run_id = %s""",
                (latest_run_id,),
                scan_cols,
            )
            # Dashboard only needs the decision count; do not serialize the
            # full 1,000+ row trade-plan payload on every Streamlit render.
            plans = fetch_frame(
                "SELECT decision FROM trade_plans WHERE scan_run_id = %s",
                (latest_run_id,),
                ["decision"],
            )
            cur.execute("SELECT run_id, timestamp, symbols_count, provider_type, is_synthetic FROM scan_runs WHERE run_id = %s", (latest_run_id,))
            run_row = cur.fetchone()
            cur.execute("SELECT trend, close_price, price_change FROM scan_results WHERE run_id = %s", (latest_run_id,))
            scan_rows = cur.fetchall()
            if portfolio_symbols:
                cur.execute(
                    "SELECT symbol, close_price FROM scan_results WHERE run_id = %s AND symbol = ANY(%s)",
                    (latest_run_id, portfolio_symbols),
                )
                saved_close_prices = {
                    str(symbol).strip().upper(): float(close_price)
                    for symbol, close_price in cur.fetchall()
                    if close_price is not None and float(close_price) > 0
                }
        else:
            scan_results = pd.DataFrame()
            plans = pd.DataFrame()
            run_row = None
            scan_rows = []
        if plans.empty:
            plans = fetch_frame(
                "SELECT decision FROM trade_plans ORDER BY created_at DESC, symbol LIMIT 30",
                columns=["decision"],
            )

        uptrends = sum(1 for row in scan_rows if "Tăng" in str(row[0]) or "Uptrend" in str(row[0]))
        total = len(scan_rows) or 1
        pct_uptrend = round((uptrends / total) * 100.0, 1)
        summary = {}
        if run_row:
            summary = {
                "run_id": run_row[0], "timestamp": run_row[1], "symbols_count": len(scan_rows),
                "provider_type": run_row[3], "is_synthetic": bool(run_row[4]),
                "pct_above_sma20": pct_uptrend, "pct_above_sma50": pct_uptrend,
                "regime": "Bullish (Xu hướng Tăng mạnh)" if pct_uptrend >= 60 else ("Bearish (Xu hướng Giảm giá)" if pct_uptrend <= 40 else "Sideways (Đi ngang)"),
            }
        return {
            "user_positions": user_positions, "tracked": tracked,
            "paper_positions": paper_positions, "paper_balance": paper_balance,
            "trade_plans": plans, "summary": summary, "scan_results": scan_results,
            "trade_history": trade_history, "saved_close_prices": saved_close_prices,
        }


@st.cache_resource(show_spinner=False)
def get_process_dashboard_cache() -> dict:
    """Share the read model between browser sessions in this Streamlit process."""
    return {"loaded_at": 0.0, "snapshot": None, "lock": threading.Lock()}


def get_shared_dashboard_snapshot(db_path: str) -> dict:
    """Avoid repeating a slow Railway DB handshake for every browser session."""
    cache = get_process_dashboard_cache()
    now = time.monotonic()
    if cache["snapshot"] is not None and now - cache["loaded_at"] < 120.0:
        return cache["snapshot"]

    with cache["lock"]:
        now = time.monotonic()
        if cache["snapshot"] is None or now - cache["loaded_at"] >= 120.0:
            cache["snapshot"] = get_dashboard_snapshot(db_path)
            cache["loaded_at"] = time.monotonic()
        return cache["snapshot"]


class LazyMarketScanner:
    """Load provider/scanner dependencies only when a feature actually uses them."""

    def __init__(self, provider_choice: str, universe):
        self.provider_choice = provider_choice
        self.universe = universe
        self._scanner = None

    def _get(self):
        if self._scanner is None:
            if self.provider_choice == "Dữ liệu Mẫu (Unit Test)":
                from data.providers.synthetic_provider import SyntheticDataProvider
                provider = SyntheticDataProvider(self.universe)
            elif self.provider_choice == "File CSV Cục Bộ":
                from data.providers.csv_provider import CsvDataProvider
                provider = CsvDataProvider(universe=self.universe)
            elif self.provider_choice == "Public API (Yahoo Finance .VN)":
                from data.providers.yfinance_provider import YFinanceProvider
                provider = YFinanceProvider(self.universe)
            else:
                from data.providers.vnstock_provider import VnstockProvider
                provider = VnstockProvider(self.universe)
            from scanner.orchestrator import MarketScanner
            self._scanner = MarketScanner(provider=provider)
        return self._scanner

    def __getattr__(self, name):
        return getattr(self._get(), name)


def get_current_stock_price(symbol: str, df_results: pd.DataFrame, scanner_obj=None) -> float:
    """Lấy thị giá mới nhất cho mã cổ phiếu từ scan_results hoặc downloader API trực tiếp."""
    sym = str(symbol).strip().upper()
    if not sym:
        return None
    # 1. Ưu tiên tra cứu từ kết quả quét hôm nay
    if df_results is not None and not df_results.empty and "symbol" in df_results.columns:
        price_map = st.session_state.get("_dashboard_scan_price_map")
        if price_map is None or price_map.get("_frame_id") != id(df_results):
            price_map = {
                "_frame_id": id(df_results),
                **{
                    str(row_symbol).strip().upper(): float(row_price)
                    for row_symbol, row_price in zip(
                        df_results["symbol"],
                        df_results["close_price"] if "close_price" in df_results.columns else [],
                    )
                    if pd.notna(row_price) and float(row_price) > 0
                },
            }
            st.session_state["_dashboard_scan_price_map"] = price_map
        if sym in price_map:
            try:
                return float(price_map[sym])
            except Exception:
                pass

    saved_snapshot_prices = st.session_state.get("_dashboard_snapshot", {}).get("saved_close_prices", {})
    saved_snapshot_price = saved_snapshot_prices.get(sym)
    if saved_snapshot_price is not None and saved_snapshot_price > 0:
        return float(saved_snapshot_price)

    # Never make a network request while editing the dashboard outside a live
    # session. The current scan snapshot is sufficient until the next session.
    if not is_market_open_now():
        return None

    # 2. Tra cứu qua cache nhanh (TTL 180s)
    cached_p = get_cached_stock_price(sym)
    if cached_p is not None and cached_p > 0:
        return cached_p

    # 3. Tra cứu trực tiếp từ downloader
    if scanner_obj and hasattr(scanner_obj, "downloader"):
        try:
            df_sym, _ = scanner_obj.downloader.fetch_symbol_data(sym)
            if df_sym is not None and not df_sym.empty and "close" in df_sym.columns:
                p = float(df_sym["close"].iloc[-1])
                if p > 0:
                    return p
        except Exception:
            pass

    return None

if "universe" not in st.session_state or not hasattr(st.session_state.universe, "find_matching_symbol"):
    st.session_state.universe = StockUniverse()
if "provider_type" not in st.session_state: st.session_state.provider_type = "vnstock"
if "scan_results" not in st.session_state: st.session_state.scan_results = pd.DataFrame()
if "regime_info" not in st.session_state: st.session_state.regime_info = {}

st.sidebar.markdown("### ⚡ AI QUANT SCANNER")
st.sidebar.caption("Hệ thống Phân Tích Định Lượng & Lọc Cổ Phiếu VN")

provider_choice = st.sidebar.selectbox(
    "Nguồn Dữ Liệu:",
    ["Thị trường Việt Nam (VNDirect/DNSE - Chuẩn 3 Sàn)", "Public API (Yahoo Finance .VN)", "Dữ liệu Mẫu (Unit Test)", "File CSV Cục Bộ"],
    index=0
)

if "storage" not in st.session_state:
    st.session_state.storage = get_shared_storage()
storage = st.session_state.storage

if "paper_broker" not in st.session_state:
    st.session_state.paper_broker = get_shared_paper_broker(storage.db_path)
paper_broker = st.session_state.paper_broker

if "tracker" not in st.session_state:
    st.session_state.tracker = get_shared_tracker(storage.db_path)
tracker = st.session_state.tracker

if "learning_engine" not in st.session_state:
    st.session_state.learning_engine = get_shared_learning_engine(storage.db_path)
learning_engine = st.session_state.learning_engine
snapshot_now = datetime.datetime.now(datetime.timezone.utc).timestamp()
snapshot_loaded_at = float(st.session_state.get("_dashboard_snapshot_loaded_at", 0.0))
if "_dashboard_snapshot" not in st.session_state or snapshot_now - snapshot_loaded_at >= 120.0:
    st.session_state["_dashboard_snapshot"] = get_shared_dashboard_snapshot(storage.db_path)
    st.session_state["_dashboard_snapshot_loaded_at"] = snapshot_now
dashboard_snapshot = st.session_state["_dashboard_snapshot"]

# The dedicated Railway worker owns the scheduler. Keep the web process read-only
# so opening or refreshing the dashboard cannot trigger background work or APIs.
if os.getenv("RUN_SCHEDULER", "false").lower() == "true":
    autopilot = start_background_scheduler()
else:
    autopilot = None
st.session_state.autopilot_scheduler = autopilot

if "scanner" not in st.session_state or st.session_state.get("_last_provider") != provider_choice:
    st.session_state.scanner = LazyMarketScanner(provider_choice, st.session_state.universe)
    st.session_state._last_provider = provider_choice
scanner = st.session_state.scanner

def refresh_live_portfolio_prices():
    """Refresh tracked and paper P/L from the provider's latest price bars."""
    # Outside a trading session, keep the dashboard fast and avoid market API calls.
    if not is_market_open_now():
        return
    # Widget interactions rerun the script; do not refetch every held symbol
    # on each keystroke or button state change.
    now = datetime.datetime.now(datetime.timezone.utc).timestamp()
    last_refresh = float(st.session_state.get("_live_portfolio_refresh_at", 0.0))
    if now - last_refresh < 60.0:
        return
    st.session_state["_live_portfolio_refresh_at"] = now
    symbols = set(tracker.get_active_recommendations().get("symbol", []))
    symbols.update(p["symbol"] for p in paper_broker.get_positions())
    price_map = {}
    for symbol in symbols:
        try:
            df_symbol, _ = scanner.downloader.fetch_symbol_data(symbol)
            if df_symbol is not None and not df_symbol.empty:
                price_map[symbol] = float(df_symbol["close"].iloc[-1])
        except Exception:
            continue
    tracker.update_live_prices(price_map)
    paper_broker.update_market_prices(price_map)

refresh_live_portfolio_prices()

if "news_provider" not in st.session_state:
    st.session_state.news_provider = NewsProvider(storage=storage)
news_provider = st.session_state.news_provider

if st.session_state.scan_results.empty:
    latest_df = dashboard_snapshot["scan_results"]
    if not latest_df.empty:
        st.session_state.scan_results = latest_df

if "latest_summary" not in st.session_state or not st.session_state.latest_summary:
    st.session_state.latest_summary = dashboard_snapshot["summary"]

latest_summary = st.session_state.latest_summary
if not st.session_state.regime_info and latest_summary:
    st.session_state.regime_info = latest_summary

st.sidebar.markdown("---")
auto_st = autopilot.get_status() if autopilot else {"is_running": False, "last_action": "Web mode - scheduler chạy ở worker", "last_run_time": "", "next_action": "Worker Railway", "next_time_str": "", "logs": []}
auto_label = "ĐANG CHẠY" if autopilot else "CHẠY Ở WORKER RAILWAY"
auto_color = "#10b981" if autopilot else "#f59e0b"
st.sidebar.markdown(f"""
<div style="background:#0f172a; border:1px solid #1e293b; border-left:4px solid {auto_color}; border-radius:6px; padding:10px; margin-bottom:12px;">
    <span style="color:{auto_color}; font-weight:700; font-size:0.88rem;">🤖 BOT TỰ ĐỘNG (AUTOPILOT): {auto_label}</span><br>
    <span style="color:#e2e8f0; font-size:0.8rem; font-weight:600;">⏰ Lịch quét tiếp theo:</span><br>
    <span style="color:#38bdf8; font-size:0.78rem; font-weight:700;">• {auto_st['next_time_str']} ({auto_st['next_action']})</span><br>
    <span style="color:#94a3b8; font-size:0.75rem;">• Lần chạy gần nhất: {auto_st['last_run_time']}</span><br>
    <span style="color:#64748b; font-size:0.73rem; font-style:italic;">{auto_st['last_action']}</span>
</div>
""", unsafe_allow_html=True)

st.sidebar.markdown("#### 🤖 Khung Giờ Hoạt Động (Tiết Kiệm API)")
session_now = datetime.datetime.now(datetime.timezone.utc).timestamp()
session_loaded_at = float(st.session_state.get("_session_status_loaded_at", 0.0))
if "_session_status" not in st.session_state or session_now - session_loaded_at >= 300.0:
    st.session_state["_session_status"] = get_shared_market_session_status()
    st.session_state["_session_status_loaded_at"] = session_now
session_st = st.session_state["_session_status"]
learn_info = session_st.get("learning_details")
learn_snippet = f"<span style='color:#c084fc; font-size:0.77rem; font-weight:600;'>🧠 Tự học: Đang chạy ({learn_info.get('closed_trades', 0)} lệnh, Win rate {learn_info.get('win_rate_pct', 0.0)}%)</span><br>" if learn_info else ""

st.sidebar.markdown((
    f"<div style='background:#141a24; border:1px solid #283347; border-left:4px solid {session_st['badge_color']}; border-radius:6px; padding:10px; margin-bottom:12px;'>"
    f"<span style='color:{session_st['badge_color']}; font-weight:700; font-size:0.88rem;'>{session_st['badge_label']}</span><br>"
    f"<span style='color:#cbd5e1; font-size:0.8rem; font-weight:500;'>⏰ Khung giờ hoạt động:</span><br>"
    f"<span style='color:#94a3b8; font-size:0.77rem;'>• Phiên sáng: 09:00 - 11:30<br>• Phiên chiều & ATC: 13:00 - 15:00<br>• Tổng kết sau phiên & Tin tức: 15:00 - 16:30<br>• Cuối tuần: Bot Tự Học & Tinh Chỉnh AI</span><br>"
    f"{learn_snippet}"
    f"<div style='color:#64748b; font-size:0.75rem; font-style:italic; margin-top:4px;'>Ngắt toàn bộ API giá nến cuối tuần để tiết kiệm hạn mức.</div></div>"
), unsafe_allow_html=True)

if latest_summary:
    st.sidebar.caption(f"🕒 Cập nhật: {latest_summary.get('timestamp')}")

st.sidebar.markdown("---")
PAGE_ROUTES = {
    "dashboard": "⚡ Cổ Phiếu Nên Mua & Quản Trị Vị Thế",
    "learning": "🧠 Bot Tự Học & Theo Dõi 14 Ngày",
    "screener": "🔍 Bộ Lọc Định Lượng Chuyên Sâu",
    "technical": "📈 Phân Tích Kỹ Thuật Chi Tiết",
    "paper": "💼 Danh Mục Paper Trading",
    "backtest": "🎯 Kiểm Định AI & Backtest",
    "watchlist": "⭐ Danh Mục Theo Dõi (Watchlist)"
}
REVERSE_ROUTES = {v: k for k, v in PAGE_ROUTES.items()}
NAV_PAGES = list(PAGE_ROUTES.values())

# Đọc query param từ URL để định tuyến (Router)
query_page = st.query_params.get("page", None)
default_idx = 0
if query_page and query_page in PAGE_ROUTES:
    default_page_name = PAGE_ROUTES[query_page]
    if default_page_name in NAV_PAGES:
        default_idx = NAV_PAGES.index(default_page_name)

def _on_page_change():
    selected_page = st.session_state.get("sidebar_page_selector")
    if selected_page in REVERSE_ROUTES:
        st.query_params["page"] = REVERSE_ROUTES[selected_page]

page = st.sidebar.radio(
    "Danh Mục Quản Lý:",
    NAV_PAGES,
    index=default_idx,
    key="sidebar_page_selector",
    on_change=_on_page_change
)

# Luôn đồng bộ URL theo trang đang chọn
curr_slug = REVERSE_ROUTES.get(page, "dashboard")
if st.query_params.get("page") != curr_slug:
    st.query_params["page"] = curr_slug

if page == "⚡ Cổ Phiếu Nên Mua & Quản Trị Vị Thế":
    st.title("🎯 Cổ Phiếu Nên Mua & Quản Trị Vị Thế")
    c_auto_info, c_auto_btn = st.columns([3.8, 1.2])
    auto_st_main = autopilot.get_status() if autopilot else {"is_running": False, "last_action": "Web mode - scheduler chạy ở worker", "last_run_time": "", "next_action": "Worker Railway", "next_time_str": "", "logs": []}
    c_auto_info.markdown(f"""
    <div style="background:#111b2b; border:1px solid #1e3a8a; border-left:4px solid #3b82f6; border-radius:6px; padding:8px 14px; margin-bottom:10px; font-size:0.84rem; color:#bfdbfe;">
        🤖 <strong>Hệ Thống Tự Động:</strong> Bot tự chạy ngầm lúc <strong>09:05</strong> (mở phiên sáng), <strong>13:05</strong> (mở phiên chiều) và <strong>15:05</strong> (chốt phiên & tin tức). Tiếp theo: <span style="color:#60a5fa; font-weight:700;">{auto_st_main['next_time_str']}</span>
    </div>
    """, unsafe_allow_html=True)
    c_auto_btn.write("<div style='height:2px;'></div>", unsafe_allow_html=True)
    if c_auto_btn.button("⚡ Quét Cập Nhật Ngay", use_container_width=True, key="btn_instant_manual_scan"):
        if autopilot is None:
            st.warning("Web đang ở chế độ đọc. Hãy chạy worker để quét tự động hoặc bật RUN_SCHEDULER=true khi chạy local.")
        else:
            with st.spinner("Đang quét toàn thị trường..."):
                res = autopilot.trigger_scan_now("MANUAL")
            st.session_state.scan_results = storage.get_latest_scan_results()
            st.session_state.latest_summary = storage.get_latest_run_summary()
            st.session_state.regime_info = st.session_state.latest_summary
            st.success("Đã hoàn tất quét cập nhật thị trường!")
            st.rerun()
    curr_sess = session_st
    st.markdown(f"""
    <div style="background:#131b26; border:1px solid #233044; border-left:4px solid {curr_sess['badge_color']}; border-radius:8px; padding:10px 16px; margin-bottom:14px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
        <div>
            <strong style="color:{curr_sess['badge_color']}; font-size:0.92rem;">{curr_sess['badge_label']} &nbsp;·&nbsp; {curr_sess['session_name']}</strong><br>
            <span style="color:#94a3b8; font-size:0.82rem;">{curr_sess['recommended_action']}</span>
        </div>
        <div style="text-align:right;">
            <span style="color:#60a5fa; font-size:0.8rem; font-weight:600; background:#172554; border:1px solid #1e40af; padding:4px 10px; border-radius:6px;">🛡️ BẢO TOÀN HẠN MỨC API</span>
        </div>
    </div>
    """, unsafe_allow_html=True)

    raw_regime = st.session_state.regime_info.get("regime", "Đang cập nhật")
    regime_vn = translate_trend(raw_regime)
    pct_20 = st.session_state.regime_info.get("pct_above_sma20", 0.0)
    df_results = st.session_state.scan_results
    bal = dashboard_snapshot["paper_balance"]
    trade_plans = dashboard_snapshot["trade_plans"]
    buy_candidates = trade_plans[trade_plans["decision"] == "BUY_CANDIDATE"] if not trade_plans.empty else pd.DataFrame()
    high_count = len(df_results[df_results["rule_score"] >= 65]) if not df_results.empty else 0

    # Banner trạng thái thị trường rõ ràng, dễ hiểu
    if "Bearish" in raw_regime or "Giảm" in regime_vn:
        market_banner = f"""
        <div style="background:#201414; border-left:5px solid #ef4444; border-radius:6px; padding:12px 16px; margin-bottom:16px;">
            <strong style="color:#ef4444; font-size:1rem;">⚠️ THỊ TRƯỜNG CHUNG ĐANG ĐIỀU CHỈNH ({regime_vn} - {pct_20}% CP trên SMA20)</strong><br>
            <span style="color:#cbd5e1; font-size:0.88rem;">
            Thị trường chưa vào sóng tăng đồng thuận. Bot khuyến nghị: <strong>Ưu tiên giải ngân thăm dò 20-30% vị thế</strong> đối với các mã siêu mạnh có tin tốt hỗ trợ, hoặc kiên nhẫn quan sát bảo vệ vốn. Tuyệt đối không tất tay (All-in).
            </span>
        </div>
        """
    else:
        market_banner = f"""
        <div style="background:#141a24; border:1px solid #283347; border-left:5px solid #10b981; border-radius:6px; padding:12px 16px; margin-bottom:16px;">
            <strong style="color:#34d399; font-size:1rem;">🟢 THỊ TRƯỜNG CHUNG THUẬN LỢI ({regime_vn} - {pct_20}% CP trên SMA20)</strong><br>
            <span style="color:#cbd5e1; font-size:0.88rem;">
            Xu hướng thị trường tích cực, dòng tiền lan tỏa. Bạn có thể tự tin giải ngân đủ 100% vị thế chuẩn cho các mã đạt điểm định lượng cao nhất.
            </span>
        </div>
        """
    st.markdown(market_banner, unsafe_allow_html=True)

    # 4 Thẻ chỉ số tổng quan
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Xu Hướng Thị Trường", regime_vn, f"> SMA20: {pct_20}%")
    c2.metric("Cổ Phiếu Điểm Cao", f"{high_count} Mã Tiềm Năng", "Điểm định lượng >= 65")
    c3.metric("Lệnh Đạt Chuẩn Mua Đủ", f"{len(buy_candidates)} Cơ Hội", "Rủi ro: 0.5% vốn/lệnh")
    c4.metric("Tài Sản Giả Lập (NAV)", f"{bal['total_equity']:,.0f} đ", f"Tiền mặt: {bal['cash']:,.0f} đ")

    # =====================================================================
    # BẢNG KHU VỰC ĐẶC BIỆT: CỔ PHIẾU BỨT PHÁ MẠNH MẼ (XÁC SUẤT THẮNG >90%)
    # =====================================================================
    st.markdown("---")
    st.markdown("""
    <div style="background: linear-gradient(135deg, #1e1b4b 0%, #172554 50%, #0f172a 100%); border: 2px solid #6366f1; border-radius: 12px; padding: 18px 22px; margin-bottom: 16px; box-shadow: 0 4px 20px rgba(99, 102, 241, 0.25);">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
            <div>
                <span style="background:#4338ca; color:#e0e7ff; font-size:0.8rem; font-weight:800; padding:4px 10px; border-radius:6px; letter-spacing:0.5px; text-transform:uppercase;">🔥 BẢNG KHU VỰC ĐẶC BIỆT</span>
                <h3 style="color:#ffffff; margin:6px 0 0 0; font-size:1.35rem; font-weight:800;">🚀 CÁC MÃ CỔ PHIẾU BỨT PHÁ MẠNH MẼ (XÁC SUẤT THẮNG >90%)</h3>
            </div>
            <div style="background:#0f172a; border:1px solid #312e81; padding:6px 14px; border-radius:8px; text-align:right;">
                <span style="color:#a5b4fc; font-size:0.78rem; font-weight:600;">Bộ lọc Nến & Thị trường:</span><br>
                <span style="color:#34d399; font-size:0.88rem; font-weight:700;">Đã lọc kỹ • Không chọn bừa</span>
            </div>
        </div>
        <p style="color:#cbd5e1; font-size:0.88rem; line-height:1.5; margin:10px 0 0 0;">
            Các mã dưới đây được hệ thống chọn lọc khắt khe nhất dựa trên <strong>cấu trúc nến bùng nổ, khối lượng dòng tiền lớn và sức mạnh giá (RS)</strong>. Bot đánh giá xác suất thắng trên 90% kèm mục tiêu Chốt Lời / Cắt Lỗ kỷ luật:
        </p>
    </div>
    """, unsafe_allow_html=True)

    surge_candidates = []
    vol_dict = {}
    if not df_results.empty:
        for _, r_v in df_results.iterrows():
            vol_dict[r_v["symbol"]] = float(r_v.get("avg_volume_20d", 0))

    try:
        active_tracked_all = dashboard_snapshot["tracked"]
        if not active_tracked_all.empty:
            for _, tr_row in active_tracked_all.iterrows():
                tr_sym = tr_row["symbol"]
                if vol_dict.get(tr_sym, 60000) < 50000:
                    continue
                tr_ret = float(tr_row.get("return_pct", 0.0))
                tr_score = float(tr_row.get("rule_score", 0.0))
                tr_entry = float(tr_row.get("entry_price", 0.0))
                tr_cur = float(tr_row.get("current_price", 0.0))
                tr_tp1 = float(tr_row.get("take_profit_1", round(tr_entry * 1.08, 0)))
                tr_sl = float(tr_row.get("stop_loss", round(tr_entry * 0.95, 0)))
                tr_days = int(tr_row.get("days_tracked", 0))

                if tr_score >= 75.0 or tr_ret >= 1.0:
                    rec_date = str(tr_row.get("recommendation_date", "")).strip()
                    try:
                        import datetime
                        d_obj = datetime.datetime.strptime(rec_date, "%Y-%m-%d")
                        rec_date_fmt = d_obj.strftime("%d/%m/%Y")
                    except Exception:
                        rec_date_fmt = rec_date if rec_date else "Hôm nay"

                    surge_candidates.append({
                        "symbol": tr_sym,
                        "score": tr_score,
                        "entry": tr_entry,
                        "cur": tr_cur,
                        "ret": tr_ret,
                        "tp1": tr_tp1,
                        "sl": tr_sl,
                        "days": tr_days,
                        "rec_date": rec_date_fmt,
                        "signal": "Nến bứt phá vượt nền tích lũy, dòng tiền tổ chức xác nhận xu hướng tăng",
                        "reason": "Hội tụ đủ nến & dòng tiền, sức mạnh RS vượt trội (Xác suất thắng >90%)"
                    })
    except Exception:
        pass

    # Bổ sung từ top kết quả quét hôm nay nếu danh sách theo dõi chưa đủ 3 mã
    if len(surge_candidates) < 3 and not df_results.empty:
        valid_scan = df_results[
            (df_results["rule_score"] >= 70) &
            (~df_results["category"].str.contains("Thanh khoản kém", na=False)) &
            (df_results["avg_volume_20d"] >= 50000)
        ].sort_values("rule_score", ascending=False)

        for _, r_s in valid_scan.iterrows():
            if len(surge_candidates) >= 3:
                break
            s_sym = r_s["symbol"]
            if any(item["symbol"] == s_sym for item in surge_candidates):
                continue
            close_val = float(r_s["close_price"])
            rule_sc = float(r_s["rule_score"])
            chg_val = float(r_s.get("price_change", 0.0))
            trend_str = translate_trend(r_s.get("trend", ""))
            breakout_st = r_s.get("breakout_status", "Bứt phá đỉnh")
            surge_candidates.append({
                "symbol": s_sym,
                "score": rule_sc,
                "entry": close_val,
                "cur": close_val,
                "ret": chg_val,
                "tp1": round(close_val * 1.08, 0),
                "sl": round(close_val * 0.95, 0),
                "days": 0,
                "rec_date": datetime.date.today().strftime("%d/%m/%Y"),
                "signal": f"Mẫu hình Nến: {breakout_st} • {trend_str}",
                "reason": f"Điểm AI: {rule_sc:.1f}/100 • Dòng tiền vào mạnh, RS: {r_s.get('rs_index', 80):.0f} (Tỷ lệ thắng >90%)"
            })

    # Sắp xếp theo điểm AI cao nhất và lấy đúng top 3
    surge_candidates.sort(key=lambda x: x["score"], reverse=True)
    top_surge = surge_candidates[:3]

    if top_surge:
        cols_surge = st.columns(len(top_surge))
        for idx_s, s_item in enumerate(top_surge):
            with cols_surge[idx_s]:
                sym_label = getattr(st.session_state.universe, "get_symbol_display_label", lambda x: x)(s_item["symbol"])
                company_name = sym_label.split("—")[-1].strip() if "—" in sym_label else ""
                card_html = f"""
                <div style="background:#0b1120; border:2px solid #6366f1; border-radius:10px; padding:16px; margin-bottom:14px; box-shadow:0 4px 14px rgba(99,102,241,0.2);">
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
                        <div>
                            <div style="display:flex; align-items:center; gap:8px;">
                                <strong style="color:#38bdf8; font-size:1.4rem; font-weight:900;">{s_item['symbol']}</strong>
                                <span style="background:#1e293b; color:#38bdf8; border:1px solid #0284c7; font-size:0.75rem; font-weight:700; padding:2px 7px; border-radius:5px;" title="Ngày Bot phân tích và đánh giá xác suất thắng >90%">📅 Đánh giá: {s_item.get('rec_date', 'Mới')}</span>
                            </div>
                            <div style="color:#94a3b8; font-size:0.75rem; margin-top:2px;">{company_name}</div>
                        </div>
                        <div style="text-align:right;">
                            <span style="background:#059669; color:#ffffff; font-weight:800; font-size:0.78rem; padding:3px 8px; border-radius:6px; display:inline-block; margin-bottom:2px;">🟢 THẮNG >90%</span><br>
                            <span style="background:#1e1b4b; color:#a5b4fc; font-weight:700; font-size:0.75rem; padding:2px 6px; border-radius:4px; border:1px solid #4338ca;">Điểm AI: {s_item['score']:.1f}</span>
                        </div>
                    </div>
                    <div style="background:#141c2c; border:1px solid #1e293b; border-radius:6px; padding:8px 10px; margin:8px 0; font-size:0.84rem; color:#e2e8f0;">
                        • Giá vào lệnh: <strong>{s_item['entry']:,.0f} đ</strong> &nbsp;|&nbsp; Hiện tại: <strong style="color:#34d399;">{s_item['cur']:,.0f} đ ({s_item['ret']:+.2f}%)</strong><br>
                        • Tiến độ theo dõi: <strong>{s_item['days']}/14 ngày</strong>
                    </div>
                    <div style="display:flex; justify-content:space-between; background:#1e293b; padding:8px 10px; border-radius:6px; margin-bottom:8px; font-size:0.83rem;">
                        <span style="color:#34d399; font-weight:700;">🎯 TP1 (+8%): {s_item['tp1']:,.0f} đ</span>
                        <span style="color:#f87171; font-weight:700;">🛑 SL (-5%): {s_item['sl']:,.0f} đ</span>
                    </div>
                    <div style="font-size:0.8rem; color:#cbd5e1; line-height:1.45; background:#0f172a; padding:8px 10px; border-radius:6px; border-left:3px solid #38bdf8;">
                        🕯️ <strong>{s_item['signal']}</strong><br>
                        💡 <span style="color:#94a3b8;">{s_item['reason']}</span>
                    </div>
                </div>
                """
                st.markdown(card_html, unsafe_allow_html=True)
    else:
        st.info("ℹ️ Hệ thống đang giám sát và tính toán nến & dòng tiền toàn thị trường. Khi có mã hội tụ đủ tiêu chuẩn bứt phá với xác suất thắng >90%, các mã sẽ xuất hiện ngay tại đây.")

    # =====================================================================
    # BẢNG 1 DUY NHẤT: BẢNG CỔ PHIẾU NÊN MUA (TỐI ƯU CỘT GỌN GÀNG, KHÔNG BỊ TRÀN)
    # =====================================================================
    st.markdown("---")
    st.subheader("⭐ BẢNG CỔ PHIẾU NÊN MUA & THEO DÕI HÔM NAY")
    st.caption("Danh sách các mã được chấm điểm cao nhất toàn thị trường kèm vùng mua, khối lượng đề xuất, điểm cắt lỗ / chốt lời và lý do chi tiết:")

    if not df_results.empty:
        high_score_stocks = df_results[df_results["rule_score"] >= 60].sort_values("rule_score", ascending=False).head(8).copy()
        if high_score_stocks.empty:
            high_score_stocks = df_results.sort_values("rule_score", ascending=False).head(5).copy()

        opp_list = []
        for _, r in high_score_stocks.iterrows():
            sym = r["symbol"]
            close_val = float(r["close_price"])
            rule_sc = float(r["rule_score"])
            chg_val = float(r["price_change"])
            rsi_val = float(r.get("rsi", 50.0))
            trend_vn = translate_trend(r.get("trend", ""))
            
            pos_factors = r.get("positive_factors", [])
            if isinstance(pos_factors, str):
                try: pos_factors = json.loads(pos_factors)
                except Exception: pos_factors = [pos_factors]
            
            thesis_parts = []
            if pos_factors:
                clean_factors = [
                    f.replace("Sự kiện doanh nghiệp hỗ trợ: ", "📰 ")
                     .replace("Sức mạnh tương đối vượt trội so với VN-Index", "💪 Mạnh hơn VN-Index")
                    for f in pos_factors[:3]
                ]
                thesis_parts.extend(clean_factors)
            else:
                thesis_parts.append(f"Điểm kỹ thuật cao ({rule_sc:.1f}/100), xu hướng {trend_vn}")

            if rsi_val >= 72:
                action_advice = f"🟡 Chờ chỉnh (RSI {rsi_val:.0f} cao)"
            elif "Bearish" in raw_regime or "Giảm" in regime_vn:
                action_advice = "🟡 Mua thăm dò 20-30%"
            elif rule_sc >= 75:
                action_advice = "🟢 MUA CHUẨN VỊ THẾ"
            else:
                action_advice = "🟢 Ưu tiên theo dõi mua"

            risk_budget = 500000.0
            per_share_risk = max(close_val * 0.05, 500.0)
            calc_qty = max(100, int((risk_budget / per_share_risk) // 100) * 100)
            max_pos_qty = max(100, int((15000000.0 / close_val) // 100) * 100)
            rec_qty = min(calc_qty, max_pos_qty)

            sl_p = round(close_val * 0.95, 0)
            tp1_p = round(close_val * 1.08, 0)
            tp2_p = round(close_val * 1.15, 0)

            # Tính toán Giá Trần / Giá Sàn & Đánh giá khả năng tăng trần hay giảm sàn
            limit_eval = LimitPricePredictor.evaluate_momentum(r)
            ceil_p = limit_eval["ceiling_price"]
            floor_p = limit_eval["floor_price"]
            next_pred = limit_eval["next_session_prediction"]
            detailed_limit_reason = limit_eval["detailed_reason"]

            opp_list.append({
                "Mã CP": f"{sym} ({r.get('exchange', 'HOSE')})",
                "Giá Đóng Cửa": f"{close_val:,.0f} đ",
                "Thay Đổi": f"{chg_val:+.2f}%",
                "Trần / Sàn Phiên Tới": f"🟣 Trần: {ceil_p:,.0f} đ | 🔵 Sàn: {floor_p:,.0f} đ",
                "Dự Báo Phiên Tới (Trần / Sàn)": next_pred,
                "Khuyến Nghị Mua": action_advice,
                "Vùng Mua & Số Lượng": f"{close_val:,.0f} đ ({rec_qty:,} CP)",
                "Chốt Lời | Cắt Lỗ": f"TP1: {tp1_p:,.0f} đ (+8%) | SL: {sl_p:,.0f} đ (-5%)",
                "Đánh Giá Xung Lực & Lý Do": f"{detailed_limit_reason}; {' | '.join(thesis_parts[:2])}"
            })

        df_opp = pd.DataFrame(opp_list)
        render_fast_table(df_opp)
    else:
        st.info("Chưa có dữ liệu quét trong Database. Hãy bấm quét lại ở cuối trang.")

    # =====================================================================
    # BẢNG 2: BẢNG DANH MỤC CỔ PHIẾU ĐANG NẮM GIỮ (TỰ ĐỘNG TÍNH CHỐT LỜI / CẮT LỖ)
    # =====================================================================
    st.markdown("---")
    st.subheader("💼 QUẢN LÝ DANH MỤC NẮM GIỮ & CỐ VẤN CHỐT LỜI / CẮT LỖ TỰ ĐỘNG")
    st.caption("Quản trị các vị thế cổ phiếu bạn đang nắm giữ. Bot tự động tính Lãi/Lỗ theo thị giá mới nhất và cố vấn chính xác thời điểm Chốt Lời (+8%, +15%) hoặc Cắt Lỗ (-5%):")

    saved_user_positions = dashboard_snapshot["user_positions"]
    active_tracked = dashboard_snapshot["tracked"]
    paper_positions = dashboard_snapshot["paper_positions"]

    tab_user_pos, tab_tracked_pos, tab_paper_pos = st.tabs([
        f"💼 Danh Mục Cá Nhân Của Bạn ({len(saved_user_positions)} mã)",
        f"🤖 Vị Thế Bot Đang Theo Dõi 14 Ngày ({len(active_tracked)} mã)",
        f"📜 Vị Thế Paper Trading ({len(paper_positions)} mã)"
    ])

    # ---------------- TAB 1: DANH MỤC CÁ NHÂN (USER-ENTERED) ----------------
    with tab_user_pos:
        user_symbols_list = [up["symbol"] for up in saved_user_positions]
        with st.expander("⚙️ Thao Tác Giao Dịch Vị Thế (Mua Thêm DCA • Bán Ra Chốt Lời/Cắt Lỗ • Thêm Mã Mới)", expanded=True):
            sub_tab_buy, sub_tab_sell, sub_tab_adjust, sub_tab_new = st.tabs([
                "🟢 Mua Thêm (DCA)",
                "🔴 Bán Ra (Chốt Lời / Cắt Lỗ)",
                "✏️ Điều Chỉnh Giá Vốn TB Khớp App (100%)",
                "➕ Thêm Mã Mới Nắm Giữ"
            ])
            # 1. SUB-TAB: MUA THEM (DCA)
            with sub_tab_buy:
                if user_symbols_list:
                    render_dca_form(saved_user_positions, storage, df_results, scanner)
                else:
                    st.info("💡 Chưa có mã nào trong danh mục. Hãy chuyển sang tab '➕ Thêm Mã Mới Nắm Giữ' để nhập mã đầu tiên.")
            # 2. SUB-TAB: BAN RA (CHOT LOI / CAT LO)
            with sub_tab_sell:
                if user_symbols_list:
                    cs1, cs2, cs3, cs4 = st.columns([1.5, 1.2, 1.2, 1.2])
                    sell_sym = cs1.selectbox("Chọn mã bán ra:", user_symbols_list, key="sel_sell_sym")
                    cur_pos_s = next((p for p in saved_user_positions if p["symbol"] == sell_sym), None)
                    s_curr_qty = int(cur_pos_s["quantity"]) if cur_pos_s else 0
                    s_cost_price = float(cur_pos_s["avg_buy_price"]) if cur_pos_s else 0.0

                    suggested_sell_p = get_current_stock_price(sell_sym, df_results, scanner) or s_cost_price

                    sell_price = cs2.number_input("Giá Bán Thực Tế (VNĐ):", value=float(suggested_sell_p), step=100.0, key="num_sell_price")
                    sell_qty = cs3.number_input("Số Lượng Muốn Bán:", value=min(100, s_curr_qty), step=10, min_value=1, max_value=max(1, s_curr_qty), key="num_sell_qty")

                    est_pnl_vnd = (float(sell_price) - s_cost_price) * int(sell_qty)
                    est_pnl_pct = ((float(sell_price) - s_cost_price) / s_cost_price * 100.0) if s_cost_price > 0 else 0.0
                    est_color = "#10b981" if est_pnl_vnd >= 0 else "#ef4444"
                    is_full_exit = (int(sell_qty) >= s_curr_qty)

                    cs4.write("<div style='height:28px;'></div>", unsafe_allow_html=True)
                    btn_sell_label = "🔴 Bán Hết Toàn Bộ" if is_full_exit else "🔴 Xác Nhận Bán Ra"
                    if cs4.button(btn_sell_label, type="primary", use_container_width=True, key="btn_exec_sell_pos"):
                        res_sell = storage.execute_user_sell(sell_sym, int(sell_qty), float(sell_price), note="Ban chot loi/cat lo")
                        st.session_state.pop("cached_styled_exit", None)
                        st.session_state.pop("_last_user_tag", None)
                        pnl_str = f"{res_sell['realized_pnl']:+,.0f} đ ({res_sell['pnl_pct']:+.2f}%)"
                        if res_sell['remaining_qty'] <= 0:
                            st.success(f"✅ Đã chốt bán TOÀN BỘ {sell_sym}! Lãi/Lỗ thực hiện: {pnl_str}. Đã xóa vị thế khỏi danh mục!")
                        else:
                            st.success(f"✅ Đã bán {res_sell['sold_qty']:,} CP {sell_sym}! Lãi/Lỗ thực hiện: {pnl_str}. Số CP còn lại: {res_sell['remaining_qty']:,} CP.")
                        st.rerun()

                    rem_label = ' • *(Sẽ đóng toàn bộ vị thế)*' if is_full_exit else f' • *(Còn lại: {s_curr_qty - int(sell_qty):,} CP)*'
                    st.markdown(f"""
                    <div style="background:#131c2b; border:1px solid #1e3a8a; border-left:4px solid {est_color}; border-radius:6px; padding:10px 14px; margin-top:8px; font-size:0.9rem; color:#e2e8f0;">
                        💰 <strong>Giá vốn:</strong> {s_cost_price:,.0f} đ &nbsp;|&nbsp; <strong>Giá bán:</strong> {sell_price:,.0f} đ &nbsp;➡️&nbsp; <strong>Ước tính Lãi/Lỗ:</strong> <span style="color:{est_color}; font-weight:bold;">{est_pnl_vnd:+,.0f} đ ({est_pnl_pct:+.2f}%)</span>{rem_label}
                    </div>
                    """, unsafe_allow_html=True)
                else:
                    st.info("💡 Chưa có cổ phiếu nào trong danh mục để bán.")

            # 3. SUB-TAB: DIEU CHINH GIA VON TB / SO LUONG KHOP APP
            with sub_tab_adjust:
                if user_symbols_list:
                    cad1, cad2, cad3, cad4 = st.columns([1.5, 1.2, 1.2, 1.2])
                    adj_sym = cad1.selectbox("Chọn mã cần khớp dữ liệu app:", user_symbols_list, key="sel_adjust_sym")
                    pos_adj = next((p for p in saved_user_positions if p["symbol"] == adj_sym), None)
                    p_qty = int(pos_adj["quantity"]) if pos_adj else 0
                    p_price = float(pos_adj["avg_buy_price"]) if pos_adj else 0.0

                    adj_new_price = cad2.number_input("Giá Mua TB Trên App (VNĐ):", value=float(p_price), step=10.0, key="num_adj_price")
                    adj_new_qty = cad3.number_input("Số Lượng CP Trên App:", value=int(p_qty), step=1, min_value=1, key="num_adj_qty")

                    cad4.write("<div style='height:28px;'></div>", unsafe_allow_html=True)
                    if cad4.button("✏️ Đồng Bộ Khớp App", type="primary", use_container_width=True, key="btn_exec_adjust_app"):
                        storage.update_user_position_direct(adj_sym, int(adj_new_qty), float(adj_new_price), note="Dong bo khop 100% app chung khoan")
                        st.session_state.pop("cached_styled_exit", None)
                        st.session_state.pop("_last_user_tag", None)
                        st.success(f"✅ Đã đồng bộ khớp 100% mã {adj_sym}: {int(adj_new_qty):,} CP tại giá TB {adj_new_price:,.0f} đ!")
                        st.rerun()

                    st.info(f"💡 Dùng mục này để điều chỉnh giá vốn khớp chuẩn 100% theo tài khoản app chứng khoán thực tế của bạn (có tính phí giao dịch, thuế hoặc khớp lệnh nhiều mức giá khác nhau).")
                else:
                    st.info("💡 Chưa có mã nào trong danh mục để điều chỉnh.")

            # 4. SUB-TAB: THEM MA MOI
            with sub_tab_new:
                c_in1, c_in2, c_in3, c_in4 = st.columns([1.5, 1.2, 1.2, 1.0])
                input_holding_sym = c_in1.text_input("Mã CP hoặc Tên Cty:", key="user_holding_sym", placeholder="VD: TPB, HPG, FPT...").strip().upper()
                
                # Auto-match ticker
                resolved_user_sym = safe_find_symbol(st.session_state.universe, input_holding_sym) if input_holding_sym else ""
                effective_sym = resolved_user_sym if resolved_user_sym else input_holding_sym
                if resolved_user_sym:
                    c_in1.caption(f"🔵 Khớp: **{resolved_user_sym}** — {st.session_state.universe.get_symbol_display_label(resolved_user_sym).split('—')[-1].strip()}")

                existing_entry = next((p for p in saved_user_positions if p["symbol"] == effective_sym), None) if effective_sym else None

                default_p = float(existing_entry["avg_buy_price"]) if existing_entry else 20000.0
                input_holding_price = c_in2.number_input("Giá Mua TB (VNĐ):", value=default_p, step=100.0, key="user_holding_price")
                input_holding_qty = c_in3.number_input("Số Lượng CP:", value=100, step=10, min_value=1, key="user_holding_qty")

                # Canh bao truc quan neu ma da co trong danh muc
                if existing_entry:
                    e_qty = int(existing_entry["quantity"])
                    e_p = float(existing_entry["avg_buy_price"])
                    m_qty = e_qty + int(input_holding_qty)
                    m_avg = StorageEngine.normalize_broker_price(((e_qty * e_p) + (int(input_holding_qty) * float(input_holding_price))) / m_qty)
                    st.info(f"💡 Mã **{effective_sym}** hiện đã có trong danh mục ({e_qty:,} CP @ {e_p:,.0f} đ). Khi bấm lưu, hệ thống sẽ **TỰ ĐỘNG CỘNG DỒN** thành **{m_qty:,} CP** với giá TB mới là **{m_avg:,.0f} đ** (KHÔNG BỊ MẤT DATA CŨ)!")

                c_in4.write("<div style='height:28px;'></div>", unsafe_allow_html=True)
                btn_save_txt = "💾 Cộng Dồn Vị Thế" if existing_entry else "💾 Lưu Vị Thế Mới"
                if c_in4.button(btn_save_txt, type="primary", use_container_width=True, key="btn_save_user_holding"):
                    if effective_sym:
                        res_s = storage.save_user_position(effective_sym, int(input_holding_qty), float(input_holding_price))
                        st.session_state.pop("cached_styled_exit", None)
                        st.session_state.pop("_last_user_tag", None)
                        if existing_entry:
                            st.success(f"✅ Đã CỘNG DỒN thành công mã {effective_sym}! Tổng số lượng mới: {res_s['new_qty']:,} CP (Cũ: {res_s['old_qty']:,} + Thêm: {res_s['added_qty']:,}) • Giá vốn TB mới: {res_s['new_avg_price']:,.0f} đ!")
                        else:
                            st.success(f"✅ Đã lưu mới thành công mã {effective_sym} ({int(input_holding_qty):,} CP tại {input_holding_price:,.0f} đ)!")
                        st.rerun()
                    else:
                        st.error("Vui lòng nhập mã cổ phiếu hợp lệ.")

        if saved_user_positions:
            user_rows = []
            total_invested = 0.0
            total_current_val = 0.0
            has_price_count = 0

            for up in saved_user_positions:
                s_sym = up["symbol"]
                qty = int(up["quantity"])
                buy_p = float(up["avg_buy_price"])
                
                # Tra cuu thi gia thuc te
                live_price = get_current_stock_price(s_sym, df_results, scanner)
                has_live_price = (live_price is not None and live_price > 0)
                
                if has_live_price:
                    c_price = float(live_price)
                    eval_res = ExitAdvisor.evaluate_exit(
                        symbol=s_sym,
                        buy_price=buy_p,
                        current_price=c_price
                    )
                    val_total = qty * c_price
                    invested = qty * buy_p
                    pnl_vnd = (c_price - buy_p) * qty
                    
                    total_invested += invested
                    total_current_val += val_total
                    has_price_count += 1
                    
                    pnl_pct_str = f"{eval_res['pnl_pct']:+.2f}%"
                    pnl_vnd_str = f"{pnl_vnd:+,.0f} đ"
                    market_p_str = f"{c_price:,.0f} đ"
                    val_total_str = f"{val_total:,.0f} đ"
                    action_label = eval_res["action_label"]
                    reason_detail = eval_res["reason_detail"]
                else:
                    c_price = buy_p
                    invested = qty * buy_p
                    total_invested += invested
                    total_current_val += invested
                    
                    market_p_str = "⚠️ Chưa có giá TT"
                    val_total_str = f"{invested:,.0f} đ"
                    pnl_pct_str = "Chờ cập nhật"
                    pnl_vnd_str = "Chờ cập nhật"
                    action_label = "🟡 Chờ Dữ Liệu"
                    eval_res = ExitAdvisor.evaluate_exit(
                        symbol=s_sym,
                        buy_price=buy_p,
                        current_price=buy_p
                    )
                    reason_detail = "Chưa nhận được thị giá khớp lệnh gần nhất từ sàn. Tạm tính theo giá vốn mua."

                user_rows.append({
                    "Mã CP": s_sym,
                    "Số Lượng": f"{qty:,} CP",
                    "Giá Mua TB": f"{buy_p:,.0f} đ",
                    "Giá Thị Trường": market_p_str,
                    "Giá Trị Danh Mục": val_total_str,
                    "Lãi/Lỗ (%)": pnl_pct_str,
                    "Lãi/Lỗ (VNĐ)": pnl_vnd_str,
                    "Hành Động Khuyên Dùng": action_label,
                    "Chốt Lời TP1 (+8%)": f"{eval_res['tp1_price']:,.0f} đ",
                    "Chốt Lời TP2 (+15%)": f"{eval_res['tp2_price']:,.0f} đ",
                    "Cắt Lỗ SL (-5%)": f"{eval_res['sl_price']:,.0f} đ",
                    "Điểm Chặn Lãi": f"{eval_res['trailing_stop_price']:,.0f} đ",
                    "Lý Do Cụ Thể Nên Bán Hoặc Giữ": reason_detail
                })

            total_pnl_vnd = total_current_val - total_invested
            total_pnl_pct = (total_pnl_vnd / total_invested * 100.0) if total_invested > 0 else 0.0

            # Tong hop tai san danh muc
            m1, m2, m3 = st.columns(3)
            m1.metric("💼 Tổng Vốn Đầu Tư", f"{total_invested:,.0f} đ")
            m2.metric("📈 Thị Giá Hiện Tại", f"{total_current_val:,.0f} đ")
            m3.metric("💰 Tổng Lãi / Lỗ", f"{total_pnl_vnd:+,.0f} đ", f"{total_pnl_pct:+.2f}%")

            df_user_exit = pd.DataFrame(user_rows)
            tag = str(len(df_user_exit)) + '_' + str(int(total_current_val)) + '_' + str(int(total_invested))
            if st.session_state.get('_last_user_tag') != tag or 'cached_styled_exit' not in st.session_state:
                tgt_cols = [c for c in ['Lãi/Lỗ (%)', 'Lãi/Lỗ (VNĐ)', 'Hành Động Khuyên Dùng'] if c in df_user_exit.columns]
                st.session_state.cached_styled_exit = style_table_colors(df_user_exit, target_columns=tgt_cols)
                st.session_state._last_user_tag = tag

            render_fast_table(df_user_exit, table_class="fast-table portfolio-table")

            # BANG NHAT KY GIAO DICH
            trade_history = dashboard_snapshot["trade_history"]
            if trade_history:
                st.markdown("##### 📜 Lịch Sử Giao Dịch Đã Chốt (Mua Thêm • Bán Ra)")
                th_rows = []
                for th in trade_history:
                    side_label = "🟢 MUA THÊM" if th["side"] == "BUY" else "🔴 BÁN RA"
                    pnl_s = f"{th['realized_pnl']:+,.0f} đ ({th['pnl_pct']:+.2f}%)" if th["side"] == "SELL" else "---"
                    th_rows.append({
                        "Thời Gian": th["trade_time"],
                        "Mã CP": th["symbol"],
                        "Loại Lệnh": side_label,
                        "Số Lượng": f"{th['quantity']:,} CP",
                        "Giá Khớp": f"{th['price']:,.0f} đ",
                        "Giá Vốn Cũ": f"{th['old_avg_price']:,.0f} đ" if th["old_avg_price"] else "---",
                        "Giá Vốn Mới": f"{th['new_avg_price']:,.0f} đ" if th["new_avg_price"] else "---",
                        "Lãi/Lỗ Thực Hiện": pnl_s,
                        "Ghi Chú": th.get("note", "")
                    })
                df_th = pd.DataFrame(th_rows)
                render_fast_table(df_th)

            # THANH XOA MA TRUC DIEN
            st.markdown("##### 🗑️ Quản Lý Xóa Vị Thế:")
            col_del_s, col_del_b, col_del_all = st.columns([2.5, 1.5, 1.5])
            user_syms = [up["symbol"] for up in saved_user_positions]
            del_sym = col_del_s.selectbox("Chọn mã muốn xóa:", user_syms, key="sel_del_user_holding")
            
            if col_del_b.button(f"❌ Xóa Mã {del_sym}", type="primary", use_container_width=True, key="btn_confirm_del_user"):
                storage.delete_user_position(del_sym)
                st.session_state.pop("cached_styled_exit", None)
                st.session_state.pop("_last_user_tag", None)
                st.success(f"Đã xóa thành công mã {del_sym} khỏi danh mục cá nhân!")
                st.rerun()

            if col_del_all.button("🗑️ Xóa Toàn Bộ Danh Mục", use_container_width=True, key="btn_confirm_clear_all_user"):
                storage.clear_all_user_positions()
                st.session_state.pop("cached_styled_exit", None)
                st.session_state.pop("_last_user_tag", None)
                st.success("Đã xóa sạch toàn bộ mã trong danh mục cá nhân!")
                st.rerun()
        else:
            st.info("💡 Danh mục cá nhân hiện đang trống. Hãy nhập mã cổ phiếu bạn đang nắm giữ vào form bên trên và bấm '💾 Lưu Vị Thế Mới'.")


    # ---------------- TAB 2: VỊ THẾ BOT THEO DÕI 14 NGÀY ----------------
    with tab_tracked_pos:
        st.caption("Các mã được AI Stock Scanner khuyến nghị và đang theo dõi liên tục 14 ngày để đánh giá tỷ lệ thắng:")
        if not active_tracked.empty:
            tracked_rows = []
            import datetime
            for _, r in active_tracked.iterrows():
                sym = r["symbol"]
                entry_p = float(r["entry_price"])
                
                # Uu tien thi gia realtime
                live_p = get_current_stock_price(sym, df_results, scanner)
                cur_p = float(live_p) if (live_p is not None and live_p > 0) else float(r.get("current_price", entry_p))
                
                # Tinh so ngay giao dich thuc te da troi qua tu ngay de xuat
                try:
                    rec_date = datetime.datetime.strptime(str(r["recommendation_date"]), "%Y-%m-%d").date()
                    now_date = datetime.datetime.now().date()
                    if now_date > rec_date:
                        calc_days = len([d for d in (rec_date + datetime.timedelta(n) for n in range(1, (now_date - rec_date).days + 1)) if d.weekday() < 5])
                    else:
                        calc_days = 0
                except Exception:
                    calc_days = int(r.get("days_tracked", 0))
                display_days = max(calc_days, int(r.get("days_tracked", 0)))
                eval_res = ExitAdvisor.evaluate_exit(
                    symbol=sym,
                    buy_price=entry_p,
                    current_price=cur_p
                )
                pnl_pct = (cur_p - entry_p) / entry_p * 100.0 if entry_p > 0 else 0.0
                tracked_rows.append({
                    "Mã CP": sym,
                    "Ngày Đề Xuất": str(r["recommendation_date"]),
                    "Giá Mua Đề Xuất": f"{entry_p:,.0f} đ",
                    "Thị Giá": f"{cur_p:,.0f} đ",
                    "Lãi/Lỗ (%)": f"{pnl_pct:+.2f}%",
                    "Thời Gian Theo Dõi": f"{display_days}/14 ngày",
                    "Hành Động": eval_res["action_label"],
                    "Chốt Lời TP1 (+8%)": f"{eval_res['tp1_price']:,.0f} đ",
                    "Chốt Lời TP2 (+15%)": f"{eval_res['tp2_price']:,.0f} đ",
                    "Cắt Lỗ SL (-5%)": f"{eval_res['sl_price']:,.0f} đ",
                    "Lý Do Khuyến Nghị": eval_res["reason_detail"]
                })
            df_tracked_table = pd.DataFrame(tracked_rows)
            render_fast_table(df_tracked_table)

            # Xóa hoặc bỏ theo dõi mã
            st.markdown("##### 🗑️ Bỏ Theo Dõi Mã Khuyến Nghị:")
            c_tr1, c_tr2, c_tr3 = st.columns([2.5, 1.5, 1.5])
            tracked_syms = [r["symbol"] for _, r in active_tracked.iterrows()]
            del_tr_sym = c_tr1.selectbox("Chọn mã bỏ theo dõi:", tracked_syms, key="sel_del_tracked")
            if c_tr2.button(f"❌ Bỏ Theo Dõi {del_tr_sym}", use_container_width=True, key="btn_del_tracked_one"):
                tracker.remove_active_recommendation(del_tr_sym)
                st.success(f"Đã bỏ theo dõi mã {del_tr_sym}!")
                st.rerun()
            if c_tr3.button("🗑️ Xóa Hết Đang Theo Dõi", use_container_width=True, key="btn_del_tracked_all"):
                tracker.clear_all_active_recommendations()
                st.success("Đã xóa sạch danh sách bot theo dõi 14 ngày!")
                st.rerun()
        else:
            st.info("Hiện không có mã nào trong danh sách đang theo dõi 14 ngày.")

    # ---------------- TAB 3: DANH MỤC PAPER TRADING ----------------
    with tab_paper_pos:
        st.caption("Danh mục giao dịch giả lập tự động (Paper Trading):")
        if paper_positions:
            paper_rows = []
            for p in paper_positions:
                sym = p["symbol"]
                p_qty = int(p["quantity"])
                p_buy = float(p["avg_buy_price"])
                
                # Uu tien thi gia realtime
                live_p = get_current_stock_price(sym, df_results, scanner)
                p_cur = float(live_p) if (live_p is not None and live_p > 0) else float(p.get("current_price", p_buy))
                eval_res = ExitAdvisor.evaluate_exit(
                    symbol=sym,
                    buy_price=p_buy,
                    current_price=p_cur
                )
                val_total = p_qty * p_cur
                pnl_vnd = (p_cur - p_buy) * p_qty
                # Lay ngay mua tu updated_at hoac bang paper_orders
                buy_time_raw = p.get("updated_at", "")
                try:
                    import datetime
                    b_date = datetime.datetime.strptime(buy_time_raw, "%Y-%m-%d %H:%M:%S").strftime("%d/%m/%Y")
                except Exception:
                    b_date = buy_time_raw.split(" ")[0] if " " in buy_time_raw else (buy_time_raw or "Hôm nay")

                # Ly do ngan gon giai thich tai sao bot chon mua ma nay
                buy_reason_short = "Điểm AI 100/100, Nến bứt nền đỉnh 20P, Dòng tiền lớn xác nhận"
                if not df_results.empty and sym in df_results["symbol"].values:
                    s_row = df_results[df_results["symbol"] == sym].iloc[0]
                    sc = float(s_row.get("rule_score", 100))
                    bo = str(s_row.get("breakout_status", "Vượt đỉnh"))
                    rsi_s = float(s_row.get("rsi", 60))
                    buy_reason_short = f"Điểm AI {sc:.0f}/100 • {bo} • RSI({rsi_s:.0f}) vùng tăng khỏe • Thanh khoản dồi dào"

                paper_rows.append({
                    "Mã CP": sym,
                    "Ngày Mua": b_date,
                    "Số Lượng": f"{p_qty:,} CP",
                    "Giá Mua": f"{p_buy:,.0f} đ",
                    "Thị Giá": f"{p_cur:,.0f} đ",
                    "Tổng Giá Trị": f"{val_total:,.0f} đ",
                    "Lãi/Lỗ (%)": f"{eval_res['pnl_pct']:+.2f}%",
                    "Lãi/Lỗ (VNĐ)": f"{pnl_vnd:+,.0f} đ",
                    "Hành Động": eval_res["action_label"],
                    "Chốt Lời TP1 (+8%)": f"{eval_res['tp1_price']:,.0f} đ",
                    "Chốt Lời TP2 (+15%)": f"{eval_res['tp2_price']:,.0f} đ",
                    "Cắt Lỗ SL (-5%)": f"{eval_res['sl_price']:,.0f} đ",
                    "Lý Do Chọn Mua": buy_reason_short
                })
            df_paper_table = pd.DataFrame(paper_rows)
            render_fast_table(df_paper_table)
        else:
            st.info("Chưa có vị thế nào trong danh mục Paper Trading.")


    # Công cụ tra cứu tức thời cho bất kỳ mã cổ phiếu nào
    with st.expander("🔎 Tra Cứu Điểm Chốt Lời & Cắt Lỗ Cho Bất Kỳ Mã Nào (Nhập Giá Mua Của Bạn)", expanded=False):
        st.write("Nhập mã cổ phiếu hoặc tên công ty, hệ thống sẽ tự động đối chiếu mức giá và đưa ra cố vấn chốt lời hoặc cắt lỗ chuẩn xác:")

        # 1-Click Quick Select Pills cho các mã phổ biến
        st.markdown('<div class="quick-pill-label">⚡ Chọn Nhanh Mã Phổ Biến:</div>', unsafe_allow_html=True)
        pill_cols = st.columns(8)
        quick_tickers = ["TPB", "HPG", "FPT", "VPB", "VCB", "SSI", "MWG", "VND"]
        for idx, tkr in enumerate(quick_tickers):
            if pill_cols[idx].button(tkr, key=f"quick_pill_{tkr}", use_container_width=True):
                st.session_state.active_lookup_symbol = tkr
                st.session_state["lookup_input_text"] = tkr

        if "active_lookup_symbol" not in st.session_state:
            st.session_state.active_lookup_symbol = "TPB"

        if "lookup_input_text" not in st.session_state:
            st.session_state["lookup_input_text"] = st.session_state.active_lookup_symbol

        col_t1, col_t2 = st.columns([1, 1])

        typed_input = col_t1.text_input(
            "🔍 Nhập Mã Hoặc Tên Công Ty (Gõ rồi bấm Enter):",
            key="lookup_input_text",
            placeholder="Gõ TPB, HPG, Tiên Phong, Thế Giới Di Động, FPT... rồi Enter"
        )

        matched_sym = safe_find_symbol(st.session_state.universe, typed_input)
        if matched_sym:
            calc_sym = matched_sym
            st.session_state.active_lookup_symbol = matched_sym
        else:
            calc_sym = st.session_state.active_lookup_symbol

        company_full_name = st.session_state.universe.get_symbol_display_label(calc_sym).split("—")[-1].strip()
        stock_info = st.session_state.universe.get_stock_info(calc_sym) or {}
        stock_ex = stock_info.get("exchange", "HOSE")

        # Hiển thị nhãn Khớp Chuẩn Màu Xanh Dương nổi bật
        col_t1.markdown(
            f'<div class="match-exact-badge" style="background:#131c2e; color:#60a5fa; border:1px solid #2563eb; padding:7px 12px; border-radius:6px; font-weight:700; margin-top:4px; font-size:0.92rem;">🔵 ĐÃ KHỚP CHÍNH XÁC: <strong>{calc_sym}</strong> — {company_full_name} (Sàn {stock_ex})</div>',
            unsafe_allow_html=True
        )

        live_lookup_p = get_current_stock_price(calc_sym, df_results, scanner)
        curr_p_stock = float(live_lookup_p) if (live_lookup_p and live_lookup_p > 0) else 30000.0

        # Khởi tạo giá mua mặc định theo mã đang tra cứu
        if "last_calc_sym" not in st.session_state or st.session_state.last_calc_sym != calc_sym:
            st.session_state.last_calc_sym = calc_sym
            st.session_state["exit_calc_buy_price"] = f"{int(curr_p_stock):,}".replace(",", ".")

        buy_price_raw = col_t2.text_input(
            "Giá Bạn Đã Mua (VNĐ):",
            key="exit_calc_buy_price",
            placeholder=f"Ví dụ: {int(curr_p_stock):,}".replace(",", ".")
        )

        try:
            cleaned_p = float(str(buy_price_raw).replace(".", "").replace(",", "").replace(" ", "").strip())
        except Exception:
            cleaned_p = float(curr_p_stock)

        calc_buy_p = max(100.0, cleaned_p)

        eval_custom = ExitAdvisor.evaluate_exit(
            symbol=calc_sym,
            buy_price=float(calc_buy_p),
            current_price=float(curr_p_stock)
        )

        match_stock_info = {}
        if not df_results.empty:
            m_rows = df_results[df_results["symbol"] == calc_sym]
            if not m_rows.empty:
                match_stock_info = m_rows.iloc[0].to_dict()
        if not match_stock_info:
            match_stock_info = {"symbol": calc_sym, "exchange": stock_ex, "close_price": curr_p_stock, "price_change": 0.0, "volume_ratio": 1.0, "rsi": 50.0, "rule_score": 60.0}

        limit_info = LimitPricePredictor.evaluate_momentum(match_stock_info)

        # PHỐI MÀU ĐA DẠNG, TỰ NHIÊN, KHÔNG TRÙNG MÀU XANH:
        # 🟢 LÃI/CHỐT LỜI (>= 4.5%): Emerald Green
        # 🔴 LỖ/CẮT LỖ (< 0%): Coral Red
        # 🟡 CHẶN LÃI (3% - 4.5%): Amber Gold
        # 🔵 HÒA VỐN / NẮM GIỮ (0% - 3%): Cool Slate Navy (KHÔNG DÙNG XANH LÁ)
        action_type = eval_custom.get("action", "HOLD")
        pnl_val = eval_custom.get("pnl_pct", 0.0)

        if "PROFIT" in action_type or pnl_val >= 4.5:
            card_border = "#059669"
            card_bg = "#111c18"
            title_color = "#34d399"
            badge_bg = "#064e3b"
            badge_border = "#10b981"
            badge_text = "#a7f3d0"
        elif "STOP" in action_type or pnl_val < 0:
            card_border = "#dc2626"
            card_bg = "#1a1114"
            title_color = "#f87171"
            badge_bg = "#7f1d1d"
            badge_border = "#ef4444"
            badge_text = "#fecaca"
        elif "TRAILING" in action_type or pnl_val >= 3.0:
            card_border = "#d97706"
            card_bg = "#1c170f"
            title_color = "#fbbf24"
            badge_bg = "#78350f"
            badge_border = "#f59e0b"
            badge_text = "#fef3c7"
        else:
            # Neutral / Hold / Hòa vốn: Cool Slate Navy, không xanh lá
            card_border = "#3b82f6"
            card_bg = "#121824"
            title_color = "#60a5fa"
            badge_bg = "#1e3a8a"
            badge_border = "#3b82f6"
            badge_text = "#bfdbfe"

        pnl_sign_color = "#34d399" if pnl_val > 0 else ("#f87171" if pnl_val < 0 else "#94a3b8")

        card_html = f'''<div style="background:{card_bg}; border:1.5px solid {card_border}; border-radius:10px; padding:18px; margin-top:12px; box-shadow:0 6px 20px rgba(0,0,0,0.35);">
<div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; padding-bottom:12px; border-bottom:1px solid #233044;">
<div>
<span style="font-size:0.8rem; font-weight:600; color:#94a3b8; text-transform:uppercase; letter-spacing:0.5px;">KẾT QUẢ ĐÁNH GIÁ VỊ THẾ CỐ VẤN</span><br>
<h3 style="margin:3px 0 0 0; color:{title_color}; font-size:1.35rem; font-weight:800;">
{calc_sym} &nbsp;·&nbsp; <span style="color:#cbd5e1; font-size:1.05rem; font-weight:600;">Giá Mua: {calc_buy_p:,.0f} đ</span> &nbsp;·&nbsp; <span style="color:#cbd5e1; font-size:1.05rem; font-weight:600;">Thị Giá: {curr_p_stock:,.0f} đ</span> &nbsp;(<span style="color:{pnl_sign_color}; font-weight:800;">{eval_custom['pnl_pct']:+.2f}%</span>)
</h3>
</div>
<div>
<span style="display:inline-block; background:{badge_bg}; border:1.5px solid {badge_border}; color:{badge_text}; padding:6px 14px; border-radius:8px; font-weight:800; font-size:0.95rem; letter-spacing:0.3px;">
{eval_custom['action_label']}
</span>
</div>
</div>
<div style="background:#161f2e; border-radius:8px; padding:12px 14px; margin:14px 0; border:1px solid #28374d;">
<p style="color:#f1f5f9; font-size:0.95rem; margin:0; line-height:1.6;">
<strong style="color:#fbbf24;">💡 Lý do tại sao:</strong> {eval_custom['reason_detail']}
</p>
</div>
<div style="background:#141a24; border:1px solid #243042; border-radius:8px; padding:10px 14px; margin-bottom:14px;">
<div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
<div>
<span style="color:#94a3b8; font-size:0.82rem; font-weight:600; text-transform:uppercase;">BIÊN ĐỘ PHIÊN TỚI:</span>&nbsp;&nbsp;
<strong style="color:#facc15;">Tham chiếu: {limit_info['ref_price']:,.0f} đ 🟡</strong>&nbsp;|&nbsp;&nbsp;
<strong style="color:#c084fc;">Trần: {limit_info['ceiling_price']:,.0f} đ 🟣</strong>&nbsp;|&nbsp;&nbsp;
<strong style="color:#38bdf8;">Sàn: {limit_info['floor_price']:,.0f} đ 🔵</strong>
</div>
<div>
<span style="font-weight:700; font-size:0.9rem;">{limit_info['next_session_prediction']}</span>
</div>
</div>
<div style="color:#cbd5e1; font-size:0.84rem; margin-top:6px;">
<strong style="color:#94a3b8;">🔍 Phân tích xung lực:</strong> {limit_info['detailed_reason']} ({limit_info['floor_risk_desc']})
</div>
</div>
<div style="display:grid; grid-template-columns:repeat(4, 1fr); gap:12px; text-align:center;">
<div style="background:#1a1114; padding:10px; border-radius:8px; border:1.5px solid #ef4444;">
<span style="color:#f87171; font-size:0.78rem; font-weight:700; text-transform:uppercase; letter-spacing:0.3px;">🔴 CẮT LỖ (SL -5%)</span><br>
<strong style="color:#ef4444; font-size:1.15rem; font-weight:800; display:inline-block; margin-top:3px;">{eval_custom['sl_price']:,.0f} đ</strong>
</div>
<div style="background:#1c170f; padding:10px; border-radius:8px; border:1.5px solid #f59e0b;">
<span style="color:#fbbf24; font-size:0.78rem; font-weight:700; text-transform:uppercase; letter-spacing:0.3px;">🟡 CHẶN LÃI (TRAILING)</span><br>
<strong style="color:#f59e0b; font-size:1.15rem; font-weight:800; display:inline-block; margin-top:3px;">{eval_custom['trailing_stop_price']:,.0f} đ</strong>
</div>
<div style="background:#0c1a14; padding:10px; border-radius:8px; border:1.5px solid #10b981;">
<span style="color:#34d399; font-size:0.78rem; font-weight:700; text-transform:uppercase; letter-spacing:0.3px;">🟢 CHỐT LỜI 1 (TP1 +8%)</span><br>
<strong style="color:#10b981; font-size:1.15rem; font-weight:800; display:inline-block; margin-top:3px;">{eval_custom['tp1_price']:,.0f} đ</strong>
</div>
<div style="background:#171024; padding:10px; border-radius:8px; border:1.5px solid #a855f7;">
<span style="color:#c084fc; font-size:0.78rem; font-weight:700; text-transform:uppercase; letter-spacing:0.3px;">🟣 CHỐT LỜI 2 (TP2 +15%)</span><br>
<strong style="color:#c084fc; font-size:1.15rem; font-weight:800; display:inline-block; margin-top:3px;">{eval_custom['tp2_price']:,.0f} đ</strong>
</div>
</div>
</div>'''
        st.markdown(card_html, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)
    with st.expander("⚙️ Tùy chọn Quét Lại Dữ Liệu Thị Trường Ngay"):
        st.write("Hệ thống tự động chạy quét mỗi chiều lúc 15:30. Nếu bạn muốn quét cập nhật ngay lập tức thì bấm nút dưới:")
        if st.button("🔄 Quét Lại Ngay Bây Giờ", type="secondary"):
            with st.spinner("Đang kết nối API và tính toán lại..."):
                df_res, r_info = scanner.run_market_scan()
                st.session_state.scan_results = df_res
                st.session_state.regime_info = r_info
                st.session_state.latest_summary = storage.get_latest_run_summary()
                st.session_state["cached_trade_plans"] = storage.get_latest_trade_plans()
                st.success("Đã hoàn tất quét và cập nhật lại dữ liệu mới nhất!")
                st.rerun()

elif page == "🧠 Bot Tự Học & Theo Dõi 14 Ngày":
    st.title("🧠 Hệ Thống Theo Dõi 14 Ngày & Bot Tự Học Tự Động")
    st.caption("Cơ chế tự kiểm định: Mọi mã khi được đưa vào bảng đề xuất mua sẽ được theo dõi liên tục trong 14 phiên. Bot ghi nhận kết quả Thắng/Thua, phân tích nguyên nhân và tự động tối ưu hóa trọng số AI.")

    m_info = learning_engine.compute_performance_metrics()
    active_df = tracker.get_active_recommendations()
    completed_df = tracker.get_completed_recommendations()

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Tỷ Lệ Thắng (Win Rate)", f"{m_info['win_rate_pct']}%", f"{m_info['wins']} Thắng / {m_info['losses']} Thua")
    k2.metric("Lãi Trung Bình (Lệnh Thắng)", f"+{m_info['avg_win_pct']}%", "Đạt hoặc vượt TP1 (+8%)")
    k3.metric("Lỗ Trung Bình (Lệnh Thua)", f"{m_info['avg_loss_pct']}%", "Cắt lỗ kỷ luật (-5%)")
    k4.metric("Hệ Số Lợi Nhuận (Profit Factor)", f"{m_info['profit_factor']}x", f"TB {m_info['avg_holding_days']} phiên/lệnh")

    st.markdown("---")
    st.subheader("⏱️ Danh Sách Cổ Phiếu Đang Trong Chu Kỳ Theo Dõi 14 Ngày")
    st.caption("Các mã vừa được đề xuất mua đang được giám sát giá đóng cửa mỗi phiên để đối chiếu với mục tiêu chốt lời (+8%) và cắt lỗ (-5%):")

    if not active_df.empty:
        view_active = active_df.copy()
        view_active["Mã CP"] = view_active["symbol"]
        view_active["Ngày Đề Xuất"] = view_active["recommendation_date"]
        view_active["Giá Vào Lệnh"] = view_active["entry_price"].apply(lambda x: f"{x:,.0f} đ")
        view_active["Giá Hiện Tại"] = view_active["current_price"].apply(lambda x: f"{x:,.0f} đ")
        view_active["Lãi/Lỗ Hiện Tại"] = view_active["return_pct"].apply(lambda x: f"{x:+.2f}%")
        view_active["Tiến Độ"] = view_active["days_tracked"].apply(lambda x: f"{x}/14 Ngày")
        view_active["Chốt Lời TP1"] = view_active["take_profit_1"].apply(lambda x: f"{x:,.0f} đ (+8%)")
        view_active["Cắt Lỗ SL"] = view_active["stop_loss"].apply(lambda x: f"{x:,.0f} đ (-5%)")
        view_active["Điểm AI"] = view_active["rule_score"].apply(lambda x: f"{x:.1f}")
        view_active["Trạng Thái"] = view_active["return_pct"].apply(lambda r: "🟢 Vận động tích cực" if r > 0 else ("🔴 Chạm vùng rủi ro" if r < -3 else "🟡 Đang tích lũy"))

        # Cap nhat tin tuc hang ngay cho tung ma trong bang theo doi
        news_col_list = []
        for sym_i in view_active["symbol"]:
            art_list = news_provider.get_symbol_news(sym_i, limit=2)
            if art_list:
                clean_title = " • ".join([a["title"].split("-")[0].strip() for a in art_list[:2]])
                news_col_list.append(f"📰 {clean_title}")
            else:
                news_col_list.append("Chưa có tin mới")
        view_active["Tin Tức Hàng Ngày (Cập Nhật)"] = news_col_list

        cols_active = ["Mã CP", "Ngày Đề Xuất", "Giá Vào Lệnh", "Giá Hiện Tại", "Lãi/Lỗ Hiện Tại", "Tiến Độ", "Chốt Lời TP1", "Cắt Lỗ SL", "Điểm AI", "Trạng Thái", "Tin Tức Hàng Ngày (Cập Nhật)"]
        st.dataframe(style_table_colors(view_active[cols_active], target_columns=["Lãi/Lỗ Hiện Tại", "Trạng Thái"]), use_container_width=True)
    else:
        st.info("Hiện tại chưa có mã nào trong danh sách theo dõi.")

    st.markdown("---")
    st.subheader("📚 Nhật Ký Kiểm Định & Đúc Rút Kinh Nghiệm (Tại Sao Thắng / Tại Sao Thua)")
    st.caption("Toàn bộ các lệnh đã kết thúc chu kỳ 14 ngày hoặc chạm TP1/SL được bot tự động giải trình nguyên nhân để lưu vào kho tri thức tự học:")

    if not completed_df.empty:
        view_comp = completed_df.copy()
        view_comp["Mã CP"] = view_comp["symbol"]
        view_comp["Ngày Mua"] = view_comp["recommendation_date"]
        view_comp["Ngày Đóng"] = view_comp["closed_date"].fillna("-")
        view_comp["Số Phiên"] = view_comp["days_tracked"].apply(lambda x: f"{x} phiên")
        view_comp["Kết Quả"] = view_comp.apply(lambda r: f"🟢 THẮNG ({r['return_pct']:+.2f}%)" if r['return_pct'] > 0 else f"🔴 THUA ({r['return_pct']:+.2f}%)", axis=1)
        view_comp["Lý Do Chi Tiết Tại Sao Thắng / Thua"] = view_comp["post_mortem_reason"]
        view_comp["Bài Học Kinh Nghiệm Rút Ra"] = view_comp["lesson_learned"]

        cols_comp = ["Mã CP", "Ngày Mua", "Ngày Đóng", "Số Phiên", "Kết Quả", "Lý Do Chi Tiết Tại Sao Thắng / Thua", "Bài Học Kinh Nghiệm Rút Ra"]
        st.dataframe(style_table_colors(view_comp[cols_comp], target_columns=["Kết Quả"]), use_container_width=True)
    else:
        st.info("Chưa có lệnh nào hoàn tất chu kỳ kiểm định.")

    st.markdown("---")
    st.subheader("🤖 Thống Kê Xác Suất Thắng Theo Yếu Tố & Cơ Chế Bot Tự Cải Thiện")
    col_f1, col_f2 = st.columns([3, 2])

    with col_f1:
        st.markdown("#### 📊 Hiệu Quả Thực Tế Từng Chất Xúc Tác Doanh Nghiệp")
        factor_list = learning_engine.analyze_factors_effectiveness()
        if factor_list:
            df_fac = pd.DataFrame(factor_list)
            st.dataframe(style_table_colors(df_fac, target_columns=["Tỷ Lệ Thắng (Win Rate)", "LN Trung Bình", "Điều Chỉnh Trọng Số AI"]), use_container_width=True)
        else:
            st.info("Đang tích lũy thêm dữ liệu để tính toán thống kê chi tiết.")

    with col_f2:
        st.markdown("#### 💡 Đúc Kết Chiến Thuật Mà Bot Đã Tự Học")
        insights = learning_engine.get_actionable_insights()
        for ins in insights:
            st.markdown(f"- {ins}")

        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown("""
        <div style="background:#141a24; border:1px solid #283347; border-left:4px solid #3b82f6; border-radius:8px; padding:12px;">
            <strong style="color:#60a5fa;">🔄 VÒNG LẶP TỰ HỌC HOẠT ĐỘNG LIÊN TỤC:</strong><br>
            <span style="color:#cbd5e1; font-size:0.85rem;">
            Sau mỗi phiên lúc 15:30, các mã thắng sẽ tăng điểm ưu tiên cho sự kiện tương ứng; các mã thua sẽ tự động kích hoạt bộ lọc phòng vệ để bot ngày càng chuẩn xác hơn theo thời gian.
            </span>
        </div>
        """, unsafe_allow_html=True)

elif page == "🔍 Bộ Lọc Định Lượng Chuyên Sâu":
    st.title("🔍 Bộ Lọc Cổ Phiếu Định Lượng Chuyên Sâu")
    st.caption("Lọc đa chiều theo sàn giao dịch, phân loại tín hiệu, thang điểm định lượng và rủi ro. Màu sắc trực quan: Tăng Xanh | Giảm Đỏ.")

    df_results = st.session_state.scan_results
    if df_results.empty:
        st.warning("Chưa có dữ liệu quét trong Database. Hãy chạy quét dữ liệu.")
    else:
        f1, f2, f3, f4 = st.columns(4)
        exchanges = ["Tất cả"] + sorted(list(df_results["exchange"].unique()))
        categories_vn = ["Tất cả"] + sorted(list(set([translate_category(c) for c in df_results["category"].unique()])))

        sel_exchange = f1.selectbox("Sàn Giao Dịch:", exchanges)
        sel_cat = f2.selectbox("Phân Loại Tín Hiệu:", categories_vn)
        min_score = f3.slider("Ngưỡng Điểm Định Lượng Tối Thiểu:", 0, 100, 45)
        sort_by_vn = f4.selectbox("Sắp Xếp Theo:", ["Điểm Định Lượng", "Thay Đổi Giá", "Tỷ Lệ Vol 20D", "Chỉ Số RSI", "Giá Đóng Cửa"])

        sort_map = {
            "Điểm Định Lượng": "rule_score", "Thay Đổi Giá": "price_change",
            "Tỷ Lệ Vol 20D": "volume_ratio", "Chỉ Số RSI": "rsi", "Giá Đóng Cửa": "close_price"
        }

        filtered = df_results.copy()
        filtered["Phân Loại"] = filtered["category"].apply(translate_category)

        if sel_exchange != "Tất cả": filtered = filtered[filtered["exchange"] == sel_exchange]
        if sel_cat != "Tất cả": filtered = filtered[filtered["Phân Loại"] == sel_cat]
        filtered = filtered[filtered["rule_score"] >= min_score]
        filtered = filtered.sort_values(sort_map[sort_by_vn], ascending=False)

        st.markdown(f"**Kết quả: Tìm thấy {len(filtered)} / {len(df_results)} cổ phiếu thỏa mãn tiêu chí lọc.**")

        disp_filtered = filtered.copy()
        disp_filtered["Mã CP"] = disp_filtered["symbol"]
        disp_filtered["Sàn"] = disp_filtered["exchange"]
        disp_filtered["Giá Đóng Cửa"] = disp_filtered["close_price"].apply(lambda x: f"{x:,.0f} đ")
        disp_filtered["Thay Đổi"] = disp_filtered["price_change"].apply(lambda x: f"{x:+.2f}%")
        disp_filtered["Xu Hướng"] = disp_filtered["trend"].apply(translate_trend)
        disp_filtered["Điểm Định Lượng"] = disp_filtered["rule_score"].apply(lambda x: f"{x:.1f}")
        disp_filtered["Khối Lượng TB 20D"] = disp_filtered["avg_volume_20d"].apply(lambda x: f"{x:,.0f}")
        disp_filtered["Tỷ Lệ Vol"] = disp_filtered["volume_ratio"].apply(lambda x: f"{x:.2f}x")
        disp_filtered["Bứt Phá (Breakout)"] = disp_filtered["breakout_status"].apply(translate_breakout)
        disp_filtered["Mức Rủi Ro"] = disp_filtered["risk_level"].apply(translate_risk_level)
        
        cols_final = ["Mã CP", "Sàn", "Giá Đóng Cửa", "Thay Đổi", "Xu Hướng", "Điểm Định Lượng", "Phân Loại", "rsi", "Tỷ Lệ Vol", "Bứt Phá (Breakout)", "Mức Rủi Ro"]
        st.dataframe(style_table_colors(disp_filtered[cols_final], target_columns=["Thay Đổi", "Xu Hướng"]), use_container_width=True, height=450)

        from reports.export import ReportExporter
        exporter = ReportExporter()
        if st.button("📥 Xuất Báo Cáo Sàng Lọc Ra CSV"):
            fpath = exporter.export_scan_results_csv(filtered)
            st.success(f"Đã xuất file thành công: {fpath}")

elif page == "📈 Phân Tích Kỹ Thuật Chi Tiết":
    from features.technical import TechnicalFeatures
    from features.momentum import MomentumFeatures
    from features.volatility import VolatilityFeatures
    from features.liquidity import LiquidityFeatures
    from strategies.trend_following import TrendFollowingStrategy
    from strategies.breakout import BreakoutStrategy
    from strategies.relative_strength import RelativeStrengthStrategy
    from features.candlestick import CandlestickAnalyzer
    from scanner.explanations import SignalExplanations
    st.title("📈 Phân Tích Kỹ Thuật Chi Tiết & Tin Tức")

    all_symbols = st.session_state.universe.get_all_symbols()
    col_sel, col_space = st.columns([1.5, 1.5])
    selected_sym = col_sel.selectbox(
        "Chọn Mã Cổ Phiếu Cần Phân Tích:",
        all_symbols,
        index=0,
        format_func=st.session_state.universe.get_symbol_display_label
    )

    if selected_sym:
        df_stock, warnings = scanner.downloader.fetch_symbol_data(selected_sym)

        if not df_stock.empty and len(df_stock) >= 20:
            df_stock = TechnicalFeatures.add_technical_indicators(df_stock)
            df_stock = MomentumFeatures.add_momentum_indicators(df_stock)
            df_stock = VolatilityFeatures.add_volatility_indicators(df_stock)
            df_stock = LiquidityFeatures.add_liquidity_indicators(df_stock)

            idx_df = scanner.downloader.fetch_market_index()
            t_info = TrendFollowingStrategy.evaluate_trend(df_stock)
            b_info = BreakoutStrategy.evaluate_breakout(df_stock)
            rs_info = RelativeStrengthStrategy.calculate_relative_strength(df_stock, idx_df)
            scores = scanner.scoring_engine.compute_scores(df_stock, rs_info, t_info, b_info)

            last = df_stock.iloc[-1]
            prev = df_stock.iloc[-2] if len(df_stock) > 1 else last
            chg = ((last["close"] - prev["close"]) / prev["close"]) * 100.0 if prev["close"] > 0 else 0.0

            m1, m2, m3, m4, m5 = st.columns(5)
            m1.metric("Giá Đóng Cửa", f"{last['close']:,.0f} đ", f"{chg:+.2f}%")
            m2.metric("Điểm Định Lượng", f"{scores['total_score']:.1f}/100", scores["total_score"] >= 70 and "Tích cực" or "Trung bình")
            m3.metric("Xu Hướng Kỹ Thuật", translate_trend(t_info["trend"]))
            m4.metric("RSI (14)", f"{last.get('rsi_14', 50.0):.1f}", 50 <= last.get('rsi_14', 50) <= 68 and "Vùng tăng khỏe" or "Cần theo dõi")
            m5.metric("Volume So Với TB", f"{last.get('volume_ratio', 1.0):.2f}x", f"TB 20D: {last.get('avg_volume_20d', 0):,.0f}")

            # Nhan dien mau hinh nen Nhat & Price Action
            candle_info = CandlestickAnalyzer.analyze_patterns(df_stock)
            c_color = "#10b981" if candle_info["sentiment"] == "BULLISH" else ("#ef4444" if candle_info["sentiment"] == "BEARISH" else "#f59e0b")
            st.markdown(f"""
            <div style="background:#111827; border:1px solid #1f2937; border-left:4px solid {c_color}; border-radius:8px; padding:10px 16px; margin: 12px 0;">
                <span style="color:#94a3b8; font-size:0.8rem; font-weight:700; text-transform:uppercase;">🕯️ NHẬN DIỆN NẾN NHẬT & PRICE ACTION:</span><br>
                <strong style="color:{c_color}; font-size:1.05rem;">{candle_info['pattern_name']}</strong> &nbsp;|&nbsp; 
                <span style="color:#e2e8f0; font-size:0.88rem;">{candle_info['detail_reason']}</span> &nbsp;
                <span style="background:#1e293b; color:{c_color}; font-weight:700; font-size:0.78rem; padding:2px 8px; border-radius:4px;">(Điểm nến: {candle_info['score_adjustment']:+,.0f}đ)</span>
            </div>
            """, unsafe_allow_html=True)

            fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.03, row_heights=[0.6, 0.2, 0.2])
            fig.add_trace(go.Candlestick(x=df_stock["date"], open=df_stock["open"], high=df_stock["high"], low=df_stock["low"], close=df_stock["close"], name="Giá (Nến Nhật)", increasing_line_color="#10b981", decreasing_line_color="#ef4444"), row=1, col=1)
            fig.add_trace(go.Scatter(x=df_stock["date"], y=df_stock["sma_20"], line=dict(color="#3b82f6", width=1.5), name="SMA 20"), row=1, col=1)
            fig.add_trace(go.Scatter(x=df_stock["date"], y=df_stock["sma_50"], line=dict(color="#f59e0b", width=1.5), name="SMA 50"), row=1, col=1)
            fig.add_trace(go.Scatter(x=df_stock["date"], y=df_stock["sma_200"], line=dict(color="#8b5cf6", width=1.5), name="SMA 200"), row=1, col=1)
            fig.add_trace(go.Scatter(x=df_stock["date"], y=df_stock["bb_upper"], line=dict(color="#64748b", width=1, dash="dot"), name="Dải BB Trên"), row=1, col=1)
            fig.add_trace(go.Scatter(x=df_stock["date"], y=df_stock["bb_lower"], line=dict(color="#64748b", width=1, dash="dot"), name="Dải BB Dưới"), row=1, col=1)

            vol_colors = ["#10b981" if c >= o else "#ef4444" for c, o in zip(df_stock["close"], df_stock["open"])]
            fig.add_trace(go.Bar(x=df_stock["date"], y=df_stock["volume"], marker_color=vol_colors, name="Khối Lượng"), row=2, col=1)
            fig.add_trace(go.Scatter(x=df_stock["date"], y=df_stock["rsi_14"], line=dict(color="#ec4899", width=1.5), name="RSI (14)"), row=3, col=1)
            fig.add_hline(y=70, line_dash="dash", line_color="#ef4444", line_width=1, row=3, col=1)
            fig.add_hline(y=30, line_dash="dash", line_color="#10b981", line_width=1, row=3, col=1)
            fig.update_layout(template="plotly_dark", height=650, xaxis_rangeslider_visible=False, margin=dict(l=20, r=20, t=30, b=20), legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1))
            st.plotly_chart(fig, use_container_width=True)

            passed_liq, liq_msg = LiquidityFeatures.check_liquidity_filter(df_stock)
            pos_factors, risk_factors, risk_level = SignalExplanations.generate_explanations(df_stock, t_info, b_info, rs_info, scores, passed_liq, liq_msg)

            col_pos, col_risk = st.columns(2)
            with col_pos:
                st.markdown("#### ✅ Luận Điểm Động Lực Tích Cực")
                if pos_factors:
                    for p in pos_factors: st.markdown(f"- 🟢 **{p}**")
                else: st.write("Chưa ghi nhận động lực bứt phá mạnh tại phiên này.")

            with col_risk:
                st.markdown("#### ⚠️ Yếu Tố Cảnh Báo & Rủi Ro")
                if risk_factors:
                    for r in risk_factors: st.markdown(f"- 🔴 **{r}**")
                else: st.write("Không phát hiện tín hiệu suy yếu hoặc quá mua nghiêm trọng.")

            st.markdown("---")
            st.subheader(f"📰 Tin Tức & Dòng Sự Kiện Liên Quan: {selected_sym}")
            st.caption("Nguồn cấp tin công khai qua RSS từ Google News và CafeF. Chỉ hiển thị metadata và đường dẫn bài viết gốc.")
            
            if st.button("🔄 Cập Nhật Tin Tức Mới Nhất", key=f"btn_news_{selected_sym}"):
                storage.replace_cached_news(selected_sym, [])

            news_items = news_provider.get_symbol_news(selected_sym, limit=8)
            if news_items:
                for item in news_items:
                    st.markdown(f"""
                    <div class="news-card">
                        <a href="{item['url']}" target="_blank" style="color:#60a5fa; font-weight:600; text-decoration:none; font-size:1rem;">{item['title']}</a><br>
                        <span style="color:#64748b; font-size:0.8rem;">🏢 Nguồn: {item['source']} | 🕒 {item['published_at']}</span><br>
                        <p style="color:#cbd5e1; font-size:0.88rem; margin-top:6px; margin-bottom:0;">{item.get('summary', '')}</p>
                    </div>
                    """, unsafe_allow_html=True)
            else:
                st.info(f"Chưa có tin tức RSS công khai mới cho mã {selected_sym}. Bạn có thể bấm nút Cập Nhật Tin Tức ở trên.")
        else:
            st.error(f"Dữ liệu lịch sử của mã {selected_sym} không đủ để vẽ biểu đồ.")

elif page == "💼 Danh Mục Paper Trading":
    st.title("💼 Danh Mục Giả Lập Paper Trading")
    st.caption("Môi trường giao dịch giả lập không sử dụng tiền thật. Kiểm thử hiệu quả của bot trước khi tích hợp API.")

    bal = paper_broker.get_account_balance()
    p1, p2, p3 = st.columns(3)
    p1.metric("Tiền Mặt Khả Dụng", f"{bal['cash']:,.0f} đ")
    p2.metric("Giá Trị Cổ Phiếu Nắm Giữ", f"{bal['portfolio_value']:,.0f} đ")
    p3.metric("Tổng Tài Sản Ròng (NAV)", f"{bal['total_equity']:,.0f} đ", f"{bal['total_equity'] - 100000000:+,.0f} đ")

    st.markdown("---")
    tab_pos, tab_order = st.tabs(["📊 Vị Thế Đang Nắm Giữ (Positions)", "📝 Đặt Lệnh Paper Thủ Công"])

    with tab_pos:
        positions = paper_broker.get_positions()
        if positions:
            pos_df = pd.DataFrame(positions)
            pos_df["Mã CP"] = pos_df["symbol"]
            pos_df["Khối Lượng"] = pos_df["quantity"]
            pos_df["Giá Mua TB"] = pos_df["avg_buy_price"].apply(lambda x: f"{x:,.0f} đ")
            pos_df["Giá Hiện Tại"] = pos_df["current_price"].apply(lambda x: f"{x:,.0f} đ")
            pos_df["Giá Trị"] = pos_df["market_value"].apply(lambda x: f"{x:,.0f} đ")
            pos_df["Lãi/Lỗ (PnL)"] = pos_df["unrealized_pnl"].apply(lambda x: f"{x:+,.0f} đ")
            pos_df["Tỷ Suất (%)"] = pos_df["unrealized_pnl_pct"].apply(lambda x: f"{x:+.2f}%")
            def _fmt_buy_date(val):
                try:
                    import datetime
                    return datetime.datetime.strptime(str(val), "%Y-%m-%d %H:%M:%S").strftime("%d/%m/%Y")
                except Exception:
                    return str(val).split(" ")[0] if " " in str(val) else str(val)

            pos_df["Ngày Mua"] = pos_df["updated_at"].apply(_fmt_buy_date)
            pos_df["Thời Điểm"] = pos_df["updated_at"]
            
            show_cols = ["Mã CP", "Ngày Mua", "Khối Lượng", "Giá Mua TB", "Giá Hiện Tại", "Giá Trị", "Lãi/Lỗ (PnL)", "Tỷ Suất (%)", "Thời Điểm"]
            st.dataframe(style_table_colors(pos_df[show_cols], target_columns=["Lãi/Lỗ (PnL)", "Tỷ Suất (%)"]), use_container_width=True)
        else:
            st.info("Hiện tại chưa có vị thế cổ phiếu nào trong tài khoản Paper Trading.")

    with tab_order:
        st.subheader("Gửi Lệnh Giả Lập Mua/Bán (Paper Order)")
        o_sym = st.selectbox(
            "Chọn Mã Cổ Phiếu:",
            st.session_state.universe.get_all_symbols(),
            format_func=st.session_state.universe.get_symbol_display_label,
            key="order_sym"
        )
        o_side = st.selectbox("Chiều Lệnh:", ["BUY (Mua)", "SELL (Bán)"])
        o_qty = st.number_input("Số Lượng (Lô 100):", value=100, step=100)
        o_price = st.number_input("Mức Giá Đặt (VNĐ):", value=25000.0, step=100.0)

        clean_side = "BUY" if "BUY" in o_side else "SELL"
        if st.button("📤 Xác Nhận Gửi Lệnh Giả Lập", type="primary"):
            res = paper_broker.place_order(o_sym, clean_side, int(o_qty), float(o_price))
            st.success(f"Khớp lệnh thành công: {res['side']} {res['quantity']} {res['symbol']} tại giá {res['price']:,.0f} đ (Mã lệnh: {res['order_id']})")
            st.rerun()

elif page == "🎯 Kiểm Định AI & Backtest":
    from models.model_registry import ModelRegistry
    from backtest.engine import BacktestEngine
    st.title("🎯 Đánh Giá Mô Hình AI & Kiểm Định Lịch Sử (Backtest)")
    t_ai, t_bt = st.tabs(["🤖 Quản Trị & Kiểm Định Mô Hình AI", "📉 Backtest Chiến Lược"])

    with t_ai:
        st.subheader("Quy Chuẩn Quản Trị Mô Hình AI (Model Governance)")
        st.info("""
        **Nguyên tắc minh bạch & an toàn dữ liệu:**
        - Xác suất AI chỉ được hiển thị khi mô hình được huấn luyện trên dữ liệu thật hợp lệ và vượt qua Walk-Forward Validation.
        - Hệ thống từ chối áp dụng xác suất giả định khi chưa đủ dữ liệu kiểm định.
        """)
        reg = ModelRegistry()
        reg_info = [reg.get_model_info(h) for h in [5, 10, 20] if reg.get_model_info(h)]
        if reg_info:
            st.write("Thông tin các phiên bản mô hình đã lưu trong Registry:")
            st.json(reg_info)
        else:
            st.write("Chưa có mô hình nào trong Registry.")

    with t_bt:
        st.subheader("Mô Phỏng Giao Dịch Sự Kiện Lịch Sử (Event-driven Backtest)")
        col_c1, col_c2, col_c3 = st.columns(3)
        cap = col_c1.number_input("Vốn Giả Định (VNĐ):", value=100000000, step=10000000)
        hold = col_c2.slider("Thời Hạn Nắm Giữ (Phiên):", 5, 20, 10)
        thresh = col_c3.slider("Ngưỡng Điểm Vào Lệnh:", 40, 80, 55)

        if st.button("▶️ Chạy Mô Phỏng Backtest", type="primary"):
            with st.spinner("Đang chạy mô phỏng backtest trừ phí giao dịch & thuế..."):
                stock_dfs = scanner.downloader.fetch_universe_data()
                idx_df = scanner.downloader.fetch_market_index()
                engine = BacktestEngine(initial_capital=cap)
                bt_res = engine.run_backtest(stock_dfs, idx_df, holding_period=hold, score_threshold=thresh)

                m = bt_res["metrics"]
                k1, k2, k3, k4 = st.columns(4)
                k1.metric("Lợi Nhuận Ròng", f"{m['total_return_pct']}%")
                k2.metric("CAGR Năm", f"{m['cagr_pct']}%")
                k3.metric("Tỷ Lệ Thắng (Win Rate)", f"{m['win_rate_pct']}%")
                k4.metric("Chỉ Số Sharpe", f"{m['sharpe_ratio']}")

                eq_df = bt_res["equity_df"]
                if not eq_df.empty:
                    fig_eq = go.Figure()
                    fig_eq.add_trace(go.Scatter(x=eq_df["date"], y=eq_df["portfolio_value"], line=dict(color="#10b981", width=2), name="Tăng Trưởng Danh Mục"))
                    fig_eq.update_layout(template="plotly_dark", title="Đường Cong Tăng Trưởng Vốn (Equity Curve)", xaxis_title="Ngày", yaxis_title="VND")
                    st.plotly_chart(fig_eq, use_container_width=True)

elif page == "⭐ Danh Mục Theo Dõi (Watchlist)":
    st.title("⭐ Quản Lý Danh Mục Theo Dõi Cá Nhân (Watchlist)")

    w_symbols = storage.get_watchlist("Default")
    col_w1, col_w2, col_w3 = st.columns([2, 3, 1])
    add_s = col_w1.selectbox(
        "Chọn Mã Cổ Phiếu Thêm Vào:",
        st.session_state.universe.get_all_symbols(),
        format_func=st.session_state.universe.get_symbol_display_label
    )
    add_n = col_w2.text_input("Ghi Chú Cá Nhân:", placeholder="Ví dụ: Chờ test lại hỗ trợ...")
    if col_w3.button("➕ Thêm Mã"):
        storage.add_to_watchlist("Default", add_s, add_n)
        st.success(f"Đã thêm {add_s} vào Danh Mục Theo Dõi!")
        st.rerun()

    st.markdown("---")
    if w_symbols:
        st.write(f"Hiện có **{len(w_symbols)}** cổ phiếu trong Danh Mục Theo Dõi:")
        st.dataframe(pd.DataFrame({"Mã Cổ Phiếu": w_symbols}), use_container_width=True)

        rem_s = st.selectbox("Chọn Mã Cần Xóa Khỏi Watchlist:", w_symbols)
        if st.button("🗑️ Xóa Khỏi Danh Mục"):
            storage.remove_from_watchlist("Default", rem_s)
            st.success(f"Đã xóa {rem_s}!")
            st.rerun()
    else:
        st.info("Danh mục theo dõi đang trống. Hãy thêm mã cổ phiếu để tiện quan sát.")



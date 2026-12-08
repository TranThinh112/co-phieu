from __future__ import annotations

import math
from dataclasses import asdict
from typing import Any, Dict

from risk.position_sizing import PositionSizer


class TradePlanEngine:
    """
    Produces rule-based paper-trade plans combining Technical Quant Rules + News Catalysts.
    It enforces the 'Buy the rumor, sell the news' safeguard:
    - Positive news cannot trigger a buy if RSI is overbought (bull trap prevention).
    - Fatal negative news instantly invalidates buy signals.
    """

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        risk = config["risk"]
        self.sizer = PositionSizer(
            risk_per_trade_pct=risk["risk_per_trade_pct"],
            max_position_pct=risk["max_position_pct"],
            minimum_order_value_vnd=risk["minimum_order_value_vnd"],
            board_lot_size=risk["board_lot_size"],
        )

    def build_plan(
        self,
        result: Dict[str, Any],
        last_row: Dict[str, Any],
        regime: str,
        equity: float,
        available_cash: float,
        open_positions: int,
    ) -> Dict[str, Any]:
        trade = self.config["trade_plan"]
        risk = self.config["risk"]
        bearish_config = trade.get("bearish_exception", {})
        is_bearish = "Bearish" in regime
        close = float(result["close_price"])
        atr = float(last_row.get("atr_14") or 0.0)
        sma_20 = float(last_row.get("sma_20") or close)
        recent_low = float(last_row.get("low") or close)
        structural_stop = min(sma_20, recent_low) * (1 - trade["structural_stop_buffer_pct"])
        atr_stop = close - (atr * trade["atr_stop_multiple"])
        stop = max(0.01, min(structural_stop, atr_stop))
        risk_per_share = close - stop

        base = {
            "symbol": result["symbol"],
            "decision": "DO_NOT_BUY",
            "entry_price": round(close, 2),
            "stop_loss": round(stop, 2),
            "take_profit_1": None,
            "take_profit_2": None,
            "quantity": 0,
            "position_value": 0.0,
            "risk_amount": 0.0,
            "risk_reward_1": 0.0,
            "risk_reward_2": 0.0,
            "holding_period_sessions": trade["holding_period_sessions"],
            "execution_mode": "PAPER_ONLY",
            "reason": "",
            "invalidates_if": "Close below stop-loss, negative news breaks, or risk limits are exceeded",
        }

        exclusions = []

        # 1. Fatal News Check (Legal risk, bankruptcy, investigation, fraud)
        if result.get("has_fatal_news"):
            exclusions.append(f"CẢNH BÁO PHÁP LÝ/TIN XẤU: {'; '.join(result.get('negative_warnings', []))}")

        # 2. 'Buy the rumor, sell the news' Bull Trap Safeguard:
        # If there are strong positive catalysts (trúng thầu, cổ tức...) but RSI > 72 or already extended, reject!
        if result.get("detected_catalysts") and result.get("rsi", 0) >= 72:
            exclusions.append("Nguy cơ bẫy 'Tin ra là bán': Tin tích cực nhưng RSI quá mua (> 72), giá đã phản ánh")

        # 3. Rule Score check (adjusted by news impact)
        if result.get("rule_score", 0) < trade["min_rule_score"]:
            exclusions.append("Điểm định lượng (kèm tin tức) chưa đạt ngưỡng chuẩn (tối thiểu 70)")

        # 4. Market regime check. A Bearish exception is allowed only for
        # unusually strong, liquid, confirmed-breakout candidates.
        bearish_exception_approved = False
        if is_bearish:
            if not bearish_config.get("enabled", False):
                exclusions.append("Thị trường chung đang trong xu hướng Giảm (Bearish)")
            else:
                exception_min_score = float(
                    bearish_config.get("min_rule_score", trade["min_rule_score"])
                )
                allowed_risk_levels = set(
                    bearish_config.get("allowed_risk_levels", ["Low", "Medium"])
                )
                min_avg_volume = float(bearish_config.get("min_avg_volume_20d", 50_000))
                min_avg_value = float(bearish_config.get("min_avg_value_20d", 1_000_000_000))

                if float(result.get("rule_score", 0) or 0) < exception_min_score:
                    exclusions.append(
                        f"Ngoại lệ Bearish yêu cầu điểm định lượng tối thiểu {exception_min_score:.0f}"
                    )

                if result.get("risk_level") not in allowed_risk_levels:
                    levels = ", ".join(sorted(allowed_risk_levels))
                    exclusions.append(f"Ngoại lệ Bearish chỉ chấp nhận rủi ro: {levels}")

                avg_volume = float(result.get("avg_volume_20d", 0) or 0)
                avg_value = float(result.get("avg_value_20d", 0) or 0)
                passed_liquidity = result.get("passed_liquidity")
                if passed_liquidity is None:
                    passed_liquidity = avg_volume >= min_avg_volume and avg_value >= min_avg_value
                if not passed_liquidity or avg_volume < min_avg_volume or avg_value < min_avg_value:
                    exclusions.append(
                        "Ngoại lệ Bearish yêu cầu thanh khoản đạt chuẩn "
                        f"(TB 20 phiên >= {min_avg_volume:,.0f} CP và {min_avg_value:,.0f} VND)"
                    )

                if bearish_config.get("require_breakout", True):
                    breakout_flag = result.get("is_breakout")
                    if breakout_flag is None:
                        breakout_flag = str(result.get("breakout_status", "")).strip().lower().startswith("breakout")
                    if not breakout_flag:
                        exclusions.append("Ngoại lệ Bearish yêu cầu breakout đã được xác nhận")

                bearish_exception_approved = not exclusions

        # 5. Overbought RSI check
        if result.get("rsi", 0) >= trade["reject_rsi_above"]:
            exclusions.append("RSI nằm ở vùng quá mua rủi ro")

        # 6. Technical Risk check
        if trade["reject_high_risk"] and result.get("risk_level") == "High":
            exclusions.append("Mức độ rủi ro biến động kỹ thuật cao")

        # 7. Open positions quota
        if open_positions >= risk["max_open_positions"]:
            exclusions.append("Đã đạt giới hạn tối đa số vị thế nắm giữ đồng thời")

        # 8. Stop loss integrity
        if stop >= close or risk_per_share <= 0:
            exclusions.append("Không thể xác định ngưỡng cắt lỗ hợp lệ")

        if exclusions:
            base["reason"] = "; ".join(exclusions)
            return base

        # Calculate position size
        sizing = self.sizer.calculate(equity, available_cash, close, stop)
        if sizing.quantity == 0:
            base["reason"] = sizing.reason
            return base

        quantity = sizing.quantity
        position_value = sizing.position_value
        risk_amount = sizing.risk_amount
        reasons = ["Thỏa mãn toàn bộ tiêu chí kỹ thuật, dòng tiền và kiểm soát rủi ro"]

        if bearish_exception_approved:
            position_size_factor = float(bearish_config.get("position_size_factor", 0.5))
            position_size_factor = max(0.0, min(1.0, position_size_factor))
            lot_size = self.sizer.board_lot_size
            quantity = math.floor(sizing.quantity * position_size_factor / lot_size) * lot_size
            position_value = quantity * close
            if quantity <= 0 or position_value < self.sizer.minimum_order_value_vnd:
                base["reason"] = (
                    "Ứng viên đạt điều kiện ngoại lệ Bearish nhưng quy mô giảm theo cấu hình "
                    "không đạt lô/giá trị lệnh tối thiểu"
                )
                return base
            risk_amount = quantity * risk_per_share
            reasons.append(
                "Ngoại lệ Bearish có kiểm soát: breakout xác nhận, thanh khoản đạt, "
                f"rủi ro {result.get('risk_level')}, giảm quy mô còn {position_size_factor:.0%}"
            )

        if result.get("detected_catalysts"):
            reasons.append(f"Cộng hưởng tin tốt: {', '.join(result['detected_catalysts'])}")

        target_1 = close + risk_per_share * trade["target_one_r_multiple"]
        target_2 = close + risk_per_share * trade["target_two_r_multiple"]

        base.update({
            "decision": "BUY_CANDIDATE",
            "take_profit_1": round(target_1, 2),
            "take_profit_2": round(target_2, 2),
            "quantity": quantity,
            "position_value": round(position_value, 2),
            "risk_amount": round(risk_amount, 2),
            "risk_reward_1": trade["target_one_r_multiple"],
            "risk_reward_2": trade["target_two_r_multiple"],
            "reason": "; ".join(reasons),
        })
        return base

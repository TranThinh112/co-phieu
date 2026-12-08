from scanner.trade_plan import TradePlanEngine


def test_trade_plan_respects_position_sizing():
    config = {
        "risk": {"risk_per_trade_pct": 0.005, "max_position_pct": 0.15, "minimum_order_value_vnd": 1_000_000, "board_lot_size": 100, "max_open_positions": 5},
        "trade_plan": {"holding_period_sessions": 10, "min_rule_score": 70, "min_market_regime": "Sideways", "atr_stop_multiple": 2.0, "structural_stop_buffer_pct": 0.02, "target_one_r_multiple": 2.0, "target_two_r_multiple": 3.0, "scale_out_at_target_one_pct": 0.5, "trailing_stop_atr_multiple": 2.0, "reject_rsi_above": 75, "reject_high_risk": True},
    }
    engine = TradePlanEngine(config)
    result = {"symbol": "FPT", "close_price": 100_000, "rule_score": 80, "rsi": 60, "risk_level": "Low"}
    row = {"atr_14": 2_000, "sma_20": 98_500, "low": 99_000}
    plan = engine.build_plan(result, row, "Sideways", 100_000_000, 90_000_000, 0)
    assert plan["decision"] == "BUY_CANDIDATE"
    assert plan["quantity"] % 100 == 0
    assert plan["position_value"] <= 15_000_000
    assert plan["take_profit_2"] > plan["take_profit_1"] > plan["entry_price"] > plan["stop_loss"]


def test_trade_plan_rejects_bearish_market():
    config = {
        "risk": {"risk_per_trade_pct": 0.005, "max_position_pct": 0.15, "minimum_order_value_vnd": 1_000_000, "board_lot_size": 100, "max_open_positions": 5},
        "trade_plan": {"holding_period_sessions": 10, "min_rule_score": 70, "min_market_regime": "Sideways", "atr_stop_multiple": 2.0, "structural_stop_buffer_pct": 0.02, "target_one_r_multiple": 2.0, "target_two_r_multiple": 3.0, "scale_out_at_target_one_pct": 0.5, "trailing_stop_atr_multiple": 2.0, "reject_rsi_above": 75, "reject_high_risk": True},
    }
    plan = TradePlanEngine(config).build_plan({"symbol": "FPT", "close_price": 100_000, "rule_score": 80, "rsi": 60, "risk_level": "Low"}, {"atr_14": 2_000, "sma_20": 98_500, "low": 99_000}, "Bearish (Xu huong Giam gia)", 100_000_000, 90_000_000, 0)
    assert plan["decision"] == "DO_NOT_BUY"


def _bearish_exception_config():
    return {
        "risk": {"risk_per_trade_pct": 0.005, "max_position_pct": 0.15, "minimum_order_value_vnd": 1_000_000, "board_lot_size": 100, "max_open_positions": 5},
        "trade_plan": {
            "holding_period_sessions": 10, "min_rule_score": 70, "min_market_regime": "Sideways",
            "atr_stop_multiple": 2.0, "structural_stop_buffer_pct": 0.02, "target_one_r_multiple": 2.0,
            "target_two_r_multiple": 3.0, "scale_out_at_target_one_pct": 0.5, "trailing_stop_atr_multiple": 2.0,
            "reject_rsi_above": 75, "reject_high_risk": True,
            "bearish_exception": {
                "enabled": True, "min_rule_score": 90, "allowed_risk_levels": ["Low", "Medium"],
                "position_size_factor": 0.5, "require_breakout": True,
                "min_avg_volume_20d": 50_000, "min_avg_value_20d": 1_000_000_000,
            },
        },
    }


def _qualifying_bearish_result(**overrides):
    result = {
        "symbol": "FPT", "close_price": 10_000, "rule_score": 95, "rsi": 60, "risk_level": "Medium",
        "avg_volume_20d": 100_000, "avg_value_20d": 2_000_000_000,
        "passed_liquidity": True, "is_breakout": True,
        "breakout_status": "Breakout Kháng cự 20 Phiên",
    }
    result.update(overrides)
    return result


def test_trade_plan_allows_qualified_bearish_exception_with_reduced_size():
    plan = TradePlanEngine(_bearish_exception_config()).build_plan(
        _qualifying_bearish_result(), {"atr_14": 200, "sma_20": 9_850, "low": 9_900},
        "Bearish (Xu huong Giam gia)", 100_000_000, 90_000_000, 0
    )
    assert plan["decision"] == "BUY_CANDIDATE"
    assert plan["quantity"] == 600
    assert plan["position_value"] == 6_000_000
    assert "Ngoại lệ Bearish" in plan["reason"]


def test_trade_plan_rejects_bearish_exception_without_confirmed_breakout():
    result = _qualifying_bearish_result(is_breakout=False, breakout_status="Sát Vùng Kháng Cự (Chờ Breakout)")
    plan = TradePlanEngine(_bearish_exception_config()).build_plan(
        result, {"atr_14": 200, "sma_20": 9_850, "low": 9_900},
        "Bearish (Xu huong Giam gia)", 100_000_000, 90_000_000, 0
    )
    assert plan["decision"] == "DO_NOT_BUY"
    assert "breakout đã được xác nhận" in plan["reason"]


def test_trade_plan_rejects_bearish_exception_with_insufficient_liquidity_or_high_risk():
    result = _qualifying_bearish_result(avg_volume_20d=10_000, passed_liquidity=False, risk_level="High")
    plan = TradePlanEngine(_bearish_exception_config()).build_plan(
        result, {"atr_14": 200, "sma_20": 9_850, "low": 9_900},
        "Bearish (Xu huong Giam gia)", 100_000_000, 90_000_000, 0
    )
    assert plan["decision"] == "DO_NOT_BUY"
    assert "chỉ chấp nhận rủi ro" in plan["reason"]
    assert "thanh khoản đạt chuẩn" in plan["reason"]


def test_trade_plan_rejects_bearish_exception_with_overbought_rsi():
    plan = TradePlanEngine(_bearish_exception_config()).build_plan(
        _qualifying_bearish_result(rsi=75), {"atr_14": 200, "sma_20": 9_850, "low": 9_900},
        "Bearish (Xu huong Giam gia)", 100_000_000, 90_000_000, 0
    )
    assert plan["decision"] == "DO_NOT_BUY"
    assert "quá mua" in plan["reason"]

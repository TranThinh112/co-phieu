from web_api import DcaPreviewRequest, _decode_json, _rows_to_scan, dca_preview


def test_dca_preview_includes_fee_and_broker_rounding():
    result = dca_preview(
        DcaPreviewRequest(
            current_quantity=500,
            current_average_price=23400,
            buy_quantity=200,
            buy_price=21700,
        )
    )

    assert result["new_quantity"] == 700
    assert result["new_average_price"] == 22_920
    assert result["added_cost"] == 4_346_510


def test_scan_rows_decode_factor_json_without_changing_scalars():
    rows = _rows_to_scan([
        {
            "symbol": "CTS",
            "rule_score": 95.4,
            "positive_factors": '["RS mạnh"]',
            "risk_factors": None,
            "news_catalysts": "[]",
        }
    ])

    assert rows[0]["symbol"] == "CTS"
    assert rows[0]["rule_score"] == 95.4
    assert rows[0]["positive_factors"] == ["RS mạnh"]
    assert rows[0]["risk_factors"] == []
    assert rows[0]["news_catalysts"] == []


def test_decode_json_has_safe_fallback_for_legacy_text():
    assert _decode_json("legacy text", []) == []
    assert _decode_json('[{"name":"x"}]', {}) == [{"name": "x"}]

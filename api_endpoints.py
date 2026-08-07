# -*- coding: utf-8 -*-
"""
Compatibility API module for MEHDI GOLD AI PRO V5.

The current main.py registers these endpoints directly. This module is kept
so older deployments that still import api_endpoints do not crash.
"""
from flask import jsonify

def _has_route(app, path, method="GET"):
    for rule in app.url_map.iter_rules():
        if rule.rule == path and method in rule.methods:
            return True
    return False

def register_api(app, get_active_trade, set_active_trade, reset_trade_flags):
    """Register API routes only when they are not already present."""
    if not _has_route(app, "/api/status"):
        @app.route("/api/status", methods=["GET"])
        def api_status_compat():
            try:
                from main import SYMBOLS, daily_profit, total_profit, bot_errors, last_error_time
                return jsonify({
                    "status": "online",
                    "bot": "MEHDI GOLD AI PRO V5",
                    "symbol": SYMBOLS[0] if SYMBOLS else "XAU/USD",
                    "active_trade": get_active_trade(),
                    "daily_profit": round(daily_profit, 2),
                    "total_profit": round(total_profit, 2),
                    "bot_errors": bot_errors,
                    "last_error_time": last_error_time,
                }), 200
            except Exception as e:
                return jsonify({"status": "error", "error": str(e)}), 500

    if not _has_route(app, "/api/trade"):
        @app.route("/api/trade", methods=["GET"])
        def api_trade_compat():
            try:
                trade = get_active_trade()
                return jsonify({"active": trade is not None, "trade": trade}), 200
            except Exception as e:
                return jsonify({"error": str(e)}), 500

    if not _has_route(app, "/api/trade/reset", "POST"):
        @app.route("/api/trade/reset", methods=["POST"])
        def api_trade_reset_compat():
            try:
                set_active_trade(None)
                reset_trade_flags()
                return jsonify({"success": True, "message": "Active trade reset"}), 200
            except Exception as e:
                return jsonify({"success": False, "error": str(e)}), 500

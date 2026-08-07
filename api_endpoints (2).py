# -*- coding: utf-8 -*-
"""
MEHDI GOLD AI PRO V5
Self-contained API endpoints required by main.py.
"""

from flask import jsonify, request


def register_api(app, get_active_trade, set_active_trade, reset_trade_flags):
    """Register the API routes used by main.py."""

    @app.route("/api/status", methods=["GET"])
    def api_status():
        return jsonify({
            "status": "online",
            "active_trade": get_active_trade(),
        })

    @app.route("/api/trade", methods=["GET"])
    def api_trade():
        return jsonify({
            "active_trade": get_active_trade()
        })

    @app.route("/api/trade", methods=["POST"])
    def api_set_trade():
        data = request.get_json(silent=True)
        if data is None:
            return jsonify({"ok": False, "error": "Invalid JSON"}), 400

        set_active_trade(data)
        return jsonify({
            "ok": True,
            "active_trade": get_active_trade()
        })

    @app.route("/api/reset-flags", methods=["POST"])
    def api_reset_flags():
        reset_trade_flags()
        return jsonify({"ok": True})

    @app.route("/health", methods=["GET"])
    def health():
        return jsonify({"status": "ok"})

    return app

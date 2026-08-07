from flask import jsonify


def register_api(app, get_active_trade, set_active_trade, reset_trade_flags):

    @app.route("/api/status")
    def status():
        trade = get_active_trade()

        return jsonify({
            "status": "online",
            "active_trade": trade
        })

    @app.route("/api/trade", methods=["GET"])
    def get_trade():
        return jsonify(get_active_trade())

    @app.route("/api/trade/reset", methods=["POST"])
    def reset_trade():
        set_active_trade(None)
        reset_trade_flags()
        return jsonify({"success": True})

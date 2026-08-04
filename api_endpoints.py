"""
API Endpoints للبوت - استقبال الصفقات manual
البوت كيتسجل الصفقة وبدا يتابعها ويراقبها
"""
from flask import request, jsonify
from datetime import datetime
from config import LOT_START, SL_POINTS, TP1_POINTS, TP2_POINTS, TP3_POINTS


def register_api(app, get_active_trade, set_active_trade, reset_trade_flags):
    """
    كنسجل API endpoints على Flask app
    
    Endpoints:
    POST /api/trade        → استقبال صفقة جديدة
    GET  /api/trade/status → حالة الصفقة الحالية
    POST /api/trade/close  → إغلاق الصفقة يدوياً
    GET  /api/health       → حالة البوت
    """

    @app.route("/api/health", methods=["GET"])
    def health():
        trade = get_active_trade()
        return jsonify({
            "status": "ONLINE",
            "bot": "MEHDI GOLD AI PRO V4",
            "active_trade": trade is not None,
            "trade_info": {
                "signal": trade.get("signal"),
                "entry_price": trade.get("entry_price"),
                "entry_time": trade.get("entry_time"),
                "sl": trade.get("sl"),
                "tp1": trade.get("tp1"),
                "tp2": trade.get("tp2"),
                "tp3": trade.get("tp3"),
                "tp1_hit": trade.get("tp1_hit"),
                "tp2_hit": trade.get("tp2_hit"),
                "tp3_hit": trade.get("tp3_hit"),
            } if trade else None
        })

    @app.route("/api/trade", methods=["POST"])
    def receive_trade():
        """
        استقبال صفقة جديدة من مصدر خارجي (manual signal)
        
        JSON body:
        {
            "signal": "BUY" or "SELL",
            "price": 4071.39,
            "sl": 4051.39,
            "tp1": 4077.39,
            "tp2": 4083.39,
            "tp3": 4091.39,
            "confidence": "75%",
            "lot": 0.01
        }
        """
        trade = get_active_trade()
        if trade is not None:
            return jsonify({
                "error": "كاينة صفقة مفتوحة دابا - ما يمكنش فتح صفقة جديدة",
                "active_trade": {
                    "signal": trade.get("signal"),
                    "entry_price": trade.get("entry_price"),
                    "entry_time": trade.get("entry_time")
                }
            }), 400

        data = request.get_json()
        if not data or "signal" not in data or "price" not in data:
            return jsonify({"error": "خص signal و price"}), 400

        signal = data["signal"].upper()
        price = float(data["price"])

        if signal not in ("BUY", "SELL"):
            return jsonify({"error": "signal خصو BUY ولا SELL"}), 400

        # SL / TP
        sl = float(data.get("sl", price - SL_POINTS if signal == "BUY" else price + SL_POINTS))
        tp1 = float(data.get("tp1", price + TP1_POINTS if signal == "BUY" else price - TP1_POINTS))
        tp2 = float(data.get("tp2", price + TP2_POINTS if signal == "BUY" else price - TP2_POINTS))
        tp3 = float(data.get("tp3", price + TP3_POINTS if signal == "BUY" else price - TP3_POINTS))
        confidence = data.get("confidence", "Manual")
        lot = float(data.get("lot", LOT_START))

        new_trade = {
            "signal": signal,
            "entry_price": price,
            "sl": sl,
            "tp1": tp1,
            "tp2": tp2,
            "tp3": tp3,
            "entry_time": datetime.now().isoformat(),
            "tp1_hit": False,
            "tp2_hit": False,
            "tp3_hit": False,
            "confidence": confidence,
            "lot": lot,
            "source": "manual_api",
        }

        set_active_trade(new_trade)
        reset_trade_flags()

        return jsonify({
            "success": True,
            "message": f"الصفقة تسجلات - البوت غادي يتابعها",
            "trade": new_trade
        }), 200

    @app.route("/api/trade/status", methods=["GET"])
    def trade_status():
        """حالة الصفقة الحالية"""
        trade = get_active_trade()
        if trade is None:
            return jsonify({
                "active": False,
                "message": "ما كاينش صفقة مفتوحة"
            }), 200

        return jsonify({
            "active": True,
            "signal": trade.get("signal"),
            "entry_price": trade.get("entry_price"),
            "entry_time": trade.get("entry_time"),
            "sl": trade.get("sl"),
            "tp1": trade.get("tp1"),
            "tp2": trade.get("tp2"),
            "tp3": trade.get("tp3"),
            "tp1_hit": trade.get("tp1_hit"),
            "tp2_hit": trade.get("tp2_hit"),
            "tp3_hit": trade.get("tp3_hit"),
            "confidence": trade.get("confidence"),
            "lot": trade.get("lot"),
            "source": trade.get("source", "auto")
        }), 200

    @app.route("/api/trade/close", methods=["POST"])
    def close_trade():
        """إغلاق الصفقة الحالية يدوياً"""
        trade = get_active_trade()
        if trade is None:
            return jsonify({
                "error": "ما كاينش صفقة مفتوحة باش تسد"
            }), 400

        info = {
            "signal": trade.get("signal"),
            "entry_price": trade.get("entry_price"),
            "entry_time": trade.get("entry_time"),
            "closed_by": "manual_api",
            "closed_at": datetime.now().isoformat()
        }

        set_active_trade(None)
        reset_trade_flags()

        return jsonify({
            "success": True,
            "message": "الصفقة تسدات يدوياً",
            "trade": info
        }), 200


#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
moz1 机器人真机 HTTP 服务（方式 1: 阻塞接口）
接口阻塞等待任务完成后才返回
"""

from flask import Flask, jsonify
import time

app = Flask(__name__)


@app.route("/make", methods=["POST"])
def make():
    """统一制作接口（阻塞模式）"""
    from flask import request
    
    data = request.get_json() or {}
    item = data.get("item", "水果串")
    
    print(f"[Robot] Starting making {item}...")

    try:
        # 模拟制作过程（阻塞等待完成）
        time.sleep(3)
    except Exception as e:
        print(f"[Robot] Making failed: {e}")
        return (
            jsonify({"success": False, "error": "execution_failed", "message": str(e)}),
            500,
        )

    print(f"[Robot] {item} making completed!")

    return jsonify({"success": True, "message": f"{item} completed successfully"})


@app.route("/health", methods=["GET"])
def health_check():
    """健康检查"""
    return jsonify({"status": "ok", "robot": "moz1", "version": "1.0"})


if __name__ == "__main__":
    print("=" * 60)
    print("moz1 Robot HTTP Service")
    print("=" * 60)
    print("Robot: moz1 (Tanghulu Maker)")
    print("Mode: Blocking (接口阻塞等待完成)")
    print("Listening on: http://0.0.0.0:8100")
    print("Available endpoints:")
    print("  POST /make - Make item (blocks until done)")
    print("  GET  /health - Health check")
    print("=" * 60)

    app.run(host="0.0.0.0", port=8100, debug=False)

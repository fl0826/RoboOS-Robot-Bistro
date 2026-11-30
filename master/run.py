import json
import threading

import psutil
from agents.agent import GlobalAgent
from flask import Flask, jsonify, request
from flask_cors import CORS
from flask_socketio import SocketIO

app = Flask(__name__, static_folder="assets")
CORS(app, resources={r"/*": {"origins": "*"}})
socketio = SocketIO(app, cors_allowed_origins="*")


master_agent = GlobalAgent(config_path="config.yaml")


def send_text_to_forntend(text):
    socketio.emit("text_update", {"data": text}, namespace="/")


@app.route("/system_status", methods=["GET"])
def system_status():
    """
    Get the system status.

    Returns:
        JSON response with system status
    """
    cpu_load = psutil.cpu_percent(interval=1)

    memory = psutil.virtual_memory()
    memory_usage = memory.percent

    return jsonify(
        {
            "cpu_load": round(cpu_load, 1),
            "memory_usage": round(memory_usage, 1),
        }
    )


@app.route("/robot_status", methods=["GET"])
def robot_status():
    """
    Get the status of all robots.

    Returns:
        JSON response with robot status
    """
    try:
        registered_robots = master_agent.collaborator.read_all_agents_info()
        registered_robots_status = []
        for robot_name, robot_info in registered_robots.items():
            registered_robots_status.append(
                {
                    "robot_name": robot_name,
                    "robot_state": json.loads(robot_info).get("robot_state"),
                }
            )
        return jsonify(registered_robots_status), 200
    except Exception as e:
        return jsonify({"error": "Internal server error", "details": str(e)}), 500


@app.route("/publish_task", methods=["POST", "GET"])
def publish_task():
    """
    Publish a task to the Redis channel.

    Request JSON format:
    {
        "food_item": "糖火烧",
        "drink_item": "美式咖啡",
        "refresh": false  # Optional, default is false
    }

    Returns:
        JSON response with status or error message
    """
    if request.method == "GET":
        return jsonify({"status": "success"}), 200
    
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Invalid request - JSON body required"}), 400
        
        # 验证必需字段
        if "food_item" not in data or "drink_item" not in data:
            return jsonify({"error": "Invalid request - 'food_item' and 'drink_item' fields required"}), 400
        
        food_item = data["food_item"]
        drink_item = data["drink_item"]
        refresh = data.get("refresh", False)
        task_id = data.get("task_id")
        
        # 发布任务
        result = master_agent.publish_global_task(
            food_item=food_item,
            drink_item=drink_item,
            refresh=refresh,
            task_id=task_id
        )
        
        # 检查是否有错误
        if "error" in result:
            return jsonify(result), 400
        
        return jsonify(result), 200

    except Exception as e:
        return jsonify({"error": "Internal server error", "details": str(e)}), 500


@app.route("/get_queue_status", methods=["GET"])
def get_queue_status():
    """
    Get the current queue status.

    Returns:
        JSON response with queue length and estimated wait time
        {
            "queue_length": 3,
            "estimated_wait_time": 4.5
        }
    """
    try:
        status = master_agent.get_queue_status()
        return jsonify(status), 200
    except Exception as e:
        return jsonify({"error": "Internal server error", "details": str(e)}), 500


@app.route("/get_order_status", methods=["GET"])
def get_order_status():
    """
    Get the status of a specific order.

    Query parameters:
        order_number: Order number (required)

    Returns:
        JSON response with order status
        {
            "order_number": 5,
            "status": "making",  # queued/making/completed/failed
            "food_item": "糖火烧",
            "drink_item": "美式咖啡",
            "estimated_wait_time": 4.0  # Only for queued orders
        }
    """
    try:
        order_number = request.args.get("order_number")
        if not order_number:
            return jsonify({"error": "Invalid request - 'order_number' parameter required"}), 400
        
        try:
            order_number = int(order_number)
        except ValueError:
            return jsonify({"error": "Invalid request - 'order_number' must be an integer"}), 400
        
        # 调用agent的方法，包含等待时间计算
        order_status = master_agent.get_order_status(order_number)
        if order_status:
            return jsonify(order_status), 200
        else:
            return jsonify({"error": f"Order {order_number} not found"}), 404
        
    except Exception as e:
        return jsonify({"error": "Internal server error", "details": str(e)}), 500


# ==================== 管理接口 ====================

@app.route("/admin/recovery_status", methods=["GET"])
def admin_recovery_status():
    """获取恢复状态"""
    try:
        status = master_agent.get_recovery_status()
        return jsonify(status), 200
    except Exception as e:
        return jsonify({"error": "Internal server error", "details": str(e)}), 500


@app.route("/admin/confirm_recovery", methods=["POST"])
def admin_confirm_recovery():
    """确认开始恢复"""
    try:
        result = master_agent.confirm_recovery_start()
        return jsonify(result), 200
    except Exception as e:
        return jsonify({"error": "Internal server error", "details": str(e)}), 500


@app.route("/admin/clear_recovery", methods=["POST"])
def admin_clear_recovery():
    """清空恢复队列 - 已移除，重启后必须继续制作未完成订单"""
    return jsonify({"error": "此功能已禁用，重启后必须继续制作未完成订单"}), 400


@app.route("/admin/system_stats", methods=["GET"])
def admin_system_stats():
    """获取系统统计信息"""
    try:
        stats = master_agent.get_system_stats()
        return jsonify(stats), 200
    except Exception as e:
        return jsonify({"error": "Internal server error", "details": str(e)}), 500


@app.route("/admin/reset_database", methods=["POST"])
def admin_reset_database():
    """重置数据库"""
    try:
        data = request.get_json()
        if not data or "auth_key" not in data:
            return jsonify({"error": "Invalid request - 'auth_key' field required"}), 400
        
        auth_key = data["auth_key"]
        result = master_agent.reset_system_database(auth_key)
        return jsonify(result), 200
    except Exception as e:
        return jsonify({"error": "Internal server error", "details": str(e)}), 500


if __name__ == "__main__":
    print("=" * 60)
    print("🤖 RoboOS Master 启动中...")
    print("=" * 60)
    print("✅ Agent 初始化完成")
    print("🌐 Flask API 服务: http://0.0.0.0:5000")
    print("💡 Gradio 管理界面: 请手动运行 python gradio_test_ui.py")
    print("=" * 60)
    
    # 运行 Flask 应用（主线程）
    app.run(host="0.0.0.0", port=5000)

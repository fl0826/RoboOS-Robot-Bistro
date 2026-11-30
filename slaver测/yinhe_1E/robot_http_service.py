#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
机器人3 HTTP服务 - 银河通用G1零售货架
部署到真机: 192.168.40.223:8003
"""

from flask import Flask, request, jsonify
import threading
import time

app = Flask(__name__)


class RetailRobot:
    """零售货架机器人控制器"""
    
    def __init__(self):
        self.is_busy = False
        self.lock = threading.Lock()
        
        # 可用商品列表
        self.available_items = [
            "北冰洋", "豌豆黄", "糖火烧", 
            "可乐", "雪碧", "矿泉水"
        ]
    
    def get_item_task(self, item_name):
        """实际的取货逻辑（在线程中执行）"""
        try:
            print(f"[Task] 开始从货架取{item_name}...")
            
            # 检查商品是否存在
            if item_name not in self.available_items:
                print(f"[Error] 商品不存在: {item_name}")
                return False
            
            # TODO: 替换为真实的机器人API调用
            # 例如：
            # import rospy
            # rospy.call_service('/retail_shelf/get_item', 
            #                   GetItemRequest(item_name=item_name))
            
            # 模拟75秒取货时间
            time.sleep(75)
            
            print(f"[Task] {item_name}已取出")
            return True
            
        except Exception as e:
            print(f"[Error] 取货失败: {e}")
            return False
        
        finally:
            # 释放忙碌状态
            with self.lock:
                self.is_busy = False
            print("[Task] 机器人已就绪，可接受新任务")
    
    def get_item(self, item_name):
        """
        从货架取商品（非阻塞）
        Args:
            item_name: 商品名称
        Returns:
            dict: {"success": bool, "message": str}
        """
        # 检查是否忙碌
        with self.lock:
            if self.is_busy:
                return {
                    "success": False,
                    "message": f"机器人正忙，无法取{item_name}"
                }
            self.is_busy = True
        
        # 启动线程执行任务
        task_thread = threading.Thread(
            target=self.get_item_task,
            args=(item_name,),
            daemon=True
        )
        task_thread.start()
        
        return {
            "success": True,
            "message": f"开始取{item_name}，预计75秒完成"
        }


# 创建全局机器人实例
robot = RetailRobot()


# ========================================
# HTTP API 接口
# ========================================

@app.route('/health', methods=['GET'])
def health_check():
    """健康检查"""
    return jsonify({
        "status": "ok",
        "service": "retail_robot",
        "robot": "yinhe_g1_retail",
        "busy": robot.is_busy,
        "available_items": robot.available_items
    })


@app.route('/get_item', methods=['POST'])
def get_item():
    """
    从货架取商品
    Body: {"item_name": "北冰洋"}
    """
    print("[HTTP] 收到取货请求")
    
    data = request.json
    item_name = data.get('item_name')
    
    if not item_name:
        return jsonify({
            "success": False,
            "message": "缺少参数: item_name"
        }), 400
    
    print(f"[HTTP] 商品名称: {item_name}")
    
    result = robot.get_item(item_name)
    
    print(f"[HTTP] 返回结果: {result}")
    
    if result["success"]:
        return jsonify(result), 200
    else:
        return jsonify(result), 409  # 409 Conflict (busy)


@app.route('/status', methods=['GET'])
def get_status():
    """获取机器人状态"""
    return jsonify({
        "busy": robot.is_busy,
        "message": "忙碌中" if robot.is_busy else "空闲"
    })


@app.route('/items', methods=['GET'])
def list_items():
    """列出可用商品"""
    return jsonify({
        "available_items": robot.available_items
    })


if __name__ == '__main__':
    print("=" * 60)
    print("银河通用G1零售货架 HTTP 服务")
    print("=" * 60)
    print("启动服务: http://0.0.0.0:8003")
    print("可用接口:")
    print("  GET  /health    - 健康检查")
    print("  GET  /status    - 获取状态")
    print("  GET  /items     - 列出商品")
    print("  POST /get_item  - 取货")
    print("=" * 60)
    print(f"可用商品: {robot.available_items}")
    print("=" * 60)
    
    # 启动 Flask 服务器
    app.run(host='0.0.0.0', port=8003, debug=False)

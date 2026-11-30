#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
机器人 HTTP 服务 - 部署到真机
提供 HTTP 接口供 skill.py 调用
"""

from flask import Flask, request, jsonify
import rospy
import subprocess
import os
import threading

app = Flask(__name__)

class RobotController:
    """机器人控制器"""
    
    def __init__(self):
        # 初始化 ROS 节点（允许匿名，避免冲突）
        try:
            rospy.init_node('robot_http_service', anonymous=True, disable_signals=True)
            rospy.loginfo("Robot HTTP Service started")
        except rospy.exceptions.ROSException as e:
            print(f"ROS init warning: {e}")
            print("Continuing without ROS node initialization...")
        
        # 状态标志
        self.is_busy = False
        self.lock = threading.Lock()
    
    def call_control_mode_service(self):
        """切换控制模式"""
        cmd = 'rosservice call /humanoid_change_arm_ctrl_mode "control_mode: 2"'
        rospy.loginfo(f"Switching control mode: {cmd}")
        ret = subprocess.call(cmd, shell=True)
        return ret == 0
    
    def play_bag_task(self, bag_path):
        """播放 rosbag（在线程中执行）"""
        try:
            rospy.loginfo(f"Starting task: {bag_path}")
            
            # 1. 切换控制模式
            if not self.call_control_mode_service():
                rospy.logerr("Failed to switch control mode")
                return False
            
            # 2. 检查文件是否存在
            if not os.path.exists(bag_path):
                rospy.logerr(f"File not found: {bag_path}")
                return False
            
            # 3. 播放 rosbag
            rospy.loginfo(f"Playing bag: {bag_path}")
            ret = subprocess.call(["rosbag", "play", bag_path])
            rospy.loginfo(f"Bag playback finished: {bag_path}")
            
            return ret == 0
            
        except Exception as e:
            rospy.logerr(f"Task execution error: {e}")
            return False
        
        finally:
            # 释放忙碌状态
            with self.lock:
                self.is_busy = False
            rospy.loginfo("Task completed, ready for new commands")
    
    def play_trajectory(self, bag_name):
        """
        播放轨迹
        Args:
            bag_name: rosbag 文件名或完整路径
        Returns:
            dict: {"success": bool, "message": str}
        """
        # 检查是否忙碌
        with self.lock:
            if self.is_busy:
                return {
                    "success": False,
                    "message": f"Robot is busy, cannot play: {bag_name}"
                }
            self.is_busy = True
        
        # 处理路径
        if not os.path.isabs(bag_name):
            # 如果不是绝对路径，使用默认路径
            default_path = "/home/lab/kuavo-ros-control/src/zgc_demo/rosbag"
            bag_path = os.path.join(default_path, bag_name)
        else:
            bag_path = bag_name
        
        # 启动线程执行任务
        task_thread = threading.Thread(
            target=self.play_bag_task, 
            args=(bag_path,)
        )
        task_thread.setDaemon(True)
        task_thread.start()
        
        return {
            "success": True,
            "message": f"Started playing trajectory: {bag_name}"
        }


# 创建全局机器人控制器实例
robot = RobotController()


# ========================================
# HTTP API 接口
# ========================================

@app.route('/health', methods=['GET'])
def health_check():
    """健康检查"""
    return jsonify({
        "status": "ok",
        "service": "robot_http_service",
        "busy": robot.is_busy
    })


@app.route('/play_trajectory', methods=['POST'])
def play_trajectory():
    """
    播放轨迹
    Body: {"bag_name": "zgc3_v6.bag"}
    """
    print(f"[HTTP] Received play_trajectory request")  # 增加日志
    
    data = request.json
    bag_name = data.get('bag_name')
    
    print(f"[HTTP] bag_name: {bag_name}")  # 增加日志
    
    if not bag_name:
        return jsonify({
            "success": False,
            "message": "Missing parameter: bag_name"
        }), 400
    
    result = robot.play_trajectory(bag_name)
    
    print(f"[HTTP] Result: {result}")  # 增加日志
    
    if result["success"]:
        return jsonify(result)
    else:
        return jsonify(result), 409  # 409 Conflict (busy)


@app.route('/status', methods=['GET'])
def get_status():
    """获取机器人状态"""
    return jsonify({
        "busy": robot.is_busy,
        "message": "Busy" if robot.is_busy else "Idle"
    })


if __name__ == '__main__':
    print("=" * 60)
    print("Robot HTTP Service")
    print("=" * 60)
    print("Starting HTTP server on http://0.0.0.0:8001")
    print("Available endpoints:")
    print("  GET  /health          - Health check")
    print("  GET  /status          - Get robot status")
    print("  POST /play_trajectory - Play trajectory")
    print("=" * 60)
    
    # 启动 Flask 服务器
    app.run(host='0.0.0.0', port=8001, debug=False)

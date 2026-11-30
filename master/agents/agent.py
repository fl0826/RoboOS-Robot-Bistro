import asyncio
import json
import logging
import os
import threading
import uuid
from typing import Dict

import yaml
from meal_combos import get_order_workflow, list_available_items, validate_order
from flag_scale.flagscale.agent.collaboration import Collaborator
from database import DatabaseManager


class GlobalAgent:
    def __init__(self, config_path="config.yaml"):
        """Initialize GlobalAgent"""
        self._init_config(config_path)
        self._init_logger(self.config["logger"])
        
        # 设置所有第三方库的日志级别，避免显示过多调试信息
        import logging
        logging.getLogger('flag_scale').setLevel(logging.ERROR)
        logging.getLogger('Collaborator').setLevel(logging.ERROR)
        logging.getLogger('redis').setLevel(logging.ERROR)
        
        self.collaborator = Collaborator.from_config(self.config["collaborator"])

        self.logger.info(f"Configuration loaded from {config_path} ...")
        self.logger.info(f"Master Configuration:\n{self.config}")

        self._init_scene(self.config["profile"])
        self._start_listener()
        
        # 数据库初始化
        self.db = DatabaseManager()
        
        # 订单队列：支持并行制作，串行配送
        self.order_queue = []  # 等待制作的订单队列
        self.making_orders = {}  # 正在制作的订单 {order_number: order_info}
        self.delivery_queue = []  # 等待配送的订单队列
        self.queue_lock = threading.Lock()
        self.is_delivering = False  # 是否正在配送
        self.max_parallel_orders = 2  # 最大并行制作订单数
        
        # 机器人占用状态追踪：{robot_name: {"status": "idle/making/waiting_grab", "order_number": int, "item": str}}
        self.robot_occupation = {}
        self.robot_occupation_lock = threading.Lock()
        
        # 失败订单处理锁：确保同一时间只处理一个失败订单
        self.failed_order_processing_lock = threading.Lock()
        
        # 系统暂停标志：当处理失败订单时暂停所有队列处理
        self.system_paused = False
        self.system_pause_lock = threading.Lock()
        
        # 失败订单队列：用于在主线程中处理用户输入
        self.failed_orders_queue = []
        self.failed_orders_lock = threading.Lock()
        
        # 订单号计数器：从数据库恢复
        self.order_number = 0
        self.order_number_lock = threading.Lock()
        
        # 订单状态管理：{order_number: {"status": "queued/making/completed/failed", "food_item": "xxx", "drink_item": "xxx", "task_id": "xxx"}}
        self.order_status = {}
        self.order_status_lock = threading.Lock()
        
        # 任务结果存储：{task_id: {"robot_name": result}}
        self.task_results = {}
        self.task_results_lock = threading.Lock()
        
        # 启动恢复检查
        self._startup_recovery()
        
        # 启动订单处理线程
        threading.Thread(target=self._process_make_queue, daemon=True).start()  # 制作队列处理
        threading.Thread(target=self._process_delivery_queue, daemon=True).start()  # 配送队列处理
        threading.Thread(target=self._process_failed_orders, daemon=False).start()  # 失败订单处理（非daemon，可读取stdin）
        
        # 加载动态食品+饮品配置
        available_items = list_available_items()
        self.logger.info("Loaded available items:")
        self.logger.info(f"  Foods: {', '.join(available_items['foods'])}")
        self.logger.info(f"  Drinks: {', '.join(available_items['drinks'])}")

    def _init_logger(self, logger_config):
        """Initialize an independent logger for GlobalAgent"""
        self.logger = logging.getLogger(logger_config["master_logger_name"])
        self.logger.propagate = False
        logger_file = logger_config["master_logger_file"]
        os.makedirs(os.path.dirname(logger_file), exist_ok=True)
        file_handler = logging.FileHandler(logger_file, encoding='utf-8')

        # Set the logging level
        if logger_config["master_logger_level"] == "DEBUG":
            self.logger.setLevel(logging.DEBUG)
            file_handler.setLevel(logging.DEBUG)
        elif logger_config["master_logger_level"] == "INFO":
            self.logger.setLevel(logging.INFO)
            file_handler.setLevel(logging.INFO)
        elif logger_config["master_logger_level"] == "WARNING":
            self.logger.setLevel(logging.WARNING)
            file_handler.setLevel(logging.WARNING)
        elif logger_config["master_logger_level"] == "ERROR":
            self.logger.setLevel(logging.ERROR)
            file_handler.setLevel(logging.ERROR)

        formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
        file_handler.setFormatter(formatter)
        self.logger.addHandler(file_handler)
        
        # 添加控制台输出 handler
        console_handler = logging.StreamHandler()
        console_handler.setLevel(self.logger.level)
        console_handler.setFormatter(formatter)
        self.logger.addHandler(console_handler)
        
        # 确保日志立即写入文件 - 使用无缓冲模式
        file_handler.stream.reconfigure(line_buffering=True)

    def _init_config(self, config_path="config.yaml"):
        """Initialize configuration"""
        with open(config_path, "r", encoding="utf-8") as f:
            self.config = yaml.safe_load(f)

    def _init_scene(self, scene_config):
        """Initialize scene object"""
        path = scene_config["path"]
        if not os.path.exists(path):
            self.logger.error(f"Scene config file {path} does not exist.")
            raise FileNotFoundError(f"Scene config file {path} not found.")
        with open(path, "r", encoding="utf-8") as f:
            self.scene = yaml.safe_load(f)

        scenes = self.scene.get("scene", [])
        for scene_info in scenes:
            scene_name = scene_info.pop("name", None)
            if scene_name:
                self.collaborator.record_environment(scene_name, json.dumps(scene_info))
            else:
                print("Warning: Missing 'name' in scene_info:", scene_info)

    def _handle_register(self, robot_name: Dict) -> None:
        """Listen for robot registrations."""
        robot_info = self.collaborator.read_agent_info(robot_name)
        self.logger.info(
            f"AGENT_REGISTRATION: {robot_name} \n {json.dumps(robot_info, ensure_ascii=False, indent=2)}"
        )

        # Register functions for processing robot execution results in the brain
        channel_r2b = f"{robot_name}_to_RoboOS"
        threading.Thread(
            target=lambda: self.collaborator.listen(channel_r2b, self._handle_result),
            daemon=True,
            name=channel_r2b,
        ).start()

        self.logger.info(
            f"RoboOS has listened to [{robot_name}] by channel [{channel_r2b}]"
        )

    def _handle_result(self, data: str):
        data = json.loads(data)

        """Handle results from agents."""
        robot_name = data.get("robot_name")
        subtask_handle = data.get("subtask_handle")
        subtask_result = data.get("subtask_result")
        task_id = data.get("task_id")

        if robot_name and subtask_handle and subtask_result:
            # 存储任务结果
            if task_id:
                with self.task_results_lock:
                    if task_id not in self.task_results:
                        self.task_results[task_id] = {}
                    self.task_results[task_id][robot_name] = subtask_result
            
            self.collaborator.update_agent_busy(robot_name, False)

        else:
            self.logger.warning(f"[WARNING] Incomplete result from {robot_name}")

    def _get_task_result(self, task_id: str, robot_name: str, timeout: int = 120) -> Dict:
        """
        获取指定任务的执行结果
        
        Args:
            task_id: 任务ID
            robot_name: 机器人名称
            timeout: 超时时间（秒）
        
        Returns:
            Dict: 执行结果 {"success": bool, "code": int, "message": str}
        """
        import time
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            with self.task_results_lock:
                if task_id in self.task_results and robot_name in self.task_results[task_id]:
                    result = self.task_results[task_id][robot_name]
                    
                    # 解析结果
                    if isinstance(result, dict):
                        return result
                    elif isinstance(result, str):
                        if "成功" in result or "Success" in result or "success" in result:
                            return {"success": True, "code": 0, "message": result}
                        else:
                            import re
                            match = re.search(r'code[=:]?\s*(\d+)', result)
                            code = int(match.group(1)) if match else 1
                            return {"success": False, "code": code, "message": result}
                    else:
                        return {"success": False, "code": 1, "message": str(result)}
            
            time.sleep(0.1)
        
        # 超时
        return {"success": False, "code": -1, "message": "任务执行超时"}
    
    def _clear_task_result(self, task_id: str, robot_name: str = None):
        """清除任务结果"""
        with self.task_results_lock:
            if task_id in self.task_results:
                if robot_name:
                    self.task_results[task_id].pop(robot_name, None)
                else:
                    self.task_results.pop(task_id, None)

    def _start_listener(self):
        """Start listen in a background thread."""
        threading.Thread(
            target=lambda: self.collaborator.listen(
                "AGENT_REGISTRATION", self._handle_register
            ),
            daemon=True,
        ).start()
        self.logger.info("Started listening for robot registrations...")

    def get_queue_status(self) -> Dict:
        """
        获取队列状态 - 优化版：快速读取，保证数据正确性
        
        Returns:
            Dict: {"queue_length": int, "estimated_wait_time": float}
        """
        import time
        
        # 尝试快速获取锁（最多等待10ms）
        queue_length = 0
        try:
            if self.queue_lock.acquire(timeout=0.01):  # 10ms超时
                try:
                    # 队列长度 = 等待制作 + 正在制作（只包含未完成制作的订单）
                    queue_length = len(self.order_queue) + len(self.making_orders)
                    # 更新缓存（带时间戳）
                    self._last_queue_data = {
                        "length": queue_length,
                        "timestamp": time.time()
                    }
                finally:
                    self.queue_lock.release()
            else:
                # 锁被占用，使用缓存值（检查时效性）
                cached = getattr(self, '_last_queue_data', None)
                if cached and (time.time() - cached["timestamp"] < 2.0):  # 缓存2秒内有效
                    queue_length = cached["length"]
                else:
                    # 缓存过期或不存在，使用保守估计
                    queue_length = getattr(self, '_fallback_queue_length', 0)
        except Exception:
            # 异常情况，使用保守估计
            queue_length = getattr(self, '_fallback_queue_length', 0)
        
        # 更新备用值（用于下次估算）
        self._fallback_queue_length = queue_length
        
        estimated_wait_time = queue_length * 2.0  # 每单2分钟
        
        return {
            "queue_length": queue_length,
            "estimated_wait_time": round(estimated_wait_time, 1)
        }
    
    def get_order_status(self, order_number: int) -> Dict:
        """
        获取订单状态 - 直接从数据库查询（数据库是唯一真实来源）
        
        Args:
            order_number: 订单号
        
        Returns:
            Dict: 订单状态信息，如果订单不存在则返回None
        """
        try:
            db_order = self.db.get_order_by_number(order_number)
            if not db_order:
                return None
            
            # 基本订单信息
            result = {
                "order_number": db_order['order_number'],
                "status": db_order['status'],
                "food_item": db_order['food_item'],
                "drink_item": db_order['drink_item']
            }
            
            # 只有queued状态的订单才计算等待时间（making状态表示正在制作，无需等待）
            if db_order['status'] == 'queued':
                estimated_wait_time = self._calculate_order_wait_time(order_number)
                result["estimated_wait_time"] = estimated_wait_time
            
            return result
        except Exception as e:
            self.logger.error(f"查询订单状态失败: {str(e)}")
            return None
    
    def _calculate_order_wait_time(self, target_order_number: int) -> float:
        """
        计算指定订单的等待时间（不包括订单本身的制作时间）
        
        Args:
            target_order_number: 目标订单号
        
        Returns:
            float: 预计等待时间（分钟）
        """
        try:
            with self.queue_lock:
                # 1. 如果目标订单已经在制作中，等待时间为0（正在制作，不需要等待）
                if target_order_number in self.making_orders:
                    return 0.0
                
                # 2. 统计制作中的订单数量（都在目标订单前面）
                making_count = len(self.making_orders)
                
                # 3. 统计在目标订单之前的等待订单数量
                waiting_before = 0
                for order in self.order_queue:
                    if order["order_number"] < target_order_number:
                        waiting_before += 1
                
                # 4. 总的前面订单数 = 制作中 + 前面等待的
                total_ahead = making_count + waiting_before
                
                # 5. 等待时间 = 前面订单数 * 每单2分钟（不包括目标订单本身）
                estimated_wait_time = total_ahead * 2.0
                
                return round(estimated_wait_time, 1)
        except Exception:
            # 异常情况返回保守估计
            return 0.0
    
    def _update_order_status(self, order_number: int, status: str):
        """更新订单状态"""
        with self.order_status_lock:
            if order_number in self.order_status:
                self.order_status[order_number]["status"] = status
        
        # 同步到数据库
        self.db.update_order_status(order_number, status)

    def _startup_recovery(self):
        """启动时恢复系统状态"""
        # 1. 恢复订单号
        max_order = self.db.get_max_order_number()
        with self.order_number_lock:
            self.order_number = max_order
        
        # 2. 检查是否有未完成订单
        queued_orders = self.db.get_orders_by_status('queued')
        making_orders = self.db.get_orders_by_status('making')
        
        if queued_orders or making_orders:
            # 有未完成订单，设置恢复标志
            self.need_recovery_confirm = True
            self.pending_orders = queued_orders + making_orders
            
            self.logger.info("="*60)
            self.logger.info("🔄 检测到系统重启，发现未完成订单")
            self.logger.info("="*60)
            self.logger.info(f"📊 订单统计:")
            self.logger.info(f"   - 已完成: {self.db.count_orders_by_status('completed')} 单")
            self.logger.info(f"   - 失败: {self.db.count_orders_by_status('failed')} 单")
            self.logger.info(f"   - 待处理: {len(self.pending_orders)} 单")
            self.logger.info(f"   - 下个订单号: {max_order + 1}")
            self.logger.info("="*60)
            self.logger.info("⏸️  系统已暂停，等待 Gradio 管理界面确认开始")
            self.logger.info("="*60)
        else:
            self.logger.info(f"✅ 系统正常启动，下个订单号: {max_order + 1}")

    def confirm_recovery_start(self):
        """确认开始恢复（由 Gradio 调用）"""
        if not hasattr(self, 'need_recovery_confirm'):
            return {"status": "error", "message": "无需恢复"}
        
        try:
            # 制作中的订单重新排队
            for order_data in self.pending_orders:
                if order_data['status'] == 'making':
                    self.db.update_order_status(order_data['order_number'], 'queued')
            
            # 重新获取所有排队订单
            all_queued = self.db.get_orders_by_status('queued')
            all_queued.sort(key=lambda x: x['order_number'])
            
            # 重建队列
            with self.queue_lock:
                for order_data in all_queued:
                    order = {
                        "task_id": str(uuid.uuid4()).replace("-", ""),
                        "order_number": order_data['order_number'],
                        "order_config": get_order_workflow(order_data['food_item'], order_data['drink_item']),
                        "refresh": False,
                        "food_item": order_data['food_item'],
                        "drink_item": order_data['drink_item']
                    }
                    self.order_queue.append(order)
                    
                    # 恢复内存中的订单状态
                    with self.order_status_lock:
                        self.order_status[order_data['order_number']] = {
                            "order_number": order_data['order_number'],
                            "status": "queued",
                            "food_item": order_data['food_item'],
                            "drink_item": order_data['drink_item'],
                            "task_id": order["task_id"]
                        }
            
            # 设置需要初始复位标志
            self.need_initial_reset = True
            
            # 清除恢复标志
            delattr(self, 'need_recovery_confirm')
            delattr(self, 'pending_orders')
            
            self.logger.info(f"✅ 恢复完成，队列中有 {len(all_queued)} 个订单")
            
            # 关键：重启恢复后，立即执行乐聚初始复位
            self.logger.info("🔄 重启恢复，执行乐聚初始复位...")
            self._reset_leju_after_failure()
            
            self.logger.info("🚀 系统开始工作...")
            
            return {
                "status": "success", 
                "message": f"恢复完成，{len(all_queued)} 个订单已加入队列",
                "recovered_orders": len(all_queued)
            }
            
        except Exception as e:
            self.logger.error(f"恢复失败: {str(e)}")
            return {"status": "error", "message": f"恢复失败: {str(e)}"}

    def clear_recovery_queue(self):
        """清空恢复队列（由 Gradio 调用）"""
        if not hasattr(self, 'need_recovery_confirm'):
            return {"status": "error", "message": "无需清空"}
        
        try:
            # 将所有待处理订单标记为失败
            failed_count = 0
            for order_data in self.pending_orders:
                self.db.update_order_status(order_data['order_number'], 'failed')
                failed_count += 1
            
            # 清除恢复标志
            delattr(self, 'need_recovery_confirm')
            delattr(self, 'pending_orders')
            
            self.logger.info(f"✅ 队列已清空，{failed_count} 个订单标记为失败")
            
            return {
                "status": "success", 
                "message": f"队列已清空，{failed_count} 个订单标记为失败",
                "cleared_orders": failed_count
            }
            
        except Exception as e:
            self.logger.error(f"清空队列失败: {str(e)}")
            return {"status": "error", "message": f"清空队列失败: {str(e)}"}

    def get_recovery_status(self):
        """获取恢复状态（由 Gradio 调用）"""
        if not hasattr(self, 'need_recovery_confirm'):
            return {"need_recovery": False}
        
        return {
            "need_recovery": True,
            "pending_orders": len(self.pending_orders),
            "orders": [
                {
                    "order_number": order['order_number'],
                    "food_item": order['food_item'],
                    "drink_item": order['drink_item'],
                    "status": order['status']
                }
                for order in self.pending_orders[:10]  # 只返回前10个
            ],
            "total_completed": self.db.count_orders_by_status('completed'),
            "total_failed": self.db.count_orders_by_status('failed')
        }

    def reset_system_database(self, auth_key: str = None):
        """重置系统数据库（由 Gradio 调用）"""
        if auth_key != "ROBOOS_RESET_2024":
            return {"status": "error", "message": "无权限操作"}
        
        try:
            # 清空数据库
            self.db.clear_all_orders()
            
            # 重置内存状态
            with self.order_number_lock:
                self.order_number = 0
            
            with self.queue_lock:
                self.order_queue.clear()
                self.making_orders.clear()
                self.delivery_queue.clear()
                self.is_delivering = False
            
            with self.order_status_lock:
                self.order_status.clear()
            
            # 重置机器人状态
            with self.robot_occupation_lock:
                self.robot_occupation.clear()
            
            self.logger.info("✅ 系统数据库已重置，订单号将从1开始")
            
            return {
                "status": "success", 
                "message": "系统已重置，订单号将从1开始"
            }
            
        except Exception as e:
            self.logger.error(f"重置系统失败: {str(e)}")
            return {"status": "error", "message": f"重置失败: {str(e)}"}

    def retry_failed_order(self, order_number: int):
        """重新制作失败订单（由 Gradio 调用）"""
        try:
            # 获取订单信息
            order_info = self.db.get_order_by_number(order_number)
            if not order_info or order_info['status'] != 'failed':
                return {"status": "error", "message": f"订单#{order_number} 不存在或状态不正确"}
            
            # 重新生成订单对象
            order = {
                "task_id": str(uuid.uuid4()).replace("-", ""),
                "order_number": order_number,
                "order_config": get_order_workflow(order_info['food_item'], order_info['drink_item']),
                "refresh": False,
                "food_item": order_info['food_item'],
                "drink_item": order_info['drink_item']
            }
            
            # 更新状态为排队
            self.db.update_order_status(order_number, "queued")
            
            # 加入队列
            with self.queue_lock:
                # 按订单号插入到正确位置
                inserted = False
                for i, existing_order in enumerate(self.order_queue):
                    if order_number < existing_order['order_number']:
                        self.order_queue.insert(i, order)
                        inserted = True
                        break
                
                if not inserted:
                    self.order_queue.append(order)
            
            # 更新内存状态
            with self.order_status_lock:
                self.order_status[order_number] = {
                    "order_number": order_number,
                    "status": "queued",
                    "food_item": order_info['food_item'],
                    "drink_item": order_info['drink_item'],
                    "task_id": order["task_id"]
                }
            
            self.logger.info(f"🔄 订单#{order_number} 已重新加入制作队列")
            
            return {
                "status": "success", 
                "message": f"订单#{order_number} 已重新加入制作队列"
            }
            
        except Exception as e:
            self.logger.error(f"重试订单#{order_number}失败: {str(e)}")
            return {"status": "error", "message": f"重试失败: {str(e)}"}

    def get_system_stats(self):
        """获取系统统计信息（由 Gradio 调用）- 优化版：快速读取，保证数据正确性"""
        import time
        
        try:
            # 尝试快速获取内存状态
            current_making = 0
            current_queued = 0
            current_delivery = 0
            is_delivering = False
            
            if self.queue_lock.acquire(timeout=0.01):  # 10ms超时
                try:
                    current_making = len(self.making_orders)
                    current_queued = len(self.order_queue)
                    current_delivery = len(self.delivery_queue)
                    is_delivering = self.is_delivering
                    
                    # 更新缓存（带时间戳）
                    self._last_stats_data = {
                        "making": current_making,
                        "queued": current_queued,
                        "delivery": current_delivery,
                        "delivering": is_delivering,
                        "timestamp": time.time()
                    }
                finally:
                    self.queue_lock.release()
            else:
                # 锁被占用，使用缓存值（检查时效性）
                cached = getattr(self, '_last_stats_data', None)
                if cached and (time.time() - cached["timestamp"] < 2.0):  # 缓存2秒内有效
                    current_making = cached["making"]
                    current_queued = cached["queued"]
                    current_delivery = cached["delivery"]
                    is_delivering = cached["delivering"]
                else:
                    # 缓存过期，使用保守估计（从数据库推算）
                    total_orders = self.db.count_orders()
                    completed_orders = self.db.count_orders_by_status('completed')
                    failed_orders = self.db.count_orders_by_status('failed')
                    # 估算：总订单 - 完成 - 失败 = 进行中
                    estimated_active = max(0, total_orders - completed_orders - failed_orders)
                    current_making = min(estimated_active, 2)  # 最多2个制作中
                    current_queued = max(0, estimated_active - current_making)
            
            return {
                "total_orders": self.db.count_orders(),
                "completed_orders": self.db.count_orders_by_status('completed'),
                "failed_orders": self.db.count_orders_by_status('failed'),
                "making_orders": current_making,
                "queued_orders": current_queued,
                "delivery_queue": current_delivery,
                "is_delivering": is_delivering,
                "next_order_number": self.order_number + 1,
                "recent_orders": self.db.get_recent_orders(100)
            }
        except Exception as e:
            self.logger.error(f"获取系统统计失败: {str(e)}")
            return {"error": str(e)}

    def publish_global_task(self, food_item: str, drink_item: str, refresh: bool, task_id: str = None) -> Dict:
        """
        发布全局任务 - 动态食品+饮品组合
        
        注意：新订单会加入队列，系统按顺序处理
        
        Args:
            food_item: 食品名称
            drink_item: 饮品名称
            refresh: 是否刷新机器人状态
            task_id: 任务ID（可选）
        
        Returns:
            Dict: 任务执行结果
        """
        # 1. 验证订单
        is_valid, error_msg = validate_order(food_item, drink_item)
        if not is_valid:
            self.logger.error(error_msg)
            available_items = list_available_items()
            return {
                "error": error_msg,
                "available_items": available_items
            }
        
        # 2. 生成工作流配置
        order_config = get_order_workflow(food_item, drink_item)
        
        # 3. 生成任务ID
        task_id = task_id or str(uuid.uuid4()).replace("-", "")
        
        # 4. 生成订单号（自增）
        with self.order_number_lock:
            self.order_number += 1
            order_number = self.order_number
        
        # 5. 保存到数据库
        self.db.create_order(order_number, food_item, drink_item)
        
        # 6. 记录订单状态
        with self.order_status_lock:
            self.order_status[order_number] = {
                "order_number": order_number,
                "status": "queued",
                "food_item": food_item,
                "drink_item": drink_item,
                "task_id": task_id
            }
        
        # 6. 加入订单队列（优化：快速获取锁，立即释放）
        order = {
            "task_id": task_id,
            "order_number": order_number,
            "order_config": order_config,
            "refresh": refresh,
            "food_item": food_item,
            "drink_item": drink_item
        }
        
        # 快速获取队列信息并加入订单
        with self.queue_lock:
            self.order_queue.append(order)
            queue_position = len(self.order_queue) - 1  # 前面有几单等待
            current_making = len(self.making_orders)
        
        # 使用统一的等待时间计算方法
        estimated_wait_time = self._calculate_order_wait_time(order_number)
        
        self.logger.info(f"📋 订单#{order_number} ({food_item}+{drink_item}) 加入队列 [制作中:{current_making}/2, 等待:{queue_position}]")

        return {
            "status": "success",
            "order_number": order_number,
            "queue_position": queue_position,
            "estimated_wait_time": estimated_wait_time
        }

    def _process_make_queue(self):
        """
        制作队列处理线程：维持最多2个订单并行制作
        
        关键逻辑：
        - 队列里固定2个订单（制作中 + 等待配送 + 正在配送）
        - 只有配送完成后，下一个订单才能加入队列
        - 制作任务是并行的，但需要避免点位冲突
        """
        import time
        
        while True:
            # 检查是否需要恢复确认（重启后）
            if hasattr(self, 'need_recovery_confirm'):
                time.sleep(0.5)
                continue
            
            # 检查系统是否暂停（处理失败订单时）
            with self.system_pause_lock:
                if self.system_paused:
                    time.sleep(0.5)
                    continue
            
            orders_to_start = []
            
            # 检查是否可以开始新的制作任务
            with self.queue_lock:
                # 当前制作中的订单数量
                current_making = len(self.making_orders)
                
                # 等待配送的订单数量（不在制作队列中的）
                # 注意：订单可能同时在making_orders和delivery_queue中（食品完成但饮品还在制作）
                waiting_delivery_only = 0
                for order in self.delivery_queue:
                    if order["order_number"] not in self.making_orders:
                        waiting_delivery_only += 1
                
                # 正在配送的订单数量（0或1）
                delivering_count = 1 if self.is_delivering else 0
                
                # 总的"队列中"订单数 = 制作中 + 纯等待配送（不在制作中） + 正在配送
                total_in_queue = current_making + waiting_delivery_only + delivering_count
                
                # 关键：只有队列中的订单数小于2，才能加入新订单
                # 这意味着只有配送完成后，下一个订单才能加入
                can_start = min(
                    self.max_parallel_orders - total_in_queue,
                    len(self.order_queue)
                )
                
                # 从队列中取出订单开始制作
                for _ in range(can_start):
                    if self.order_queue:
                        order = self.order_queue.pop(0)
                        orders_to_start.append(order)
                        self.making_orders[order["order_number"]] = order
            
            # 启动制作任务
            for order in orders_to_start:
                order_number = order["order_number"]
                food_drink = f"{order['food_item']}+{order['drink_item']}"
                self.logger.info(f"🔄 订单#{order_number} ({food_drink}) 开始制作")
                
                # 更新订单状态为制作中
                self._update_order_status(order_number, "making")
                
                # 关键优化：订单开始制作时，如果机器人空闲，立即导航到食品点位等待
                self._check_and_navigate_to_queue_order()
                
                # 在新线程中执行制作
                threading.Thread(
                    target=self._execute_make_workflow,
                    args=(order,),
                    daemon=True
                ).start()
            
            time.sleep(0.5)

    def _process_delivery_queue(self):
            """配送队列处理线程：按订单顺序串行配送"""
            import time

            while True:
                # 检查是否需要恢复确认（重启后）
                if hasattr(self, 'need_recovery_confirm'):
                    time.sleep(0.5)
                    continue
                
                # 检查系统是否暂停（处理失败订单时）
                with self.system_pause_lock:
                    if self.system_paused:
                        time.sleep(0.5)
                        continue
                
                order = None

                # 从配送队列取出订单（必须按订单号顺序）
                with self.queue_lock:
                    if len(self.delivery_queue) > 0 and not self.is_delivering:
                        # 找到配送队列中的最小订单号
                        min_delivery_order = min(o["order_number"] for o in self.delivery_queue)
                        
                        # 检查制作队列中是否有更小的订单号
                        # 如果制作队列中有更小的订单号，说明前面的订单还没完成，需要等待
                        if len(self.making_orders) > 0:
                            min_making_order = min(self.making_orders.keys())
                            if min_making_order < min_delivery_order:
                                # 制作队列中有更小的订单号，等待
                                pass
                            else:
                                # 制作队列中没有更小的订单号，可以配送
                                for i, o in enumerate(self.delivery_queue):
                                    if o["order_number"] == min_delivery_order:
                                        order = self.delivery_queue.pop(i)
                                        self.is_delivering = True
                                        break
                        else:
                            # 制作队列为空，直接配送最小订单号
                            for i, o in enumerate(self.delivery_queue):
                                if o["order_number"] == min_delivery_order:
                                    order = self.delivery_queue.pop(i)
                                    self.is_delivering = True
                                    break

                if order:
                    order_number = order["order_number"]
                    food_drink = f"{order['food_item']}+{order['drink_item']}"
                    self.logger.info(f"🚚 订单#{order_number} ({food_drink}) 开始配送")

                    success = False  # 初始化success变量
                    try:
                        # 创建新的事件循环并执行配送
                        loop = asyncio.new_event_loop()
                        asyncio.set_event_loop(loop)
                        try:
                            # 检查是否是第一个订单（需要初始复位）
                            is_first_order = self._is_first_delivery_order(order_number)

                            success = loop.run_until_complete(
                                self._execute_delivery_workflow(order, is_first_order)
                            )

                            # 处理配送结果
                            if success:
                                self._update_order_status(order_number, "completed")
                                self.logger.info(f"✅ 订单#{order_number} ({food_drink}) 配送完成")
                            else:
                                # 配送失败，需要人工确认是否重新制作
                                self._update_order_status(order_number, "failed")
                                self.logger.error(f"❌ 订单#{order_number} ({food_drink}) 配送失败")
                                self._handle_failed_order(order)
                        finally:
                            loop.close()
                    except Exception as e:
                        self.logger.error(f"配送处理异常: {str(e)}")
                        import traceback
                        self.logger.error(traceback.format_exc())
                        self._update_order_status(order_number, "failed")
                        self._handle_failed_order(order)
                        success = False  # 确保异常时success为False
                    finally:
                        # 释放配送锁
                        with self.queue_lock:
                            self.is_delivering = False
                        
                        # 配送完成后，检查制作队列是否有订单需要导航
                        if success:
                            self._check_and_navigate_to_queue_order()
                else:
                    # 配送队列为空，等待
                    time.sleep(0.5)


    def _execute_make_workflow(self, order: Dict):
        """
        执行制作工作流（在独立线程中运行）
        
        关键变化：食品制作完成后立即进入配送队列，饮品可能还在制作中
        
        Args:
            order: 订单信息
        """
        order_number = order["order_number"]
        
        # 初始化食品和饮品完成标志
        order["food_ready"] = False
        order["drink_ready"] = False
        
        try:
            # 创建新的事件循环
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            
            try:
                # 启动制作任务（异步执行，不等待完成）
                make_task = loop.create_task(self._execute_make_tasks_only(order))
                
                # 等待食品制作完成或制作任务失败
                while not order["food_ready"]:
                    # 检查制作任务是否已经完成（可能失败了）
                    if make_task.done():
                        # 任务已完成，检查结果
                        try:
                            make_success = make_task.result()
                            if not make_success:
                                # 制作失败，跳出等待循环
                                break
                        except Exception:
                            # 任务异常，跳出循环
                            break
                    loop.run_until_complete(asyncio.sleep(0.5))
                
                # 检查是否因为失败而跳出循环
                if make_task.done():
                    make_success = make_task.result()
                    if not make_success:
                        # 制作失败，直接处理失败逻辑
                        food_drink = f"{order['food_item']}+{order['drink_item']}"
                        self.logger.error(f"❌ 订单#{order_number} ({food_drink}) 制作失败")
                        
                        with self.queue_lock:
                            self.making_orders.pop(order_number, None)
                            self.delivery_queue = [o for o in self.delivery_queue if o["order_number"] != order_number]
                        
                        self._update_order_status(order_number, "failed")
                        self._handle_failed_order(order)
                        return  # 提前返回，不继续执行后续逻辑
                
                # 食品完成，立即加入配送队列
                food_drink = f"{order['food_item']}+{order['drink_item']}"
                self.logger.info(f"✅ 订单#{order_number} 食品完成，加入配送队列")
                
                # 加入配送队列 - 按订单号顺序插入
                # 注意：此时订单仍在制作队列中（饮品可能还在制作），不要从making_orders移除
                with self.queue_lock:
                    # 按订单号顺序插入配送队列
                    inserted = False
                    for i, existing_order in enumerate(self.delivery_queue):
                        if order_number < existing_order['order_number']:
                            self.delivery_queue.insert(i, order)
                            inserted = True
                            break
                    
                    if not inserted:
                        self.delivery_queue.append(order)
                
                # 等待制作任务完全完成（饮品也完成）
                make_success = loop.run_until_complete(make_task)
                
                if make_success:
                    # 所有制作任务完成后，从制作队列移除
                    with self.queue_lock:
                        self.making_orders.pop(order_number, None)
                else:
                    # 制作失败，需要从配送队列和制作队列中移除
                    food_drink = f"{order['food_item']}+{order['drink_item']}"
                    self.logger.error(f"❌ 订单#{order_number} ({food_drink}) 制作失败")
                    
                    with self.queue_lock:
                        self.making_orders.pop(order_number, None)
                        # 从配送队列中移除（如果已加入）
                        self.delivery_queue = [o for o in self.delivery_queue if o["order_number"] != order_number]
                    
                    self._update_order_status(order_number, "failed")
                    self._handle_failed_order(order)
                
            finally:
                loop.close()
                
        except Exception as e:
            self.logger.error(f"制作工作流异常: {str(e)}")
            import traceback
            self.logger.error(traceback.format_exc())
            
            # 异常情况，从制作队列和配送队列中移除
            with self.queue_lock:
                self.making_orders.pop(order_number, None)
                # 从配送队列中移除（如果已加入）
                self.delivery_queue = [o for o in self.delivery_queue if o["order_number"] != order_number]
            
            # 标记订单失败并触发失败处理流程
            self._update_order_status(order_number, "failed")
            self._handle_failed_order(order)

    async def _execute_make_tasks_only(self, order: Dict) -> bool:
        """
        只执行制作任务（不包含配送）
        
        Args:
            order: 订单信息
        
        Returns:
            bool: 制作是否成功
        """
        from meal_combos import get_make_tasks
        
        task_id = order["task_id"]
        order_number = order["order_number"]
        order_config = order["order_config"]
        refresh = order["refresh"]
        
        try:
            # 执行制作任务
            make_tasks = get_make_tasks(order_config)
            
            make_results = await self._execute_make_tasks_parallel(task_id, make_tasks, refresh, order_number, order)
            
            # 检查制作结果
            if not all(result["success"] for result in make_results.values()):
                self.logger.error(f"订单 {order_number} 制作失败")
                return False
            
            return True
        
        except Exception as e:
            self.logger.error(f"订单 {order_number} 制作异常: {str(e)}")
            import traceback
            self.logger.error(traceback.format_exc())
            return False

    def _is_first_delivery_order(self, order_number: int) -> bool:
            """
            判断是否是第一个配送订单（需要初始复位）

            Args:
                order_number: 订单号

            Returns:
                bool: 是否是第一个配送订单
            """
            # 检查是否需要初始复位（重启后第一个订单）
            # 注意：标志不在这里清除，而是在配送成功后清除
            if hasattr(self, 'need_initial_reset') and self.need_initial_reset:
                return True

            # 检查是否有已完成的订单（从数据库查询）
            completed_count = self.db.count_orders_by_status('completed')

            # 如果没有已完成的订单，说明这是第一个
            return completed_count == 0

    def _reset_leju_after_failure(self):
        """
        订单失败后或重启恢复时的乐聚初始复位（不打招呼）
        """
        try:
            # 创建新的事件循环
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            
            try:
                # 生成临时任务ID
                temp_task_id = f"reset_after_failure_{uuid.uuid4().hex[:8]}"
                
                # 执行初始复位（is_victory=False，不打招呼）
                reset_result = loop.run_until_complete(
                    self._call_delivery_skill(temp_task_id, "leju", "reset", {"is_victory": False})
                )
                
                if reset_result["success"]:
                    self.logger.info("✅ 乐聚初始复位成功")
                else:
                    self.logger.error(f"❌ 乐聚初始复位失败 (code={reset_result['code']})")
                    
            finally:
                loop.close()
                
        except Exception as e:
            self.logger.error(f"乐聚初始复位异常: {str(e)}")
            import traceback
            self.logger.error(traceback.format_exc())

    async def _execute_delivery_workflow(self, order: Dict, is_first_order: bool) -> bool:
        """
        执行配送工作流：复位 + 导航 + 抓取 + 配送
        
        Args:
            order: 订单信息
            is_first_order: 是否是第一个订单（需要初始复位）
        
        Returns:
            bool: 配送是否成功
        """
        from meal_combos import get_delivery_task
        
        task_id = order["task_id"]
        order_number = order["order_number"]
        order_config = order["order_config"]
        refresh = order["refresh"]
        
        try:
            self.logger.info(f"========== 配送订单#{order_number} ==========")
            
            delivery_task = get_delivery_task(order_config)
            robot_name = delivery_task["robot"]
            food_location = delivery_task["food_location"]
            drink_location = delivery_task["drink_location"]
            drink_item = delivery_task["drink_item"]
            target = delivery_task["target"]
            
            # 获取食品和饮品的制作机器人
            food_robot = order_config["food"]["robot"]
            drink_robot = order_config["drink"]["robot"]
            
            if refresh:
                self.collaborator.clear_agent_status(robot_name)
            
            # 步骤1: 导航逻辑
            if is_first_order and hasattr(self, 'need_initial_reset') and self.need_initial_reset:
                # 重启恢复的第一个订单：直接导航（初始复位已在恢复时完成）
                nav_result = await self._call_delivery_skill(
                    task_id, robot_name, "navigate", {"location": food_location}
                )
                if not nav_result["success"]:
                    return False
            else:
                # 所有其他情况：导航到当前配送订单的食品点位
                # 注意：即使是第一个订单（正常启动），也需要导航，因为预导航可能导航到了另一个订单的点位
                nav_result = await self._call_delivery_skill(
                    task_id, robot_name, "navigate", {"location": food_location}
                )
                if not nav_result["success"]:
                    return False
            
            # 步骤2: 等待食品完成并抓取
            while not order.get("food_ready", False):
                await asyncio.sleep(0.5)
            
            grab_result = await self._call_delivery_skill(task_id, robot_name, "grab", {"target_id": 1})
            if not grab_result["success"]:
                return False
            
            # 释放食品制作机器人
            self._release_robot(food_robot)
            
            # 步骤3: 导航到饮品点位
            nav_result = await self._call_delivery_skill(
                task_id, robot_name, "navigate", {"location": drink_location}
            )
            if not nav_result["success"]:
                return False
            
            # 步骤4: 等待饮品完成并抓取
            while not order.get("drink_ready", False):
                await asyncio.sleep(0.5)
            
            # 特殊处理：咖啡等待8秒
            if drink_item in ["美式咖啡", "拿铁"]:
                await asyncio.sleep(8)
                drink_target_id = 2
            else:
                drink_target_id = 1
            
            grab_result = await self._call_delivery_skill(task_id, robot_name, "grab", {"target_id": drink_target_id})
            if not grab_result["success"]:
                return False
            
            # 释放饮品制作机器人
            if drink_robot != "haoyin":
                self._release_robot(drink_robot)
            
            # 步骤5: 导航到配送点
            nav_result = await self._call_delivery_skill(
                task_id, robot_name, "navigate", {"location": target}
            )
            if not nav_result["success"]:
                return False
            
            # 步骤6: 放置物品（传入订单号用于语音播报）
            place_result = await self._call_delivery_skill(task_id, robot_name, "place", {"order_number": order_number})
            if not place_result["success"]:
                return False
            
            # 步骤7: 庆祝复位
            reset_result = await self._call_delivery_skill(task_id, robot_name, "reset", {"is_victory": True})
            # 庆祝复位失败不影响订单完成
            
            # 配送成功后，清除初始复位标志
            if hasattr(self, 'need_initial_reset') and self.need_initial_reset:
                self.need_initial_reset = False
                self.logger.info("✅ 重启后首次配送成功，初始复位标志已清除")
            
            return True
        
        except Exception as e:
            self.logger.error(f"订单 {order_number} 配送异常: {str(e)}")
            import traceback
            self.logger.error(traceback.format_exc())
            return False

    def _check_and_navigate_to_queue_order(self):
        """
        检查制作队列中是否有订单，如果有且机器人空闲，导航到第一个订单的食品点位
        """
        with self.queue_lock:
            # 检查制作队列是否有订单且机器人空闲
            if len(self.making_orders) > 0 and not self.is_delivering:
                # 获取制作队列中订单号最小的订单（第一个订单）
                first_order_number = min(self.making_orders.keys())
                first_order = self.making_orders[first_order_number]
                self._navigate_to_order_async(first_order)


    def _navigate_to_order_async(self, order: Dict):
        """
        异步导航到订单食品点位（在后台线程中执行）
        
        Args:
            order: 订单信息
        """
        # 在后台线程中执行导航
        import threading
        nav_thread = threading.Thread(
            target=self._execute_navigation_async, 
            args=(order,)
        )
        nav_thread.daemon = True
        nav_thread.start()

    def _execute_navigation_async(self, order: Dict):
        """
        实际执行导航的方法（在后台线程中运行）
        
        Args:
            order: 订单信息
        """
        try:
            # 创建新的事件循环
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            
            try:
                # 获取订单的食品取餐点位
                from meal_combos import get_delivery_task
                delivery_task = get_delivery_task(order["order_config"])
                food_location = delivery_task["food_location"]
                order_number = order["order_number"]
                
                # 执行导航
                nav_result = loop.run_until_complete(
                    self._call_delivery_skill(
                        f"pre_nav_{order_number}", "leju", "navigate", {"location": food_location}
                    )
                )
                
                # 预导航失败不影响主流程，只记录错误
                if not nav_result["success"]:
                    self.logger.error(f"❌ 预导航失败：订单#{order_number}")
                    
            finally:
                loop.close()
                
        except Exception as e:
            self.logger.error(f"预导航异常: {str(e)}")


    async def _execute_make_tasks_parallel(
        self, task_id: str, make_tasks: list, refresh: bool, order_number: int, order: Dict
    ) -> Dict:
        """
        并行执行制作任务（支持智能分配千寻机器人 + 机器人占用检测）
        
        Args:
            task_id: 任务ID
            make_tasks: 制作任务列表 [{"robot": "xxx", "item": "xxx", "param": "xxx"}, ...]
            refresh: 是否刷新机器人状态
            order_number: 订单号
            order: 订单对象（用于更新食品/饮品完成状态）
        
        Returns:
            Dict: 每个机器人的执行结果 {"robot_name": {"success": True/False}}
        """
        results = {}
        
        # 智能分配千寻机器人
        optimized_tasks = self._optimize_qianxun_allocation(make_tasks, order_number)
        
        # 为每个制作任务创建异步任务
        async def execute_single_make_task(robot_name: str, item: str, item_type: str):
            # 等待机器人空闲（避免点位冲突）
            await self._wait_robot_available(robot_name, order_number, item)
            
            # 标记机器人为制作中
            self._mark_robot_making(robot_name, order_number, item)
            
            # 清除之前的结果
            self._clear_task_result(task_id, robot_name)
            
            # 发送制作任务
            subtask_data = {
                "task_id": task_id,
                "task": f"制作{item}",
                "item": item
            }
            
            if refresh:
                self.collaborator.clear_agent_status(robot_name)
            
            self.collaborator.send(
                f"roboos_to_{robot_name}", json.dumps(subtask_data)
            )
            self.collaborator.update_agent_busy(robot_name, True)
            
            # 在线程池中运行阻塞的 wait_agents_free
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None, 
                self.collaborator.wait_agents_free, 
                [robot_name]
            )
            
            # 获取实际执行结果
            result = self._get_task_result(task_id, robot_name, timeout=120)
            
            if result["success"]:
                # 输出关键日志：订单号 + 机器人 + 制作任务 + 结果
                self.logger.info(f"✅ 订单#{order_number} [{robot_name}] 制作{item} 成功")
                
                # 更新订单的食品/饮品完成状态
                if item_type == "food":
                    # 特殊处理：银河1E制作食品完成后等待3秒，确保食品放置到位
                    if robot_name == "yinhe_1E":
                        self.logger.info(f"⏳ 订单#{order_number} [{robot_name}] 等待3秒确保食品放置完成...")
                        await asyncio.sleep(3)
                        self.logger.info(f"✅ 订单#{order_number} [{robot_name}] 食品放置完成，可以抓取")
                    order["food_ready"] = True
                elif item_type == "drink":
                    order["drink_ready"] = True
                
                # 特殊处理：好饮制作完成后立即释放（state=6时银河2已抓取，好饮可制作下一单）
                if robot_name == "haoyin":
                    self._release_robot(robot_name)
                else:
                    # 标记机器人为等待抓取状态（物品在点位上，机器人不能开始下一单）
                    self._mark_robot_waiting_grab(robot_name, order_number, item)
                return {"success": True, "code": result["code"], "robot": robot_name, "item_type": item_type}
            else:
                # 输出关键日志：订单号 + 机器人 + 制作任务 + 结果
                self.logger.error(f"❌ 订单#{order_number} [{robot_name}] 制作{item} 失败 (code={result['code']})")
                
                # 制作失败，释放机器人
                self._release_robot(robot_name)
                return {"success": False, "code": result["code"], "robot": robot_name, "item_type": item_type}
        
        # 并行执行所有制作任务
        tasks = [
            execute_single_make_task(task["robot"], task["item"], task.get("type", "unknown"))
            for task in optimized_tasks
        ]
        
        task_results = await asyncio.gather(*tasks)
        
        # 整理结果
        for i, task in enumerate(optimized_tasks):
            results[task["robot"]] = task_results[i]
        
        return results

    def _optimize_qianxun_allocation(self, make_tasks: list, order_number: int) -> list:
        """
        智能分配千寻机器人：优先使用1B，有冲突时使用2C
        
        Args:
            make_tasks: 原始制作任务列表
            order_number: 当前订单号
        
        Returns:
            list: 优化后的制作任务列表
        """
        optimized_tasks = []
        
        # 检查当前制作中的订单占用的千寻机器人
        qianxun_1b_busy = False
        qianxun_2c_busy = False
        
        with self.queue_lock:
            for order_info in self.making_orders.values():
                if order_info.get("food_item") == "糖葫芦":
                    # 检查这个订单分配的千寻机器人
                    assigned = order_info.get("assigned_qianxun")
                    if assigned == "qianxun_1B":
                        qianxun_1b_busy = True
                    elif assigned == "qianxun_2C":
                        qianxun_2c_busy = True
        
        for task in make_tasks:
            if task["item"] == "糖葫芦":
                # 糖葫芦制作：优先1B，冲突时用2C
                if not qianxun_1b_busy:
                    allocated_robot = "qianxun_1B"
                    qianxun_1b_busy = True
                elif not qianxun_2c_busy:
                    allocated_robot = "qianxun_2C"
                    qianxun_2c_busy = True
                else:
                    # 两个都忙，这不应该发生（因为最多2个订单）
                    self.logger.error("两个千寻机器人都忙，这不应该发生！")
                    allocated_robot = "qianxun_1B"  # 默认使用1B
                
                # 记录分配结果到订单中，并更新点位
                with self.queue_lock:
                    if order_number in self.making_orders:
                        self.making_orders[order_number]["assigned_qianxun"] = allocated_robot
                        # 更新订单配置中的食品点位：千寻1B→B点，千寻2C→C点
                        if allocated_robot == "qianxun_1B":
                            self.making_orders[order_number]["order_config"]["food"]["location"] = "B"
                        elif allocated_robot == "qianxun_2C":
                            self.making_orders[order_number]["order_config"]["food"]["location"] = "C"
                
                optimized_tasks.append({"robot": allocated_robot, "item": task["item"], "type": task.get("type", "unknown")})
            else:
                # 非糖葫芦任务直接使用原配置
                optimized_tasks.append(task)
        
        return optimized_tasks

    async def _wait_robot_available(self, robot_name: str, order_number: int, item: str):
        """
        等待机器人空闲（避免点位冲突）
        
        糖葫芦有2台机器人，不需要等待
        其他机器人只有1台，需要等待之前订单的物品被抓取后才能开始制作
        
        Args:
            robot_name: 机器人名称
            order_number: 当前订单号
            item: 制作物品名称
        """
        # 糖葫芦有2台千寻机器人，不需要等待
        if robot_name in ["qianxun_1B", "qianxun_2C"]:
            return
        
        # 其他机器人需要等待空闲
        while True:
            # 检查系统是否暂停（处理失败订单时）
            with self.system_pause_lock:
                if self.system_paused:
                    await asyncio.sleep(0.5)
                    continue
            
            with self.robot_occupation_lock:
                if robot_name not in self.robot_occupation:
                    # 机器人空闲
                    return
                
                occupation = self.robot_occupation[robot_name]
                if occupation["status"] == "idle":
                    # 机器人空闲
                    return
            
            # 等待一段时间后重试（静默等待，不打印日志）
            await asyncio.sleep(0.5)
    
    def _mark_robot_making(self, robot_name: str, order_number: int, item: str):
        """标记机器人为制作中"""
        with self.robot_occupation_lock:
            self.robot_occupation[robot_name] = {
                "status": "making",
                "order_number": order_number,
                "item": item
            }
    
    def _mark_robot_waiting_grab(self, robot_name: str, order_number: int, item: str):
        """标记机器人为等待抓取状态（物品在点位上）"""
        with self.robot_occupation_lock:
            self.robot_occupation[robot_name] = {
                "status": "waiting_grab",
                "order_number": order_number,
                "item": item
            }
    
    def _release_robot(self, robot_name: str):
        """释放机器人（物品已被抓取或制作失败）"""
        with self.robot_occupation_lock:
            self.robot_occupation[robot_name] = {"status": "idle"}

    def _ask_retry_confirmation(self, failed_order: Dict) -> bool:
        """
        询问用户是否重新制作失败的订单
        
        Args:
            failed_order: 失败的订单信息
        
        Returns:
            bool: True=重新制作, False=跳过
        """
        order_number = failed_order["order_number"]
        food_item = failed_order["food_item"]
        drink_item = failed_order["drink_item"]
        
        print("\n" + "="*60)
        print(f"订单 {order_number} 制作失败！")
        print(f"订单内容: {food_item} + {drink_item}")
        print("="*60)
        print("请选择处理方式:")
        print("  y - 重新制作该订单")
        print("  n - 跳过该订单，继续下一单")
        print("="*60)
        
        # 尝试多种输入方式
        max_attempts = 3
        for attempt in range(max_attempts):
            try:
                print(f"请输入选择 (y/n): ", end='', flush=True)
                
                # 使用 sys.stdin.readline() 而不是 input()
                import sys
                choice = sys.stdin.readline().strip().lower()
                
                if choice in ['y', 'yes', '是', '重新制作']:
                    return True
                elif choice in ['n', 'no', '否', '跳过']:
                    return False
                else:
                    print(f"无效输入 '{choice}'，请输入 y (重新制作) 或 n (跳过)")
                    if attempt == max_attempts - 1:
                        print("多次无效输入，默认跳过该订单")
                        return False
                        
            except KeyboardInterrupt:
                print("\n用户中断，默认跳过该订单")
                return False
            except Exception as e:
                print(f"输入错误: {e}")
                if attempt == max_attempts - 1:
                    print("输入异常，默认跳过该订单")
                    return False
        
        return False

    def _retry_failed_order(self, failed_order: Dict):
        """
        重新制作失败的订单（保持原订单号不变）
        
        Args:
            failed_order: 失败的订单信息
        """
        # 保持原订单号不变，只生成新的任务ID
        original_order_number = failed_order["order_number"]
        new_task_id = str(uuid.uuid4()).replace("-", "")
        
        # 创建重新制作的订单（保持原订单号）
        retry_order = {
            "task_id": new_task_id,
            "order_number": original_order_number,  # 保持原订单号
            "order_config": failed_order["order_config"],
            "refresh": failed_order["refresh"],
            "food_item": failed_order["food_item"],
            "drink_item": failed_order["drink_item"]
        }
        
        # 更新订单状态为排队中（重新制作）
        with self.order_status_lock:
            self.order_status[original_order_number] = {
                "order_number": original_order_number,
                "status": "queued",  # 重新排队
                "food_item": failed_order["food_item"],
                "drink_item": failed_order["drink_item"],
                "task_id": new_task_id
            }
        
        # 将重新制作的订单插入到制作队列最前面（优先处理）
        with self.queue_lock:
            self.order_queue.insert(0, retry_order)
        
        self.logger.info(f"订单 {original_order_number} 重新制作已加入制作队列（保持原订单号）")
        self.logger.info(f"新任务ID: {new_task_id}")
        self.logger.info(f"重新制作订单已插入队列最前面，将优先处理")

    def _handle_failed_order(self, failed_order: Dict):
        """
        将失败订单放入队列，由主线程处理
        
        Args:
            failed_order: 失败的订单信息
        """
        # 释放失败订单占用的所有机器人
        self._release_failed_order_robots(failed_order)
        
        # 将失败订单放入队列
        with self.failed_orders_lock:
            self.failed_orders_queue.append(failed_order)
        
        # 暂停系统，等待主线程处理
        with self.system_pause_lock:
            self.system_paused = True
            self.logger.info("⏸️  系统已暂停，等待处理失败订单")
    
    def _release_failed_order_robots(self, failed_order: Dict):
        """
        释放失败订单占用的所有机器人
        
        Args:
            failed_order: 失败的订单信息
        """
        try:
            order_config = failed_order.get("order_config")
            if not order_config:
                return
            
            # 释放食品制作机器人
            food_robot = order_config["food"]["robot"]
            self._release_robot(food_robot)
            
            # 释放饮品制作机器人
            drink_robot = order_config["drink"]["robot"]
            self._release_robot(drink_robot)
            
        except Exception as e:
            self.logger.error(f"释放失败订单机器人时出错: {str(e)}")
    
    def _process_failed_orders(self):
        """
        主线程处理失败订单（非daemon线程，可以读取stdin）
        定期检查失败订单队列，弹出y/n提示让用户决定
        """
        import time
        
        while True:
            time.sleep(0.5)
            
            # 检查是否有失败订单需要处理
            failed_order = None
            with self.failed_orders_lock:
                if self.failed_orders_queue:
                    failed_order = self.failed_orders_queue.pop(0)
            
            if failed_order:
                try:
                    # 询问用户是否重新制作
                    retry_decision = self._ask_retry_confirmation(failed_order)
                    
                    # 无论y还是n，都先执行乐聚初始复位
                    self.logger.info("🔄 执行乐聚初始复位...")
                    self._reset_leju_after_failure()
                    
                    if retry_decision:
                        self.logger.info(f"用户选择重新制作订单 {failed_order['order_number']}")
                        self._retry_failed_order(failed_order)
                    else:
                        self.logger.info(f"用户选择跳过订单 {failed_order['order_number']}，继续处理下一单")
                    
                except Exception as e:
                    self.logger.error(f"处理失败订单时出错: {str(e)}")
                    self.logger.info(f"默认跳过订单 {failed_order['order_number']}")
                finally:
                    # 恢复系统
                    with self.system_pause_lock:
                        self.system_paused = False
                        self.logger.info("▶️  系统已恢复，继续处理订单队列")

    async def _call_delivery_skill(
        self, task_id: str, robot_name: str, skill: str, params: Dict
    ) -> Dict:
        """
        调用配送机器人的单个技能接口
        
        Args:
            task_id: 任务ID
            robot_name: 机器人名称
            skill: 技能名称 (navigate/grab/place/reset)
            params: 技能参数
        
        Returns:
            Dict: {"success": bool, "code": int, "message": str}
        """
        # 从task_id中提取订单号用于日志
        order_number = "unknown"
        if "pre_nav_" in task_id:
            order_number = task_id.replace("pre_nav_", "")
        else:
            # 从making_orders中查找对应的订单号
            with self.queue_lock:
                for order_num, order_info in self.making_orders.items():
                    if order_info.get("task_id") == task_id:
                        order_number = str(order_num)
                        break
                # 如果在making_orders中没找到，检查delivery_queue
                if order_number == "unknown":
                    for order_info in self.delivery_queue:
                        if order_info.get("task_id") == task_id:
                            order_number = str(order_info["order_number"])
                            break
        
        # 清除之前的结果
        self._clear_task_result(task_id, robot_name)
        
        subtask_data = {
            "task_id": task_id,
            "task": f"{skill}",
            "skill": skill,
            "params": params
        }
        
        self.collaborator.send(
            f"roboos_to_{robot_name}", json.dumps(subtask_data)
        )
        self.collaborator.update_agent_busy(robot_name, True)
        
        # 等待机器人完成
        self.collaborator.wait_agents_free([robot_name])
        
        # 获取实际执行结果
        result = self._get_task_result(task_id, robot_name, timeout=120)
        
        # 输出关键日志：订单号 + 机器人 + 技能 + 结果
        if result["success"]:
            if skill == "navigate" and "location" in params:
                # 导航技能显示目标点位
                location = params["location"]
                self.logger.info(f"✅ 订单#{order_number} [{robot_name}] navigate {location}点 成功")
            else:
                self.logger.info(f"✅ 订单#{order_number} [{robot_name}] {skill} 成功")
        else:
            if skill == "navigate" and "location" in params:
                # 导航技能显示目标点位
                location = params["location"]
                self.logger.error(f"❌ 订单#{order_number} [{robot_name}] navigate {location}点 失败 (code={result['code']})")
            else:
                self.logger.error(f"❌ 订单#{order_number} [{robot_name}] {skill} 失败 (code={result['code']})")
        
        return result

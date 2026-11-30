#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
好饮咖啡机器人 HTTP 服务 - 部署到真机上位机
提供 HTTP 接口供 RoboOS skill.py 调用

工作流程：
1. 接收 RoboOS 的制作请求 (POST /make_coffee)
2. 调用 hooloo 云端 API 创建订单 (POST /embed/v1/order/create)
3. 订单同步到 brain 库，咖啡机自动开始制作
4. RoboOS 轮询状态 (GET /status)，查询 hooloo 订单状态
5. state=4: 制作完成，等待银河2抓取
6. state=6: 银河2抓取成功，返回 busy=False

配置从同目录 config.yaml 读取
"""

import hashlib
import hmac
import json
import logging
import threading
import time
from pathlib import Path

import requests
import yaml
from flask import Flask, request, jsonify

# ========================================
# 日志配置
# ========================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

app = Flask(__name__)


# ========================================
# 加载配置文件
# ========================================
_CONFIG = None


def _load_config() -> dict:
    """从 config.yaml 加载配置，配置文件与脚本同目录"""
    global _CONFIG
    if _CONFIG is not None:
        return _CONFIG

    config_path = Path(__file__).resolve().parent / "config.yaml"
    if not config_path.exists():
        logger.warning(f"[Config] 配置文件不存在: {config_path}，使用默认配置")
        _CONFIG = _default_config()
        return _CONFIG

    try:
        with open(config_path, encoding="utf-8") as f:
            _CONFIG = yaml.safe_load(f) or {}
    except Exception as e:
        logger.error(f"[Config] 加载配置失败: {e}，使用默认配置")
        _CONFIG = _default_config()

    # 合并默认值，确保必要字段存在
    default = _default_config()
    for key, val in default.items():
        if isinstance(val, dict) and key in _CONFIG:
            _CONFIG[key] = {**val, **_CONFIG.get(key, {})}
        elif key not in _CONFIG:
            _CONFIG[key] = val

    return _CONFIG


def _default_config() -> dict:
    """默认配置"""
    return {
        "server": {"host": "0.0.0.0", "port": 8003},
        "hooloo": {
            "base_url": "http://openapi.ihaoin.com",
            "api_key": "6s2YbJ3X052Tl999",
            "api_secret": "18750BFAFDE7ABCD",
            "shop_token": "PCSPNCXA",
            "coffee_types": {
                "1": {
                    "sku_id": "5cb1d056462fe5ad3353a30fbcaf1501",
                    "name": "美式咖啡"
                },
                "2": {
                    "sku_id": "f37ad5121c12099e8128f0bc90760d63",
                    "name": "拿铁咖啡"
                }
            },
        },
        "poll": {"interval": 3, "max_wait": 180},
    }


def _cfg(path: str, default=None):
    """按路径获取配置，如 _cfg('hooloo.base_url')"""
    c = _load_config()
    keys = path.split(".")
    for key in keys[:-1]:
        c = (c.get(key) if isinstance(c, dict) else None) or {}
        if not isinstance(c, dict):
            return default
    if not keys:
        return default
    last = keys[-1]
    return c.get(last, default) if isinstance(c, dict) else default


# hooloo 订单状态码
HOOLOO_ORDER_STATE_MAKING_DONE = 4  # 制作完成，等待银河2抓取
HOOLOO_ORDER_STATE_GRABBED = 6      # 银河2抓取成功，咖啡已在F点位或运送中


def _generate_hooloo_signature(timestamp: str, body: str) -> str:
    """
    生成 hooloo 开放平台请求签名
    签名算法：HMAC-SHA256(timestamp + body, api_secret)，hex 编码
    与 hooloo brain/controller/open_platform 的 ValidateEmbedSignature 一致
    """
    api_secret = _cfg("hooloo.api_secret", "")
    message = timestamp + body
    signature = hmac.new(
        api_secret.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return signature


def _get_hooloo_headers(body: str) -> dict:
    """获取调用 hooloo 接口所需的请求头（含签名）"""
    timestamp = str(int(time.time()))
    signature = _generate_hooloo_signature(timestamp, body)
    return {
        "Content-Type": "application/json",
        "X-Api-Key": _cfg("hooloo.api_key", ""),
        "X-Timestamp": timestamp,
        "X-Signature": signature,
    }


def _call_hooloo_create_order(shop_token: str, goods: list) -> tuple[bool, str, str | None]:
    """
    调用 hooloo 云端 API 创建订单
    
    Args:
        shop_token: 店铺 token
        goods: 商品列表 [{"sku_id": "xxx", "num": 1}]
    
    Returns:
        (success, message, order_no): 成功时 order_no 有值
    """
    base_url = _cfg("hooloo.base_url", "http://127.0.0.1:10005").rstrip("/")
    url = f"{base_url}/embed/v1/order/create"
    payload = {"shop_token": shop_token, "goods": goods}
    body = json.dumps(payload, ensure_ascii=False)
    headers = _get_hooloo_headers(body)

    logger.info(f"[Hooloo] 创建订单: goods={goods}")

    try:
        resp = requests.post(url, data=body.encode("utf-8"), headers=headers, timeout=15)

        if resp.status_code == 502:
            logger.error(f"[Hooloo] HTTP 502 - hooloo 服务不可用: {base_url}")
            return False, "hooloo 服务不可用（HTTP 502）", None

        if resp.status_code != 200:
            logger.error(f"[Hooloo] HTTP {resp.status_code}: {resp.text[:500]}")
            return False, f"HTTP {resp.status_code} 错误", None

        try:
            data = resp.json()
        except json.JSONDecodeError as json_err:
            logger.error(f"[Hooloo] JSON解析失败: {json_err}")
            return False, f"JSON解析失败: {str(json_err)}", None

        code = data.get("code", -1)
        msg = data.get("message", "")
        result_data = data.get("data") or {}

        if code == 0:
            order_no = result_data.get("order_no", "")
            logger.info(f"[Hooloo] 订单创建成功: order_no={order_no}")
            return True, "订单已创建", order_no
        else:
            logger.error(f"[Hooloo] 订单创建失败: code={code}, message={msg}")
            return False, msg or "未知错误", None

    except requests.RequestException as e:
        logger.error(f"[Hooloo] 请求异常: {e}")
        return False, f"请求失败: {str(e)}", None


def _call_hooloo_order_status(order_no: str) -> tuple[bool, int | None]:
    """
    查询 hooloo 订单状态
    
    Returns:
        (ok, state): ok 表示请求成功，state 为订单状态码
    """
    base_url = _cfg("hooloo.base_url", "http://127.0.0.1:10003").rstrip("/")
    url = f"{base_url}/embed/v1/order/status/{order_no}"
    headers = _get_hooloo_headers("")

    try:
        resp = requests.get(url, headers=headers, timeout=10)
        data = resp.json()

        if data.get("code") != 0:
            logger.warning(f"[Hooloo] 查询订单状态失败: order_no={order_no}")
            return False, None

        result = data.get("data") or {}
        state = result.get("state")
        return True, state

    except Exception as e:
        logger.warning(f"[Hooloo] 查询订单状态异常: order_no={order_no}, error={e}")
        return False, None


class CoffeeRobotController:
    """
    咖啡机器人控制器
    通过调用 hooloo 开放平台 CreateOrder 接口创建订单，
    订单同步到 brain 后写入制作队列，咖啡机自动制作。
    """

    def __init__(self):
        self._is_busy = False
        self._lock = threading.Lock()
        self._current_order_no = None  # 当前订单号，用于轮询状态

    @property
    def is_busy(self):
        with self._lock:
            return self._is_busy

    def get_current_order_no(self) -> str | None:
        """获取当前跟踪的订单号（供 GET /status 调用 hooloo 查询）"""
        with self._lock:
            return self._current_order_no

    def _set_busy(self, busy: bool, order_no: str = None):
        with self._lock:
            self._is_busy = busy
            self._current_order_no = order_no

    def _make_coffee_task(self, shop_token: str, goods: list):
        """
        制作咖啡任务（后台线程执行）
        调用 hooloo CreateOrder 创建订单，订单同步到 brain 并写入制作队列
        """
        try:
            logger.info(f"[CoffeeRobot] 开始制作: goods={goods}")

            if not shop_token or not goods:
                logger.error("[CoffeeRobot] shop_token 或 goods 为空")
                self._set_busy(False)
                return

            success, msg, order_no = _call_hooloo_create_order(shop_token, goods)

            if not success:
                logger.error(f"[CoffeeRobot] 创建订单失败: {msg}")
                # 如果是闭店错误，立即设置为不忙碌，让skill.py快速返回失败
                if "闭店" in msg or "禁止下单" in msg:
                    self._set_busy(False)
                    logger.info("[CoffeeRobot] 检测到闭店错误，立即设置为不忙碌")
                # 其他错误保持busy=True，让skill.py超时处理失败
                return

            self._set_busy(True, order_no)
            logger.info(f"[CoffeeRobot] 订单已创建: order_no={order_no}")
            
            # 自动轮询订单状态，等待完成后重置busy状态
            self._auto_poll_order_status(order_no)
        except Exception as e:
            logger.error(f"[CoffeeRobot] 制作异常: {e}", exc_info=True)
            self._set_busy(False)

    def _auto_poll_order_status(self, order_no: str):
        """
        自动轮询订单状态，等待银河2抓取完成后重置busy状态
        这样即使没有skill.py轮询，gradio单独调用也能正常重置
        """
        max_wait = _cfg("poll.max_wait", 180)  # 最大等待时间
        interval = _cfg("poll.interval", 3)    # 轮询间隔
        start_time = time.time()
        
        logger.info(f"[CoffeeRobot] 开始自动轮询订单状态: order_no={order_no}")
        
        while time.time() - start_time < max_wait:
            time.sleep(interval)
            
            ok, state = _call_hooloo_order_status(order_no)
            if not ok:
                continue
                
            # state=6: 银河2抓取成功，重置busy状态
            if state == HOOLOO_ORDER_STATE_GRABBED:
                self._set_busy(False)
                logger.info(f"[CoffeeRobot] 自动轮询检测到银河2抓取成功: order_no={order_no}, state={state}")
                return
                
            # state=4: 制作完成，继续等待银河2抓取
            if state == HOOLOO_ORDER_STATE_MAKING_DONE:
                logger.debug(f"[CoffeeRobot] 制作完成，等待银河2抓取: order_no={order_no}, state={state}")
                continue
        
        # 超时后也重置状态，避免永久卡住
        logger.warning(f"[CoffeeRobot] 自动轮询超时，重置busy状态: order_no={order_no}")
        self._set_busy(False)


# 全局控制器实例
robot = CoffeeRobotController()


# ========================================
# HTTP API 接口
# ========================================


@app.route("/health", methods=["GET"])
def health_check():
    """健康检查"""
    logger.debug("[HTTP] GET /health")
    return jsonify(
        {
            "status": "ok",
            "service": "coffee_robot_http_service",
            "busy": robot.is_busy,
        }
    )


@app.route("/status", methods=["GET"])
def get_status():
    """
    获取机器人状态（供 skill.py 轮询）
    查询 hooloo 订单状态：
    - state=4: 制作完成，等待银河2抓取 → busy=True
    - state=6: 银河2抓取成功 → busy=False
    """
    order_no = robot.get_current_order_no()
    if not order_no:
        return jsonify({"busy": False, "message": "Idle", "state": None})

    ok, state = _call_hooloo_order_status(order_no)
    if not ok:
        is_busy = robot.is_busy
        return jsonify({"busy": is_busy, "message": "Busy" if is_busy else "Idle", "state": None})

    # state=6: 银河2抓取成功
    if state == HOOLOO_ORDER_STATE_GRABBED:
        robot._set_busy(False)
        logger.info(f"[HTTP] 银河2抓取成功: order_no={order_no}, state={state}")
        return jsonify({"busy": False, "message": "Idle", "state": state})
    
    # state=4: 制作完成，等待银河2抓取
    if state == HOOLOO_ORDER_STATE_MAKING_DONE:
        logger.debug(f"[HTTP] 制作完成，等待银河2: order_no={order_no}, state={state}")
        return jsonify({"busy": True, "message": "Busy", "state": state})

    # 其他状态（制作中等）
    return jsonify({"busy": True, "message": "Busy", "state": state})


@app.route("/make_coffee", methods=["POST"])
def make_coffee():
    """
    制作咖啡（立即返回，任务后台执行）
    
    Body 格式:
    {
        "coffee_type": "1"  # 1=美式咖啡, 2=拿铁咖啡
    }
    """
    logger.info("[HTTP] POST /make_coffee")

    data = request.json or {}
    coffee_type = str(data.get("coffee_type", "1"))
    
    # 获取咖啡配置
    coffee_types = _cfg("hooloo.coffee_types") or {}
    coffee_config = coffee_types.get(coffee_type)
    
    if not coffee_config:
        logger.warning(f"[HTTP] 不支持的咖啡类型: {coffee_type}")
        return jsonify({
            "success": False,
            "message": f"不支持的咖啡类型: {coffee_type}，只支持: 1(美式), 2(拿铁)"
        }), 400
    
    sku_id = coffee_config.get("sku_id")
    coffee_name = coffee_config.get("name", "咖啡")
    shop_token = _cfg("hooloo.shop_token", "")
    
    if not shop_token:
        logger.warning("[HTTP] 配置错误: shop_token 为空")
        return jsonify({"success": False, "message": "配置错误: shop_token 为空"}), 500

    if robot.is_busy:
        logger.warning("[HTTP] 机器人忙碌")
        return jsonify({"success": False, "message": "Robot is busy"}), 409

    # 构造订单参数
    goods = [{"sku_id": sku_id, "num": 1}]

    # 后台执行制作任务
    robot._set_busy(True, None)
    task_thread = threading.Thread(
        target=robot._make_coffee_task,
        args=(shop_token, goods),
        daemon=True,
    )
    task_thread.start()

    logger.info(f"[HTTP] 任务已启动: {coffee_name} (type={coffee_type}, sku={sku_id})")
    return jsonify({
        "success": True,
        "message": f"Started making {coffee_name}",
        "coffee_type": coffee_type,
        "coffee_name": coffee_name,
    })


if __name__ == "__main__":
    _load_config()
    server = _cfg("server") or {}
    host = server.get("host", "0.0.0.0")
    port = int(server.get("port", 8003))

    logger.info("=" * 60)
    logger.info("Coffee Robot HTTP Service")
    logger.info("=" * 60)
    logger.info(f"Config: config.yaml")
    logger.info(f"Hooloo URL: {_cfg('hooloo.base_url')}")
    logger.info(f"Shop Token: {_cfg('hooloo.shop_token') or '(未配置)'}")
    logger.info(f"Starting on http://{host}:{port}")
    logger.info("Endpoints:")
    logger.info("  GET  /health      - Health check")
    logger.info("  GET  /status      - Get robot status (for polling)")
    logger.info("  POST /make_coffee - Make coffee (calls hooloo CreateOrder)")
    logger.info("=" * 60)

    app.run(host=host, port=port, debug=False, threaded=True)
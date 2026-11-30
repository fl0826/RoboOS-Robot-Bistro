#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
咖啡机器人 HTTP 服务 - 部署到真机上位机
提供 HTTP 接口供 RoboOS skill.py 调用
采用方式 2：接口立即返回 + 状态轮询（适合 1-2 分钟制作时长的任务）

核心逻辑：POST /make_coffee 时远程调用 hooloo 开放平台的 /embed/v1/order/create 接口，
创建订单后会同步到 brain 库并写入制作队列，咖啡机自动开始制作。

配置从同目录 config.yaml 读取。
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
            "goods": [{"sku_id": "5cb1d056462fe5ad3353a30fbcaf1501", "num": 1}],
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


# hooloo 订单状态：4=制作完成, 6=正常完成（人工取餐完成）
# state=4 或 state=6 时都视为完成
HOOLOO_ORDER_STATE_DONE = [4, 6]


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


def _call_hooloo_create_order(
    shop_token: str, goods: list
) -> tuple[bool, str, str | None]:
    """
    调用 hooloo 开放平台创建订单接口
    POST /embed/v1/order/create
    创建订单后会同步到 brain 库并写入制作队列，咖啡机自动开始制作

    Args:
        shop_token: 店铺 token
        goods: 商品列表 [{"sku_id": "xxx", "num": 1}, ...]

    Returns:
        (success, message, order_no): 成功时 order_no 有值
    """
    base_url = _cfg("hooloo.base_url", "http://127.0.0.1:10005")
    # 去掉 base_url 末尾的斜杠，避免双斜杠
    base_url = base_url.rstrip("/")
    url = f"{base_url}/embed/v1/order/create"
    payload = {"shop_token": shop_token, "goods": goods}
    body = json.dumps(payload, ensure_ascii=False)
    headers = _get_hooloo_headers(body)

    logger.info(f"[Hooloo] 调用创建订单: url={url}, goods={goods}")

    try:
        resp = requests.post(
            url, data=body.encode("utf-8"), headers=headers, timeout=15
        )

        # 检查 HTTP 状态码
        if resp.status_code == 502:
            logger.error(f"[Hooloo] HTTP 502 Bad Gateway - hooloo 服务可能未启动或崩溃")
            logger.error(f"[Hooloo] 请检查 hooloo 服务是否正常运行: {base_url}")
            return False, "hooloo 服务不可用（HTTP 502）", None

        if resp.status_code != 200:
            logger.error(f"[Hooloo] HTTP 错误: {resp.status_code}")
            logger.error(f"[Hooloo] Response: {resp.text[:500]}")
            return False, f"HTTP {resp.status_code} 错误", None

        # 调试信息
        logger.info(f"[Hooloo] HTTP Status: {resp.status_code}")
        logger.debug(f"[Hooloo] Response Headers: {dict(resp.headers)}")
        logger.debug(f"[Hooloo] Response Text (前500字符): {resp.text[:500]}")

        try:
            data = resp.json()
        except json.JSONDecodeError as json_err:
            logger.error(f"[Hooloo] JSON解析失败: {json_err}")
            logger.error(f"[Hooloo] 完整响应内容: {resp.text}")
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
    GET /embed/v1/order/status/:order_no
    响应结构参考 GetOrderStatusResponse：order_no, state, state_desc, amount, paid_amount, ...

    Returns:
        (ok, state): ok 表示请求成功，state 为订单状态码（6=正常完成/人工取餐完成）
    """
    base_url = _cfg("hooloo.base_url", "http://127.0.0.1:10003")
    # 去掉 base_url 末尾的斜杠，避免双斜杠
    base_url = base_url.rstrip("/")
    url = f"{base_url}/embed/v1/order/status/{order_no}"
    # GET 请求签名：timestamp + query_string，无 query 时 bodyData 为空串
    headers = _get_hooloo_headers("")

    try:
        resp = requests.get(url, headers=headers, timeout=10)
        data = resp.json()

        if data.get("code") != 0:
            logger.warning(
                f"[Hooloo] 查询订单状态失败: order_no={order_no}, message={data.get('message')}"
            )
            return False, None

        # 响应 data 对应 GetOrderStatusResponse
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
        仅负责调用 hooloo CreateOrder 创建订单，订单同步到 brain 并写入制作队列。
        完成状态由 GET /status 轮询 hooloo 订单状态（state=6 人工取餐完成）时更新。
        """
        try:
            logger.info(
                f"[CoffeeRobot] 开始制作: shop_token={shop_token}, goods={goods}"
            )

            if not shop_token or not goods:
                logger.error("[CoffeeRobot] shop_token 或 goods 为空，无法创建订单")
                return

            success, msg, order_no = _call_hooloo_create_order(shop_token, goods)

            if not success:
                logger.error(f"[CoffeeRobot] 创建订单失败: {msg}")
                self._set_busy(False)
                return

            self._set_busy(True, order_no)
            logger.info(
                f"[CoffeeRobot] 订单已创建，制作队列中: order_no={order_no}，等待人工取餐后 state=6"
            )
        except Exception as e:
            logger.error(f"[CoffeeRobot] 制作异常: {e}", exc_info=True)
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
    每次调用时主动请求 hooloo GET /embed/v1/order/status/:order_no，
    根据订单 state 判断 busy：仅 state=6（正常完成/人工取餐完成）时 busy=False，实现闭环。
    """
    logger.debug("[HTTP] GET /status")

    order_no = robot.get_current_order_no()
    if not order_no:
        # 无跟踪订单，直接返回空闲
        return jsonify({"busy": False, "message": "Idle"})

    # 有跟踪订单时，调用 hooloo 查询实际订单状态
    ok, state = _call_hooloo_order_status(order_no)
    if not ok:
        # 查询失败，保持当前 busy 状态
        is_busy = robot.is_busy
        return jsonify(
            {
                "busy": is_busy,
                "message": "Busy" if is_busy else "Idle",
            }
        )

    # state=4 或 state=6 表示完成（4=制作完成, 6=人工取餐完成）
    if state == 4 or state == 6:
        robot._set_busy(False)
        logger.info(
            f"[HTTP] GET /status 订单已取餐完成: order_no={order_no}, state={state}"
        )
        return jsonify({"busy": False, "message": "Idle"})

    return jsonify({"busy": True, "message": "Busy"})


@app.route("/make_coffee", methods=["POST"])
def make_coffee():
    """
    制作咖啡（立即返回，任务后台执行）
    内部会远程调用 hooloo 的 POST /embed/v1/order/create 创建订单，
    订单同步到 brain 库后写入制作队列，咖啡机自动开始制作。

    Body 格式与 hooloo CreateOrderRequest 一致:
    {
        "shop_token": "PCSPNCXJ",
        "goods": [{"sku_id": "8908F43A4ACE293A", "num": 1}]
    }
    若不传 body 或部分字段为空，则从 config.yaml 的 hooloo 配置中读取默认值。
    """
    logger.info("[HTTP] POST /make_coffee 收到请求")

    data = request.json or {}
    shop_token = data.get("shop_token") or _cfg("hooloo.shop_token", "")
    goods = data.get("goods") or _cfg("hooloo.goods") or []

    # 标准化 goods 格式
    if goods and isinstance(goods[0], dict):
        goods = [
            {"sku_id": str(g.get("sku_id", "")), "num": int(g.get("num", 1))}
            for g in goods
        ]
    else:
        goods = []

    if not shop_token:
        logger.warning("[HTTP] 缺少参数: shop_token")
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Missing required parameter: shop_token",
                }
            ),
            400,
        )

    if not goods:
        logger.warning("[HTTP] 缺少参数: goods 或 goods 为空")
        return (
            jsonify(
                {
                    "success": False,
                    "message": 'Missing required parameter: goods (e.g. [{"sku_id": "8908F43A4ACE293A", "num": 1}])',
                }
            ),
            400,
        )

    if robot.is_busy:
        logger.warning("[HTTP] 机器人忙碌，拒绝新订单")
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Robot is busy, cannot make coffee",
                }
            ),
            409,
        )

    # 立即返回，后台执行（调用 hooloo CreateOrder + 轮询状态）
    robot._set_busy(True, None)
    task_thread = threading.Thread(
        target=robot._make_coffee_task,
        args=(shop_token, goods),
        daemon=True,
    )
    task_thread.start()

    logger.info(
        f"[HTTP] 任务已启动，将调用 hooloo 创建订单: shop_token={shop_token}, goods={goods}"
    )
    return jsonify(
        {
            "success": True,
            "message": "Started making coffee",
        }
    )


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

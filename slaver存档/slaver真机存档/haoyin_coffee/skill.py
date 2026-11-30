#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
咖啡机器人技能库 - 在 RoboOS 服务器上运行
通过 HTTP 调用真机上位机上的 robot_http_service.py
采用方式 2：异步接口 + 轮询 /status 等待完成
"""

import asyncio
import logging

import httpx
from mcp.server.fastmcp import FastMCP

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# 咖啡机器人真机上位机 IP 和端口（部署时需修改）
ROBOT_URL = "http://127.0.0.1:8003"

# 调用 /make_coffee 时使用的固定参数，与 hooloo CreateOrderRequest 一致
MAKE_COFFEE_PAYLOAD = {
    "shop_token": "PCSPNCXA",
    "goods": [{"sku_id": "5cb1d056462fe5ad3353a30fbcaf1501", "num": 1}],
}

# 初始化 FastMCP 服务器（stdio 模式）
mcp = FastMCP("coffee_robot")

# HTTP 客户端（长超时，用于轮询阶段）
http_client = httpx.AsyncClient(timeout=300.0)


@mcp.tool()
async def make(item: str, param: str = None) -> tuple[str, dict]:
    """
    制作咖啡（使用轮询方式）
    
    Args:
        item: 物品名称（咖啡）
        param: 咖啡类型（美式/拿铁），默认美式
    
    Returns:
        tuple[str, dict]: (结果消息, 结果字典)
        结果字典格式: {"success": bool, "code": int, "message": str}
    
    Example:
        result_msg, result_dict = await make("咖啡", "美式")
    """
    try:
        coffee_type = param if param else "美式"
        logger.info(f"[Info] 开始制作{coffee_type}咖啡...")
        logger.info(f"[Info] 调用真机服务: {ROBOT_URL}/make_coffee")

        # 1. 发送制作命令（立即返回）
        response = await http_client.post(
            f"{ROBOT_URL}/make_coffee",
            json=MAKE_COFFEE_PAYLOAD,
            timeout=10.0,
        )

        result = response.json()

        if not result.get("success"):
            error_msg = result.get("message", "启动制作失败")
            logger.error(f"[Error] {error_msg}")
            return (error_msg, {
                "success": False,
                "code": 1,
                "message": error_msg
            })

        logger.info(f"[Info] 制作任务已启动，开始轮询状态...")

        # 2. 轮询状态直到完成
        max_wait_time = 300  # 5分钟
        poll_interval = 3    # 每3秒查询一次
        elapsed_time = 0

        while elapsed_time < max_wait_time:
            await asyncio.sleep(poll_interval)
            elapsed_time += poll_interval

            try:
                status_response = await http_client.get(
                    f"{ROBOT_URL}/status",
                    timeout=5.0,
                )
                status_data = status_response.json()

                # 检查是否完成（busy=False 表示完成）
                if not status_data.get("busy", True):
                    logger.info(f"[Success] 制作{coffee_type}咖啡完成")
                    return (f"制作{coffee_type}咖啡完成", {
                        "success": True,
                        "code": 0,
                        "message": f"制作{coffee_type}咖啡成功"
                    })

                logger.debug(f"[Info] 制作中... 已等待 {elapsed_time} 秒")

            except Exception as poll_error:
                logger.warning(f"[Warning] 状态查询失败: {str(poll_error)}")
                # 继续轮询

        # 超时
        error_msg = f"制作超时（{max_wait_time}秒），任务可能仍在进行"
        logger.error(error_msg)
        return (error_msg, {
            "success": False,
            "code": 1,
            "message": error_msg
        })

    except httpx.TimeoutException:
        error_msg = "请求超时"
        logger.error(error_msg)
        return (error_msg, {
            "success": False,
            "code": 1,
            "message": error_msg
        })
    except httpx.ConnectError:
        error_msg = f"无法连接到真机服务: {ROBOT_URL}"
        logger.error(error_msg)
        return (error_msg, {
            "success": False,
            "code": 1,
            "message": error_msg
        })
    except Exception as e:
        error_msg = f"意外错误: {str(e)}"
        logger.error(error_msg)
        return (error_msg, {
            "success": False,
            "code": 1,
            "message": error_msg
        })


if __name__ == "__main__":
    import io
    import sys

    if sys.platform == "win32":
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

    logger.info("=" * 60)
    logger.info("好饮咖啡机器人 MCP Skill Service")
    logger.info("=" * 60)
    logger.info(f"Robot URL: {ROBOT_URL}")
    logger.info("Available tools:")
    logger.info("  - make: 制作咖啡")
    logger.info("Server running on stdio transport...")
    logger.info("=" * 60)

    mcp.run(transport="stdio")

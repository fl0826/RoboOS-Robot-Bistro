#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
好饮咖啡机器人技能库 - RoboOS Skill Service
通过 HTTP 调用真机上位机的 robot_http_service.py

工作流程：
1. RoboOS Master 调用 make("美式咖啡") 或 make("拿铁咖啡")
2. Skill 发送 HTTP 请求到真机上位机服务
3. 真机服务调用 hooloo 云端 API 创建订单
4. 好饮咖啡机制作咖啡 (state=4)
5. 好饮内部调用银河2抓取咖啡并运送到F点位 (state=6)
6. Skill 检测到 state=6 后立即返回，3秒延迟在 Master 配送逻辑中处理
7. 返回成功给 RoboOS Master
"""

import asyncio
import logging

import httpx
from mcp.server.fastmcp import FastMCP

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# 真机上位机 HTTP 服务地址
ROBOT_URL = "http://127.0.0.1:8003"

# 咖啡类型映射
COFFEE_TYPE_MAPPING = {
    "美式咖啡": "1",
    "拿铁咖啡": "2",
}

mcp = FastMCP("haoyin")
http_client = httpx.AsyncClient(timeout=300.0)


@mcp.tool()
async def make(item: str) -> tuple[str, dict]:
    """
    制作咖啡
    
    Args:
        item: 咖啡类型（美式咖啡/拿铁）
    
    Returns:
        tuple[str, dict]: (结果消息, {"success": bool, "code": int, "message": str})
    """
    import asyncio
    
    # 重试3次
    for attempt in range(3):
        try:
            if attempt > 0:
                logger.info(f"[Retry] 第{attempt + 1}次尝试制作{item}...")
                await asyncio.sleep(2)
            
            # 验证咖啡类型
            if item not in COFFEE_TYPE_MAPPING:
                error_msg = f"不支持的咖啡类型: {item}，只支持: 美式咖啡、拿铁"
                logger.error(f"[Error] {error_msg}")
                return (error_msg, {"success": False, "code": 1, "message": error_msg})
            
            coffee_type = COFFEE_TYPE_MAPPING[item]
            if attempt == 0:
                logger.info(f"[Info] 开始制作{item} (coffee_type={coffee_type})")

            # 发送制作命令
            response = await http_client.post(
                f"{ROBOT_URL}/make_coffee",
                json={"coffee_type": coffee_type},
                timeout=10.0,
            )
            
            # 检查HTTP状态码
            if response.status_code != 200:
                error_msg = f"HTTP {response.status_code}: {response.text}"
                logger.error(f"[Error] {error_msg}")
                if attempt < 2:
                    continue
                return (error_msg, {"success": False, "code": 1, "message": error_msg})
            
            result = response.json()

            if not result.get("success"):
                error_msg = result.get("message", "启动制作失败")
                logger.error(f"[Error] {error_msg}")
                if attempt < 2:
                    continue
                return (error_msg, {"success": False, "code": 1, "message": error_msg})

            if attempt == 0:
                logger.info(f"[Info] 制作任务已启动，开始轮询状态...")

            # 轮询状态直到完成
            max_wait_time = 300
            poll_interval = 3
            elapsed_time = 0

            while elapsed_time < max_wait_time:
                await asyncio.sleep(poll_interval)
                elapsed_time += poll_interval

                try:
                    status_response = await http_client.get(f"{ROBOT_URL}/status", timeout=5.0)
                    status_data = status_response.json()

                    # 检测到 state=6（银河2已抓取咖啡）
                    if not status_data.get("busy", True):
                        state = status_data.get("state")
                        logger.info(f"[Success] 检测到 state={state}，银河2已抓取咖啡")
                        logger.info(f"[Success] 制作{item}完成，好饮取餐口已空")
                        
                        # 立即返回成功，让好饮可以制作下一单
                        # 3秒延迟将在 Master 的配送逻辑中处理
                        return (f"制作{item}完成", {
                            "success": True,
                            "code": 0,
                            "message": f"制作{item}成功"
                        })

                    # 打印当前状态
                    state = status_data.get("state")
                    if state == 4:
                        logger.debug(f"[Info] 咖啡制作完成，等待银河2抓取...")
                    else:
                        logger.debug(f"[Info] 制作中 (state={state})...")

                except Exception as poll_error:
                    logger.warning(f"[Warning] 状态查询失败: {str(poll_error)}")

            # 超时
            error_msg = f"制作超时（{max_wait_time}秒）"
            logger.error(error_msg)
            if attempt < 2:
                continue
            return (error_msg, {"success": False, "code": 1, "message": error_msg})

        except (httpx.TimeoutException, httpx.ConnectError) as e:
            logger.error(f"[Error] 请求失败: {e}")
            if attempt < 2:  # 不是最后一次，继续重试
                continue
            # 最后一次失败
            if isinstance(e, httpx.TimeoutException):
                error_msg = "请求超时"
            else:
                error_msg = f"无法连接到真机服务: {ROBOT_URL}"
            return (error_msg, {"success": False, "code": 1, "message": error_msg})
        
        except ValueError as e:
            # JSON解析错误（response.json()失败）
            error_msg = f"JSON解析失败: {str(e)}"
            logger.error(f"[Error] {error_msg}")
            if attempt < 2:  # 不是最后一次，继续重试
                continue
            # 最后一次失败
            return (error_msg, {"success": False, "code": 1, "message": error_msg})
        
        except Exception as e:
            error_msg = f"意外错误: {str(e)}"
            logger.error(error_msg)
            # 其他未知错误不重试，直接返回
            return (error_msg, {"success": False, "code": 1, "message": error_msg})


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
    logger.info("  - make: 制作咖啡（美式咖啡/拿铁）")
    logger.info("Server running on stdio transport...")
    logger.info("=" * 60)

    mcp.run(transport="stdio")
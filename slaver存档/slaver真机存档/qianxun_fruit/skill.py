#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
moz1 机器人技能库
通过 HTTP 调用真机上的服务（方式 1: 阻塞接口）
"""

from mcp.server.fastmcp import FastMCP
import httpx

# 机器人真机 IP 和端口
ROBOT_URL = "http://192.168.0.43:8100"

# 初始化 FastMCP 服务器（stdio 模式）
mcp = FastMCP("qianxun_fruit")

# HTTP 客户端
http_client = httpx.AsyncClient(timeout=300.0)


@mcp.tool()
async def make(item: str) -> tuple[str, dict]:
    """
    制作指定物品
    
    Args:
        item: 物品名称（水果串）
    
    Returns:
        tuple[str, dict]: (结果消息, 状态更新)
    
    Example:
        result, state = await make("水果串")
    """
    try:
        print(f"[Info] 开始制作{item}...")

        # 调用真机接口（阻塞等待完成）
        response = await http_client.post(
            f"{ROBOT_URL}/make", json={"item": item}, timeout=300.0
        )

        data = response.json()

        if data.get("success"):
            result_msg = f"{item}制作完成"
            print(f"[Success] {result_msg}")
            return result_msg, {
                "success": True,
                "code": 0,
                "status": "completed",
                "item": item
            }
        else:
            error_msg = data.get("message", "未知错误")
            code = data.get("code", 1)
            print(f"[Error] {error_msg}")
            return f"{item}制作失败: code={code}", {
                "success": False,
                "code": code,
                "status": "error"
            }

    except httpx.TimeoutException:
        error_msg = "请求超时"
        print(f"[Error] {error_msg}")
        return error_msg, {
            "success": False,
            "code": 1,
            "status": "error",
            "error": "timeout"
        }

    except Exception as e:
        error_msg = f"意外错误: {str(e)}"
        print(f"[Error] {error_msg}")
        return error_msg, {
            "success": False,
            "code": 1,
            "status": "error",
            "error": error_msg
        }


if __name__ == "__main__":
    import sys
    import io

    # 修复 Windows UTF-8 编码问题
    if sys.platform == "win32":
        sys.stdout = io.TextIOWrapper(
            sys.stdout.buffer, encoding="utf-8", errors="replace"
        )
        sys.stderr = io.TextIOWrapper(
            sys.stderr.buffer, encoding="utf-8", errors="replace"
        )

    print("=" * 60)
    print("千寻水果串机器人 MCP Skill Service")
    print("=" * 60)
    print(f"Robot URL: {ROBOT_URL}")
    print("Available tools:")
    print("  - make: 制作水果串")
    print("Server running on stdio transport...")
    print("=" * 60)

    # 运行 MCP 服务器（stdio 模式）
    mcp.run(transport="stdio")

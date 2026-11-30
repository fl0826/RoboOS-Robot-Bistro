#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
机器人技能库 - 千寻2C(C点糖葫芦制作)
"""

from mcp.server.fastmcp import FastMCP
import asyncio

# 初始化 FastMCP 服务器（stdio 模式）
mcp = FastMCP("qianxun_2C")


@mcp.tool()
async def make(item: str) -> tuple[str, dict]:
    """
    制作指定物品（伪代码测试版本）
    
    Args:
        item: 物品名称
    
    Returns:
        tuple[str, dict]: (结果消息, 结果字典)
        结果字典格式: {"success": bool, "code": int, "message": str}
    
    Example:
        result_msg, result_dict = await make("物品名")
    """
    print(f"[千寻2C] 开始制作{item}...")
    await asyncio.sleep(2)  # 模拟制作时间2秒
    print(f"[千寻2C] 制作{item}完成")
    
    return (f"制作{item}完成", {
        "success": True,
        "code": 0,
        "message": f"制作{item}成功"
    })


if __name__ == "__main__":
    import sys
    import io
    
    # 修复 Windows UTF-8 编码问题
    if sys.platform == 'win32':
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')
    
    print("=" * 60)
    print("千寻2C机器人 MCP Skill Service (伪代码测试版)")
    print("=" * 60)
    print("Available tools:")
    print("  - make: 制作物品（2秒后返回成功）")
    print("Server running on stdio transport...")
    print("=" * 60)
    
    # 运行 MCP 服务器（stdio 模式）
    mcp.run(transport="stdio")
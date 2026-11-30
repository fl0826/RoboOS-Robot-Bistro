#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
银河2咖啡抓取机器人 MCP Server
抓取好饮制作的咖啡并放到F点
"""

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent
import asyncio


# 创建MCP服务器实例
app = Server("yinhe2_coffee")


@app.list_tools()
async def list_tools() -> list[Tool]:
    """列出所有可用的工具"""
    return [
        Tool(
            name="make",
            description="抓取咖啡并放到F点（固定流程）",
            inputSchema={
                "type": "object",
                "properties": {
                    "item": {
                        "type": "string",
                        "description": "物品名称（咖啡）"
                    }
                },
                "required": ["item"]
            }
        )
    ]


@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    """处理工具调用"""
    if name == "make":
        return await grab_and_place_coffee(arguments.get("item"))
    else:
        return [TextContent(
            type="text",
            text=str(("错误", {"success": False, "code": 1, "message": f"未知工具: {name}"}))
        )]


async def grab_and_place_coffee(item: str) -> list[TextContent]:
    """
    抓取咖啡并放到F点
    
    流程：
    1. 等待好饮制作完成
    2. 抓取咖啡
    3. 放到F点
    
    Args:
        item: 物品名称（应该是"咖啡"）
    
    Returns:
        list[TextContent]: 执行结果
    """
    try:
        # TODO: 这里应该调用真实的机器人服务
        # 目前返回模拟成功
        print(f"[银河2] 开始抓取咖啡")
        await asyncio.sleep(0.5)  # 模拟抓取时间
        print(f"[银河2] 咖啡已放到F点")
        
        return [TextContent(
            type="text",
            text=str(("咖啡已放到F点", {
                "success": True,
                "code": 0,
                "message": "咖啡已放到F点"
            }))
        )]
        
    except Exception as e:
        return [TextContent(
            type="text",
            text=str((f"抓取失败: {str(e)}", {
                "success": False,
                "code": 1,
                "message": f"抓取失败: {str(e)}"
            }))
        )]


async def main():
    """启动MCP服务器"""
    async with stdio_server() as (read_stream, write_stream):
        await app.run(
            read_stream,
            write_stream,
            app.create_initialization_options()
        )


if __name__ == "__main__":
    asyncio.run(main())

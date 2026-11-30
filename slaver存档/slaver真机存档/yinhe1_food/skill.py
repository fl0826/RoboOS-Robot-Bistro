#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
银河1餐品制作机器人 MCP Server
制作糖火烧和奶皮子酥
"""

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent
import asyncio


# 创建MCP服务器实例
app = Server("yinhe1_food")


@app.list_tools()
async def list_tools() -> list[Tool]:
    """列出所有可用的工具"""
    return [
        Tool(
            name="make",
            description="制作餐品（糖火烧或奶皮子酥）",
            inputSchema={
                "type": "object",
                "properties": {
                    "item": {
                        "type": "string",
                        "description": "餐品名称"
                    },
                    "param": {
                        "type": "string",
                        "description": "餐品类型（糖火烧或奶皮子酥）"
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
        return await make(arguments.get("item"), arguments.get("param"))
    else:
        return [TextContent(
            type="text",
            text=str(("错误", {"success": False, "code": 1, "message": f"未知工具: {name}"}))
        )]


async def make(item: str, param: str = None) -> list[TextContent]:
    """
    制作餐品
    
    Args:
        item: 餐品名称
        param: 餐品类型（糖火烧或奶皮子酥）
    
    Returns:
        list[TextContent]: 制作结果
    """
    try:
        # 如果没有传param，使用item作为param
        food_type = param if param else item
        
        # 验证餐品类型
        if food_type not in ["糖火烧", "奶皮子酥"]:
            return [TextContent(
                type="text",
                text=str((f"无效的餐品类型: {food_type}", {
                    "success": False,
                    "code": 1,
                    "message": f"无效的餐品类型: {food_type}。可选: 糖火烧, 奶皮子酥"
                }))
            )]
        
        # TODO: 这里应该调用真实的机器人服务
        # 目前返回模拟成功
        print(f"[银河1] 开始制作 {food_type}")
        await asyncio.sleep(0.5)  # 模拟制作时间
        print(f"[银河1] {food_type} 制作完成")
        
        return [TextContent(
            type="text",
            text=str((f"{food_type}制作完成", {
                "success": True,
                "code": 0,
                "message": f"{food_type}制作完成"
            }))
        )]
        
    except Exception as e:
        return [TextContent(
            type="text",
            text=str((f"制作失败: {str(e)}", {
                "success": False,
                "code": 1,
                "message": f"制作失败: {str(e)}"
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

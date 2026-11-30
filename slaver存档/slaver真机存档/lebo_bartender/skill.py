#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
lebo_bartender 机器人技能库
功能: 制作果茶
"""

from mcp.server.fastmcp import FastMCP
import httpx

# 初始化 FastMCP 服务器（stdio 模式）
mcp = FastMCP("lebo_bartender")

# 真机服务地址
ROBOT_URL = "http://192.168.3.55:3366"


@mcp.tool()
async def make(item: str) -> tuple[str, dict]:
    """
    制作指定物品
    
    Args:
        item: 物品名称（果茶）
    
    Returns:
        tuple[str, dict]: (结果消息, 结果字典)
        结果字典格式: {"success": bool, "code": int, "message": str}
    
    Example:
        result_msg, result_dict = await make("果茶")
    """
    try:
        print(f"[Info] 开始制作{item}...")
        print(f"[Info] 调用真机服务: {ROBOT_URL}/make")
        
        # 调用真机HTTP服务
        async with httpx.AsyncClient(timeout=500.0) as client:
            response = await client.post(
                f"{ROBOT_URL}/make",
                json={"item": item}
            )
            
            # 解析响应（强制 UTF-8）
            try:
                # 先检查响应状态码
                if response.status_code != 200:
                    error_msg = f"HTTP错误: {response.status_code}"
                    print(f"[Error] {error_msg}")
                    print(f"[Debug] Response Text: {response.text}")
                    return (error_msg, {
                        "success": False,
                        "code": 1,
                        "message": error_msg
                    })
                
                result = response.json()
            except Exception as json_error:
                # 只在解析失败时打印调试信息
                print(f"[Error] JSON解析失败: {str(json_error)}")
                print(f"[Debug] HTTP Status: {response.status_code}")
                print(f"[Debug] Response Headers: {dict(response.headers)}")
                print(f"[Debug] Response Text (完整): {response.text}")
                print(f"[Debug] Response Content (bytes): {response.content}")
                
                error_msg = f"JSON解析失败: {str(json_error)}"
                return (error_msg, {
                    "success": False,
                    "code": 1,
                    "message": error_msg
                })
            
            # 检查响应格式
            if "success" in result and "code" in result:
                if result["success"]:
                    print(f"[Success] 制作{item}成功")
                else:
                    print(f"[Error] 制作{item}失败: {result.get('message', '未知错误')}")
                
                return (f"制作{item}完成", result)
            else:
                # 响应格式不正确
                error_msg = f"真机服务返回格式错误: {result}"
                print(f"[Error] {error_msg}")
                return (error_msg, {
                    "success": False,
                    "code": 1,
                    "message": error_msg
                })
        
    except httpx.TimeoutException:
        error_msg = "请求超时（120秒）"
        print(f"[Error] {error_msg}")
        return (error_msg, {
            "success": False,
            "code": 1,
            "message": error_msg
        })
    except httpx.ConnectError:
        error_msg = f"无法连接到真机服务: {ROBOT_URL}"
        print(f"[Error] {error_msg}")
        return (error_msg, {
            "success": False,
            "code": 1,
            "message": error_msg
        })
    except Exception as e:
        error_msg = f"意外错误: {str(e)}"
        print(f"[Error] {error_msg}")
        return (error_msg, {
            "success": False,
            "code": 1,
            "message": error_msg
        })


if __name__ == "__main__":
    import sys
    import io
    
    # 修复 Windows UTF-8 编码问题
    if sys.platform == 'win32':
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')
    
    print("=" * 60)
    print("乐博调酒机器人 MCP Skill Service")
    print("=" * 60)
    print(f"真机服务地址: {ROBOT_URL}")
    print("Available tools:")
    print("  - make: 制作果茶")
    print("Server running on stdio transport...")
    print("=" * 60)
    
    # 运行 MCP 服务器（stdio 模式）
    mcp.run(transport="stdio")

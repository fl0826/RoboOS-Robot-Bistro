#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
lebo_bartender 机器人技能库
功能: 制作果茶
"""

from mcp.server.fastmcp import FastMCP
import httpx

# 初始化 FastMCP 服务器（stdio 模式）
mcp = FastMCP("lebo_D")

# 真机服务地址
ROBOT_URL = "http://192.168.50.130:3366"
# ROBOT_URL = "http://192.168.50.160:3366"

# 饮品名称到 ID 的映射
ITEM_TO_ID = {
    "石榴果茶": 1,
    "葡萄果茶": 2,
    "酸梅汤特调": 3,
    "（含酒精）大曲酿特调": 4
}


@mcp.tool()
async def make(item: str) -> tuple[str, dict]:
    """
    制作指定饮品
    
    Args:
        item: 饮品名称（石榴果茶/葡萄果茶/酸梅汤特调/（含酒精）大曲酿特调）
    
    Returns:
        tuple[str, dict]: (结果消息, 结果字典)
        结果字典格式: {"success": bool, "code": int, "message": str}
    
    Example:
        result_msg, result_dict = await make("石榴果茶")
    """
    import asyncio
    
    # 重试3次
    for attempt in range(3):
        try:
            if attempt > 0:
                print(f"[Retry] 第{attempt + 1}次尝试制作{item}...")
                await asyncio.sleep(2)
            
            # 检查饮品是否支持
            if item not in ITEM_TO_ID:
                error_msg = f"不支持的饮品: {item}，只支持: 石榴果茶、葡萄果茶、酸梅汤特调、（含酒精）大曲酿特调"
                print(f"[Error] {error_msg}")
                return (error_msg, {
                    "success": False,
                    "code": 1,
                    "message": error_msg
                })
            
            item_id = ITEM_TO_ID[item]
            
            if attempt == 0:
                print(f"[Info] 开始制作{item} (ID: {item_id})...")
                print(f"[Info] 调用真机服务: {ROBOT_URL}/make")
            
            # 调用真机HTTP服务
            async with httpx.AsyncClient(timeout=300.0) as client:
                response = await client.post(
                    f"{ROBOT_URL}/make",
                    json={"item": item_id}
                )
                
                # 解析响应（强制 UTF-8）
                try:
                    # 先检查响应状态码
                    if response.status_code != 200:
                        error_msg = f"HTTP错误: {response.status_code}"
                        print(f"[Error] {error_msg}")
                        print(f"[Debug] Response Text: {response.text}")
                        if attempt < 2:
                            continue
                        return (error_msg, {
                            "success": False,
                            "code": 1,
                            "message": error_msg
                        })
                    
                    result = response.json()
                except Exception as json_error:
                    # JSON解析失败，支持重试
                    print(f"[Error] JSON解析失败: {str(json_error)}")
                    print(f"[Debug] HTTP Status: {response.status_code}")
                    print(f"[Debug] Response Text: {response.text[:200]}")
                    
                    error_msg = f"JSON解析失败: {str(json_error)}"
                    if attempt < 2:  # 不是最后一次，继续重试
                        continue
                    # 最后一次失败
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
                    if attempt < 2:
                        continue
                    return (error_msg, {
                        "success": False,
                        "code": 1,
                        "message": error_msg
                    })
            
        except (httpx.TimeoutException, httpx.ConnectError) as e:
            print(f"[Error] 请求失败: {e}")
            if attempt < 2:  # 不是最后一次，继续重试
                continue
            # 最后一次失败
            if isinstance(e, httpx.TimeoutException):
                error_msg = "请求超时（300秒）"
            else:
                error_msg = f"无法连接到真机服务: {ROBOT_URL}"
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
    print("  - make: 制作果茶（石榴果茶/葡萄果茶/酸梅汤特调/（含酒精）大曲酿特调）")
    print("饮品映射: 石榴果茶=1, 葡萄果茶=2, 酸梅汤特调=3, （含酒精）大曲酿特调=4")
    print("Server running on stdio transport...")
    print("=" * 60)
    
    # 运行 MCP 服务器（stdio 模式）
    mcp.run(transport="stdio")

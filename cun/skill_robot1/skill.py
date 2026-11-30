#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
饮品机器人技能库 - Fusion Robot
通过 HTTP 调用真机上的 server_beverage.js
"""

from mcp.server.fastmcp import FastMCP
import httpx
import asyncio

# 饮品机器人真机 IP 和端口
ROBOT_URL = "http://192.168.6.179:3366"

# 初始化 FastMCP 服务器（stdio 模式，无需端口）
mcp = FastMCP("fusion_robot")

# HTTP 客户端
http_client = httpx.AsyncClient(timeout=300.0)


@mcp.tool()
async def make_beverage(beverage_name: str, ingredients: str) -> str:
    """
    Make a beverage. The robot will automatically prepare the specified beverage according to the recipe.
    
    Args:
        beverage_name (str): Beverage name, e.g., "Jasmine Apple Tea", "Lemonade"
        ingredients (str): JSON string of ingredient list, format:
                          '[{"id": 303, "volume": 80, "unit": "ml"}, {"id": 522, "volume": 40, "unit": "ml"}]'
                          Each ingredient contains:
                          - id: ingredient ID
                          - volume: amount (numeric value)
                          - unit: unit (usually "ml")
    
    Returns:
        str: Result message, e.g., "Beverage Jasmine Apple Tea completed" or error message
    
    Example:
        result = await make_beverage(
            "Jasmine Apple Tea",
            '[{"id": 303, "volume": 80, "unit": "ml"}, {"id": 522, "volume": 40, "unit": "ml"}]'
        )
    """
    import json
    
    try:
        # Parse ingredients JSON
        try:
            ingredients_list = json.loads(ingredients)
        except json.JSONDecodeError:
            return "Invalid ingredient format, please provide a valid JSON string"
        
        # Construct beverage data
        beverage_data = {
            "id": 1,
            "sort": 0,
            "action": "build",
            "isIce": False,
            "price": 2000,
            "isCompleted": False,
            "name": beverage_name,
            "fixedCategory": 2,
            "ingredients": ingredients_list
        }
        
        print(f"[Fusion Robot] Starting to make beverage: {beverage_name}")
        print(f"[Fusion Robot] Ingredients: {ingredients_list}")
        
        # Send beverage making command
        response = await http_client.post(
            f"{ROBOT_URL}/make_beverage",
            json=beverage_data,
            timeout=10.0
        )
        
        data = response.json()
        
        if not data.get("success"):
            error_msg = data.get("message", "Unknown error")
            print(f"[Fusion Robot Error] {error_msg}")
            return f"Failed to make beverage: {error_msg}"
        
        print(f"[Fusion Robot] Beverage making task started")
        
        # Poll and wait for task completion
        max_wait_time = 300  # 5 minutes
        poll_interval = 3
        elapsed_time = 0
        
        while elapsed_time < max_wait_time:
            await asyncio.sleep(poll_interval)
            elapsed_time += poll_interval
            
            try:
                status_response = await http_client.get(
                    f"{ROBOT_URL}/status",
                    timeout=5.0
                )
                status_data = status_response.json()
                is_busy = status_data.get("busy")
                
                if not is_busy:
                    print(f"[Fusion Robot] Beverage completed, took {elapsed_time} seconds")
                    return f"Beverage {beverage_name} completed successfully (took {elapsed_time}s)"
                else:
                    print(f"[Fusion Robot] Making beverage... (elapsed {elapsed_time}s)")
            
            except Exception as e:
                print(f"[Fusion Robot Warning] Status check failed: {e}")
        
        return f"Task timeout ({max_wait_time}s), beverage may still be in progress"
    
    except httpx.TimeoutException:
        return "Request timeout, robot may be busy or unreachable"
    
    except httpx.HTTPError as e:
        return f"HTTP request failed: {str(e)}"
    
    except Exception as e:
        return f"Unknown error: {str(e)}"



if __name__ == "__main__":
    import sys
    import io
    
    # 修复 Windows UTF-8 编码问题
    if sys.platform == 'win32':
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')
    
    print("=" * 60)
    print("Fusion Robot MCP Skill Service")
    print("=" * 60)
    print(f"Robot URL: {ROBOT_URL}")
    print("Available tools:")
    print("  - make_beverage: Make beverages automatically")
    print("Server running on stdio transport...")
    print("=" * 60)
    
    # 运行 MCP 服务器（stdio 模式）
    mcp.run(transport="stdio")

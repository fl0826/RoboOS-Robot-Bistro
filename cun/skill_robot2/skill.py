#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
机器人技能库 - 在你的电脑上运行 (Python 3.10)
通过 HTTP 调用真机上的 robot_http_service.py
"""

from mcp.server.fastmcp import FastMCP
import httpx

# 机器人真机 IP 和端口
ROBOT_URL = "http://192.168.40.221:8001"  # 真机 IP + 端口

# 初始化 FastMCP 服务器
mcp = FastMCP("kuavo_robot")

# HTTP 客户端（超长超时时间）
http_client = httpx.AsyncClient(timeout=300.0)  # 5分钟超时


@mcp.tool()
async def play_trajectory(bag_name: str) -> tuple[str, dict]:
    """
    Play a trajectory from rosbag file.
    
    Args:
        bag_name: Name of the rosbag file (e.g., "zgc3_v6.bag") or full path
    
    Returns:
        tuple[str, dict]: (result message, state update)
    
    Example:
        result, state = await play_trajectory("zgc3_v6.bag")
    """
    import asyncio
    
    try:
        # 1. 发送启动命令
        print(f"[Info] Starting trajectory: {bag_name}")
        response = await http_client.post(
            f"{ROBOT_URL}/play_trajectory",
            json={"bag_name": bag_name},
            timeout=10.0
        )
        
        data = response.json()
        
        if not data.get("success"):
            error_msg = data.get("message", "Unknown error")
            print(f"[Error] {error_msg}")
            return f"Failed: {error_msg}", {"status": "error", "error": error_msg}
        
        print(f"[Success] Task started: {bag_name}")
        
        # 2. 轮询等待任务完成（最多5分钟）
        max_wait_time = 300  # 最大等待时间（秒）= 5分钟
        poll_interval = 3    # 轮询间隔（秒）
        elapsed_time = 0
        
        print(f"[Info] Waiting for task to complete (max {max_wait_time}s, checking every {poll_interval}s)...")
        
        while elapsed_time < max_wait_time:
            await asyncio.sleep(poll_interval)
            elapsed_time += poll_interval
            
            # 查询机器人状态
            try:
                status_response = await http_client.get(
                    f"{ROBOT_URL}/status",
                    timeout=5.0
                )
                status_data = status_response.json()
                is_busy = status_data.get("busy")
                
                print(f"[Info] Status check at {elapsed_time}s: busy={is_busy}")
                
                if not is_busy:
                    # 任务完成
                    print(f"[Success] ✓ Task completed in {elapsed_time}s")
                    return f"Trajectory {bag_name} completed successfully (took {elapsed_time}s)", {
                        "status": "completed",
                        "bag_name": bag_name,
                        "duration": elapsed_time
                    }
                else:
                    # 任务仍在执行
                    print(f"[Info] → Task still running... ({elapsed_time}s elapsed)")
            
            except Exception as e:
                print(f"[Warning] Status check failed: {e}, continuing to wait...")
        
        # 3. 超时
        print(f"[Warning] ⚠ Task timeout after {max_wait_time}s")
        return f"Task timeout after {max_wait_time}s (task may still be running on robot)", {
            "status": "timeout",
            "bag_name": bag_name,
            "duration": max_wait_time
        }
    
    except httpx.TimeoutException:
        error_msg = f"Request timeout (robot may be busy or unreachable)"
        print(f"[Error] {error_msg}")
        return error_msg, {"status": "error", "error": "timeout"}
    
    except httpx.HTTPError as e:
        error_msg = f"HTTP request failed: {str(e)}"
        print(f"[Error] {error_msg}")
        return error_msg, {"status": "error", "error": error_msg}
    
    except Exception as e:
        error_msg = f"Unexpected error: {str(e)}"
        print(f"[Error] {error_msg}")
        return error_msg, {"status": "error", "error": error_msg}


@mcp.tool()
async def check_robot_status() -> tuple[str, dict]:
    """
    Check if the robot is busy or idle.
    
    Returns:
        tuple[str, dict]: (status message, state)
    """
    try:
        response = await http_client.get(
            f"{ROBOT_URL}/status",
            timeout=5.0  # 状态查询短超时
        )
        data = response.json()
        
        status = "Busy" if data.get("busy") else "Idle"
        result = f"Robot status: {status}"
        print(f"[Status] {result}")
        
        return result, {"busy": data.get("busy"), "status": status.lower()}
    
    except httpx.TimeoutException:
        error_msg = "Status check timeout (robot may be unreachable)"
        print(f"[Error] {error_msg}")
        return error_msg, {"status": "error", "error": "timeout"}
    
    except Exception as e:
        error_msg = f"Failed to check status: {str(e)}"
        print(f"[Error] {error_msg}")
        return error_msg, {"status": "error", "error": error_msg}


if __name__ == "__main__":
    import sys
    import io
    
    # 修复 Windows UTF-8 编码问题
    if sys.platform == 'win32':
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')
    
    print("=" * 60)
    print("Kuavo Robot MCP Skill Service (Python 3.10)")
    print("=" * 60)
    print(f"Robot URL: {ROBOT_URL}")
    print("Available tools:")
    print("  - play_trajectory: Play a trajectory from rosbag")
    print("  - check_robot_status: Check if robot is busy")
    print("Server running on stdio transport...")
    print("=" * 60)
    
    # 运行 MCP 服务器
    mcp.run(transport="stdio")

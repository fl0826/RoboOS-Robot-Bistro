#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
银河1E机器人技能库 - E点食品制作
制作奶皮子酥和糖火烧：从货架抓取点心 → 放到E点位
"""

from mcp.server.fastmcp import FastMCP
import httpx
import asyncio

# 银河1E真机 IP 和端口
# ROBOT_URL = "http://192.168.50.131:9050"
ROBOT_URL = "http://192.168.50.132:9050"

# 初始化 FastMCP 服务器（stdio 模式）
mcp = FastMCP("yinhe_1E")

# HTTP 客户端
http_client = httpx.AsyncClient(timeout=300.0)

# 物品名称到 SKU ID 的映射
ITEM_TO_SKUID = {
    "奶皮子酥": 1,
    "糖火烧": 2
}


@mcp.tool()
async def make(item: str) -> tuple[str, dict]:
    """
    制作指定食品（从货架抓取 → 放到E点位）
    
    Args:
        item: 物品名称（奶皮子酥/糖火烧）
    
    Returns:
        tuple[str, dict]: (结果消息, 结果字典)
        结果字典格式: {"success": bool, "code": int, "message": str}
    
    Example:
        result_msg, result_dict = await make("奶皮子酥")
    """
    import asyncio
    
    # 重试3次
    for attempt in range(3):
        try:
            if attempt > 0:
                print(f"[Retry] 第{attempt + 1}次尝试制作{item}...")
                await asyncio.sleep(2)
            
            # 检查物品是否支持
            if item not in ITEM_TO_SKUID:
                error_msg = f"不支持的物品: {item}，只支持: 奶皮子酥、糖火烧"
                print(f"[Error] {error_msg}")
                return (error_msg, {
                    "success": False,
                    "code": 1,
                    "message": error_msg
                })
            
            skuid = ITEM_TO_SKUID[item]
            
            if attempt == 0:
                print(f"[Info] 开始制作{item} (SKU ID: {skuid})...")
            
            # 1. 发送制作命令
            order_data = {"sku_id": skuid, "quantity": 1}
            
            response = await http_client.post(
                f"{ROBOT_URL}/api/order/push",
                json=order_data,
                timeout=10.0
            )
            
            data = response.json()
            
            if data.get("code") != 0:
                error_msg = data.get("msg", "未知错误")
                print(f"[Error] 启动制作失败: {error_msg}")
                if attempt < 2:
                    continue
                return (f"制作{item}失败", {
                    "success": False,
                    "code": 1,
                    "message": error_msg
                })
            
            task_id = data.get("data")
            print(f"[Info] 制作任务已启动，task_id={task_id}，开始轮询状态...")
            
            # 2. 轮询状态直到完成
            max_wait_time = 300  # 5分钟
            poll_interval = 3    # 每3秒查询一次
            elapsed_time = 0
            
            while elapsed_time < max_wait_time:
                await asyncio.sleep(poll_interval)
                elapsed_time += poll_interval
                
                try:
                    status_data = {"task_id": task_id}
                    
                    status_response = await http_client.post(
                        f"{ROBOT_URL}/api/order/check_status",
                        json=status_data,
                        timeout=5.0
                    )
                    status_result = status_response.json()
                    
                    if status_result.get("code") != 0:
                        error_msg = status_result.get("msg", "未知错误")
                        print(f"[Error] 状态查询失败: {error_msg}")
                        if attempt < 2:
                            break  # 跳出轮询，进行重试
                        return (f"制作{item}失败", {
                            "success": False,
                            "code": 1,
                            "message": error_msg
                        })
                    
                    # 检查状态
                    status_code = status_result.get("data")
                    
                    if status_code == 200:
                        # 成功完成
                        print(f"[Success] 制作{item}完成")
                        return (f"制作{item}完成", {
                            "success": True,
                            "code": 0,
                            "message": f"制作{item}成功"
                        })
                    
                    if status_code != 1:
                        # 失败（不是进行中状态）
                        print(f"[Error] 制作{item}失败，状态码: {status_code}")
                        if attempt < 2:
                            break  # 跳出轮询，进行重试
                        return (f"制作{item}失败", {
                            "success": False,
                            "code": 1,
                            "message": f"制作失败，状态码: {status_code}"
                        })
                    
                    # status_code == 1 表示进行中，继续轮询
                    logger.debug(f"[Info] 制作中...")
                
                except Exception as poll_error:
                    print(f"[Warning] 状态查询异常: {poll_error}")
                    # 继续轮询
            
            # 超时
            error_msg = f"制作超时（{max_wait_time}秒），任务可能仍在进行"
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
                error_msg = "请求超时"
            else:
                error_msg = f"无法连接到真机服务: {ROBOT_URL}"
            return (error_msg, {
                "success": False,
                "code": 1,
                "message": error_msg
            })
        
        except ValueError as e:
            # JSON解析错误（response.json()失败）
            error_msg = f"JSON解析失败: {str(e)}"
            print(f"[Error] {error_msg}")
            if attempt < 2:  # 不是最后一次，继续重试
                continue
            # 最后一次失败
            return (error_msg, {
                "success": False,
                "code": 1,
                "message": error_msg
            })
        
        except Exception as e:
            error_msg = f"意外错误: {str(e)}"
            print(f"[Error] {error_msg}")
            # 其他未知错误不重试，直接返回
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
    print("银河1E机器人 MCP Skill Service")
    print("=" * 60)
    print(f"真机服务地址: {ROBOT_URL}")
    print("Available tools:")
    print("  - make: 制作奶皮子酥、糖火烧（从货架抓取 → 放到E点位）")
    print("Server running on stdio transport...")
    print("=" * 60)
    
    # 运行 MCP 服务器（stdio 模式）
    mcp.run(transport="stdio")
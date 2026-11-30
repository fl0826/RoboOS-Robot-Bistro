import asyncio
import httpx
import json
from mcp.server.fastmcp import FastMCP

# 配置机器人服务地址 (建议使用127.0.0.1避免网络延迟)
ROBOT_URL = "http://192.168.3.42:5000"

# 初始化 FastMCP
mcp = FastMCP("Kuavo_Delivery_Robot")

# 创建全局 HTTP 客户端 (设置120秒超时，对齐标准)
http_client = httpx.AsyncClient(timeout=125.0)


async def _blocking_task_call(endpoint: str, payload: dict = None) -> tuple[str, dict]:
    """
    通用阻塞式任务调用逻辑 (对大模型不可见)
    """
    try:
        # 发起 POST 请求并等待执行完成 (最多等待120+s)
        resp = await http_client.post(f"{ROBOT_URL}{endpoint}", json=payload or {})

        # 强制使用 UTF-8 解码，解决 Windows 可能出现的乱码问题
        data = json.loads(resp.content.decode("utf-8"))

        # 标准返回消息格式
        message = data.get("message", "任务结束")
        result_dict = {
            "success": data.get("success", False),
            "code": data.get("code", 0),
            "message": message,
        }

        return message, result_dict

    except httpx.ConnectError:
        return "无法连接到机器人服务，请检查网络或服务是否启动。", {
            "success": False,
            "code": -1,
            "message": "连接错误",
        }
    except httpx.TimeoutException:
        return "机器人执行任务超时(120s)，请检查机器人状态。", {
            "success": False,
            "code": 99,
            "message": "任务超时",
        }
    except Exception as e:
        return f"接口调用发生未知错误: {str(e)}", {
            "success": False,
            "code": -1,
            "message": str(e),
        }


# ==============================================================================
# 机器人标准技能 (MCP Tools)
# ==============================================================================


@mcp.tool()
async def navigate(location: str) -> tuple[str, dict]:
    """
    让配送机器人导航到指定的点位（A/B/D/E/F）。
    此接口为阻塞式调用，会等待机器人到达目标点后返回结果。

    Args:
        location: 目标位置名称 (A:初始点, B:千寻取餐, D:乐博取餐, E:银河取餐, F:最终放置点)
    """
    return await _blocking_task_call("/navigate", {"location": location})


@mcp.tool()
async def grab(target_id: int = 1) -> tuple[str, dict]:
    """
    控制机器人执行视觉抓取动作。机器人会自动识别并抓取面前的杯子。
    
    Args:
        target_id: 抓取目标ID (1=默认抓取, 2=抓取北冰洋)
    
    系统会自动区分抓取次数（第一次抓饮品，第二次抓点心）。
    """
    return await _blocking_task_call("/grab", {"target_id": target_id})


@mcp.tool()
async def place() -> tuple[str, dict]:
    """
    控制机器人执行放置动作并自动执行安全撤回。
    放置后会自动抬升手臂防止刮碰杯口，完成后返回。
    """
    return await _blocking_task_call("/place")


@mcp.tool()
async def reset() -> tuple[str, dict]:
    """
    将机器人复位到初始待命状态（回A点并全身复位）。
    执行此操作会清空抓取计数器。
    """
    return await _blocking_task_call("/reset")


if __name__ == "__main__":
    # 使用 stdio 传输
    mcp.run(transport="stdio")

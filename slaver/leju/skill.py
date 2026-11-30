import asyncio
import httpx
import json
from mcp.server.fastmcp import FastMCP

# 配置机器人服务地址 (建议使用127.0.0.1避免网络延迟)
ROBOT_URL = "http://192.168.50.187:5000"  #  234   187    64

# 初始化 FastMCP
mcp = FastMCP("leju")

# 创建全局 HTTP 客户端 (设置120秒超时，对齐标准)
http_client = httpx.AsyncClient(timeout=125.0)


async def _blocking_task_call(endpoint: str, payload: dict = None) -> tuple[str, dict]:
    """
    通用阻塞式任务调用逻辑 (对大模型不可见)
    支持3次重试机制
    """
    # 重试3次
    for attempt in range(3):
        try:
            if attempt > 0:
                print(f"[Retry] 第{attempt + 1}次尝试调用{endpoint}...")
                await asyncio.sleep(2)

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

        except (httpx.ConnectError, httpx.TimeoutException) as e:
            print(f"[Error] 请求失败: {e}")
            if attempt < 2:  # 不是最后一次，继续重试
                continue
            # 最后一次失败
            if isinstance(e, httpx.ConnectError):
                return "无法连接到机器人服务，请检查网络或服务是否启动。", {
                    "success": False,
                    "code": -1,
                    "message": "连接错误",
                }
            else:  # TimeoutException
                return "机器人执行任务超时(120s)，请检查机器人状态。", {
                    "success": False,
                    "code": 99,
                    "message": "任务超时",
                }
        except json.JSONDecodeError as e:
            # JSON解析错误也支持重试
            error_msg = f"JSON解析失败: {str(e)}, 响应内容: {resp.text[:200] if 'resp' in locals() else 'N/A'}"
            print(f"[Error] {error_msg}")
            if attempt < 2:  # 不是最后一次，继续重试
                continue
            # 最后一次失败
            return error_msg, {
                "success": False,
                "code": -1,
                "message": f"JSON解析失败: {str(e)}",
            }
        except Exception as e:
            error_msg = f"接口调用发生未知错误: {str(e)}"
            print(f"[Error] {error_msg}")
            # 其他未知错误不重试，直接返回
            return error_msg, {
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
        target_id: 抓取目标ID (1=默认抓取, 2=抓取咖啡)

    系统会自动区分抓取次数（第一次抓饮品，第二次抓点心）。
    """
    return await _blocking_task_call("/grab", {"target_id": target_id})


@mcp.tool()
async def place(order_number: int = None) -> tuple[str, dict]:
    """
    控制机器人执行放置动作并自动执行安全撤回。
    放置后会自动抬升手臂防止刮碰杯口，完成后返回。

    Args:
        order_number: 订单号，用于语音播报（可选，支持1-99）
    """
    payload = {"order_number": order_number} if order_number is not None else {}
    return await _blocking_task_call("/place", payload)


@mcp.tool()
async def reset(is_victory: bool = False) -> tuple[str, dict]:
    """
    将机器人复位到初始待命状态（回A点并全身复位）。
    执行此操作会清空抓取计数器。

    Args:
        is_victory: 是否执行庆祝动作 (True=配送成功庆祝, False=普通复位)
    """
    payload = {"is_victory": is_victory} if is_victory else {}
    return await _blocking_task_call("/reset", payload)


if __name__ == "__main__":
    # 使用 stdio 传输
    mcp.run(transport="stdio")

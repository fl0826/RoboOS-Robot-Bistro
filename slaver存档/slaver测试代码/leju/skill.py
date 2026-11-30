import asyncio
from mcp.server.fastmcp import FastMCP

# 初始化 FastMCP
mcp = FastMCP("leju")


async def _mock_task_call(task_name: str, params: dict = None) -> tuple[str, dict]:
    """
    伪代码任务调用逻辑 - 测试版本
    """
    print(f"[乐聚] 开始执行{task_name}...")
    if params:
        print(f"[乐聚] 参数: {params}")
    
    # 模拟不同任务的执行时间
    if task_name == "导航":
        await asyncio.sleep(2)  # 导航2秒
    elif task_name == "抓取":
        await asyncio.sleep(1.5)  # 抓取1.5秒
    elif task_name == "放置":
        await asyncio.sleep(1)  # 放置1秒
    elif task_name == "复位":
        await asyncio.sleep(3)  # 复位3秒
    else:
        await asyncio.sleep(1)  # 其他1秒
    
    print(f"[乐聚] {task_name}完成")
    
    return f"{task_name}完成", {
        "success": True,
        "code": 0,
        "message": f"{task_name}成功"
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
    return await _mock_task_call("导航", {"location": location})


@mcp.tool()
async def grab(target_id: int = 1) -> tuple[str, dict]:
    """
    控制机器人执行视觉抓取动作。机器人会自动识别并抓取面前的杯子。
    
    Args:
        target_id: 抓取目标ID (1=默认抓取, 2=抓取咖啡)
    
    系统会自动区分抓取次数（第一次抓饮品，第二次抓点心）。
    """
    return await _mock_task_call("抓取", {"target_id": target_id})


@mcp.tool()
async def place() -> tuple[str, dict]:
    """
    控制机器人执行放置动作并自动执行安全撤回。
    放置后会自动抬升手臂防止刮碰杯口，完成后返回。
    """
    return await _mock_task_call("放置")


@mcp.tool()
async def reset(is_victory: bool = False) -> tuple[str, dict]:
    """
    将机器人复位到初始待命状态（回A点并全身复位）。
    执行此操作会清空抓取计数器。
    
    Args:
        is_victory: 是否执行庆祝动作 (True=配送成功庆祝, False=普通复位)
    """
    return await _mock_task_call("复位", {"is_victory": is_victory})


if __name__ == "__main__":
    import sys
    import io
    
    # 修复 Windows UTF-8 编码问题
    if sys.platform == 'win32':
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')
    
    print("=" * 60)
    print("乐聚配送机器人 MCP Skill Service (伪代码测试版)")
    print("=" * 60)
    print("Available tools:")
    print("  - navigate: 导航到指定点位（2秒）")
    print("  - grab: 抓取物品（1.5秒）")
    print("  - place: 放置物品（1秒）")
    print("  - reset: 复位机器人（3秒）")
    print("Server running on stdio transport...")
    print("=" * 60)
    
    # 使用 stdio 传输
    mcp.run(transport="stdio")
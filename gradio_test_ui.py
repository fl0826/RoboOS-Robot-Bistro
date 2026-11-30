# -*- coding: utf-8 -*-
"""
RoboOS 管理界面 - 简化版
"""
import requests
import json
import gradio as gr

# 服务器地址
SERVER_URL = "http://192.168.50.14:5000"

# 机器人服务地址配置（用于直接调试）
ROBOT_URLS = {
    "千寻1B": "http://192.168.50.8:8100",
    "千寻2C": "http://192.168.50.31:8100",
    "乐博D": "http://192.168.50.130:3366",
    "银河1E": "http://192.168.50.132:9050",
    "好饮": "http://127.0.0.1:8003",  # 好饮HTTP服务（本地8003端口）
    "乐聚": "http://192.168.50.187:5000",  # 乐聚地址  234  187   64
}

# 可选的食品和饮品
FOODS = ["糖葫芦", "糖火烧", "奶皮子酥"]
DRINKS = [
    "石榴果茶",
    "葡萄果茶",
    "酸梅汤特调",
    "（含酒精）大曲酿特调",
    "美式咖啡",
    "拿铁",
]


def make_request(
    endpoint: str, method: str = "GET", data: dict = None, timeout: int = 5
) -> tuple[bool, dict]:
    """通用HTTP请求函数"""
    try:
        url = f"{SERVER_URL}{endpoint}"
        if method == "GET":
            response = requests.get(url, params=data, timeout=timeout)
        else:
            response = requests.post(url, json=data, timeout=timeout)

        if response.status_code == 200:
            return True, response.json()
        else:
            return False, {"error": f"HTTP {response.status_code}"}
    except Exception as e:
        return False, {"error": str(e)}


def call_robot_api(
    robot_name: str, endpoint: str, payload: dict = None, timeout: int = 30
) -> str:
    """直接调用机器人API"""
    try:
        url = ROBOT_URLS.get(robot_name)
        if not url or "xxx" in url:
            return f"❌ 未配置{robot_name}的服务地址，请在代码中修改ROBOT_URLS"

        full_url = f"{url}{endpoint}"
        response = requests.post(full_url, json=payload or {}, timeout=timeout)

        if response.status_code == 200:
            data = response.json()
            return f"✅ 成功\n{json.dumps(data, ensure_ascii=False, indent=2)}"
        else:
            return f"❌ HTTP {response.status_code}\n{response.text}"
    except Exception as e:
        return f"❌ 错误: {str(e)}"


# ==================== 制作机器人接口 ====================


def make_qianxun_1b():
    return call_robot_api("千寻1B", "/make", {"item": "糖葫芦"}, timeout=120)


def make_qianxun_2c():
    return call_robot_api("千寻2C", "/make", {"item": "糖葫芦"}, timeout=120)


def make_lebo(item: str):
    # 乐博D真机服务需要数字ID，不是字符串名称
    item_to_id = {
        "石榴果茶": 1,
        "葡萄果茶": 2,
        "酸梅汤特调": 3,
        "（含酒精）大曲酿特调": 4,
    }

    if item not in item_to_id:
        return f"❌ 不支持的饮品: {item}"

    item_id = item_to_id[item]
    return call_robot_api("乐博D", "/make", {"item": item_id}, timeout=120)


def make_yinhe(item: str):
    skuid = 1 if item == "奶皮子酥" else 2
    return call_robot_api(
        "银河1E", "/api/order/push", {"sku_id": skuid, "quantity": 1}, timeout=120
    )


def make_haoyin(item: str):
    """好饮制作咖啡（特殊接口）"""
    try:
        url = ROBOT_URLS.get("好饮")
        if not url:
            return "❌ 未配置好饮的服务地址"

        # 好饮使用特殊的接口 /make_coffee
        coffee_type_map = {"美式咖啡": 1, "拿铁": 2}

        coffee_type = coffee_type_map.get(item)
        if not coffee_type:
            return f"❌ 不支持的咖啡类型: {item}"

        full_url = f"{url}/make_coffee"
        response = requests.post(
            full_url, json={"coffee_type": coffee_type}, timeout=120
        )

        if response.status_code == 200:
            data = response.json()
            return f"✅ 成功\n{json.dumps(data, ensure_ascii=False, indent=2)}"
        else:
            return f"❌ HTTP {response.status_code}\n{response.text}"
    except Exception as e:
        return f"❌ 错误: {str(e)}"


# ==================== 乐聚配送机器人接口 ====================


def leju_navigate(location: str):
    return call_robot_api("乐聚", "/navigate", {"location": location}, timeout=120)


def leju_grab(target_id: int):
    return call_robot_api("乐聚", "/grab", {"target_id": target_id}, timeout=120)


def leju_place(order_number: int):
    return call_robot_api("乐聚", "/place", {"order_number": order_number}, timeout=120)


def leju_reset(is_victory: bool):
    return call_robot_api("乐聚", "/reset", {"is_victory": is_victory}, timeout=120)


# 状态映射
STATUS_MAP = {
    "queued": "🟡 排队中",
    "making": "🔵 制作中",
    "completed": "🟢 已完成",
    "failed": "🔴 失败",
}


def get_order_status(order_number: str) -> str:
    """查询订单状态"""
    if not order_number or not order_number.strip():
        return "⚠️ 请输入订单号"

    try:
        order_num = int(order_number.strip())
        success, data = make_request(
            "/get_order_status", "GET", {"order_number": order_num}
        )

        if success:
            status_text = STATUS_MAP.get(data["status"], data["status"])
            result = f"""📦 订单号: {data['order_number']}
📊 状态: {status_text}
🍽️ 食品: {data['food_item']}
🥤 饮品: {data['drink_item']}"""

            # 如果有等待时间信息，显示出来
            if "estimated_wait_time" in data:
                result += f"\n⏰ 预计等待: {data['estimated_wait_time']} 分钟"

            return result
        else:
            return f"❌ 查询失败: {data.get('error', '未知错误')}"
    except ValueError:
        return "⚠️ 订单号必须是数字"


def get_recovery_status():
    """获取恢复状态"""
    try:
        response = requests.get(f"{SERVER_URL}/admin/recovery_status", timeout=5)
        if response.status_code == 200:
            status = response.json()

            if not status["need_recovery"]:
                return "✅ 系统正常运行，无需恢复"

            html = f"""
            <div style="background: #fff3cd; padding: 15px; border-radius: 8px; margin: 10px 0;">
                <h3>⚠️ 检测到系统重启</h3>
                <p><strong>待处理订单:</strong> {status['pending_orders']} 单</p>
                <p><strong>已完成订单:</strong> {status['total_completed']} 单</p>
                <p><strong>失败订单:</strong> {status['total_failed']} 单</p>
                
                <h4>待处理订单详情:</h4>
                <ul>
            """

            for order in status["orders"]:
                html += f"<li>订单#{order['order_number']}: {order['food_item']}+{order['drink_item']} ({order['status']})</li>"

            if status["pending_orders"] > len(status["orders"]):
                html += f"<li>... 还有 {status['pending_orders'] - len(status['orders'])} 个订单</li>"

            html += """
                </ul>
                <p><strong>系统将继续制作这些未完成订单</strong></p>
            </div>
            """

            return html
        else:
            return f"❌ 获取恢复状态失败 (HTTP {response.status_code})"

    except Exception as e:
        return f"❌ 获取恢复状态失败: {str(e)}"


def confirm_recovery():
    """确认开始恢复"""
    try:
        response = requests.post(f"{SERVER_URL}/admin/confirm_recovery", timeout=10)
        if response.status_code == 200:
            result = response.json()

            if result["status"] == "success":
                return f"✅ {result['message']}", "✅ 系统正常运行，无需恢复"
            else:
                return f"❌ {result['message']}", get_recovery_status()
        else:
            return f"❌ 恢复失败 (HTTP {response.status_code})", get_recovery_status()

    except Exception as e:
        return f"❌ 恢复失败: {str(e)}", get_recovery_status()


def get_system_status():
    """获取系统状态"""
    try:
        response = requests.get(f"{SERVER_URL}/admin/system_stats", timeout=5)
        if response.status_code == 200:
            stats = response.json()

            if "error" in stats:
                return f"❌ 获取状态失败: {stats['error']}"

            html = f"""
            <div style="display: flex; gap: 20px; flex-wrap: wrap;">
                <div style="background: #e8f5e8; padding: 15px; border-radius: 8px; min-width: 120px;">
                    <h3>✅ 已完成</h3>
                    <h2>{stats['completed_orders']}</h2>
                </div>
                <div style="background: #fff3cd; padding: 15px; border-radius: 8px; min-width: 120px;">
                    <h3>🔄 制作中</h3>
                    <h2>{stats['making_orders']}</h2>
                </div>
                <div style="background: #d1ecf1; padding: 15px; border-radius: 8px; min-width: 120px;">
                    <h3>📋 等待</h3>
                    <h2>{stats['queued_orders']}</h2>
                </div>
                <div style="background: #f8d7da; padding: 15px; border-radius: 8px; min-width: 120px;">
                    <h3>❌ 失败</h3>
                    <h2>{stats['failed_orders']}</h2>
                </div>
            </div>
            <div style="margin-top: 15px;">
                <p><strong>总订单数:</strong> {stats['total_orders']}</p>
                <p><strong>下个订单号:</strong> {stats['next_order_number']}</p>
                <p><strong>配送队列:</strong> {stats['delivery_queue']} 单</p>
                <p><strong>配送状态:</strong> {'🚚 配送中' if stats['is_delivering'] else '💤 空闲'}</p>
            </div>
            """

            return html
        else:
            return f"❌ 获取系统状态失败 (HTTP {response.status_code})"

    except Exception as e:
        return f"❌ 获取系统状态失败: {str(e)}"


def get_queue_status_html():
    """获取队列状态HTML"""
    try:
        response = requests.get(f"{SERVER_URL}/get_queue_status", timeout=5)
        if response.status_code == 200:
            data = response.json()
            return f"""
            <div style="background: #e8f5e8; padding: 15px; border-radius: 8px;">
                <h3>📋 队列状态</h3>
                <p><strong>队列长度:</strong> {data['queue_length']} 单</p>
                <p><strong>预计等待:</strong> {data['estimated_wait_time']} 分钟</p>
                <p><strong>服务器:</strong> {SERVER_URL}</p>
            </div>
            """
        else:
            return f"❌ 获取队列状态失败 (HTTP {response.status_code})"
    except Exception as e:
        return f"❌ 获取队列状态失败: {str(e)}"


def get_recent_orders():
    """获取最近订单"""
    try:
        response = requests.get(f"{SERVER_URL}/admin/system_stats", timeout=5)
        if response.status_code == 200:
            stats = response.json()
            if "error" in stats:
                return []

            orders = stats["recent_orders"]
            return [
                [
                    order["order_number"],
                    order["food_item"],
                    order["drink_item"],
                    order["status"],
                    order["created_at"],
                ]
                for order in orders
            ]
        else:
            return []

    except Exception as e:
        return []


def simple_order(food_item, drink_item):
    """简化的下单函数"""
    try:
        response = requests.post(
            f"{SERVER_URL}/publish_task",
            json={"food_item": food_item, "drink_item": drink_item},
            timeout=10,
        )

        if response.status_code == 200:
            result = response.json()
            if "error" in result:
                return f"❌ 下单失败: {result['error']}"
            else:
                return f"✅ 下单成功！\n订单号: {result['order_number']}\n队列位置: {result['queue_position']}\n预计等待: {result['estimated_wait_time']}分钟"
        else:
            return f"❌ 下单失败 (HTTP {response.status_code})"
    except Exception as e:
        return f"❌ 下单失败: {str(e)}"


def reset_database():
    """重置数据库"""
    try:
        response = requests.post(
            f"{SERVER_URL}/admin/reset_database",
            json={"auth_key": "ROBOOS_RESET_2024"},
            timeout=10,
        )

        if response.status_code == 200:
            result = response.json()

            if result["status"] == "success":
                return f"✅ {result['message']}", gr.Column(visible=False)
            else:
                return f"❌ {result['message']}", gr.Column(visible=False)
        else:
            return f"❌ 重置失败 (HTTP {response.status_code})", gr.Column(
                visible=False
            )

    except Exception as e:
        return f"❌ 重置失败: {str(e)}", gr.Column(visible=False)


def show_confirm_area():
    """显示确认区域"""
    return gr.Column(visible=True)


def hide_confirm_area():
    """隐藏确认区域"""
    return gr.Column(visible=False)


# 创建简化的Gradio界面
with gr.Blocks(
    title="RoboOS 管理界面",
    theme=gr.themes.Soft(primary_hue="blue", secondary_hue="cyan"),
) as app:

    gr.Markdown("# 🤖 RoboOS 管理界面")

    with gr.Tabs():

        # Tab 1: 下单和查询（合并）
        with gr.TabItem("🍽️ 下单查询"):
            with gr.Row():
                with gr.Column():
                    gr.Markdown("### 📝 下单测试")

                    food_dropdown = gr.Dropdown(
                        choices=FOODS, label="选择食品", value=FOODS[0]
                    )

                    drink_dropdown = gr.Dropdown(
                        choices=DRINKS, label="选择饮品", value=DRINKS[0]
                    )

                    order_btn = gr.Button("🛒 下单", variant="primary", size="lg")

                    order_result = gr.Textbox(
                        label="下单结果", lines=4, interactive=False
                    )

                with gr.Column():
                    gr.Markdown("### 🔍 订单查询")

                    order_number_input = gr.Textbox(
                        label="订单号", placeholder="输入订单号查询状态", lines=1
                    )

                    query_btn = gr.Button("🔍 查询", variant="secondary")

                    order_query_result = gr.Textbox(
                        label="订单状态", lines=4, interactive=False
                    )

            gr.Markdown("---")

            # 数据库管理区域
            with gr.Column():
                gr.Markdown("### 🗑️ 数据库重置")
                gr.Markdown("**⚠️ 危险操作：将清空所有订单数据，订单号重新从1开始**")

                reset_db_btn = gr.Button("🗑️ 重置数据库", variant="stop")

                # 确认区域（默认隐藏）
                with gr.Column(visible=False) as confirm_area:
                    gr.Markdown("### ⚠️ 确认重置数据库")
                    gr.Markdown("**此操作将永久删除所有订单数据，无法恢复！**")

                    with gr.Row():
                        cancel_btn = gr.Button("❌ 取消", variant="secondary")
                        confirm_reset_btn = gr.Button("✅ 确认重置", variant="stop")

                reset_result = gr.HTML(label="重置结果")

        # Tab 2: 系统状态（合并监控和恢复）
        with gr.TabItem("📊 系统状态"):
            with gr.Column():
                # 重启恢复区域
                gr.Markdown("### 🔄 重启恢复")
                gr.Markdown("**说明**: 系统重启后会自动恢复未完成订单继续制作")

                recovery_status = gr.HTML(label="恢复状态")
                confirm_recovery_btn = gr.Button("✅ 确认开始恢复", variant="primary")
                recovery_result = gr.HTML(label="操作结果")

                gr.Markdown("---")

                # 系统监控区域
                gr.Markdown("### � 实时监控")

                with gr.Row():
                    queue_status_btn = gr.Button("🔄 刷新队列", variant="secondary")
                    system_status_btn = gr.Button("🔄 刷新统计", variant="secondary")

                with gr.Row():
                    with gr.Column():
                        queue_status_display = gr.HTML(label="队列状态")
                    with gr.Column():
                        system_status_display = gr.HTML(label="系统统计")

                gr.Markdown("### � 最近订单")
                recent_orders_table = gr.Dataframe(
                    headers=["订单号", "食品", "饮品", "状态", "创建时间"],
                    label="最近订单",
                    interactive=False,
                )
                refresh_orders_btn = gr.Button("🔄 刷新订单", variant="secondary")

        # Tab 3: 机器人调试
        with gr.TabItem("🔧 机器人调试"):
            gr.Markdown("### 🔧 直接调用机器人技能接口")
            gr.Markdown("**说明**: 绕过Master直接调用机器人HTTP接口，用于调试")

            with gr.Tabs():
                # 制作机器人
                with gr.TabItem("🍡 制作机器人"):
                    with gr.Row():
                        with gr.Column():
                            gr.Markdown("#### 千寻1B/2C（糖葫芦）")
                            btn_qx1b = gr.Button("千寻1B 制作糖葫芦")
                            btn_qx2c = gr.Button("千寻2C 制作糖葫芦")
                            output_qx = gr.Textbox(label="执行结果", lines=6)

                            btn_qx1b.click(make_qianxun_1b, outputs=output_qx)
                            btn_qx2c.click(make_qianxun_2c, outputs=output_qx)

                        with gr.Column():
                            gr.Markdown("#### 乐博D（果茶）")
                            lebo_item = gr.Dropdown(
                                choices=[
                                    "石榴果茶",
                                    "葡萄果茶",
                                    "酸梅汤特调",
                                    "（含酒精）大曲酿特调",
                                ],
                                label="选择饮品",
                                value="石榴果茶",
                            )
                            btn_lebo = gr.Button("乐博D 制作", variant="primary")
                            output_lebo = gr.Textbox(label="执行结果", lines=6)

                            btn_lebo.click(
                                make_lebo, inputs=lebo_item, outputs=output_lebo
                            )

                    with gr.Row():
                        with gr.Column():
                            gr.Markdown("#### 银河1E（食品）")
                            yh_item = gr.Dropdown(
                                choices=["糖火烧", "奶皮子酥"],
                                label="选择食品",
                                value="糖火烧",
                            )
                            btn_yh = gr.Button("银河1E 制作", variant="primary")
                            output_yh = gr.Textbox(label="执行结果", lines=6)

                            btn_yh.click(make_yinhe, inputs=yh_item, outputs=output_yh)

                        with gr.Column():
                            gr.Markdown("#### 好饮（咖啡）")
                            hy_item = gr.Dropdown(
                                choices=["美式咖啡", "拿铁"],
                                label="选择咖啡",
                                value="美式咖啡",
                            )
                            btn_hy = gr.Button("好饮 制作", variant="primary")
                            output_hy = gr.Textbox(label="执行结果", lines=6)

                            btn_hy.click(make_haoyin, inputs=hy_item, outputs=output_hy)

                # 乐聚配送机器人
                with gr.TabItem("🚚 乐聚配送"):
                    with gr.Row():
                        with gr.Column():
                            gr.Markdown("#### 导航")
                            nav_location = gr.Dropdown(
                                choices=["A", "B", "C", "D", "E", "F", "G"],
                                label="目标点位",
                                value="A",
                            )
                            btn_nav = gr.Button("导航", variant="primary")
                            output_nav = gr.Textbox(label="导航结果", lines=5)

                            btn_nav.click(
                                leju_navigate, inputs=nav_location, outputs=output_nav
                            )

                            gr.Markdown(
                                """
                            **点位说明**:
                            - A: 初始点/复位点
                            - B: 千寻1B取餐
                            - C: 千寻2C取餐
                            - D: 乐博D取餐
                            - E: 银河1E取餐
                            - F: 好饮取餐
                            - G: 配送点
                            """
                            )

                        with gr.Column():
                            gr.Markdown("#### 抓取")
                            grab_target = gr.Dropdown(
                                choices=[1, 2], label="抓取目标ID", value=1
                            )
                            btn_grab = gr.Button("抓取", variant="primary")
                            output_grab = gr.Textbox(label="抓取结果", lines=5)

                            btn_grab.click(
                                leju_grab, inputs=grab_target, outputs=output_grab
                            )

                            gr.Markdown(
                                """
                            **目标ID说明**:
                            - 1: 默认抓取（食品、果茶）
                            - 2: 咖啡抓取
                            """
                            )

                    gr.Markdown("---")

                    with gr.Row():
                        with gr.Column():
                            gr.Markdown("#### 放置")
                            place_order_number = gr.Number(
                                label="订单号",
                                value=1,
                                precision=0,
                                info="测试时使用1，实际订单使用真实订单号",
                            )
                            btn_place = gr.Button(
                                "放置物品", variant="primary", size="lg"
                            )
                            output_place = gr.Textbox(label="放置结果", lines=5)

                            btn_place.click(
                                leju_place,
                                inputs=place_order_number,
                                outputs=output_place,
                            )

                        with gr.Column():
                            gr.Markdown("#### 复位")
                            btn_reset_normal = gr.Button(
                                "普通复位（不打招呼）", size="lg"
                            )
                            btn_reset_victory = gr.Button(
                                "打招呼复位", variant="primary", size="lg"
                            )
                            output_reset = gr.Textbox(label="复位结果", lines=5)

                            btn_reset_normal.click(
                                lambda: leju_reset(False), outputs=output_reset
                            )
                            btn_reset_victory.click(
                                lambda: leju_reset(True), outputs=output_reset
                            )

    # ==================== 事件绑定 ====================

    # 下单和查询
    order_btn.click(
        fn=simple_order, inputs=[food_dropdown, drink_dropdown], outputs=[order_result]
    )

    query_btn.click(
        fn=get_order_status, inputs=[order_number_input], outputs=[order_query_result]
    )

    order_number_input.submit(
        fn=get_order_status, inputs=[order_number_input], outputs=[order_query_result]
    )

    # 系统状态和恢复
    confirm_recovery_btn.click(
        fn=confirm_recovery, outputs=[recovery_result, recovery_status]
    )

    queue_status_btn.click(fn=get_queue_status_html, outputs=[queue_status_display])

    system_status_btn.click(fn=get_system_status, outputs=[system_status_display])

    refresh_orders_btn.click(fn=get_recent_orders, outputs=[recent_orders_table])

    # 数据库管理
    reset_db_btn.click(fn=show_confirm_area, outputs=[confirm_area])

    cancel_btn.click(fn=hide_confirm_area, outputs=[confirm_area])

    confirm_reset_btn.click(fn=reset_database, outputs=[reset_result, confirm_area])

    # 页面加载时自动刷新
    app.load(fn=get_queue_status_html, outputs=[queue_status_display])

    app.load(fn=get_system_status, outputs=[system_status_display])

    app.load(fn=get_recovery_status, outputs=[recovery_status])

    app.load(fn=get_recent_orders, outputs=[recent_orders_table])


if __name__ == "__main__":
    print("=" * 60)
    print("🤖 RoboOS 管理界面")
    print("=" * 60)
    print(f"Master API: {SERVER_URL}")
    print("启动 Gradio 管理界面...")
    print("=" * 60)

    app.launch(server_name="0.0.0.0", server_port=7864, share=False, show_error=True)

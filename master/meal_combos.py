#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
动态食品+饮品配置
用于餐吧场景的动态组合工作流
"""

# 食品配置：{食品名称: {机器人, 点位, 制作参数}}
FOOD_ITEMS = {
    "糖葫芦": {
        "robot": "qianxun_1B",
        "location": "B",
        "make_item": "糖葫芦"  # 传给make的item参数
    },
    "糖火烧": {
        "robot": "yinhe_1E",
        "location": "E",
        "make_item": "糖火烧"  # 传给make的item参数
    },
    "奶皮子酥": {
        "robot": "yinhe_1E",
        "location": "E",
        "make_item": "奶皮子酥"  # 传给make的item参数
    }
}

# 饮品配置：{饮品名称: {机器人, 点位, 制作参数, 是否需要银河2抓取}}
DRINK_ITEMS = {
    "石榴果茶": {
        "robot": "lebo_D",
        "location": "D",
        "make_item": "石榴果茶",
        "need_grab": False
    },
    "葡萄果茶": {
        "robot": "lebo_D",
        "location": "D",
        "make_item": "葡萄果茶",
        "need_grab": False
    },
    "酸梅汤特调": {
        "robot": "lebo_D",
        "location": "D",
        "make_item": "酸梅汤特调",
        "need_grab": False
    },
    "（含酒精）大曲酿特调": {
        "robot": "lebo_D",
        "location": "D",
        "make_item": "（含酒精）大曲酿特调",
        "need_grab": False
    },
    "美式咖啡": {
        "robot": "haoyin",
        "location": "F",
        "make_item": "美式咖啡",
        "need_grab": True  # 需要银河2抓取
    },
    "拿铁": {
        "robot": "haoyin",
        "location": "F",
        "make_item": "拿铁咖啡",
        "need_grab": True  # 需要银河2抓取
    }
}


def validate_order(food_item: str, drink_item: str) -> tuple:
    """
    验证订单是否有效
    
    Args:
        food_item: 食品名称
        drink_item: 饮品名称
    
    Returns:
        tuple: (is_valid, error_message)
    """
    if food_item not in FOOD_ITEMS:
        return False, f"无效的食品: {food_item}。可选: {', '.join(FOOD_ITEMS.keys())}"
    
    if drink_item not in DRINK_ITEMS:
        return False, f"无效的饮品: {drink_item}。可选: {', '.join(DRINK_ITEMS.keys())}"
    
    return True, None


def get_order_workflow(food_item: str, drink_item: str):
    """
    根据食品和饮品生成工作流配置
    
    Args:
        food_item: 食品名称
        drink_item: 饮品名称
    
    Returns:
        dict: 工作流配置
    """
    # 验证订单
    is_valid, error_msg = validate_order(food_item, drink_item)
    if not is_valid:
        return None
    
    food_config = FOOD_ITEMS[food_item]
    drink_config = DRINK_ITEMS[drink_item]
    
    return {
        "food": {
            "item": food_item,
            "robot": food_config["robot"],
            "location": food_config["location"],
            "make_item": food_config["make_item"]
        },
        "drink": {
            "item": drink_item,
            "robot": drink_config["robot"],
            "location": drink_config["location"],
            "make_item": drink_config["make_item"],
            "need_grab": drink_config["need_grab"]
        }
    }


def get_make_tasks(order_config):
    """
    从订单配置中提取制作任务列表
    
    Args:
        order_config: 订单配置字典
    
    Returns:
        list: 制作任务列表 [{"robot": "xxx", "item": "xxx", "type": "food/drink"}, ...]
    """
    tasks = []
    
    # 添加食品制作任务
    food_robot = order_config["food"]["robot"]
    food_item = order_config["food"]["make_item"]
    
    # 糖葫芦需要智能分配千寻机器人（在 agent.py 中处理）
    if food_item == "糖葫芦":
        food_robot = "qianxun_1B"  # 默认使用千寻1B
    
    tasks.append({
        "robot": food_robot,
        "item": food_item,
        "type": "food"  # 标记为食品
    })
    
    # 添加饮品制作任务
    # 咖啡：好饮制作完成后会内部调用银河2F抓取并放到F点位
    tasks.append({
        "robot": order_config["drink"]["robot"],
        "item": order_config["drink"]["make_item"],
        "type": "drink"  # 标记为饮品
    })
    
    return tasks


def get_delivery_task(order_config):
    """
    从订单配置中提取配送任务
    
    Args:
        order_config: 订单配置字典
    
    Returns:
        dict: 配送任务配置
    """
    return {
        "robot": "leju",
        "food_location": order_config["food"]["location"],
        "drink_location": order_config["drink"]["location"],
        "food_item": order_config["food"]["item"],
        "drink_item": order_config["drink"]["item"],
        "target": "G"  # 最终配送点
    }


def list_available_items():
    """
    列出所有可用的食品和饮品
    
    Returns:
        dict: {"foods": [...], "drinks": [...]}
    """
    return {
        "foods": list(FOOD_ITEMS.keys()),
        "drinks": list(DRINK_ITEMS.keys())
    }

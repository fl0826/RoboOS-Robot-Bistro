# RoboOS API 接口文档 - 前端版

## 基础信息

- **服务器地址**: `http://219.142.141.178:5000`
- **请求头**: `Content-Type: application/json`

---

## 1. 下单接口

**POST** `/publish_task`

**请求参数**:

```json
{
  "food_item": "糖火烧",
  "drink_item": "美式咖啡"
}
```

**返回结果**:

```json
{
  "status": "success",
  "order_number": 5,
  "queue_position": 2,
  "estimated_wait_time": 4.0
}
```

**参数说明**:

- `food_item`: 食品名称（糖葫芦、糖火烧、奶皮子酥）
- `drink_item`: 饮品名称（石榴果茶、葡萄果茶、酸梅汤特调、（含酒精）大曲酿特调、美式咖啡、拿铁）

**返回字段**:

- `status`: 状态（success/error）
- `order_number`: 订单号
- `queue_position`: 队列位置（前面还有几单）
- `estimated_wait_time`: 预估等待时间（分钟）

---

## 2. 队列状态接口

**GET** `/get_queue_status`

**返回结果**:

```json
{
  "queue_length": 3,
  "estimated_wait_time": 6.0
}
```

**返回字段**:

- `queue_length`: 未完成订单数量
- `estimated_wait_time`: 预估等待时间（分钟）

**使用说明**: 当 `queue_length > 3` 时，建议弹窗提示用户等待时间

---

## 3. 订单状态接口

**GET** `/get_order_status?order_number={订单号}`

**返回结果**:

```json
{
  "order_number": 5,
  "status": "making",
  "food_item": "糖火烧",
  "drink_item": "美式咖啡"
}
```

**返回字段**:

- `order_number`: 订单号
- `status`: 订单状态（queued排队中、making制作中、completed已完成、failed失败）
- `food_item`: 食品名称
- `drink_item`: 饮品名称

**使用说明**: 建议每2-3秒轮询一次，当 `status == "completed"` 时显示完成页面

---

## 调用示例

```javascript
// 1. 下单
fetch("http://219.142.141.178:5000/publish_task", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    food_item: "糖火烧",
    drink_item: "美式咖啡",
  }),
});

// 2. 查询队列状态
fetch("http://219.142.141.178:5000/get_queue_status");

// 3. 查询订单状态
fetch("http://219.142.141.178:5000/get_order_status?order_number=5");
```

## 可选组合（共18种）

**食品（3种）**: 糖葫芦、糖火烧、奶皮子酥  
**饮品（6种）**: 石榴果茶、葡萄果茶、酸梅汤特调、（含酒精）大曲酿特调、美式咖啡、拿铁

/**
 * 
 * Server
 * IP: 192.168.6.179
 * 
 * Coffee Printer
 * IP: 192.168.6.170
 * 
 * Coffee Robot
 * IP: 192.168.6.171
 * 
 * Fusion Robot
 * IP: 192.168.6.172
 * 
 * Fusion Ice Dispenser
 * IP: 192.168.6.173
 * 
 * Relay 30CH
 * IP: 192.168.6.174
 * 
 * EIO1616
 * IP: 192.168.6.175
 * 
 * Usr N540
 * IP: 192.168.6.176
 * 
 * Arduino
 * IP: 192.168.6.177
 * 
 */

const fs = require('fs')
const fsPromises = require('fs/promises')
const path = require('path')
const net = require('net')
const dgram = require('dgram')
const express = require('express')
const { Server } = require('socket.io')
const cors = require('cors')
const http = require('http')
const moment = require('moment')
const axios = require('axios')
const lodash = require('lodash')
const Database = require('better-sqlite3')
const Helper = require('./helper.js')

const OrderManager = require('./order-manager.js')
const FusionRobotClient = require('./fusion-robot-client.js')
const IO808Client = require('./io808-client.js')


/**
 * Fusion Dispensers
 * 机械臂后方出料口
 * 注意，必须配置为 e1 水，f1 冰箱抽取原料 ！！！
 */
const FUSION_DISPENSERS = [
    'e1', 'h1'
]
/**
 * Fusion Bottle Holders
 * 机械臂上方酒瓶挂载点
 * 按照如下顺序排序，是为了方便机械臂走位，共有三种走位方式
 */
const FUSION_HOLDERS = [
    'a1', 'a2', 'a3', 'a4', 'a5', 'a6', 'b1', 'b2', 'b3', 'b4', 'b5', 'b6'
]

const FUSION_HOLDERS_VOLUME_MATCH_DATA = [45, 30, 25, 20, 15, 10, 5, 0]
const FUSION_HOLDERS_TIME_MATCH_DATA = [5.00, 1.75, 1.41, 1.05, 0.73, 0.42, 0.14, 0.00]

// const db = new Database('data.db', {})
// db.prepare(`UPDATE devices SET online = ? WHERE name = ?`).run(1, 'relay_30ch')
// const items = db.prepare('SELECT * FROM fusion_holders').all()
// const {time} = db.prepare(`SELECT time FROM devices WHERE name = ?`).get('coffee_ice_dispenser')

const base = {
    db: new Database('data.db', {}),
    axios: axios.create({
        baseURL: '',
        timeout: 30000
    }),
    io: null,
    ticker: null,
    danceCount: 0,
    dancing: false,
    fusion: {
        holdersCommand: '', // 
        holdersCommandIndex: 0, // 
        dispensersCommand: '', //
        dispensersCommandIndex: 0 //
    }
}

/**
 * Order Manager
 */
const orderManager = new OrderManager()
orderManager.on('order', async (data) => {
    // if (base.dancing) {
    //     // 演示中...
    //     await waitDanceFinish()
    // }
    // else {
    //     base.danceCount = 0
    // }

    if (data.fixedCategory === 2) {
        Helper.log(`收到订单，开始制作茶饮...`)

        makeFusion(data)
    }
})
orderManager.on('idle', async () => {
    // if (!base.dancing) {
    //     base.danceCount++

    //     if (base.danceCount >= 60) {
    //         base.dancing = true

    //         await fusionRobotClient.gotoDance()

    //         await Helper.wait(1)

    //         base.danceCount = 0
    //         base.dancing = false
    //     }
    // }
})

const waitDanceFinish = () => {
    return new Promise((resolve, reject) => {
        const interval = setInterval(() => {
            if (base.dancing === false) {
                clearInterval(interval)

                resolve()
            }
        }, 500)
    })
}

/**
 * IO808Client Client
 */

const io808Client = new IO808Client()
io808Client.on('online', async () => {

    base.db.prepare('UPDATE devices SET online = ? WHERE name = ?').run(1, 'eio808')
    Helper.log('IO808 Client 已在线')

})
io808Client.on('data', async (data) => {

})
io808Client.on('error', async (error) => {

})
io808Client.on('offline', async () => {
    Helper.log('IO808 Client 已离线')
})

/**
 * Fusion Robot Client
 */
const fusionRobotClient = new FusionRobotClient()
fusionRobotClient.on('online', async () => {
    base.db.prepare('UPDATE devices SET online = ? WHERE name = ?').run(1, 'fusion_robot')

    Helper.log('Fusion Robot Client 已在线')
})
fusionRobotClient.on('data', async (data) => {
    const message = data.toString().trim()

    const array = message.split(',')

    if (array[0] === 'goto-dispenser-complete') {
        Helper.log(`来自 Fusion Robot Client 的数据 -> ${message}`)

        const id = FUSION_DISPENSERS[parseInt(array[1]) - 1]
        const time = parseFloat(array[2])

        const dispensers = base.db.prepare('SELECT * FROM fusion_dispensers').all()
        const dispenser = lodash.find(dispensers, item => item.id === id)
        if (dispenser) {            
            if (dispenser.id === 'e1') {
                await io808Client.setDO(3, true)
                await Helper.wait(time)
                await io808Client.setDO(3, false)
            }
            else {
                await io808Client.setDO(4, true)
                await Helper.wait(time)
                await io808Client.setDO(4, false)
            }
        }
    }
})
fusionRobotClient.on('error', (error) => {
    // Helper.log('来自 Fusion Robot Client 的错误')
    // console.log(error)
})
fusionRobotClient.on('offline', async () => {
    base.db.prepare('UPDATE devices SET online = ? WHERE name = ?').run(0, 'fusion_robot')

    Helper.log('Fusion Robot Client 已离线')
})
fusionRobotClient.on('sys-online', async () => {
    base.db.prepare('UPDATE devices SET sys_online = ? WHERE name = ?').run(1, 'fusion_robot')

    Helper.log('Fusion Robot Client Sys 已在线')
})
fusionRobotClient.on('sys-data', async (data) => {
    // Helper.log('来自 Fusion Robot Client Sys 的数据')
    // console.log(data)
})
fusionRobotClient.on('sys-error', async (error) => {
    // Helper.log('来自 Fusion Robot Client Sys 的错误')
    // console.log(error)
})
fusionRobotClient.on('sys-offline', async () => {
    base.db.prepare('UPDATE devices SET sys_online = ? WHERE name = ?').run(0, 'fusion_robot')

    Helper.log('Fusion Robot Client Sys 已离线')
})

/**
 * Make Fusion
 * 制作饮品
 */
const makeFusion = async (data) => {
    Helper.log(`开始制作 Fusion 饮品...`)

    try {
        fusionRobotClient.busy = true

        //去取杯子
        await getFusionCupToHandshake(data.fixedCategory)

        const holdersCommand = await generateFusionHoldersCommand(data)
        console.log(holdersCommand)
        const dispensersCommand = await generateFusionDispensersCommand(data)
        console.log(dispensersCommand)

        // 清洗夹具
        await fusionRobotClient.gotoClean()
        await Helper.wait(3)
        await fusionRobotClient.leaveClean()

        // 挂载点
        if (holdersCommand.split(',')[1] !== 'end') {
            await fusionRobotClient.takeFromHolders(holdersCommand)
        }

        // 出料口
        if (dispensersCommand.split(',')[1] !== 'end') {
            await fusionRobotClient.takeFromDispensers(dispensersCommand)
        }

        // 摇晃
        await fusionRobotClient.shake()


        // 倒酒
        await fusionRobotClient.pour()


         //降下去杯托
        await io808Client.setDO(2, false)

        // 送餐
        // await fusionRobotClient.gotoFusionDelivery()

        // 提交订单
        fusionRobotClient.busy = false

            await orderManager.finish()

        Helper.log(`Fusion 饮品制作完成`)
    }
    catch (error) {
        fusionRobotClient.busy = false
        Helper.log(`Fusion 饮品制作失败: ${error.message}`)
        throw error
    }
}


const getFusionCupToHandshake = async (fixedCategory) => {
    try {
        await fusionRobotClient.gotoCupDispenser()
        await gotoCupDispenser(1)
        await Helper.wait(1)
        await fusionRobotClient.leaveCupDispenser()
        await io808Client.setDO(2, true)
    }
    catch (error) {
        throw error
    }
}

/**
 * 取杯子
 * 
 */
const gotoCupDispenser = async (index) => {
    try {
        await io808Client.setDO(index, true)
        let result = await getCupStatus()
        if (result === true) {
            await io808Client.setDO(index, false)
        }
    }
    catch (error) {
        throw error
    }
}

const getCupStatus = async () => {
    try {
        let isCompleted = false
        while (!isCompleted) {
            const result = await io808Client.getDIs()
            if (result[0]) {
                isCompleted = true
                return true
            }
            await Helper.wait(0.5)
        }
        return false
    }
    catch (error) {
        throw error
    }
}
/**
 * Generate Fusion Holders Command
 * 
 */
const generateFusionHoldersCommand = (data) => {
    return new Promise(async (resolve, reject) => {
        base.fusion.holdersCommand = 'holders,'
        base.fusion.holdersCommandIndex = 0

        base.fusion.holders = base.db.prepare('SELECT * FROM fusion_holders').all()

        for (let i = 0; i < data.ingredients.length; i++) {
            const ingredient = data.ingredients[i]

            const activeHolders = lodash.filter(base.fusion.holders, item => item.active === 1 && item.remaining >= 100)

            const holder = lodash.find(
                activeHolders,
                item => {
                    const ingredientObj = item.ingredient ? JSON.parse(item.ingredient) : {}
                    return ingredientObj.id === ingredient.id.toString()
                }
            )

            if (holder) {
                base.db.prepare('UPDATE fusion_holders SET remaining = ? WHERE id = ?').run(holder.remaining - ingredient.volume, holder.id)

                base.fusion.holdersCommand += `${FUSION_HOLDERS.indexOf(holder.id) + 1},`
                base.fusion.holdersCommandIndex += 1

                const volumeMatchData = Helper.findClosestMatch(ingredient.volume, FUSION_HOLDERS_VOLUME_MATCH_DATA)
                const times = []
                for (let i = 0; i < volumeMatchData.length; i++) {
                    times.push(FUSION_HOLDERS_TIME_MATCH_DATA[FUSION_HOLDERS_VOLUME_MATCH_DATA.indexOf(volumeMatchData[i])])
                }

                while (times.length < 6) {
                    times.push(0)
                }

                base.fusion.holdersCommand += `${times.join(',')},`
                base.fusion.holdersCommandIndex += 6
            }
        }

        base.fusion.holdersCommand += 'end'
        base.fusion.holdersCommandIndex += 1

        while (base.fusion.holdersCommandIndex < 71) {
            base.fusion.holdersCommand += ',0'
            base.fusion.holdersCommandIndex += 1
        }

        resolve(base.fusion.holdersCommand)
    })
}


/**
 * Generate Fusion Dispensers Command
 */
const generateFusionDispensersCommand = (data) => {
    return new Promise(async (resolve, reject) => {
        base.fusion.dispensersCommand = 'dispensers,'
        base.fusion.dispensersCommandIndex = 0

        base.fusion.dispensers = base.db.prepare('SELECT * FROM fusion_dispensers').all()

        for (let i = 0; i < data.ingredients.length; i++) {
            const ingredient = data.ingredients[i]

            const activeDispensers = lodash.filter(base.fusion.dispensers, item => item.active === 1 && item.remaining >= 100)

            const dispenser = lodash.find(
                activeDispensers,
                item => {
                    const ingredientObj = item.ingredient ? JSON.parse(item.ingredient) : {}
                    return ingredientObj.id === ingredient.id.toString()
                }
            )

            if (dispenser) {
                base.db.prepare('UPDATE fusion_dispensers SET remaining = ? WHERE id = ?').run(dispenser.remaining - ingredient.volume, dispenser.id)

                const index = FUSION_DISPENSERS.indexOf(dispenser.id)
                base.fusion.dispensersCommand += `${index + 1},`
                base.fusion.dispensersCommandIndex += 1
                base.fusion.dispensersCommand += `${Math.ceil((ingredient.volume / 28) * 100) / 100},`
                base.fusion.dispensersCommandIndex += 1
            }
        }

        base.fusion.dispensersCommand += 'end'
        base.fusion.dispensersCommandIndex += 1

        while (base.fusion.dispensersCommandIndex < 71) {
            base.fusion.dispensersCommand += ',0'
            base.fusion.dispensersCommandIndex += 1
        }

        resolve(base.fusion.dispensersCommand)
    })
}

/**
 * 创建 Socket 服务
 */
const createSocketServer = (port, ip) => {
    const server = net.createServer(async (socket) => {

        socket.once('data', async (data) => {
            const message = data.toString()

            if (message === 'fusion-robot\n') {
                fusionRobotClient.initialize(socket)
            }
            else if (message === 'io808') {
                io808Client.initialize(socket)
            }
            else {

            }
        })
    })

    server.listen(port, ip, () => {
        Helper.log(`Socket 服务已创建 socket://${ip}:${port}`)
    })
}

/**
 * 创建 Fusion SYS Socket 服务
 */
const createFusionSysSocketServer = (port, ip) => {
    const server = net.createServer((socket) => {
        fusionRobotClient.initializeSys(socket)
    })

    server.listen(port, ip, () => {
        Helper.log(`Fusion Sys Socket 服务已创建 FusionSysSocket://${ip}:${port}`)
    })
}

/**
 * 创建 HTTP/SocketIO 服务
 */
const createHttpServer = (port, ip) => {
    // Express
    const app = express()
    app.use(cors({
        origin: '*'
    }))
    app.use(express.static(path.join(__dirname, 'public')))
    app.use(express.json())
    app.use(express.urlencoded({ extended: true }))

    app.get('/version', async (req, res) => {
        return res.send('v1.0.0')
    })

    // 获取设备数据
    app.get('/devices', async (req, res) => {
        try {
            const devicesData = base.db.prepare('SELECT * FROM devices').all()

            const data = {}
            for (const item of devicesData) {
                data[item.name] = item
            }

            res.send({
                code: 100000,
                message: '成功',
                data: data
            })
        }
        catch (error) {
            res.send({
                code: 400000,
                message: '失败，获取数据错误'
            })
        }
    })

    // 获取 Fusion 配置数据
    app.get('/fusion', async (req, res) => {
        try {
            const holders = base.db.prepare('SELECT * FROM fusion_holders').all()

            for (const holder of holders) {
                holder.ingredient = holder.ingredient ? JSON.parse(holder.ingredient) : {}
            }

            const dispensers = base.db.prepare('SELECT * FROM fusion_dispensers').all()

            for (const dispenser of dispensers) {
                dispenser.ingredient = dispenser.ingredient ? JSON.parse(dispenser.ingredient) : {}
            }
            
            const data = {
                holders: holders,
                dispensers: dispensers
            }

            res.send({
                code: 100000,
                message: '成功',
                data: data
            })
        }
        catch (error) {
            res.send({
                code: 400000,
                message: '失败，获取数据错误'
            })
        }
    })

    // 更新 Fusion 上方挂载点配置数据
    app.post('/fusion/holder/update', async (req, res) => {
        try {
            const { id, ingredient, active, remaining } = req.body

            const ingredientJSON = JSON.stringify(ingredient)

            base.db.prepare('UPDATE fusion_holders SET ingredient = ?, remaining = ?, active = ? WHERE id = ?').run(ingredientJSON, remaining, active, id)

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            res.send({
                code: 400000,
                message: '失败，更新数据错误'
            })
        }
    })

    // 更新 Fusion 后方出料口配置数据
    app.post('/fusion/dispenser/update', async (req, res) => {
        try {
            const { id, ingredient, active, remaining } = req.body

            const ingredientJSON = JSON.stringify(ingredient)

            base.db.prepare('UPDATE fusion_dispensers SET ingredient = ?, remaining = ?, active = ? WHERE id = ?').run(ingredientJSON, remaining, active, id)

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            res.send({
                code: 400000,
                message: '失败，更新数据错误'
            })
        }
    })

    // 更新 Coffee Ice Dispenser 时长
    app.post('/devices/coffee_ice_dispenser/time', async (req, res) => {
        try {
            const { time } = req.body

            base.db.prepare('UPDATE devices SET time = ? WHERE name = ?').run(time, 'coffee_ice_dispenser')

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            res.send({
                code: 400000,
                message: '失败，……'
            })
        }
    })

    // 更新 Fusion Ice Dispenser 时长
    app.post('/devices/fusion_ice_dispenser/time', async (req, res) => {
        try {
            const { time } = req.body

            base.db.prepare('UPDATE devices SET time = ? WHERE name = ?').run(time, 'fusion_ice_dispenser')

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            res.send({
                code: 400000,
                message: '失败，……'
            })
        }
    })

    // 更新 Coffee Printer 尺寸
    app.post('/devices/coffee_printer/size', async (req, res) => {
        try {
            const { size } = req.body

            base.db.prepare('UPDATE devices SET size = ? WHERE name = ?').run(size, 'coffee_printer')

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            res.send({
                code: 400000,
                message: '失败，……'
            })
        }
    })

    // Test
    app.post('/test/coffee', async (req, res) => {
        try {
            await makeCoffee({
                "id": "103",
                "num": 17,
                "name": "冰美式咖啡",
                "ice": true,
                "ingredients": [],
                "print": false
            })

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            console.log(error)
            res.send(error)
        }
    })

    app.post('/test/coffee_cup_dispenser/dispense', async (req, res) => {
        try {

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            res.send(error)
        }
    })

    app.post('/test/coffee_ice_dispenser/dispense', async (req, res) => {
        try {

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            res.send(error)
        }
    })

    app.post('/test/coffee_dispenser/dispense', async (req, res) => {
        try {
            

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            res.send(error)
        }
    })

    app.post('/test/coffee_printer/print', async (req, res) => {
        try {


            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            res.send(error)
        }
    })

    app.post('/test/fusion', async (req, res) => {
        try {
            await makeFusion({
                "id": 1468,
                "sort": 0,
                "action": "build",
                "isIce": false,
                "price": 2000,
                "isCompleted": false,
                "name": "茉莉苹果茶",
                "fixedCategory": 2,
                "ingredients": [
                    { "id": 303, "volume": 80, "unit": "ml" },
                    { "id": 522, "volume": 40, "unit": "ml" },
                    { "id": 532, "volume": 150, "unit": "ml" },
                    { "id": 525, "volume": 50, "unit": "ml" }
                ]
            })

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            res.send(error)
        }
    })

    app.post('/test/fusion_cup_dispenser/dispense', async (req, res) => {
        try {
            await gotoCupDispenser(1)
            
            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            res.send(error)
        }
    })

    app.post('/test/fusion_ice_dispenser/dispense', async (req, res) => {
        try {

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            res.send(error)
        }
    })

    app.post('/test/fusion/clean', async (req, res) => {
        try {
            // await relay30CHClient.setDO(13, true)
            // await Helper.wait(5)
            // await relay30CHClient.setDO(13, false)

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            res.send(error)
        }
    })

    app.post('/test/relay_30ch/dispense', async (req, res) => {
        try {
            const { index, value } = req.body

            // await relay30CHClient.setDO(index, value)

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            console.log(error)
            res.send(error)
        }
    })

    app.post('/test/fusion_robot/dance', async (req, res) => {
        try {
            await fusionRobotClient.gotoDance()

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {

        }
    })

    app.post('/test/coffee_robot/dance', async (req, res) => {
        try {

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {

        }
    })

    // Fusion Robo Control
    app.post('/fusion_robot/start', async (req, res) => {
        try {
            await fusionRobotClient.start()

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            res.send(error)
        }
    })

    app.post('/fusion_robot/stop', async (req, res) => {
        try {
            await fusionRobotClient.stop()

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            res.send(error)
        }
    })

    // Coffee Robot Control
    app.post('/coffee_robot/start', async (req, res) => {
        try {

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            res.send(error)
        }
    })

    app.post('/coffee_robot/stop', async (req, res) => {
        try {

            res.send({
                code: 100000,
                message: '成功'
            })
        }
        catch (error) {
            res.send(error)
        }
    })

    // Order Manager Control
    app.post('/order_manager/start', async (req, res) => {
        if (orderManager.isRunning) {
            return res.send({
                code: 400000,
                message: '失败，订单管理器已在运行中'
            })
        }

        base.db.prepare('UPDATE devices SET running = ? WHERE name = ?').run(1, 'order_manager')

        orderManager.start()

        res.send({
            code: 100000,
            message: '成功'
        })
    })

    app.post('/order_manager/stop', async (req, res) => {
        if (!orderManager.isRunning) {
            return res.send({
                code: 400000,
                message: '失败，订单管理器未在运行中'
            })
        }

        base.db.prepare('UPDATE devices SET running = ? WHERE name = ?').run(0, 'order_manager')

        orderManager.stop()

        res.send({
            code: 100000,
            message: '成功'
        })
    })

    // ==================== RoboOS 标准接口 ====================
    
    /**
     * 健康检查接口
     * GET /health
     */
    app.get('/health', async (req, res) => {
        res.send({
            status: 'ok',
            timestamp: new Date().toISOString()
        })
    })

    /**
     * 查询机器人状态接口
     * GET /status
     */
    app.get('/status', async (req, res) => {
        res.send({
            busy: fusionRobotClient.busy,
            online: fusionRobotClient.socket ? true : false,
            timestamp: new Date().toISOString()
        })
    })

    /**
     * 制作饮品接口（RoboOS 标准接口）
     * POST /make
     * Body: { "item": "果茶" }
     * 
     * 返回格式:
     * {
     *   "success": true,
     *   "code": 0,
     *   "message": "制作果茶成功"
     * }
     */
    app.post('/make', async (req, res) => {
        try {
            const { item } = req.body

            // 参数校验
            if (!item) {
                return res.status(400).send({
                    success: false,
                    code: 1,
                    message: '缺少参数: item'
                })
            }

            // 检查机器人是否忙碌
            if (fusionRobotClient.busy) {
                return res.status(409).send({
                    success: false,
                    code: 1,
                    message: '机器人正在执行任务，请稍后再试'
                })
            }

            // 只支持制作果茶
            if (item !== '果茶') {
                return res.status(400).send({
                    success: false,
                    code: 1,
                    message: `不支持的物品: ${item}，只支持制作果茶`
                })
            }

            Helper.log(`收到制作请求: ${item}`)

            // 构造果茶订单数据
            const orderData = {
                "id": 9999,
                "sort": 0,
                "action": "build",
                "isIce": false,
                "price": 2000,
                "isCompleted": false,
                "name": "果茶",
                "fixedCategory": 2,
                "ingredients": [
                    { "id": 303, "volume": 80, "unit": "ml" },
                    { "id": 522, "volume": 40, "unit": "ml" },
                    { "id": 532, "volume": 150, "unit": "ml" },
                    { "id": 525, "volume": 50, "unit": "ml" }
                ]
            }

            // 调用制作函数（阻塞式等待完成）
            await makeFusion(orderData)

            Helper.log(`制作完成: ${item}`)

            // 返回成功（显式设置 Content-Type）
            res.setHeader('Content-Type', 'application/json; charset=utf-8')
            res.send({
                success: true,
                code: 0,
                message: `制作${item}成功`
            })
        }
        catch (error) {
            Helper.log(`制作失败: ${error.message}`)
            console.error('制作饮品失败:', error)
            
            // 显式设置 Content-Type
            res.setHeader('Content-Type', 'application/json; charset=utf-8')
            res.status(500).send({
                success: false,
                code: 1,
                message: `制作失败: ${error.message}`
            })
        }
    })

    // Http Server
    const server = http.createServer(app)

    // Socket.IO
    base.io = new Server(server, {
        cors: { origin: '*' }
    })

    base.io.on('connection', (socket) => {
        socket.on('disconnect', () => {
            console.log('web 端已断开')
        })
    })

    server.listen(port, ip, () => {
        Helper.log(`HTTP 服务已创建 http://${ip}:${port}`)
    })
}

/**
 * 初始化
 */
const LOCAL_SERVER_IP = '192.168.6.179'
const HTTP_SERVER_PORT = 3366
const SOCKET_SERVER_PORT = 3388
const FUSION_SYS_SOCKET_SERVER_PORT = 3377

const initialize = async () => {
    // 初始化本地数据
    base.db.prepare('UPDATE devices SET online = ?').run(0)
    base.db.prepare('UPDATE devices SET sys_online = ?').run(0)
    base.db.prepare('UPDATE devices SET running = ?').run(0)

    createHttpServer(HTTP_SERVER_PORT, LOCAL_SERVER_IP)
    createSocketServer(SOCKET_SERVER_PORT, LOCAL_SERVER_IP)
    createFusionSysSocketServer(FUSION_SYS_SOCKET_SERVER_PORT, LOCAL_SERVER_IP)

}

initialize()
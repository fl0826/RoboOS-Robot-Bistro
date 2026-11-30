# -*- coding: utf-8 -*-

import argparse
import asyncio
import json
import os
import signal
import sys
import threading
import time
from contextlib import AsyncExitStack
from datetime import datetime
from typing import Dict, List, Optional

# Add current directory to Python path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import yaml
# 不再需要模型相关导入
# from agents.models import AzureOpenAIServerModel, OpenAIServerModel
# from agents.slaver_agent import ToolCallingAgent
from flag_scale.flagscale.agent.collaboration import Collaborator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client
from tools.utils import Config
# 不再需要tool matcher
# from tools.tool_matcher import ToolMatcher

# Parse command line arguments
parser = argparse.ArgumentParser(description='RoboOS Slaver Agent')
parser.add_argument('--config', type=str, default='config.yaml', 
                    help='Path to config file (default: config.yaml)')
args = parser.parse_args()

# Load configuration from specified file
config = Config.load_config(args.config)
collaborator = Collaborator.from_config(config=config["collaborator"])


class RobotManager:
    """Centralized robot management system with task handling and collaboration"""

    def __init__(self):
        self.session: Optional[ClientSession] = None
        self.exit_stack = AsyncExitStack()
        self.collaborator = collaborator
        self.heartbeat_interval = 60
        self.lock = threading.Lock()
        self._shutdown_event = threading.Event()
        # 不再需要模型
        # self.model, self.model_path = self._gat_model_info_from_config()
        self.tools = None
        self.threads = []
        self.loop = asyncio.get_event_loop()
        self.robot_name = None
        
        # 不再需要tool matcher
        # self.tool_matcher = ToolMatcher(...)
        
        # 简单的日志记录器
        self.logger = self._init_logger()

        signal.signal(signal.SIGINT, self._handle_signal)
        signal.signal(signal.SIGTERM, self._handle_signal)
    
    def _init_logger(self):
        """初始化简单的日志记录器"""
        import logging
        logger = logging.getLogger(f"RobotManager")
        logger.setLevel(logging.INFO)
        handler = logging.StreamHandler()
        formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        return logger

    def _handle_signal(self, signum, frame):
        print(f"Received signal {signum}, shutting down...")
        self._shutdown_event.set()

    async def _safe_cleanup(self):
        if hasattr(self, "session") and self.session:
            await self.cleanup()

        for thread in self.threads:
            if thread.is_alive():
                thread.join(timeout=1.0)

    def handle_task(self, data: str) -> None:
        """Process incoming tasks with thread-safe operation"""
        if self._shutdown_event.is_set():
            return

        data = json.loads(data)
        task_data = {
            "task": data.get("task"),
            "task_id": data.get("task_id"),
            "item": data.get("item"),      # 制作任务的物品参数
            "param": data.get("param"),    # 制作任务的额外参数（如咖啡类型、食品类型）
            "skill": data.get("skill"),    # 配送任务的技能名称
            "params": data.get("params"),  # 配送任务的参数
        }
        with self.lock:
            future = asyncio.run_coroutine_threadsafe(
                self._execute_task(task_data), self.loop
            )
            future.result()

    async def _execute_task(self, task_data: Dict) -> None:
        """Internal task execution logic - 直接调用skill，不使用模型"""
        if self._shutdown_event.is_set():
            return

        os.makedirs("./.log", exist_ok=True)
        
        task = task_data["task"]
        task_id = task_data["task_id"]
        
        self.logger.info(f"[{self.robot_name}] 收到任务: {task}")
        
        try:
            # 解析Master发送的任务数据
            # 制作任务格式: {"task": "制作糖火烧", "task_id": "xxx", "item": "糖火烧", "param": "糖火烧"}
            # 配送任务格式: {"task": "导航", "task_id": "xxx", "skill": "navigate", "params": {"location": "B"}}
            
            if task_data.get("skill") is not None:
                # 配送机器人：调用指定的skill
                skill_name = task_data["skill"]
                params = task_data.get("params", {})
                
                self.logger.info(f"[{self.robot_name}] 调用技能: {skill_name} {params}")
                result = await self.session.call_tool(skill_name, params)
                
                # MCP tool 返回 tuple[str, dict]，但 result.content[0].text 只包含字符串
                observation = result.content[0].text
                
                # 尝试解析为 tuple 或 dict
                import ast
                try:
                    parsed = ast.literal_eval(observation)
                    if isinstance(parsed, tuple) and len(parsed) == 2:
                        observation = parsed[1]
                    elif isinstance(parsed, dict):
                        observation = parsed
                except:
                    pass
                
                tool_call = [{"tool_name": skill_name, "arguments": params}]
                
            elif task_data.get("item") is not None:
                # 制作机器人：调用make工具
                item = task_data["item"]
                param = task_data.get("param")  # 额外参数（如咖啡类型、食品类型）
                
                self.logger.info(f"[{self.robot_name}] 开始查找make工具")
                
                # 查找make工具
                make_tool = None
                for tool in self.tools:
                    tool_name = tool.get("function", {}).get("name", "")
                    if tool_name == "make":
                        make_tool = tool_name
                        self.logger.info(f"[{self.robot_name}] 找到make工具: {make_tool}")
                        break
                
                if not make_tool:
                    error_msg = f"未找到制作工具"
                    self.logger.error(f"[{self.robot_name}] {error_msg}")
                    raise Exception(error_msg)
                
                # 构建参数
                tool_params = {"item": item}
                if param is not None:
                    # 如果有额外参数，添加到参数中
                    # 例如：咖啡类型、食品类型
                    tool_params["param"] = param
                
                self.logger.info(f"[{self.robot_name}] 制作: {item}，参数: {tool_params}")
                
                result = await self.session.call_tool(make_tool, tool_params)
                
                observation = result.content[0].text
                
                # 尝试解析为 tuple 或 dict
                import ast
                try:
                    parsed = ast.literal_eval(observation)
                    if isinstance(parsed, tuple) and len(parsed) == 2:
                        observation = parsed[1]
                    elif isinstance(parsed, dict):
                        observation = parsed
                except:
                    pass
                
                tool_call = [{"tool_name": make_tool, "arguments": tool_params}]
                
            else:
                raise Exception(f"无法识别的任务格式: {task_data}")
            
            self.logger.info(f"[{self.robot_name}] 执行结果: {observation}")
            
            # 解析结果，提取失败码
            result_data = self._parse_result(observation)
            
            # 发送结果
            self._send_result(
                robot_name=self.robot_name,
                task=task,
                task_id=task_id,
                result=result_data,
                tool_call=tool_call
            )
            
        except Exception as e:
            error_msg = f"任务执行失败: {str(e)}"
            self.logger.error(f"[{self.robot_name}] {error_msg}")
            self._send_result(
                robot_name=self.robot_name,
                task=task,
                task_id=task_id,
                result={"success": False, "code": 1, "message": error_msg},
                tool_call=[]
            )
    
    def _parse_result(self, observation: str) -> Dict:
        """
        解析技能执行结果，提取成功/失败码
        
        Args:
            observation: 技能返回的原始结果
        
        Returns:
            Dict: {"success": bool, "code": int, "message": str}
        """
        import json
        import re
        
        # 如果是 dict 格式，直接返回
        if isinstance(observation, dict):
            return observation
        
        # 如果是 tuple 格式 (message, result_dict)，取第二个元素
        if isinstance(observation, tuple) and len(observation) == 2:
            _, result_dict = observation
            if isinstance(result_dict, dict) and "success" in result_dict:
                return result_dict
        
        # 尝试解析JSON字符串
        try:
            result = json.loads(str(observation))
            if isinstance(result, dict) and "success" in result:
                return result
        except:
            pass
        
        # 字符串解析（最后的兜底逻辑）
        observation_str = str(observation).lower()
        
        # 检查是否失败（优先检查失败，避免误判）
        if "失败" in observation_str or "fail" in observation_str or "error" in observation_str or "无法连接" in observation_str:
            # 尝试提取失败码
            match = re.search(r'code[=:]?\s*(\d+)', str(observation))
            code = int(match.group(1)) if match else 1
            return {"success": False, "code": code, "message": str(observation)}
        
        # 检查是否成功
        if "成功" in observation_str or "completed" in observation_str:
            return {"success": True, "code": 0, "message": str(observation)}
        
        # 默认：假设成功
        return {"success": True, "code": 0, "message": str(observation)}

    def _send_result(
        self, robot_name: str, task: str, task_id: str, result: Dict, tool_call: List
    ) -> None:
        """Send task results to collaboration channel"""
        if self._shutdown_event.is_set():
            return

        channel = f"{robot_name}_to_RoboOS"
        payload = {
            "robot_name": robot_name,
            "subtask_handle": task,
            "subtask_result": result,
            "tools": tool_call,
            "task_id": task_id,
        }
        self.collaborator.send(channel, json.dumps(payload))

    def _heartbeat_loop(self, robot_name) -> None:
        """Continuous heartbeat signal emitter"""
        key = robot_name
        while not self._shutdown_event.is_set():
            try:
                self.collaborator.agent_heartbeat(key, seconds=60)
                time.sleep(30)
            except Exception as e:
                if not self._shutdown_event.is_set():
                    print(f"Heartbeat error: {e}")
                break

    async def connect_to_robot(self):
        """Connect to an MCP server"""

        call_type = config["robot"]["call_type"]

        if call_type == "local":
            server_params = StdioServerParameters(
                command="python", args=[config["robot"]["path"] + "/skill.py"], env=None
            )
            mcp_client = stdio_client(server_params)

        if call_type == "remote":
            mcp_client = streamablehttp_client(config["robot"]["path"] + "/mcp")

        stdio_transport = await self.exit_stack.enter_async_context(mcp_client)
        if call_type == "local":
            self.stdio, self.write = stdio_transport
        if call_type == "remote":
            self.stdio, self.write, _ = stdio_transport
        self.session = await self.exit_stack.enter_async_context(
            ClientSession(self.stdio, self.write)
        )

        await self.session.initialize()

        # init robot
        self.collaborator.record_environment(
            "robot", json.dumps({"position": None, "holding": None, "status": "idle"})
        )

        # List available tools
        response = await self.session.list_tools()
        self.tools = [
            {
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                },
                "input_schema": tool.inputSchema,
            }
            for tool in response.tools
        ]
        print("Connected to robot with tools:", str(self.tools))
        
        # 不再需要训练tool matcher
        # self.tool_matcher.fit(self.tools)

        """Complete robot registration with thread management"""
        robot_name = config["robot"]["name"]
        self.robot_name = robot_name
        register = {
            "robot_name": robot_name,
            "robot_tool": self.tools,
            "robot_state": "idle",
            "timestamp": int(datetime.now().timestamp()),
        }
        with self.lock:
            # Registration thread
            self.collaborator.register_agent(
                robot_name, json.dumps(register), expire_second=60
            )

            heartbeat_thread = threading.Thread(
                target=self._heartbeat_loop,
                daemon=True,
                args=(robot_name,),
                name=f"heartbeat_{robot_name}",
            )
            heartbeat_thread.start()
            self.threads.append(heartbeat_thread)

            # Command listener thread
            channel_b2r = f"roboos_to_{robot_name}"
            listener_thread = threading.Thread(
                target=lambda: self.collaborator.listen(channel_b2r, self.handle_task),
                daemon=True,
                name=channel_b2r,
            )
            listener_thread.start()
            self.threads.append(listener_thread)

    async def cleanup(self):
        """Clean up resources"""
        self._shutdown_event.set()
        await self.exit_stack.aclose()


async def main():
    robot_manager = RobotManager()
    try:
        print("connecting to robot...")
        await robot_manager.connect_to_robot()
        print("connection success")

        while not robot_manager._shutdown_event.is_set():
            await asyncio.sleep(1)
    except Exception as e:
        print(f"Error: {e}")
    finally:
        await robot_manager._safe_cleanup()
        print("Cleanup completed")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Program terminated by user")
        sys.exit(0)

import sqlite3
import threading
import os
from datetime import datetime
from typing import List, Dict, Optional


class DatabaseManager:
    """RoboOS 数据库管理类"""
    
    def __init__(self, db_path: str = "roboos.db"):
        self.db_path = db_path
        self.lock = threading.Lock()
        self.init_database()
    
    def _get_local_time(self) -> str:
        """获取本地时间字符串"""
        return datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    
    def init_database(self):
        """初始化数据库表结构"""
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.cursor()
                
                # 创建订单表
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS orders (
                        order_number INTEGER PRIMARY KEY,
                        food_item VARCHAR(50) NOT NULL,
                        drink_item VARCHAR(50) NOT NULL,
                        status VARCHAR(20) NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                ''')
                
                # 创建系统配置表
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS system_config (
                        key VARCHAR(50) PRIMARY KEY,
                        value TEXT NOT NULL,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                ''')
                
                # 创建索引
                cursor.execute('CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status)')
                cursor.execute('CREATE INDEX IF NOT EXISTS idx_orders_created_at ON orders(created_at)')
                
                conn.commit()
            finally:
                conn.close()
    
    def create_order(self, order_number: int, food_item: str, drink_item: str) -> bool:
        """创建新订单"""
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.cursor()
                local_time = self._get_local_time()
                cursor.execute('''
                    INSERT INTO orders (order_number, food_item, drink_item, status, created_at, updated_at)
                    VALUES (?, ?, ?, 'queued', ?, ?)
                ''', (order_number, food_item, drink_item, local_time, local_time))
                conn.commit()
                return True
            except Exception as e:
                print(f"创建订单失败: {e}")
                return False
            finally:
                conn.close()
    
    def update_order_status(self, order_number: int, status: str) -> bool:
        """更新订单状态"""
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.cursor()
                local_time = self._get_local_time()
                cursor.execute('''
                    UPDATE orders 
                    SET status = ?, updated_at = ? 
                    WHERE order_number = ?
                ''', (status, local_time, order_number))
                conn.commit()
                return cursor.rowcount > 0
            except Exception as e:
                print(f"更新订单状态失败: {e}")
                return False
            finally:
                conn.close()
    
    def get_order_by_number(self, order_number: int) -> Optional[Dict]:
        """根据订单号获取订单信息"""
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT order_number, food_item, drink_item, status, created_at, updated_at
                    FROM orders WHERE order_number = ?
                ''', (order_number,))
                row = cursor.fetchone()
                
                if row:
                    return {
                        'order_number': row[0],
                        'food_item': row[1],
                        'drink_item': row[2],
                        'status': row[3],
                        'created_at': row[4],
                        'updated_at': row[5]
                    }
                return None
            finally:
                conn.close()
    
    def get_orders_by_status(self, status: str) -> List[Dict]:
        """根据状态获取订单列表"""
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.cursor()
                if isinstance(status, list):
                    placeholders = ','.join(['?' for _ in status])
                    cursor.execute(f'''
                        SELECT order_number, food_item, drink_item, status, created_at, updated_at
                        FROM orders WHERE status IN ({placeholders})
                        ORDER BY order_number
                    ''', status)
                else:
                    cursor.execute('''
                        SELECT order_number, food_item, drink_item, status, created_at, updated_at
                        FROM orders WHERE status = ?
                        ORDER BY order_number
                    ''', (status,))
                
                rows = cursor.fetchall()
                return [{
                    'order_number': row[0],
                    'food_item': row[1],
                    'drink_item': row[2],
                    'status': row[3],
                    'created_at': row[4],
                    'updated_at': row[5]
                } for row in rows]
            finally:
                conn.close()
    
    def get_max_order_number(self) -> int:
        """获取最大订单号"""
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.cursor()
                cursor.execute('SELECT MAX(order_number) FROM orders')
                result = cursor.fetchone()
                return result[0] if result[0] is not None else 0
            finally:
                conn.close()
    
    def count_orders_by_status(self, status) -> int:
        """统计指定状态的订单数量"""
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.cursor()
                if isinstance(status, list):
                    placeholders = ','.join(['?' for _ in status])
                    cursor.execute(f'SELECT COUNT(*) FROM orders WHERE status IN ({placeholders})', status)
                else:
                    cursor.execute('SELECT COUNT(*) FROM orders WHERE status = ?', (status,))
                result = cursor.fetchone()
                return result[0] if result else 0
            finally:
                conn.close()
    
    def count_orders(self) -> int:
        """统计总订单数"""
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.cursor()
                cursor.execute('SELECT COUNT(*) FROM orders')
                result = cursor.fetchone()
                return result[0] if result else 0
            finally:
                conn.close()
    
    def get_recent_orders(self, limit: int = 100) -> List[Dict]:
        """获取最近的订单"""
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT order_number, food_item, drink_item, status, created_at, updated_at
                    FROM orders 
                    ORDER BY order_number DESC 
                    LIMIT ?
                ''', (limit,))
                
                rows = cursor.fetchall()
                return [{
                    'order_number': row[0],
                    'food_item': row[1],
                    'drink_item': row[2],
                    'status': row[3],
                    'created_at': row[4],
                    'updated_at': row[5]
                } for row in rows]
            finally:
                conn.close()
    
    def clear_all_orders(self) -> bool:
        """清空所有订单数据"""
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.cursor()
                cursor.execute('DELETE FROM orders')
                cursor.execute('DELETE FROM system_config')
                conn.commit()
                return True
            except Exception as e:
                print(f"清空数据库失败: {e}")
                return False
            finally:
                conn.close()
    
    def set_config(self, key: str, value: str) -> bool:
        """设置系统配置"""
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.cursor()
                local_time = self._get_local_time()
                cursor.execute('''
                    INSERT OR REPLACE INTO system_config (key, value, updated_at)
                    VALUES (?, ?, ?)
                ''', (key, value, local_time))
                conn.commit()
                return True
            except Exception as e:
                print(f"设置配置失败: {e}")
                return False
            finally:
                conn.close()
    
    def get_config(self, key: str, default: str = None) -> Optional[str]:
        """获取系统配置"""
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.cursor()
                cursor.execute('SELECT value FROM system_config WHERE key = ?', (key,))
                result = cursor.fetchone()
                return result[0] if result else default
            finally:
                conn.close()
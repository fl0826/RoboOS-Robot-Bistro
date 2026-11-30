@echo off
chcp 65001 >nul
echo ========================================
echo 一键启动 RoboOS 完整系统
echo ========================================

REM 获取当前脚本所在目录
set SCRIPT_DIR=%~dp0
cd /d "%SCRIPT_DIR%"

echo.
echo [0/4] 启动 Redis 服务...
start "Redis Server" cmd /k "cd /d D:\app\Redis && redis-server.exe redis.windows.conf"

echo [0/4] 等待 Redis 启动...
timeout /t 2 /nobreak >nul

echo.
echo [1/4] 启动 Master...
start "RoboOS Master" powershell -NoExit -Command "conda activate fnn; cd '%SCRIPT_DIR%'; cd master; python run.py"

echo [1/4] 等待 Master 启动...
timeout /t 3 /nobreak >nul

echo.
echo [2/4] 启动所有 Slaver...
start "千寻1B机器人" powershell -NoExit -Command "conda activate fnn; cd '%SCRIPT_DIR%'; cd slaver; python run.py --config config_qianxun_1B.yaml"

start "千寻2C机器人" powershell -NoExit -Command "conda activate fnn; cd '%SCRIPT_DIR%'; cd slaver; python run.py --config config_qianxun_2C.yaml"

start "乐博D调酒机器人" powershell -NoExit -Command "conda activate fnn; cd '%SCRIPT_DIR%'; cd slaver; python run.py --config config_lebo_D.yaml"

start "银河1E餐品制作" powershell -NoExit -Command "conda activate fnn; cd '%SCRIPT_DIR%'; cd slaver; python run.py --config config_yinhe_1E.yaml"

start "好饮咖啡机器人" powershell -NoExit -Command "conda activate fnn; cd '%SCRIPT_DIR%'; cd slaver; python run.py --config config_haoyin.yaml"

start "好饮咖啡HTTP服务" powershell -NoExit -Command "conda activate fnn; cd '%SCRIPT_DIR%'; cd slaver\haoyin; python robot_http_service.py"

start "乐聚配送机器人" powershell -NoExit -Command "conda activate fnn; cd '%SCRIPT_DIR%'; cd slaver; python run.py --config config_leju.yaml"

echo [2/4] 等待 Slaver 启动...
timeout /t 2 /nobreak >nul

echo.
echo [3/4] 启动测试界面...
start "RoboOS 测试界面" powershell -NoExit -Command "conda activate fnn; cd '%SCRIPT_DIR%'; python gradio_test_ui.py"

echo.
echo ========================================
echo RoboOS 系统启动完成！
echo ========================================
echo 已启动:
echo   - 1 个 Redis Server 窗口
echo   - 1 个 Master 窗口
echo   - 6 个 Slaver 窗口 (千寻1B, 千寻2C, 乐博D, 银河1E, 好饮, 乐聚)
echo   - 1 个好饮咖啡HTTP服务窗口
echo   - 1 个 Gradio UI 窗口 (http://localhost:7864)
echo ========================================
echo.
echo 按任意键关闭此窗口...
pause >nul

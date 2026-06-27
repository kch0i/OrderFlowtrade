#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
QQQ Option GEX & Market Microstructure Analysis System
统一启动主入口脚本 (run.py)

该脚本负责在本地/局域网环境下，自动检测环境并一键启动 FastAPI 后端与 React Frontend (Vite) 进程。
支持 Ctrl+C 优雅退出，防止 Windows 下出现后台孤儿进程（zombie processes）。

新增:
  --daemon    后台常驻模式（进程脱离终端，关闭终端后仍运行）
  --stop      读取 PID 文件并终止后台进程
"""

import os
import sys
import subprocess
import time
import signal
import argparse


class Style:
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RED = "\033[91m"
    CYAN = "\033[96m"
    BOLD = "\033[1m"
    RESET = "\033[0m"


PID_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "daemon.pid")
LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "daemon.log")


def stop_daemon():
    """读取 PID 文件并终止后台进程"""
    if not os.path.exists(PID_FILE):
        print(f"{Style.YELLOW}[STOP] 未找到后台进程 PID 文件 ({PID_FILE})，可能没有运行中的守护进程。{Style.RESET}")
        return

    with open(PID_FILE, "r") as f:
        pid_str = f.read().strip()

    if not pid_str:
        print(f"{Style.RED}[STOP] PID 文件为空。{Style.RESET}")
        os.remove(PID_FILE)
        return

    try:
        pid = int(pid_str)
    except ValueError:
        print(f"{Style.RED}[STOP] PID 文件内容无效: {pid_str}{Style.RESET}")
        os.remove(PID_FILE)
        return

    if os.name == "nt":
        result = subprocess.run(f"taskkill /F /T /PID {pid}", shell=True, capture_output=True, text=True)
        if result.returncode == 0:
            print(f"{Style.GREEN}[STOP] 后台进程树 (PID {pid}) 已强制终止。{Style.RESET}")
        else:
            print(f"{Style.YELLOW}[STOP] 无法终止进程 (PID {pid})，可能已退出。\n{result.stderr}{Style.RESET}")
    else:
        try:
            os.kill(pid, signal.SIGTERM)
            print(f"{Style.GREEN}[STOP] 已向后台进程 (PID {pid}) 发送 SIGTERM。{Style.RESET}")
        except ProcessLookupError:
            print(f"{Style.YELLOW}[STOP] 进程 (PID {pid}) 不存在，可能已退出。{Style.RESET}")

    if os.path.exists(PID_FILE):
        os.remove(PID_FILE)


def main():
    parser = argparse.ArgumentParser(description="QQQ GEX Trade System Launcher")
    parser.add_argument("--daemon", action="store_true", help="后台常驻模式（进程脱离终端）")
    parser.add_argument("--stop", action="store_true", help="终止后台常驻进程")
    parser.add_argument("--no-frontend", action="store_true", help="仅启动后端，跳过前端 Vite")
    args = parser.parse_args()

    root_dir = os.path.abspath(os.path.dirname(__file__))

    # --stop: 仅终止已有后台进程
    if args.stop:
        stop_daemon()
        return

    # --daemon: 重新以分离进程方式启动自身
    if args.daemon:
        # 确保日志目录存在
        log_dir = os.path.join(root_dir, "logs")
        os.makedirs(log_dir, exist_ok=True)

        python_exe = sys.executable

        # 构造命令（去除 --daemon 避免无限递归）
        cmd = [python_exe, __file__]
        if args.no_frontend:
            cmd.append("--no-frontend")

        log_fh = open(LOG_FILE, "a")
        log_fh.write(f"\n{'='*60}\n")
        log_fh.write(f"[DAEMON] 后台守护进程启动 @ {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        log_fh.write(f"{'='*60}\n")
        log_fh.flush()

        if os.name == "nt":
            # Windows: DETACHED_PROCESS 脱离终端
            proc = subprocess.Popen(
                cmd,
                cwd=root_dir,
                stdout=log_fh,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
            )
        else:
            # Unix: nohup 风格
            proc = subprocess.Popen(
                cmd,
                cwd=root_dir,
                stdout=log_fh,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

        # 写入 PID
        os.makedirs(os.path.dirname(PID_FILE), exist_ok=True)
        with open(PID_FILE, "w") as f:
            f.write(str(proc.pid))

        print(f"{Style.GREEN}{Style.BOLD}[DAEMON] 后台守护进程已启动 (PID: {proc.pid}){Style.RESET}")
        print(f"[DAEMON] 日志文件: {LOG_FILE}")
        print(f"[DAEMON] 使用 --stop 终止后台进程")
        print(f"[DAEMON] 后端地址: http://0.0.0.0:8000 （请使用前端或 http://localhost:5173 访问）")
        return

    # ── 正常前台模式 ──
    venv_python = os.path.join(root_dir, ".venv", "Scripts", "python.exe") if os.name == "nt" else os.path.join(root_dir, ".venv", "bin", "python")
    python_exe = venv_python if os.path.exists(venv_python) else sys.executable

    print(f"{Style.CYAN}{Style.BOLD}=== QQQ GEX System Dual-Process Launcher ==={Style.RESET}")
    print(f"[INFO] 根路径: {root_dir}")
    print(f"[INFO] 物理 Python 执行路径: {python_exe}")
    print(f"{Style.YELLOW}[INFO] 所有服务默认处于待机模式，请通过前端 Web UI 开关手动启动。{Style.RESET}\n")

    # 1. 拉起后端 FastAPI
    print(f"{Style.GREEN}[LAUNCH] 正在物理启动 FastAPI 后端服务...{Style.RESET}")
    backend_cmd = [
        python_exe, "-m", "uvicorn", "backend.main:app",
        "--host", "0.0.0.0",
        "--port", "8000",
        "--reload"
    ]

    try:
        backend_proc = subprocess.Popen(
            backend_cmd,
            cwd=root_dir,
            stdout=None,
            stderr=subprocess.STDOUT
        )
        print(f"[SUCCESS] 后端进程已启动 (PID: {backend_proc.pid})，绑定地址: http://0.0.0.0:8000")
    except Exception as e:
        print(f"{Style.RED}[ERROR] 拉起后端服务失败: {e}{Style.RESET}")
        sys.exit(1)

    # 2. 拉起前端 Vite 开发服务器
    frontend_dir = os.path.join(root_dir, "frontend")
    frontend_proc = None

    if not args.no_frontend and os.path.exists(frontend_dir):
        print(f"{Style.GREEN}[LAUNCH] 正在拉起前端 Vite 服务器...{Style.RESET}")
        node_modules = os.path.join(frontend_dir, "node_modules")
        if not os.path.exists(node_modules):
            print(f"{Style.YELLOW}[WARN] 未在 frontend 目录检测到 node_modules，请确保先运行 'npm install'{Style.RESET}")

        try:
            frontend_proc = subprocess.Popen(
                "npm run dev",
                cwd=frontend_dir,
                shell=True,
                stdout=None,
                stderr=subprocess.STDOUT
            )
            print(f"[SUCCESS] 前端开发服务器已建立.")
        except Exception as e:
            print(f"{Style.YELLOW}[WARN] 拉起前端服务失败 (请确保 npm 已安装): {e}{Style.RESET}")
    elif not os.path.exists(frontend_dir):
        print(f"{Style.YELLOW}[WARN] 未检测到前端 React 目录，跳过前端拉起。{Style.RESET}")

    print(f"\n{Style.BOLD}[SUCCESS] 系统已全面拉起！所有服务处于待机模式。{Style.RESET}")
    print(f"{Style.CYAN}请打开浏览器访问 http://localhost:5173 或 http://[本机局域网IP]:5173{Style.RESET}")
    print(f"{Style.CYAN}在 Web UI 中通过服务开关面板启动所需的数据服务。{Style.RESET}")
    print(f"{Style.YELLOW}按下 Ctrl+C 信号将自动树形回收所有物理进程...{Style.RESET}\n")

    # 3. 信号捕获与优雅退出处理
    try:
        while True:
            if backend_proc.poll() is not None:
                print(f"{Style.RED}[ERROR] 检测到后端服务异常崩溃退出。退出码: {backend_proc.returncode}{Style.RESET}")
                break
            time.sleep(1)

    except KeyboardInterrupt:
        print(f"\n{Style.YELLOW}[SHUTDOWN] 接收到 Ctrl+C 信号，启动物理资源树形强制回收...{Style.RESET}")
    finally:
        # 4.1 回收后端
        if backend_proc:
            print("[SHUTDOWN] 正在回收后端物理进程...")
            try:
                if os.name == "nt":
                    backend_proc.send_signal(signal.CTRL_C_EVENT)
                backend_proc.terminate()
                backend_proc.wait(timeout=3)
            except Exception:
                try:
                    backend_proc.kill()
                except Exception:
                    pass
            print("[SHUTDOWN] 后端进程清理成功。")

        # 4.2 物理回收前端
        if frontend_proc:
            print("[SHUTDOWN] 正在回收 Node.js 前端依赖进程树...")
            try:
                if os.name == "nt":
                    subprocess.run(f"taskkill /F /T /PID {frontend_proc.pid}", shell=True, capture_output=True)
                else:
                    frontend_proc.terminate()
                    frontend_proc.wait(timeout=3)
            except Exception as e:
                print(f"[ERR] 清理前端发生异常: {e}")
            print("[SHUTDOWN] 前端进程树彻底回收。")

        print(f"{Style.GREEN}{Style.BOLD}[SUCCESS] 物理环境完好，系统完全离线。{Style.RESET}")


if __name__ == "__main__":
    main()

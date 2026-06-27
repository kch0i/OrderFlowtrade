# QQQ 期权 GEX & 市场微观结构系统：Windows & macOS 跨平台兼容与迁移任务书 (7_cross_platform_migration.md)

> **文件路径**: `d:\kc\Desktop\OrderFlowTrade\mission\7_cross_platform_migration.md`  
> **模块定位**: 系统跨平台架构适配、多环境差异平滑、Win to Mac 迁移步骤与自动化验证规范  

---

## 一、 跨平台兼容核心解决思路 (Core Strategy)

由于本系统目前在 **Windows 11** 环境下进行高频开发，未来需要无缝迁移到 **macOS (Apple Silicon M1/M2/M3)** 设备上运行。为实现**“一次编写，两端奔跑（Write Once, Run Everywhere）”**并彻底避免硬编码导致的运行期崩溃，我们建立以下**三大平台解耦层**：

```mermaid
graph TD
    subgraph 平台解耦控制层 (Platform Abstraction Layers)
        Config["Path Separation Abstraction<br>(使用 pathlib / os.path 抹平路径差异)"]
        Proc["Process Tree Abstraction<br>(Windows taskkill vs macOS Process Group kill)"]
        Env["Virtual Env Detection<br>(Windows .venv/Scripts vs macOS .venv/bin)"]
    end

    subgraph 操作系统底层 (OS Core)
        Config & Proc & Env -->|动态分支判定| Win[Windows 运行时]
        Config & Proc & Env -->|动态分支判定| Mac[macOS 运行时]
    end
```

### 1.1 平台差异透视表与防御性设计

| 维度 / 组件 | Windows 11 物理表现 | macOS (Apple Silicon) 物理表现 | 跨平台防御性设计方案 (Solution) |
| :--- | :--- | :--- | :--- |
| **路径分隔符** | 反斜杠 `\` (例如 `backend\db\storage.db`) | 正斜杠 `/` (例如 `backend/db/storage.db`) | **禁止使用硬编码字符串拼路径**。统一使用 Python 的 `pathlib.Path` 或 `os.path.join()`。 |
| **Python 虚拟环境**| 解释器位于 `.venv/Scripts/python.exe` | 解释器位于 `.venv/bin/python` | 启动脚本 `run.py` 动态探针检测，若 `Scripts/python` 存在则用，否则退回 `bin/python`。 |
| **Vite / Node 运行** | 必须在 `shell=True` 下执行 `npm run dev` 否则找不到命令。 | 采用常规子进程（非 shell 注入）执行 `npm` 或直接拉起 node，安全性更高。 | `run.py` 在 `Popen` 时，依据 `os.name == "nt"` 动态决定是否开启 `shell=True`。 |
| **僵尸子进程回收** | Node.js 会派生孤儿进程。回收必须使用：<br>`taskkill /F /T /PID [pid]` | 回收必须通过 **POSIX 进程组 (Process Group)**：<br>`os.killpg(os.getpgid(pid), signal.SIGTERM)` | `run.py` 中引入 `preexec_fn=os.setsid`（Mac专属）并执行条件分支退出清理逻辑。 |
| **Futu OpenD 进程** | 独立 `.exe` 图形端应用，TCP 端口本地物理暴露。 | `.app` 桌面应用包或终端 Darwin 命令行包。端口一致。 | 保持 Host `127.0.0.1` 端口 `11111` 不变，但在 Mac 上提供 `launchd` plist 自动维持后台常驻。 |
| **Playwright 浏览器**| 缓存于 `%USERPROFILE%\AppData\Local` | 缓存于 `~/Library/Caches` | 运行 `playwright install` 会自动处理路径。后端使用标准的 `async_playwright()`，避开特定驱动路径。 |
| **C++ 扩展编译** | 常常需要 MSVC 生成编译 C++ 二进制扩展。 | 需要 XCode Command Line Tools 编译 Darwin 轮子（如 DuckDB）。 | 依赖库锁定标准 `duckdb`、`pydantic-settings` 预编译 Wheel。不采用任何特定系统的二进制库。 |

---

## 二、 现有文件重构规格说明 (Refactoring Specifications)

为确保现有 Windows 代码在不破坏现有功能的前提下，具备 100% 的 Mac 迁移能力，必须对以下文件实施规范化重构。

### 2.1 进程管理器：`run.py` 的跨平台重构

> [!CAUTION]
> Windows 上的 `subprocess` 和 macOS 上的 `subprocess` 在处理“信号捕获（Ctrl+C）”和“树形进程销毁（Process Tree Reclamation）”时的底层 API 存在巨大物理差异。如果不进行抽象，Mac 上退出时会挂死一堆 Node.js 僵尸进程。

#### 1) 改造后的 `run.py` 物理重构方案：

```python
import os
import sys
import subprocess
import time
import signal

# 平台环境探测
IS_WINDOWS = os.name == "nt"

def main():
    root_dir = os.path.abspath(os.path.dirname(__file__))
    
    # 1. 虚拟环境 Python 路径的动态自适应
    if IS_WINDOWS:
        venv_python = os.path.join(root_dir, ".venv", "Scripts", "python.exe")
    else:
        # macOS / Linux 标准 bin 目录
        venv_python = os.path.join(root_dir, ".venv", "bin", "python")
        
    python_exe = venv_python if os.path.exists(venv_python) else sys.executable
    print(f"[INFO] Detected OS: {'Windows' if IS_WINDOWS else 'macOS/Linux'}")
    print(f"[INFO] Using Python Interpreter: {python_exe}")

    # 2. 准备 FastAPI 启动命令
    backend_cmd = [
        python_exe, "-m", "uvicorn", "backend.main:app",
        "--host", "0.0.0.0",
        "--port", "8000"
    ]
    
    # 3. 跨平台子进程拉起参数差异化
    popen_kwargs = {}
    if not IS_WINDOWS:
        # macOS 专属：将子进程设为独立进程组 Leader
        # 这样退出时可以给该 PGID 发送 SIGTERM 从而完美回收所有派生出的 Node.js 子进程
        popen_kwargs["preexec_fn"] = os.setsid

    # 3.1 启动后端
    backend_proc = subprocess.Popen(
        backend_cmd,
        cwd=root_dir,
        **popen_kwargs
    )

    # 3.2 启动前端 Vite
    frontend_dir = os.path.join(root_dir, "frontend")
    frontend_proc = None
    
    if os.path.exists(frontend_dir):
        # Windows 必须开启 shell=True 才能找到全局 npm
        # macOS 绝对不能滥用 shell=True，以防止 shell 漏洞与不必要的子 shell 树
        frontend_cmd = "npm run dev" if IS_WINDOWS else ["npm", "run", "dev"]
        frontend_proc = subprocess.Popen(
            frontend_cmd,
            cwd=frontend_dir,
            shell=IS_WINDOWS, # 动态判定 shell 注入
            **popen_kwargs
        )
        print("[SUCCESS] Frontend process triggered.")

    # 4. 信号处理与进程优雅树状回收
    def cleanup_processes(signum, frame):
        print("\n[SHUTDOWN] Signal captured. Cleaning up process trees gracefully...")
        
        # 4.1 回收后端
        if backend_proc:
            print("[SHUTDOWN] Reclaiming FastAPI backend...")
            try:
                if IS_WINDOWS:
                    backend_proc.terminate()
                else:
                    # Mac/Linux: 杀死整个进程组
                    os.killpg(os.getpgid(backend_proc.pid), signal.SIGTERM)
                backend_proc.wait(timeout=3)
            except Exception:
                backend_proc.kill()

        # 4.2 回收前端 (重点区别)
        if frontend_proc:
            print("[SHUTDOWN] Reclaiming Node.js frontend process tree...")
            try:
                if IS_WINDOWS:
                    # Windows Taskkill 强杀
                    subprocess.run(f"taskkill /F /T /PID {frontend_proc.pid}", shell=True, capture_output=True)
                else:
                    # macOS/Linux POSIX 标准：向整个进程组发送 SIGKILL/SIGTERM
                    # 这会一次性干净地杀掉 npm 及其派生出来的 vite, esbuild, node 等进程，不留任何孤儿端口
                    os.killpg(os.getpgid(frontend_proc.pid), signal.SIGTERM)
                    frontend_proc.wait(timeout=3)
            except Exception as e:
                print(f"[ERR] Reclaiming frontend exception: {e}")
                
        print("[SUCCESS] All processes cleaned up. Exiting.")
        sys.exit(0)

    # 注册系统中断信号
    signal.signal(signal.SIGINT, cleanup_processes)
    signal.signal(signal.SIGTERM, cleanup_processes)

    # 主守护循环
    try:
        while True:
            if backend_proc.poll() is not None:
                print("[ERR] Backend died unexpectedly.")
                break
            time.sleep(1)
    except KeyboardInterrupt:
        cleanup_processes(None, None)
```

---

### 2.2 数据库连接：`backend/db/connection.py` 路径适配

> [!IMPORTANT]
> Windows 的路径采用 `\`，而 macOS 采用 `/`。如果在类中写死 `db_path = "backend\\db\\storage.db"`，代码在 macOS 上运行会直接抛出找不到目录的错误。

#### 1) 改造后的 `connection.py` 路径处理方案：

*   **必须做**：引入 Python 标准的 `pathlib.Path`。让 Python 解释器在运行时根据操作系统底层自动拼接出完美的分隔符。
*   **示例代码**：
    ```python
    import os
    from pathlib import Path
    import duckdb

    class DuckDBConnectionProvider:
        # ...
        def initialize(self, db_relative_path: str = "backend/db/storage.db") -> None:
            with self._lock:
                if self._conn is not None:
                    return
                
                # 1. 使用 Path 模块进行跨平台路径自适应转换
                # 这在 Windows 上会自动解析为 backend\db\storage.db
                # 在 macOS 上解析为 backend/db/storage.db
                root_path = Path(__file__).resolve().parent.parent.parent
                db_absolute_path = root_path / Path(db_relative_path)
                
                # 2. 确保父级文件夹物理存在
                db_absolute_path.parent.mkdir(parents=True, exist_ok=True)
                
                # 3. 建立物理连接 (在 DuckDBConnectionProvider 的完整定义中，此处将建立真实的连接)
                # self._conn = duckdb.connect(database=str(db_absolute_path), read_only=False)
    ```

---

## 三、 macOS 下富途 OpenD 运行保障说明

> [!NOTE]
> 根据最新操盘端部署反馈，**Futu OpenD 已在 Mac 电脑上成功安装**，其在 macOS 环境下的配置与使用方法与 Windows 11 **完全物理一致**。

因此，迁移至 Mac 运行时，**不需要执行任何额外的 plist 守护进程或特定的 launchd 命令行配置等复杂操作**。只需在 Mac 上：
1. 正常启动富途 OpenD 客户端。
2. 保持监听主机 IP `127.0.0.1` 及端口 `11111` 不变。
3. 后端代码将保持完全相同的套接字连通逻辑，实现无缝零门槛迁移。

---

## 四、 Mac 迁移与跨平台验证 Checklist (使用 Git / GitHub 与 .gitignore)

为保障高安全性，杜绝将敏感的 `.env` 凭证、高频 DuckDB 数据大文件（`storage.db`）、以及 Windows 本地 Python/Node 依赖包物理上传到公开仓库，我们必须统一采用 **Git、GitHub 协作分支与 `.gitignore` 过滤机制** 来完成跨平台安全迁移。

### 4.1 物理迁移执行步骤 (基于 Git & GitHub 工作流)

*   [ ] **1. 项目根目录 `.gitignore` 文件自检与规范**：
    在 Windows 宿主机根目录下创建 or 更新 `.gitignore` 文件，必须强制包含以下忽略过滤规则，防止冗余大文件和隐私泄漏：
    ```text
    # 操作系统临时文件
    .DS_Store
    Thumbs.db

    # Python 运行时及虚拟环境 (Windows/Mac 无法物理混用，必须重新生成)
    .venv/
    __pycache__/
    *.pyc
    *.pyo
    *.pyd

    # Node.js 依赖包 (必须在 Mac 上全新 npm install 重新编译 Darwin-arm64 底层 C++ 绑定)
    node_modules/
    frontend/dist/

    # 本地数据文件与缓存 (防止几十 GB 逐笔时序大文件上传崩溃)
    backend/db/storage.db
    backend/db/storage.db.wal
    *.log

    # 核心安全物理防线 (严禁将真实 API Keys、富途解锁密码推入 GitHub)
    .env
    ```
*   [ ] **2. Windows 源码推送至 GitHub**：
    在 Windows 终端中执行 Git 命令，提交干净的代码库：
    ```bash
    git init
    git add .
    git commit -m "feat: config standard cross-platform win-mac compatibility templates"
    git branch -M dev
    git remote add origin <你的GitHub私有仓库或团队仓库地址>
    git push -u origin dev
    ```
*   [ ] **3. Mac 终端下拉与环境克隆**：
    在 Mac 操盘电脑上，通过 Git 克隆干净的源码：
    ```bash
    # 1. 克隆 dev 开发分支代码 (此时由于 .gitignore 过滤，完全不含脏依赖与临时库)
    git clone -b dev <你的GitHub仓库地址> QQQGexTrade
    cd QQQGexTrade

    # 2. 建立 macOS/Darwin 专用的 Python 3 虚拟环境
    python3 -m venv .venv
    source .venv/bin/activate
    pip install --upgrade pip
    pip install -r requirements.txt

    # 3. 重新安装适配 Apple Silicon 架构的 Playwright 浏览器
    playwright install chromium

    # 4. 初始化安装前端 React/Vite 依赖包
    cd frontend
    npm install
    cd ..
    ```
*   [ ] **4. 配置文件 `.env` 手动同步**：
    由于 `.env` 包含极为敏感的富途解锁密码和 DeepSeek/Gemini API Key，**必须通过安全渠道（如加密优盘或本地局域网隔空投送 AirDrop）**，将 Windows 端的 `.env` 文件手动拷贝并粘贴到 Mac 项目的根目录下，绝对不允许推入 GitHub 提交历史！

### 4.2 跨平台一致性功能验证

*   [ ] **1. 一键启动校验**：
    在 Mac 终端运行 `python run.py`。
    * 断言：
      - 控制台无路径报错。
      - 正确识别 `Detected OS: macOS/Linux`。
      - 自动拉起 `backend.main:app`（Port: 8000）与前端 Vite 页面。
*   [ ] **2. 库表自举校验**：
    检查 `backend/db/` 目录下是否自动生成了苹果系统适配的 `storage.db` 文件。
    * 断言：
      - 命令行没有“表不存在”的报错。
      - 5 张核心数据表通过自检完全建好。
*   [ ] **3. 双曲线模拟校验**：
    使用 iPad 连入 Mac 网页。拖动 Spot / IV 滑动条。
    * 断言：
      - 浏览器内 Greeks 及 GEX 曲线重绘零卡顿，本地无写盘报错。
*   [ ] **4. 进程完美回收校验**：
    在运行 `run.py` 的 Mac 终端按下 `Ctrl+C`。
    * 断言：
      - 控制台正确捕获 `SIGINT` 信号。
      - 回收动作干净：没有残留任何 `node`、`vite`、`uvicorn` 的僵尸子进程，物理回收率 100%。

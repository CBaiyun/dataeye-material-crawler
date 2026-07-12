"""一键/打包模式入口：在本进程内启动 uvicorn（不带 --reload），自动打开浏览器。

用途：
- 作为 PyInstaller 的入口脚本，构建出 `VideoLocalizer.exe`（onedir）；
- 也可直接 `python launcher.py`（在 backend 目录、激活 venv 后）本地验证打包逻辑。

注意：单进程模式下前端由 FastAPI 从 frontend/dist 提供（见 app/main.py），
因此只需这一个进程即可在 http://localhost:8123 同时提供 UI 与 /api。
"""
import threading
import time
import webbrowser

import uvicorn

HOST = "127.0.0.1"
PORT = 8123
URL = f"http://localhost:{PORT}"


def _open_browser_when_ready() -> None:
    # 给 uvicorn 一点启动时间再开浏览器；失败不影响服务本身。
    time.sleep(2.0)
    try:
        webbrowser.open(URL)
    except Exception:
        pass


def main() -> None:
    # 延迟导入：确保 PyInstaller 冻结环境下 app 包及其数据已就绪。
    from app.main import app

    threading.Thread(target=_open_browser_when_ready, daemon=True).start()
    print(f"==> 视频本地化工具已启动：{URL}  （关闭本窗口即停止服务）")
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")


if __name__ == "__main__":
    main()

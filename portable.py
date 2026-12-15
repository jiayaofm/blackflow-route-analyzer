"""Local Windows launcher. Only the browser and the server's lifetime are managed here."""
import os
from pathlib import Path
import sys
import threading
import time
import urllib.request
import webbrowser

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.chdir(HERE)
import server


def serve():
    gui = "--launcher" in sys.argv
    headless = "--no-browser" in sys.argv
    server.load_data()
    if not (HERE / "web" / "index.html").is_file():
        raise RuntimeError("缺少页面。请先完整解压压缩包。")
    # Windows SO_REUSEADDR can otherwise let two listeners share one port.
    server.ThreadingHTTPServer.allow_reuse_address = False
    for port in [*range(4188, 4198), 0]:
        try:
            httpd = server.build_server("127.0.0.1", port)
            break
        except OSError:
            if not port:
                raise
    url = f"http://127.0.0.1:{httpd.server_port}/"
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval":.15}, daemon=True)
    thread.start()
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url+"api/health", timeout=6) as status:
            if status.status != 200:
                raise RuntimeError("规划器启动检查失败。")
        if "--no-hotkey" not in sys.argv:
            server.CAPTURE.start()
        if gui:
            print("READY " + url, flush=True)
            sys.stdin.readline()  # The parent closes this pipe on exit.
        else:
            print("黑流树海路线分析器已启动。请保留此窗口，按 Ctrl+C 停止。", flush=True)
            print(url, flush=True)
            if not headless:
                webbrowser.open(url)
            while thread.is_alive():
                time.sleep(.25)
    except KeyboardInterrupt:
        pass
    finally:
        if "--no-hotkey" not in sys.argv:
            server.CAPTURE.hotkey.stop()
        httpd.shutdown()
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(serve())

#!/usr/bin/env python3
"""Start Chaucer.

    python run.py            desktop app (native window)
    python run.py --browser  same engine, in your web browser instead
"""
import sys

if __name__ == "__main__":
    if "--browser" in sys.argv:
        import threading
        import webbrowser

        import uvicorn

        from chaucer.config import PORT
        url = f"http://127.0.0.1:{PORT}"
        print(f"\n  Chaucer running at {url}\n")
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
        uvicorn.run("chaucer.app:app", host="127.0.0.1", port=PORT, log_level="warning")
    else:
        from chaucer.desktop import main
        main()

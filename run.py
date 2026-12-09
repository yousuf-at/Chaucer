#!/usr/bin/env python3
"""Start Chaucer: python run.py  →  opens http://127.0.0.1:8765"""
import threading
import webbrowser

import uvicorn

from chaucer.config import PORT

if __name__ == "__main__":
    url = f"http://127.0.0.1:{PORT}"
    print(f"\n  Chaucer running at {url}\n  (use 127.0.0.1, not localhost, so ChatGPT sign-in works)\n")
    threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    uvicorn.run("chaucer.app:app", host="127.0.0.1", port=PORT, log_level="warning")

"""Loopback HTTP test, no OpenAI connection or real token."""
import http.client
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

token = secrets.token_urlsafe(32)
env = dict(os.environ, GATEWAY_TOKEN=token)
env.pop("OPENAI_API_KEY", None)
with subprocess.Popen([sys.executable, "-m", "gunicorn", "--no-control-socket", "--bind",
                       "127.0.0.1:39761", "gateway:application"],
                      cwd=Path(__file__).resolve().parents[1] / "backend", env=env) as proc:
    try:
        time.sleep(1)
        assert proc.poll() is None
        for key, status in [("bad", 401), (token, 503)]:
            conn = http.client.HTTPConnection("127.0.0.1", 39761, timeout=3)
            conn.request("POST", "/check", b"{}", {"Authorization": "Bearer " + key})
            res = conn.getresponse()
            assert res.status == status
            assert key.encode() not in res.read()
            print(status, "OK")
            conn.close()
    finally:
        proc.terminate()

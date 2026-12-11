"""공용 감사·수집 로거 — data/audit.log (JSON lines)."""
import json
import pathlib
import time

ROOT = pathlib.Path(__file__).parent


def log(event, **kw):
    rec = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "event": event, **kw}
    (ROOT / "data").mkdir(exist_ok=True)
    with open(ROOT / "data/audit.log", "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")

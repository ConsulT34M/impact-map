"""팀 배포 ZIP 생성: 압축 풀기 → 설치.command 1회 → 엔진시작.command.

- .venv·uploads·exports·__pycache__·audit.log 제외
- 소스 체크리스트를 sources/로 동봉하고 config 경로를 상대화(이식성)
실행: .venv/bin/python make_dist.py
"""
import json
import pathlib
import shutil
import time
import zipfile

ROOT = pathlib.Path(__file__).parent
OUT = pathlib.Path.home() / "Downloads" / f"영향도_배포_{time.strftime('%Y%m%d')}.zip"
EXCL_DIR = {".venv", "uploads", "exports", "__pycache__", "_dist", ".git", ".pytest_cache", "reports"}
EXCL_FILE = {"audit.log", "make_dist.py", "lawwatch.local.json", "stars.json", ".DS_Store"}

stage = ROOT / "_dist" / "영향도"
if (ROOT / "_dist").exists():
    shutil.rmtree(ROOT / "_dist")
stage.mkdir(parents=True)

for item in ROOT.iterdir():
    if item.name in EXCL_DIR or item.name.startswith("_dist"):
        continue
    if item.is_dir():
        shutil.copytree(item, stage / item.name,
                        ignore=shutil.ignore_patterns("__pycache__", "audit.log"))
    elif item.name not in EXCL_FILE:
        shutil.copy2(item, stage / item.name)

# 소스 체크리스트 동봉 + 경로 상대화
cfg = json.loads((stage / "config.json").read_text())
(stage / "sources").mkdir(exist_ok=True)
for src in cfg["sources"]:
    wp = pathlib.Path(src["workbook"])
    if not wp.is_absolute():
        wp = ROOT / wp
    if wp.exists():
        shutil.copy2(wp, stage / "sources" / wp.name)
        src["workbook"] = f"sources/{wp.name}"
(stage / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2))
(stage / "data/audit.log").unlink(missing_ok=True)

with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted(stage.rglob("*")):
        z.write(f, f.relative_to(stage.parent))
shutil.rmtree(ROOT / "_dist")
print(f"배포 ZIP: {OUT} ({OUT.stat().st_size/1e6:.1f} MB)")

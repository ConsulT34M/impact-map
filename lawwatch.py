"""S3: 법제처 Open API(국가법령정보 공동활용)로 감시 대상 법령의 개정을 자동 감지.

사전 준비(1회, 무료): https://open.law.go.kr 회원가입 → OC(이메일 아이디) 발급
→ lawwatch.json 의 "oc" 에 기입. 이후:

  lawwatch.py            # 전체 감시 대상 확인, 변경 있으면 알림 + 종료코드 1 (cron용)

변경이 감지되면: 크롬으로 새 판본 PDF를 받고 `lawdiff.py diff <pdf> --law <법령명>` 으로
조문 단위 영향을 계산한다 (PDF 자동 다운로드는 붙이지 않음 — 기존 수집 관행 유지).
"""
import json
import pathlib
import re
import sys
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).parent
CFG_PATH = ROOT / "lawwatch.json"
STATE_PATH = ROOT / "data/lawwatch_state.json"
API = "https://www.law.go.kr/DRF/lawSearch.do"


def get_oc(cfg):
    """OC 키 해석 순서: 환경변수 LAW_OC → lawwatch.local.json(git 제외) → lawwatch.json."""
    import os
    if os.environ.get("LAW_OC"):
        return os.environ["LAW_OC"]
    local = ROOT / "lawwatch.local.json"
    if local.exists():
        oc = json.loads(local.read_text()).get("oc")
        if oc:
            return oc
    return cfg.get("oc", "")


def fetch(oc, target, name):
    """감시 지문을 반환.

    법령(law): target=eflaw(시행일자별 목록)로 '공포됐지만 미시행'인 예정본까지 포함 —
      현행 시행본 + 시행예정 전부의 (공포번호, 시행일자) 목록. 새 공포가 나오면 즉시 잡힌다
      (제21910호를 7개월간 못 볼 뻔한 사각지대 방지).
    행정규칙(admrul): 현행 1건(발령번호·발령일자·시행일자). 행정규칙은 보통 발령 즉시
      시행이라 이것으로 충분하나, 부칙 분할시행은 lawdiff/사람 몫.
    """
    import datetime
    today = datetime.date.today().strftime("%Y%m%d")
    api_target = "eflaw" if target == "law" else target
    q = urllib.parse.urlencode({"OC": oc, "target": api_target, "type": "JSON",
                                "query": name, "display": 50})
    with urllib.request.urlopen(f"{API}?{q}", timeout=20) as r:
        data = json.load(r)
    root = data.get("LawSearch") or data.get("AdmRulSearch") or {}
    rows = root.get("law") or root.get("admrul") or []
    if isinstance(rows, dict):
        rows = [rows]
    hits = [row for row in rows
            if (row.get("법령명한글") or row.get("행정규칙명") or "").strip().replace(" ", "")
            == name.replace(" ", "")]
    if not hits:
        return None
    if target != "law":
        row = hits[0]
        return {"공포번호": row.get("공포번호") or row.get("발령번호"),
                "공포일자": row.get("공포일자") or row.get("발령일자"),
                "시행일자": row.get("시행일자")}
    ents = sorted({f"제{r.get('공포번호')}호@시행{r.get('시행일자')}"
                   for r in hits if str(r.get("시행일자", ""))})
    current = max((str(r.get("시행일자")) for r in hits
                   if str(r.get("시행일자")) <= today), default="")
    return {"현행시행": current,
            "예정포함": sorted(e for e in ents if e.split("@시행")[1] >= current)}


def main():
    cfg = json.loads(CFG_PATH.read_text())
    cfg["oc"] = get_oc(cfg)
    if not cfg["oc"]:
        print("  (개정 감시 건너뜀 — 법제처 OC 키 미설정. README의 'OC 키 설정' 참고)")
        sys.exit(0)
    state = json.loads(STATE_PATH.read_text()) if STATE_PATH.exists() else {}
    star_laws = set()
    sp = ROOT / "data/stars.json"
    if sp.exists():                       # 맵에서 꽂은 책갈피(서버 동기화본) → 감시 강조
        alias = {"신용정보보호법": "신용정보법"}
        for sid in json.loads(sp.read_text()):
            law = re.sub(r"\(.*?\)$", "", sid.split("#")[0])
            star_laws.add(alias.get(law, law))
    liu_p = ROOT / "data/laws_in_use.json"
    if liu_p.exists():
        covered = {l.get("graph", l["name"]) for l in cfg["laws"]}
        liu = json.loads(liu_p.read_text())
        outside = [k for k, v in liu.items()
                   if k not in covered and v.get("kind") not in ("가이드", "제재라벨")]
        for k in outside:
            print(f"⚠ 감시 목록 밖(체크리스트 인용 중): {k} — lawwatch.json에 추가 권장")
    changed = []
    for law in cfg["laws"]:
        cur = fetch(cfg["oc"], law["target"], law["name"])
        if cur is None:
            print(f"⚠ 조회 실패(이름 불일치?): {law['name']}")
            continue
        starred = law.get("graph", law["name"]) in star_laws
        prev = state.get(law["name"])
        if prev and prev != cur:
            changed.append(law["name"])
            print(("★★ 변경 감지 [책갈피 법령!]" if starred else "★ 변경 감지")
                  + f": {law['name']} — {prev} → {cur}")
            print(f"  → 새 PDF 수령 후: lawdiff.py diff <pdf> --law {law.get('graph', law['name'])}")
        else:
            desc = (f"현행 {cur['현행시행']}, 추적 {', '.join(cur['예정포함'])}"
                    if "예정포함" in cur else f"{cur['시행일자']} / 제{cur['공포번호']}호")
            print(("  [책갈피] " if starred else "  ") + f"변화 없음: {law['name']} ({desc})")
        state[law["name"]] = cur
    STATE_PATH.parent.mkdir(exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=1))
    import auditlog
    auditlog.log("lawwatch", checked=len(cfg["laws"]), changed=changed, source="법제처 OpenAPI")
    sys.exit(1 if changed else 0)


if __name__ == "__main__":
    main()

"""체크리스트가 인용하는 법령의 조문 본문을 법제처 Open API에서 받아온다.

  lawfetch.py --auto          # data/laws_in_use.json 중 본문 소스가 없는 법령만 수집
  lawfetch.py <법령명> ...     # 지정 법령 수집(그래프 법령명 기준)

산출: data/lawtext/<법령명>.json — 툴팁 조문 본문의 폴백(통합본 md에 없는 법령용).
OC 키는 lawwatch.json의 것을 쓴다. 법령(law)→실패 시 행정규칙(admrul) 순으로 시도.
"""
import json
import pathlib
import re
import sys
import time
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).parent
OUT = ROOT / "data/lawtext"
SEARCH = "https://www.law.go.kr/DRF/lawSearch.do"
SERVICE = "https://www.law.go.kr/DRF/lawService.do"

# 그래프 법령명(시트 관행 포함) → 법제처 정식 명칭
ALIAS = {
    "개인정보보호법": "개인정보 보호법",
    "개인정보보호법 시행령": "개인정보 보호법 시행령",
    "안전성확보조치기준": "개인정보의 안전성 확보조치 기준",
    "표준개인정보보호지침": "표준 개인정보 보호지침",
    "신용정보법": "신용정보의 이용 및 보호에 관한 법률",
    "신용정보법 시행령": "신용정보의 이용 및 보호에 관한 법률 시행령",
    "신용정보보호법": "신용정보의 이용 및 보호에 관한 법률",
}
ART_LINE = re.compile(r"(?m)^\s*(제\d+조(?:의\d+)?)\(")


def get(url, params):
    q = urllib.parse.urlencode(params)
    with urllib.request.urlopen(f"{url}?{q}", timeout=30) as r:
        return json.load(r)


def find_id(oc, name):
    """정식 명칭 → (target, ID). 법령 먼저, 없으면 행정규칙."""
    for target in ("law", "admrul"):
        data = get(SEARCH, {"OC": oc, "target": target, "type": "JSON",
                            "query": name, "display": 30})
        root = data.get("LawSearch") or data.get("AdmRulSearch") or {}
        rows = root.get("law") or root.get("admrul") or []
        if isinstance(rows, dict):
            rows = [rows]
        for row in rows:
            nm = (row.get("법령명한글") or row.get("행정규칙명") or "").strip()
            if nm.replace(" ", "") == name.replace(" ", ""):
                # 본문 서비스는 법령=법령ID, 행정규칙=행정규칙'일련번호'를 받는다
                lid = row.get("법령ID") if target == "law" else row.get("행정규칙일련번호")
                return target, str(lid or row.get("법령일련번호") or row.get("행정규칙ID"))
    return None, None


def strings_under(node, out):
    if isinstance(node, str):
        out.append(node)
    elif isinstance(node, dict):
        for v in node.values():
            strings_under(v, out)
    elif isinstance(node, list):
        for v in node:
            strings_under(v, out)


def flatten(node, keys, out):
    """응답 트리에서 조문 텍스트 필드(문자열·리스트·중첩 어느 꼴이든)를 순서대로 긁는다."""
    if isinstance(node, dict):
        for k, v in node.items():
            if any(key in k for key in keys):
                strings_under(v, out)
            else:
                flatten(v, keys, out)
    elif isinstance(node, list):
        for v in node:
            flatten(v, keys, out)


def fetch_law(oc, graph_name):
    official = ALIAS.get(graph_name, graph_name)
    target, lid = find_id(oc, official)
    if not lid:
        return False, f"법제처에서 못 찾음: {official}"
    data = get(SERVICE, {"OC": oc, "target": target, "type": "JSON", "ID": lid})
    texts = []
    flatten(data, ("조문내용", "항내용", "호내용", "목내용"), texts)
    body = "\n".join(t.strip() for t in texts if t and t.strip())
    arts, ms = {}, list(ART_LINE.finditer(body))
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(body)
        arts.setdefault(m.group(1), body[m.start():end].strip())  # 부칙 재등장 조는 본문 우선
    if not arts:
        return False, f"조문 추출 실패({target}, ID {lid}) — 응답 구조 확인 필요"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{graph_name}.json").write_text(json.dumps(
        {"law": graph_name, "official": official, "target": target, "id": lid,
         "fetched": time.strftime("%Y-%m-%d %H:%M"), "articles": arts},
        ensure_ascii=False, indent=0))
    import auditlog
    auditlog.log("lawfetch", law=graph_name, official=official, target=target,
                 id=lid, articles=len(arts), source="법제처 OpenAPI")
    return True, f"{graph_name} ← {official} ({target}) 조문 {len(arts)}개 저장"


def covered(graph_name):
    """본문 소스가 이미 있나: 통합본 md가 커버하거나 lawtext 파일이 있으면 참."""
    if (OUT / f"{graph_name}.json").exists():
        return True
    try:
        import viz
        return graph_name in viz.MD_KEY and viz.MD.exists()
    except Exception:
        return False


def main():
    from lawwatch import get_oc
    oc = get_oc(json.loads((ROOT / "lawwatch.json").read_text()))
    if not oc:
        print("법령 수집 건너뜀 — OC 키 미설정(README 참고)")
        return
    args = sys.argv[1:]
    if args and args[0] == "--auto":
        in_use = json.loads((ROOT / "data/laws_in_use.json").read_text()) \
            if (ROOT / "data/laws_in_use.json").exists() else {}
        targets = [k for k in in_use if not covered(k)]
        if not targets:
            print("법령 수집: 대상 없음(전부 본문 소스 보유)")
            return
    else:
        targets = args
    for name in targets:
        try:
            ok, msg = fetch_law(oc, name)
        except Exception as e:
            ok, msg = False, f"{name} 수집 실패: {e}"
        print(("✓ " if ok else "✗ ") + msg)


if __name__ == "__main__":
    main()

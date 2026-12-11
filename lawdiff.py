"""S3: 법령 PDF 변경 감지 — 새 판본 PDF를 떨어뜨리면 조문 단위로 바뀐 곳을 찾아
그래프에 전파하고 영향 보고서를 만든다.

사용법:
  lawdiff.py init <pdf> --law <그래프 법령명>     # 기준 스냅샷 생성 (data/lawbase/<law>.json)
  lawdiff.py diff <새pdf> --law <그래프 법령명>    # 변경 조문 감지 → 영향 보고서 + 맵 재생성
  lawdiff.py diff <새pdf> --law ... --update      # 감지 후 기준 스냅샷도 교체

원리: 법제처 PDF는 줄바꿈·띄어쓰기가 불안정하므로(50자 글자단위 개행) 공백을 전부
제거한 문자열로 조문을 잘라 비교한다. 띄어쓰기 복원 없이도 '무엇이 바뀌었는가'는
공백 제거 비교만으로 확정된다. 결정적 처리 우선 원칙(제안서 §3.4) — LLM 미사용.
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).parent
BASE = ROOT / "data/lawbase"

HEAD = re.compile(r"제(\d+)조(?:의(\d+))?\(")
BUCHIK = re.compile(r"부칙[<(]")


def pdf_articles(pdf_path):
    """법제처 PDF → {조문번호: 공백제거 본문}. 조문목록(목차)·부칙·별표는 제외."""
    raw = subprocess.run(["pdftotext", "-layout", str(pdf_path), "-"],
                         capture_output=True, text=True, check=True).stdout
    lines = [l for l in raw.split("\n")
             if not ("법제처" in l and "국가법령정보센터" in l)]
    s = re.sub(r"\s+", "", "\n".join(lines))

    # 머리말 뒤 '제N조(' 자리를 전부 찾고, 번호가 뒤로 가는 지점에서 런을 끊는다.
    # 목차 런 → 본문 런 → (부칙 안 제1조) 순으로 나타나므로 '가장 긴 런'이 본문이다.
    marks = [(int(m.group(1)), int(m.group(2) or 0), m.start()) for m in HEAD.finditer(s)]
    runs, cur = [], []
    for mk in marks:
        if cur and (mk[0], mk[1]) <= (cur[-1][0], cur[-1][1]):
            runs.append(cur)
            cur = []
        cur.append(mk)
    if cur:
        runs.append(cur)
    if not runs:
        sys.exit(f"조문 머리말을 찾지 못함: {pdf_path}")
    # 목차 런과 본문 런은 조문 수가 같다 — 길이 동률이면 뒤에 오는(본문) 런을 고른다
    body = max(runs, key=lambda r: (len(r), r[0][2]))

    # 본문 구간의 끝: 마지막 조문 뒤 첫 '부칙<' (없으면 문서 끝)
    end = len(s)
    m = BUCHIK.search(s, body[-1][2])
    if m:
        end = m.start()

    arts = {}
    for i, (n, sub, pos) in enumerate(body):
        nxt = body[i + 1][2] if i + 1 < len(body) else end
        no = f"제{n}조" + (f"의{sub}" if sub else "")
        arts[no] = s[pos:nxt]
    return arts


def art_key(no):
    m = re.match(r"제(\d+)조(?:의((\d+)))?", no)
    return (int(m.group(1)), int(m.group(3) or 0))


def impact_summary(law, changed):
    """변경 조문 중 그래프에 있는 것의 4홉 전파 요약."""
    import engine
    g = engine.load()
    out = []
    for no in changed:
        aid = f"{law}#{no}"
        if aid not in g:
            out.append((no, None))
            continue
        controls = engine.rel_succ(g, aid, "근거")
        vendors, evidence, penalties = engine.downstream(g, controls)
        out.append((no, {"controls": [c.split(":")[1] for c in controls],
                         "vendors": sorted(v.split(":")[1] for v in vendors),
                         "evidence": len(evidence), "penalties": len(penalties)}))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["init", "diff"])
    ap.add_argument("pdf", type=pathlib.Path)
    ap.add_argument("--law", required=True, help="그래프 법령명 (예: 안전성확보조치기준)")
    ap.add_argument("--update", action="store_true", help="diff 후 기준 스냅샷 교체")
    a = ap.parse_args()

    arts = pdf_articles(a.pdf)
    BASE.mkdir(parents=True, exist_ok=True)
    snap_path = BASE / f"{a.law}.json"

    if a.cmd == "init":
        snap_path.write_text(json.dumps(
            {"source": a.pdf.name, "articles": arts}, ensure_ascii=False, indent=0))
        print(f"기준 스냅샷 저장: {snap_path.name} — 조문 {len(arts)}개 ({a.pdf.name})")
        return

    if not snap_path.exists():
        sys.exit(f"기준 스냅샷 없음 — 먼저 init: lawdiff.py init <구판본.pdf> --law {a.law}")
    base = json.loads(snap_path.read_text())
    old = base["articles"]

    changed = sorted((no for no in arts if no in old and arts[no] != old[no]), key=art_key)
    added = sorted((no for no in arts if no not in old), key=art_key)
    removed = sorted((no for no in old if no not in arts), key=art_key)

    L = [f"# 법령 변경 감지 보고서 — {a.law}", "",
         f"- 기준: {base['source']}", f"- 신판: {a.pdf.name}",
         f"- 조문 {len(old)} → {len(arts)} / 개정 {len(changed)} · 신설 {len(added)} · 삭제 {len(removed)}",
         "", "## 변경 조문 → 체크리스트 영향 (4홉 전파)"]
    hits = 0
    for no, info in impact_summary(a.law, changed + added):
        kind = "신설" if no in added else "개정"
        if info is None:
            L.append(f"- {no} ({kind}) — 그래프 내 인용 없음 → **영향 0** (재점검 불필요)")
        else:
            hits += 1
            L.append(f"- **{no} ({kind}) — 영향 있음**: 통제항목 {len(info['controls'])}개"
                     f" ({', '.join(info['controls'])}) / 수탁사 {', '.join(info['vendors'])}"
                     f" / 재확인 증적 {info['evidence']}종 / 노출 제재 {info['penalties']}건")
    for no in removed:
        L.append(f"- {no} (삭제) — 인용 중이면 근거 소멸 검토 필요")
    if not (changed or added or removed):
        L.append("- 변경 없음")

    import auditlog
    auditlog.log("lawdiff", law=a.law, source=a.pdf.name,
                 개정=len(changed), 신설=len(added), 삭제=len(removed), 영향=hits)
    (ROOT / "reports").mkdir(exist_ok=True)
    rp = ROOT / "reports" / f"lawdiff_{a.law}.md"
    rp.write_text("\n".join(L))
    print("\n".join(L))
    print(f"\n[저장] {rp}")

    if hits:
        import viz
        viz.main()
        print("[갱신] reports/impact_map.html")
    if a.update:
        snap_path.write_text(json.dumps(
            {"source": a.pdf.name, "articles": arts}, ensure_ascii=False, indent=0))
        print(f"[갱신] 기준 스냅샷 → {a.pdf.name}")


if __name__ == "__main__":
    main()

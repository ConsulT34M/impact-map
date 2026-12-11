"""S1: 체크리스트 xlsx(들) → graph.json (읽기 전용).

소스마다 **헤더 행을 읽어 열 배치를 자동 인식**한다 — v21.1(법령 N·O·P·R·S·T·U, 제재 AD)과
Q열 삭제판(법령 N~T, 제재 AC)처럼 레이아웃이 달라도 법령명이 헤더에 있으면 맞게 붙는다.
등록 안 된 법령 헤더(새 법)는 '미상'으로 수용하고 data/laws_in_use.json에 노출한다
— lawfetch.py가 이 목록을 보고 법제처에서 본문을 받아온다.

다중 소스: config.json의 sources[] 순서가 우선순위다. 같은 코드가 겹치면
내용 서명(sig) 동일=겹침(자동 병합) / 다름=충돌(우선순위 승, source_overrides.json으로 뒤집기).
전량 data/conflicts.json·data/unresolved.json에 노출한다(§5.1 원칙).
"""
import hashlib
import json
import pathlib
import re
import sys

import openpyxl
from openpyxl.cell.rich_text import CellRichText
from openpyxl.utils import get_column_letter

import cites

ROOT = pathlib.Path(__file__).parent
CFG = json.loads((ROOT / "config.json").read_text())
VENDORS = json.loads((ROOT / "vendors.json").read_text())
OVR_PATH = ROOT / "data/source_overrides.json"
ALIAS_PATH = ROOT / "data/aliases.json"       # {증적 표기: 대표 표기} — 사람이 승인한 병합만

EVIDENCE_NOTE = re.compile(r"^\*")
CODE_PAT = re.compile(r"^[A-Z]{2,3}-\d{2,4}$")

# 헤더 법령명(공백·괄호 제거) → (그래프 법령명, 종별)
LAW_CANON = {
    "개인정보보호법": ("개인정보보호법", "법률"),
    "개인정보보호법시행령": ("개인정보보호법 시행령", "시행령"),
    "개인정보의안전성확보조치기준": ("안전성확보조치기준", "고시"),
    "표준개인정보보호지침": ("표준개인정보보호지침", "고시"),
    "신용정보의이용및보호에관한법률": ("신용정보법", "법률"),
    "신용정보의이용및보호에관한법률시행령": ("신용정보법 시행령", "시행령"),
    "신용정보업감독규정": ("신용정보업감독규정", "고시"),
}
SKIP_LAW = {"개인정보의기술적관리적보호조치기준"}   # 2023-9-22 폐지 고시
# 가이드(법령 아님 — 항목 코드 체계) 헤더 → (그래프 기준명, 참조 파서)
GUIDE_CANON = {
    "금취분평": ("금취분평 2026", "금취분평"),
    "주통기": ("주통기 2026", "주통기"),
    "OWASP": ("OWASP 2025", "owasp"),
}
NOT_LAW_HEADERS = {"진단기준", "분류기준", "상세분류기준", "법률", "법률근거", "점검방법", "점검결과"}
LAWMETA = {v["law"]: v for v in CFG["law_columns"].values()}   # 알려진 법령의 efYd 레지스트리


def cell_text(v):
    """셀 값 → 텍스트. v21.1 수정표시 대응: 취소선(삭제 표시) 런은 버린다.

    평문 로드는 구문구+신문구를 이어 붙여 '삭제된 인용'이 유령 엣지가 된다
    — 실측: O열 제48조의2(2023-9-12 삭제 조문)가 취소선으로 남아 있었다.
    """
    if v is None:
        return ""
    if isinstance(v, CellRichText):
        parts = []
        for run in v:
            font = getattr(run, "font", None)
            if font is not None and font.strike:
                continue
            parts.append(str(getattr(run, "text", run)))
        return "".join(parts)
    return str(v)


def evidence_lines(text):
    evs, notes = [], []
    for raw in str(text).split("\n"):
        line = raw.strip().lstrip("'").strip()
        if not line:
            continue
        if EVIDENCE_NOTE.match(line):
            notes.append(line.lstrip("* ").strip())
            continue
        evs.append(line.lstrip("- ").strip())
    return evs, notes


def norm_h(t):
    return re.sub(r"\(.*?\)|\s+", "", str(t or ""))


def detect_layout(ws):
    """헤더 행(1~2단)을 찾아 열 역할을 자동 인식 — 법령 열과 가이드(금취분평·주통기·OWASP) 열 모두."""
    found = None
    for r in range(1, 13):
        h1 = {c: norm_h(cell_text(ws.cell(r, c).value)) for c in range(1, ws.max_column + 1)}
        h2 = {c: norm_h(cell_text(ws.cell(r + 1, c).value)) for c in range(1, ws.max_column + 1)}
        pool = set(h1.values()) | set(h2.values())
        if "점검항목" in h1.values() and (
                any(v in LAW_CANON or v in GUIDE_CANON for v in pool)):
            found = (r, h1, h2)
            break
    if not found:
        return None
    r, h1, h2 = found
    lay = {"header_row": r, "law_columns": {}, "columns": {}, "unknown_laws": [], "two_row": False}
    for c in h1:
        col = get_column_letter(c)
        for h in (h1[c], h2[c]):
            if not h or h in SKIP_LAW:
                continue
            is2 = h == h2[c] and h != h1[c]
            if h in LAW_CANON:
                law, kind = LAW_CANON[h]
                lay["law_columns"][col] = {"law": law, "kind": kind,
                                           "efYd": LAWMETA.get(law, {}).get("efYd", "")}
            elif h in GUIDE_CANON:
                gname, gref = GUIDE_CANON[h]
                lay["law_columns"][col] = {"law": gname, "kind": "가이드", "efYd": "", "ref": gref}
            elif "과징금" in h and "과태료" in h:
                lay["columns"]["penalty"] = col
            elif h in ("항목", "항목CODE"):
                lay["columns"]["code"] = col
            elif h == "영역":
                lay["columns"]["area"] = col
            elif h == "점검항목":
                lay["columns"]["item"] = col
            elif h == "관련증적":
                lay["columns"]["evidence"] = col
            elif h == "점검항목상세설명":
                lay.setdefault("extras", {})[col] = "상세 설명"
            elif h == "진단기준":
                lay.setdefault("extras", {})[col] = "진단 기준"
            elif h == "점검방법":
                lay.setdefault("extras", {})[col] = "점검 방법"
            elif h not in NOT_LAW_HEADERS and re.fullmatch(r".{2,30}(법|법률|시행령|시행규칙|규정|지침|기준|고시)", h):
                lay["law_columns"][col] = {"law": h, "kind": "미상", "efYd": ""}
                lay["unknown_laws"].append(h)
            else:
                continue
            if is2:
                lay["two_row"] = True
            break
    return lay


def detect_rows(ws, code_col, start):
    rows = []
    for r in range(start, ws.max_row + 1):
        if CODE_PAT.match(cell_text(ws[f"{code_col}{r}"].value).strip()):
            rows.append(r)
    return rows


def read_source(src, report):
    """소스 1개 → {코드: 레코드}. 레코드의 laws는 {열: {law,kind,efYd,text}}."""
    wb_path = pathlib.Path(src["workbook"])
    if not wb_path.is_absolute():
        wb_path = ROOT / wb_path          # 배포 패키지의 sources/ 상대 경로
    if not wb_path.exists():
        report.append(f"[{src['id']}] 파일 없음 — 건너뜀: {src['workbook']}")
        return {}
    wb = openpyxl.load_workbook(wb_path, rich_text=True)  # 저장 금지(읽기만)
    sheet = src.get("sheet") or CFG.get("sheet")
    ws = wb[sheet] if sheet in wb.sheetnames else wb[wb.sheetnames[-1]]
    lay = detect_layout(ws)
    if lay:
        col = {**{k: None for k in CFG["columns"]}, **lay["columns"]}
        col["code"] = col["code"] or CFG["columns"]["code"]
        col["item"] = col["item"] or CFG["columns"]["item"]
        law_cols = lay["law_columns"]
        pen_col = lay["columns"].get("penalty")        # 없으면 제재 열 없음(웹 체크리스트 등)
        start = lay["header_row"] + (2 if lay.get("two_row") else 1)
        report.append(f"[{src['id']}] 헤더 r{lay['header_row']} 자동 인식 — 법령 {len(law_cols)}열"
                      f"({', '.join(sorted(set(v['law'] for v in law_cols.values())))}), 제재 {pen_col}열"
                      + (f", 미등록 법령 {lay['unknown_laws']}" if lay["unknown_laws"] else ""))
    else:
        col, law_cols, pen_col, start = CFG["columns"], CFG["law_columns"], CFG["penalty_column"], 1
        report.append(f"[{src['id']}] 헤더 인식 실패 — config.json 전역 매핑 사용")
    extras_cols = lay.get("extras", {}) if lay else {}
    rows = src.get("rows") or detect_rows(ws, col["code"], start)
    out = {}
    for r in rows:
        code = cell_text(ws[f"{col['code']}{r}"].value).strip()
        if not CODE_PAT.match(code):
            continue
        laws = {c: {**meta, "text": cell_text(ws[f"{c}{r}"].value)} for c, meta in law_cols.items()}
        raw_area = cell_text(ws[f"{col['area']}{r}"].value).strip() if col.get("area") else ""
        ov = src.get("area_override")
        rec = {"source": src["id"], "row": r,
               "item": cell_text(ws[f"{col['item']}{r}"].value).strip(),
               "area": ov or raw_area, "subarea": raw_area if ov else "",
               "laws": laws,
               "ad": cell_text(ws[f"{pen_col}{r}"].value) if pen_col else "",
               "ev": cell_text(ws[f"{col['evidence']}{r}"].value) if col.get("evidence") else "",
               "extra": {lab: t for c2, lab in extras_cols.items()
                         if (t := cell_text(ws[f"{c2}{r}"].value).strip())}}
        payload = rec["item"] + "".join(
            laws[c]["text"] for c in sorted(laws, key=lambda c: laws[c]["law"])) + rec["ad"] + rec["ev"]
        rec["sig"] = hashlib.sha1(re.sub(r"\s+", "", payload).encode()).hexdigest()[:12]
        out[code] = rec
    return out


def guide_refs(text, ref):
    """가이드 매핑 셀 → 항목 코드 목록. 금취분평 '웹·앱 22'/'전금 4', 주통기 'WEB-07', OWASP 'A07'."""
    t = str(text)
    out = []
    if ref == "금취분평":
        for m in re.finditer(r"(전금|전자금융|웹[·ㆍ]?\s?앱)\s*(\d{1,2})", t):
            out.append(f"{'전금' if m.group(1).startswith('전') else '웹·앱'} {m.group(2)}")
    elif ref == "주통기":
        out += re.findall(r"[A-Z]{1,4}-\d{2}", t)
    else:
        out += [f"A{int(n):02d}" for n in re.findall(r"A\s?(\d{1,2})", t)]
    residue = t.strip()
    bad = [] if out or residue in ("", "-", "–", "해당없음") else [residue[:60]]
    return sorted(set(out)), bad


def merge_sources(sources, overrides, report):
    records, dups, conflicts = {}, [], {}
    for src in sources:
        if not src.get("enabled", True):
            continue
        for code, rec in read_source(src, report).items():
            if code not in records:
                records[code] = rec
                continue
            kept = records[code]
            if rec["sig"] == kept["sig"]:
                dups.append({"code": code, "sources": [kept["source"], rec["source"]]})
                continue
            c = conflicts.setdefault(code, {"code": code, "candidates": [
                {"source": kept["source"], "sig": kept["sig"], "item": kept["item"][:60]}]})
            c["candidates"].append({"source": rec["source"], "sig": rec["sig"], "item": rec["item"][:60]})
            if overrides.get(code) == rec["source"]:
                records[code] = rec
    for code, c in conflicts.items():
        c["kept"] = records[code]["source"]
        c["override"] = overrides.get(code)
    return records, dups, list(conflicts.values())


def main():
    import argparse
    ap = argparse.ArgumentParser(description="기본은 config.json의 sources 병합")
    ap.add_argument("--workbook", help="이 파일 하나만 임시로 파싱(소스 설정 무시)")
    ap.add_argument("--sheet")
    ap.add_argument("--rows", help="행 범위, 예: 41-45,73-76 (생략 시 코드 자동 탐지)")
    a = ap.parse_args()

    if a.workbook:
        rows = None
        if a.rows:
            rows = []
            for part in a.rows.split(","):
                lo, _, hi = part.partition("-")
                rows.extend(range(int(lo), int(hi or lo) + 1))
        sources = [{"id": "adhoc", "label": pathlib.Path(a.workbook).name,
                    "workbook": a.workbook, "sheet": a.sheet, "rows": rows, "enabled": True}]
    else:
        sources = CFG["sources"]

    overrides = json.loads(OVR_PATH.read_text()) if OVR_PATH.exists() else {}
    aliases = json.loads(ALIAS_PATH.read_text()) if ALIAS_PATH.exists() else {}
    report = []
    records, dups, conflicts = merge_sources(sources, overrides, report)

    nodes, edges, unresolved = {}, [], []
    laws_in_use = {}

    def add_node(nid, ntype, **attrs):
        if nid not in nodes:
            nodes[nid] = {"id": nid, "type": ntype, **attrs}
        return nodes[nid]

    for vid, v in VENDORS["vendors"].items():
        add_node(f"vendor:{vid}", "vendor", **v)

    for code, rec in sorted(records.items()):
        add_node(f"control:{code}", "control", row=rec["row"], item=rec["item"],
                 area=rec["area"], subarea=rec.get("subarea", ""), source=rec["source"],
                 extra=rec.get("extra", {}))

        for c, lc in rec["laws"].items():
            cell = lc["text"]
            if not cell.strip():
                continue
            law = lc["law"]
            laws_in_use.setdefault(law, {"kind": lc["kind"], "efYd": lc["efYd"],
                                         "known": lc["kind"] == "가이드" or norm_h(law) in LAW_CANON or law in LAWMETA})
            if lc["kind"] == "가이드":
                refs, bad = guide_refs(cell, lc.get("ref"))
                for b in bad:
                    unresolved.append({"code": code, "where": f"{c}열({law})", "line": b})
                for art in refs:
                    aid = f"{law}#{art}"
                    add_node(aid, "article", law=law, kind="가이드", efYd="", article=art, title="")
                    edges.append({"src": aid, "dst": f"control:{code}", "rel": "근거",
                                  "col": c, "paras": [], "items": []})
                continue
            cs, bad = cites.parse_cell(cell)
            for b in bad:
                unresolved.append({"code": code, "where": f"{c}열({law})", "line": b})
            for ct in cs:
                aid = f"{law}#{ct['article']}"
                add_node(aid, "article", law=law, kind=lc["kind"],
                         efYd=lc["efYd"], article=ct["article"], title=ct["title"])
                edges.append({"src": aid, "dst": f"control:{code}", "rel": "근거",
                              "col": c, "paras": ct["paras"], "items": ct["items"]})

        if rec["ad"].strip():
            pens, extra = cites.parse_penalty_cell(rec["ad"])
            for law_label, ct in pens:
                if not law_label:
                    unresolved.append({"code": code, "where": "제재열", "line": f"라벨 없는 조항 {ct['article']}"})
                    continue
                pid = f"{law_label}#{ct['article']}"
                add_node(pid, "penalty", law=law_label, article=ct["article"],
                         title=ct["title"], excerpt=ct["excerpt"])
                edges.append({"src": f"control:{code}", "dst": pid, "rel": "제재",
                              "paras": ct["paras"], "items": ct["items"]})
                laws_in_use.setdefault(law_label, {"kind": "제재라벨", "efYd": "", "known": True})
            for line in extra:
                if not line.startswith("※"):
                    unresolved.append({"code": code, "where": "제재열", "line": line})

        if rec["ev"]:
            evs, notes = evidence_lines(rec["ev"])
            for ev in evs:
                ev = aliases.get(ev, ev)          # 승인된 별칭 병합
                ekey = re.sub(r"\s+", "", ev)   # 띄어쓰기만 다른 같은 증적은 한 노드로
                add_node(f"evidence:{ekey}", "evidence", name=ev)
                edges.append({"src": f"evidence:{ekey}", "dst": f"control:{code}", "rel": "입증"})
            if notes:
                nodes[f"control:{code}"]["evidence_notes"] = notes

        for vid in VENDORS["apply"].get(code, []):
            edges.append({"src": f"control:{code}", "dst": f"vendor:{vid}", "rel": "적용"})

    out = {"nodes": list(nodes.values()), "edges": edges,
           "source": {"sources": [{"id": s["id"], "label": s.get("label", s["id"]),
                                   "enabled": s.get("enabled", True)} for s in sources]}}
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "data/graph.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    (ROOT / "data/unresolved.json").write_text(json.dumps(unresolved, ensure_ascii=False, indent=1))
    (ROOT / "data/conflicts.json").write_text(json.dumps(
        {"duplicates": dups, "conflicts": conflicts}, ensure_ascii=False, indent=1))
    (ROOT / "data/laws_in_use.json").write_text(json.dumps(laws_in_use, ensure_ascii=False, indent=1))

    # 유사-중복 후보(구두점·기호 차이만): 자동 병합은 않고 노출만 — 병합은 ⚙설정에서 승인
    byloose = {}
    for n in nodes.values():
        if n["type"] == "evidence":
            k = re.sub(r"[\s·,()\-/.·ㆍ*']+", "", n["name"])
            byloose.setdefault(k, []).append(n["name"])
    cands = [sorted(v) for v in byloose.values() if len(set(v)) > 1]
    (ROOT / "data/dup_candidates.json").write_text(json.dumps(cands, ensure_ascii=False, indent=1))
    if cands:
        print(f"  유사-중복 증적 후보 {len(cands)}묶음 — ⚙설정에서 병합 승인 가능")

    for line in report:
        print(line)
    by_type = {}
    for n in nodes.values():
        by_type[n["type"]] = by_type.get(n["type"], 0) + 1
    print(f"nodes {len(nodes)} {by_type} | edges {len(edges)} | unresolved {len(unresolved)}"
          f" | 겹침 {len(dups)} · 충돌 {len(conflicts)}")
    unknown = [k for k, v in laws_in_use.items() if not v["known"]]
    if unknown:
        print(f"  미등록 법령(수집 후보): {unknown}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

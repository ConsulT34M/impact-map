"""S7: graph.json + virtual_rules.json → 자급자족 HTML 영향도 맵 (reports/impact_map.html).

열 배치: 법령 조항 → 통제항목 → 증적 → 제재 (엔진 보고서의 1~4홉 순서).
수탁사는 노드 대신 통제항목 칩으로 표기(노드 2개에 엣지 14개를 그리면 소음만 늘어서).
가상(시행예정) 조항은 조항 열 하단에 점선으로 분리 표시.
"""
import json
import pathlib
import re
import time

ROOT = pathlib.Path(__file__).parent

# 조문 본문 출처: 통합본 md (없으면 본문 없이 생성)
MD = ROOT / "lawdata/개인정보_신용정보_법령_통합본.md"
if not MD.exists():   # 개발자 PC의 원본 위치 폴백
    MD = pathlib.Path.home() / "Downloads/국가법령정보센터/개인정보_신용정보_법령_통합본.md"
MD_KEY = {  # 그래프 법령명 → md 섹션 약칭
    "개인정보보호법": "개보법", "개인정보보호법 시행령": "개보법 시행령",
    "안전성확보조치기준": "안전성기준", "표준개인정보보호지침": "표준지침",
    "신용정보법": "신정법", "신용정보보호법": "신정법",
    "신용정보법 시행령": "신정법 시행령", "신용정보업감독규정": "신정감독규정",
    "개인정보보호법(27.3.9)": "개보법(27.7.1.)", "개인정보보호법(27.7.1)": "개보법(27.7.1.)",
    "안전성확보조치기준(27.1.1)": "안전성기준",
}
ART_LINE = re.compile(r"(?m)^(제\d+조(?:의\d+)?)\(")
BODY_MAX = 4000

# 현행 기준판 공포(발령)일 — 2026-12-10~11 법제처 조회로 검증한 값
PROMUL = {
    "개인정보보호법": "2026-03-10", "개인정보보호법 시행령": "2026-11-10",
    "신용정보법": "2026-03-10", "신용정보법 시행령": "2026-09-10",
    "신용정보보호법": "2026-03-10",
    "안전성확보조치기준": "2026-07-01", "표준개인정보보호지침": "2025-04-11",
    "신용정보업감독규정": "2026-10-23",
}


def load_bodies():
    """통합본 md → {약칭: {조문번호: 본문}} + {약칭: 섹션 머리글}(별표용)."""
    if not MD.exists():
        return {}, {}
    arts, heads = {}, {}
    for part in re.split(r"(?m)^# ", MD.read_text())[1:]:
        alias = part.split("—")[0].strip()
        body = part.split("\n## 부칙")[0]  # 부칙의 제1조(시행일)가 본문을 덮지 않게
        heads[alias] = body
        ms = list(ART_LINE.finditer(body))
        sec = {}
        for i, m in enumerate(ms):
            end = ms[i + 1].start() if i + 1 < len(ms) else len(body)
            sec[m.group(1)] = body[m.start():end].strip()
        arts[alias] = sec
    return arts, heads


MD_NOISE = re.compile(r"^\s*(#{1,6}\s|-{3,}\s*$)")


def clean_body(t):
    """md 유래 잔재 제거: 장·절 제목(## …)과 페이지 구분선(---)은 조문 본문이 아니다."""
    lines = [ln for ln in t.split("\n") if not MD_NOISE.match(ln)]
    out, prev_blank = [], False
    for ln in lines:                      # 빈 줄 연쇄 정리
        blank = not ln.strip()
        if blank and prev_blank:
            continue
        out.append(ln); prev_blank = blank
    return "\n".join(out).strip()


def clip(t):
    t = clean_body(t)
    return t if len(t) <= BODY_MAX else t[:BODY_MAX].rstrip() + " …(이하 생략)"

LAW_SHORT = {
    "개인정보보호법": "개보법", "개인정보보호법 시행령": "개보법 영",
    "안전성확보조치기준": "안전성기준", "표준개인정보보호지침": "표준지침",
    "신용정보법": "신정법", "신용정보법 시행령": "신정법 영",
    "신용정보업감독규정": "감독규정", "신용정보보호법": "신정법",
    "개인정보보호법(27.3.9)": "개보법 27.3.9", "개인정보보호법(27.7.1)": "개보법 27.7.1",
        "안전성확보조치기준(27.1.1)": "안전성기준 27.1.1",
    "금취분평 2026": "금취분평", "주통기 2026": "주통기", "OWASP 2025": "OWASP",
}


def short_law(law):
    return LAW_SHORT.get(law, law)


_LAWTEXT = {}
def lawtext_body(law, art):
    if law not in _LAWTEXT:
        f = ROOT / f"data/lawtext/{law}.json"
        _LAWTEXT[law] = json.loads(f.read_text())["articles"] if f.exists() else {}
    return _LAWTEXT[law].get(art)


def body_of(bodies, heads, law, art):
    alias = MD_KEY.get(law)
    if alias:
        if art.startswith("별표"):
            t = heads.get(f"{alias} {art}")
            if t:
                return clip(t.strip())
        else:
            t = bodies.get(alias, {}).get(art)
            if t:
                return clip(t)
    t = lawtext_body(law, art)   # 통합본 md에 없으면 법제처 수집본(lawfetch) 폴백
    return clip(t) if t else None


def build_feed():
    """개정 동향 피드(화우 HIGHLIGHTS 패턴) — 감시·변경 감지·감사 로그의 최근 상태."""
    feed = []
    st = ROOT / "data/lawwatch_state.json"
    if st.exists():
        n = len(json.loads(st.read_text()))
        ts = time.strftime("%Y-%m-%d %H:%M", time.localtime(st.stat().st_mtime))
        feed.append({"tag": "WATCH", "title": f"감시 법규 {n}종 — 변화 없음",
                     "sub": f"법제처 Open API · 최근 확인 {ts}"})
    diffs = sorted((ROOT / "reports").glob("lawdiff_*.md"),
                   key=lambda q: q.stat().st_mtime, reverse=True)
    if diffs:
        q = diffs[0]
        stat = next((l.strip("- ") for l in q.read_text().splitlines()
                     if "개정" in l and "신설" in l), "")
        feed.append({"tag": "DIFF", "title": f"{q.stem.replace('lawdiff_', '')} 변경 감지",
                     "sub": (stat + " · " if stat else "")
                            + time.strftime("%Y-%m-%d", time.localtime(q.stat().st_mtime))})
    al = ROOT / "data/audit.log"
    if al.exists():
        lines = al.read_text().strip().splitlines()
        last = json.loads(lines[-1])
        names = {"lawfetch": "법령 본문 수집", "lawwatch": "개정 감시 실행", "lawdiff": "조문 변경 감지",
                 "vendor_add": "수탁사 추가", "vendor_update": "수탁사 수정", "vendor_remove": "수탁사 삭제",
                 "export": "보고서 내보내기",
                 "upload": "파일 업로드", "resolve": "충돌 해소 적용", "resolve_undo": "충돌 적용 취소",
                 "stars": "책갈피 동기화", "autofetch_toggle": "법령 자동 수집 설정",
                 "source_toggle": "소스 사용 전환", "source_remove": "소스 삭제",
                 "source_up": "소스 순서 변경", "source_down": "소스 순서 변경"}
        feed.append({"tag": "AUDIT", "title": f"최근 활동 — {names.get(last['event'], last['event'])}",
                     "sub": f"{last['ts']} · 기록 {len(lines)}건"})
    return feed


def build_data():
    g = json.loads((ROOT / "data/graph.json").read_text())
    rules = json.loads((ROOT / "virtual_rules.json").read_text())
    bodies, heads = load_bodies()
    nodes, edges = [], []
    by_id = {n["id"]: n for n in g["nodes"]}

    # control → vendor 칩
    vendors_of = {}
    for e in g["edges"]:
        if e["rel"] == "적용":
            vendors_of.setdefault(e["src"], []).append(e["dst"].split(":")[1])

    for n in g["nodes"]:
        t = n["type"]
        if t == "vendor":
            continue
        if t == "article":
            law, art = n["id"].split("#")
            full = f"{law} {art}"
            if n.get("title"):
                full += f" ({n['title']})"
            prom = PROMUL.get(law, "")
            if n.get("efYd"):
                full += f" · 시행 {n['efYd']}"
                if prom:
                    full += f" (공포 {prom})"
            nodes.append({"id": n["id"], "col": 0, "label": f"{short_law(law)} {art}",
                          "efYd": n.get("efYd", ""), "promul": prom,
                          "full": full, "body": body_of(bodies, heads, law, art)})
        elif t == "control":
            code = n["id"].split(":")[1]
            nodes.append({"id": n["id"], "col": 1, "label": code, "sub": n.get("item", ""),
                          "area": n.get("area", ""), "sub2": n.get("subarea", ""),
                          "chips": sorted(set(vendors_of.get(n["id"], []))),
                          "full": f"{code} — {n.get('item', '')}"})
        elif t == "evidence":
            codes = sorted(e["dst"].split(":")[1] for e in g["edges"]
                           if e["rel"] == "입증" and e["src"] == n["id"])
            nodes.append({"id": n["id"], "col": 2, "label": n["name"], "full": n["name"],
                          "sub": f"요구 항목 {len(codes)}개 — " + ", ".join(codes[:10])
                                 + (" 외" if len(codes) > 10 else "")})
        elif t == "penalty":
            law, art = n["id"].split("#")
            nodes.append({"id": n["id"], "col": 3, "label": f"{short_law(law)} {art}",
                          "full": f"{law} {art} ({n.get('title', '')})",
                          "body": body_of(bodies, heads, law, art)})

    for e in g["edges"]:
        if e["rel"] == "근거":
            edges.append({"s": e["src"], "t": e["dst"], "rel": "근거",
                          "paras": e.get("paras", []), "items": e.get("items", [])})
        elif e["rel"] == "입증":  # evidence→control을 화면에선 control→evidence로
            edges.append({"s": e["dst"], "t": e["src"], "rel": "입증"})
        elif e["rel"] == "제재":
            edges.append({"s": e["src"], "t": e["dst"], "rel": "제재",
                          "paras": e.get("paras", []), "items": e.get("items", [])})

    # 가상(시행예정) 조항
    vendor_tags = {vid: set(v.get("tags", [])) for vid, v in
                   json.loads((ROOT / "vendors.json").read_text())["vendors"].items()}
    apply_map = json.loads((ROOT / "vendors.json").read_text())["apply"]
    for art in rules["articles"]:
        hit_vendors = [vid for vid, tags in vendor_tags.items()
                       if "*" in art["vendor_tags"] or set(art["vendor_tags"]) & tags]
        law, no = art["id"].split("#")
        nodes.append({"id": art["id"], "col": 0, "virtual": True,
                      "label": f"{short_law(law)} {no}",
                      "efYd": art["efYd"], "promul": art.get("공포", ""),
                      "body": body_of(bodies, heads, law, no),
                      "full": f"{art['title']} · 시행 {art['efYd']}"
                              + (f" (공포 {art['공포']})" if art.get("공포") else "")
                              + ("" if hit_vendors else " · 수탁사 비해당"),
                      "cands": art["new_check_candidates"], "efYd": art["efYd"],
                      "na": not hit_vendors})
        seen = set()
        for vid in hit_vendors:
            for code, vlist in apply_map.items():
                if vid in vlist and code not in seen:
                    seen.add(code)
                    edges.append({"s": art["id"], "t": f"control:{code}", "rel": "가상"})

    scenarios = [
        {"label": "개보법 제29조 개정", "target": "개인정보보호법#제29조"},
        {"label": "안전성기준 제8조 개정", "target": "안전성확보조치기준#제8조"},
        # 시행일이 다르면 다른 사건 — 날짜별 시나리오로 분리
        *[{"label": f"시행 {ef} · {rules.get('scenario_names', {}).get(ef, '시행예정')}",
           "target": f"@virtual:{ef}"}
          for ef in sorted({a["efYd"] for a in rules["articles"]})],
        {"divider": "운영 이벤트 · 역방향 추적"},
        {"label": "증적 만료: 네트워크 구성도", "target": "evidence:네트워크 구성도(방화벽, IPS, 웹방화벽, UTM 등이 표기된 세부 구성도)"},
    ]
    dedup, by_key = [], {}
    for e in edges:
        k = (e["s"], e["t"], e["rel"])
        if k in by_key:  # 같은 엣지가 여러 번이면 인용 항·호는 합집합
            prev = by_key[k]
            for f in ("paras", "items"):
                if e.get(f):
                    prev[f] = sorted(set(prev.get(f, [])) | set(e[f]))
            continue
        by_key[k] = e
        dedup.append(e)
    conf_path = ROOT / "data/conflicts.json"
    conf = json.loads(conf_path.read_text()) if conf_path.exists() else {"duplicates": [], "conflicts": []}
    watch = 0
    lw = ROOT / "lawwatch.json"
    if lw.exists():
        watch = len(json.loads(lw.read_text()).get("laws", []))
    vends = []
    for n in g["nodes"]:
        if n["type"] == "vendor":
            vid = n["id"].split(":")[1]
            applied = sum(1 for c in g["nodes"]
                          if c["type"] == "control" and vid in vendors_of.get(c["id"], []))
            vends.append({"id": vid, "name": n.get("name", vid),
                          "services": n.get("services", []), "applied": applied})
    unmapped = sum(1 for c in g["nodes"] if c["type"] == "control" and not vendors_of.get(c["id"]))
    return {"nodes": nodes, "edges": dedup, "scenarios": scenarios,
            "meta": {"sources": g["source"]["sources"],
                     "duplicates": len(conf["duplicates"]), "conflicts": conf["conflicts"],
                     "watch": watch, "asof": time.strftime("%Y-%m-%d"),
                     "extra_cols": sorted({k for n in g["nodes"] if n["type"] == "control"
                                           for k in (n.get("extra") or {})}),
                     "vendors": vends, "unmapped": unmapped},
            "feed": build_feed(),
            "src": " + ".join(s["label"] for s in g["source"]["sources"] if s.get("enabled", True))}


def main():
    data = build_data()
    html = (ROOT / "viz_template.html").read_text().replace(
        "__DATA__", json.dumps(data, ensure_ascii=False))
    out = ROOT / "reports/impact_map.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(html)
    print(f"{out} ({out.stat().st_size:,}B, nodes {len(data['nodes'])}, edges {len(data['edges'])})")


if __name__ == "__main__":
    main()

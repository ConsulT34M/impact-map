"""S2: 영향도 전파 엔진 — graph.json 위에서 순방향·역방향·가상 노드 질의.

사용법:
  engine.py stats                  그래프 요약
  engine.py find <검색어>          노드 검색
  engine.py impact <조항 검색어>   순방향: 조항 개정 → 통제항목 → 수탁사 → 증적 → 제재
  engine.py expire <증적 검색어>   역방향: 증적 만료 → 무효화 항목 → 노출 제재
  engine.py virtual                가상 노드: virtual_rules.json 투입 후 전파 (기준 불확정)

보고서는 reports/ 아래 markdown으로도 저장된다.
"""
import json
import pathlib
import sys
from collections import defaultdict

import networkx as nx

ROOT = pathlib.Path(__file__).parent


def load():
    data = json.loads((ROOT / "data/graph.json").read_text())
    g = nx.MultiDiGraph()
    for n in data["nodes"]:
        g.add_node(n["id"], **n)
    for e in data["edges"]:
        g.add_edge(e["src"], e["dst"], rel=e["rel"], **{k: v for k, v in e.items()
                                                        if k not in ("src", "dst", "rel")})
    return g


def rel_succ(g, nid, rel):
    return sorted({v for _, v, d in g.out_edges(nid, data=True) if d["rel"] == rel})


def rel_pred(g, nid, rel):
    return sorted({u for u, _, d in g.in_edges(nid, data=True) if d["rel"] == rel})


def find_nodes(g, query, types=None):
    q = query.replace(" ", "")
    out = []
    for nid, d in g.nodes(data=True):
        if types and d["type"] not in types:
            continue
        hay = (nid + d.get("title", "") + d.get("name", "") + d.get("item", "")).replace(" ", "")
        if q in hay:
            out.append(nid)
    return sorted(out)


def control_label(g, cid):
    d = g.nodes[cid]
    return f"{cid.split(':')[1]} — {d.get('item', '')}"


def downstream(g, controls, vendor_filter=None):
    """통제항목 집합 → 수탁사 / 증적 / 제재. vendor_filter가 있으면 그 수탁사만 집계."""
    vendors, evidence, penalties = defaultdict(list), defaultdict(list), defaultdict(list)
    for c in controls:
        code = c.split(":")[1]
        for v in rel_succ(g, c, "적용"):
            if vendor_filter is not None and v not in vendor_filter:
                continue
            vendors[v].append(code)
        for e in rel_pred(g, c, "입증"):
            evidence[e].append(code)
        for p in rel_succ(g, c, "제재"):
            penalties[p].append(code)
    return vendors, evidence, penalties


def render(title, trigger_lines, controls_part, g, controls, warn=None, vendor_filter=None):
    L = [f"# 재점검 범위 보고서 — {title}", ""]
    if warn:
        L += [f"> ⚠️ {warn}", ""]
    L += ["## 트리거"] + [f"- {t}" for t in trigger_lines] + [""]
    L += controls_part
    vendors, evidence, penalties = downstream(g, controls, vendor_filter)
    L += ["", f"## 2홉 — 영향 수탁사 ({len(vendors)}곳)"]
    for v, codes in sorted(vendors.items()):
        d = g.nodes[v]
        L.append(f"- **{v.split(':')[1]}** ({d.get('name', '')}) ← {', '.join(sorted(set(codes)))}")
    L += ["", f"## 3홉 — 재확인 대상 증적 ({len(evidence)}종)"]
    for e, codes in sorted(evidence.items()):
        L.append(f"- {g.nodes[e]['name']} ← {', '.join(sorted(set(codes)))}")
    L += ["", f"## 4홉 — 노출 제재 ({len(penalties)}건)"]
    for p, codes in sorted(penalties.items()):
        d = g.nodes[p]
        L.append(f"- **{p}** ({d.get('title', '')}) ← {', '.join(sorted(set(codes)))}")
    return "\n".join(L)


def save(name, text):
    (ROOT / "reports").mkdir(exist_ok=True)
    path = ROOT / "reports" / f"{name}.md"
    path.write_text(text)
    return path


def cmd_impact(g, query):
    arts = find_nodes(g, query, types={"article"})
    if not arts:
        print(f"조항 노드를 찾지 못함: {query}")
        return 1
    controls = sorted({c for a in arts for c in rel_succ(g, a, "근거")})
    part = [f"## 1홉 — 영향 통제항목 ({len(controls)}개)"]
    for c in controls:
        basis = sorted({u.split("#")[0] for u in rel_pred(g, c, "근거") if u in arts})
        part.append(f"- **{control_label(g, c)}**  ⟵ {', '.join(basis)}")
    trig = [f"{a} ({g.nodes[a].get('title', '')}) 개정 가정" for a in arts]
    text = render(f"{query} 개정", trig, part, g, controls)
    print(text)
    print(f"\n[저장] {save('impact_' + query.replace('#', '_').replace(' ', ''), text)}")
    return 0


def cmd_expire(g, query):
    evs = find_nodes(g, query, types={"evidence"})
    if not evs:
        print(f"증적 노드를 찾지 못함: {query}")
        return 1
    controls = sorted({c for e in evs for c in rel_succ(g, e, "입증")})
    part = [f"## 1홉 — 입증력 상실로 무효화되는 통제항목 ({len(controls)}개)"]
    part += [f"- **{control_label(g, c)}**" for c in controls]
    trig = [f"증적 만료 가정: {g.nodes[e]['name']}" for e in evs]
    text = render(f"증적 만료 '{query}'", trig, part, g, controls)
    print(text)
    print(f"\n[저장] {save('expire_' + query.replace(' ', ''), text)}")
    return 0


def cmd_virtual(g):
    rules = json.loads((ROOT / "virtual_rules.json").read_text())
    affected_vendors = {}
    for nid, d in list(g.nodes(data=True)):
        if d["type"] != "vendor":
            continue
        for art in rules["articles"]:
            if "*" in art["vendor_tags"] or set(art["vendor_tags"]) & set(d.get("tags", [])):
                affected_vendors.setdefault(nid, []).append(art)
    controls = sorted({c for v in affected_vendors for c in rel_pred(g, v, "적용")})
    vfilter = set(affected_vendors)
    part = [f"## 1홉 — 재검토 대상 기존 통제항목 ({len(controls)}개)",
            "(가상 조항이 적용되는 수탁사에 걸린 항목 — 특례 발동 시 근거·범위 재검토)"]
    part += [f"- {control_label(g, c)}" for c in controls]
    part += ["", "## 신규 점검항목 후보 (기준 불확정 — 하위 법령 대기)"]
    for art in rules["articles"]:
        part.append(f"- **{art['id']}** ({art['title']}, 시행 {art['efYd']})")
        for c in art["new_check_candidates"]:
            part.append(f"    - [ ] {c}")
    trig = [f"가상 투입: {a['id']} ({a['title']})" for a in rules["articles"]]
    text = render(rules["label"], trig, part, g, controls, warn=rules["_note"], vendor_filter=vfilter)
    print(text)
    print(f"\n[저장] {save('virtual_ai특례', text)}")
    return 0


def main(argv):
    g = load()
    cmd = argv[0] if argv else "stats"
    if cmd == "stats":
        t = defaultdict(int)
        for _, d in g.nodes(data=True):
            t[d["type"]] += 1
        r = defaultdict(int)
        for _, _, d in g.edges(data=True):
            r[d["rel"]] += 1
        print("nodes:", dict(t), "\nedges:", dict(r))
        return 0
    if cmd == "find":
        for nid in find_nodes(g, argv[1]):
            print(f"  [{g.nodes[nid]['type']}] {nid} {g.nodes[nid].get('title', g.nodes[nid].get('name', g.nodes[nid].get('item', '')))}")
        return 0
    if cmd == "impact":
        return cmd_impact(g, argv[1])
    if cmd == "expire":
        return cmd_expire(g, argv[1])
    if cmd == "virtual":
        return cmd_virtual(g)
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

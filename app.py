"""로컬 서버 모드 — 영향도 맵에 드래그&드롭 입력을 붙인다.

  .venv/bin/python app.py   →  http://127.0.0.1:8456 (브라우저 자동 오픈, 중지: Ctrl+C)

받는 것:
  체크리스트(.xlsx)      → parse.py로 재파싱(열 배치는 config.json 기준) + config의 기준 파일 교체
  법령 PDF              → lawdiff.py로 조문 변경 감지 + 기준 스냅샷 갱신
  사내규정·증빙 PDF      → sha256 해시·메타데이터만 등록(data/evidence_registry.json).
                           원본은 uploads/에 로컬 보관 — 외부 전송 없음(제안서 3티어 원칙)

127.0.0.1에만 바인딩한다(외부 접속 불가).
"""
import hashlib
import io
import json
import pathlib
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser

from flask import Flask, jsonify, request, send_file

ROOT = pathlib.Path(__file__).parent
PY = pathlib.Path(sys.executable)
UPLOADS = ROOT / "uploads"
PORT = 8456

app = Flask(__name__)


def audit(event, **kw):
    """감사 로그(§3.4 ⑤): 누가/언제 무엇을 바꿨는지 추적 — data/audit.log (JSON lines)."""
    rec = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "event": event, **kw}
    (ROOT / "data").mkdir(exist_ok=True)
    with open(ROOT / "data/audit.log", "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def run(*args):
    r = subprocess.run([str(PY), *args], cwd=ROOT, capture_output=True, text=True)
    return r.returncode == 0, (r.stdout + r.stderr).strip()


@app.get("/")
def index():
    return send_file(ROOT / "reports/impact_map.html")


@app.get("/api/ping")
def ping():
    return {"ok": True}


CHROME = next((c for c in (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
) if pathlib.Path(c).exists()), None) or shutil.which("google-chrome") or shutil.which("chromium") or ""

EXPORTS = ROOT / "exports"


CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"


def law_excerpt(body, paras, items):
    """조문 전문에서 인용된 항·호만 발췌(연속줄 유지) — 맵 툴팁과 같은 규칙."""
    if not body or (not paras and not items):
        return body or ""
    out, keep = [], True
    cur_para = None
    for i, ln in enumerate(body.split("\n")):
        st = ln.strip()
        if i == 0:                                   # 머리말은 항상
            out.append(ln); continue
        if st and st[0] in CIRCLED:
            cur_para = st[0]
            keep = (not paras) or (cur_para in paras)
            if keep and items:
                out.append(ln)                        # 항 머리문장
                keep_item = False                     # 호는 아래에서 선별
                keep = ("ITEM", keep_item)
            elif keep:
                out.append(ln)
            continue
        m = __import__("re").match(r"\s*(\d+)\.", st)
        para_ok = (not paras) or (cur_para in paras) or (cur_para is None and not paras)
        if isinstance(keep, tuple) or (cur_para is None and items):
            # 호 선별 모드(항 인용됨+호 특정, 또는 항 없는 조문)
            if m:
                sel = m.group(1) in items
                keep = ("ITEM", sel) if cur_para else ("ITEM", sel)
                if sel:
                    out.append(ln)
            elif (isinstance(keep, tuple) and keep[1]):
                out.append(ln)                        # 인용 호의 연속줄
            continue
        if keep and para_ok:
            out.append(ln)
    return "\n".join(out).rstrip()


def enrich_export(d):
    """클라이언트 페이로드(codes·articles·options)를 그래프·법령 본문으로 보강."""
    g = json.loads((ROOT / "data/graph.json").read_text())
    cmap = {n["id"].split(":")[1]: n for n in g["nodes"] if n["type"] == "control"}
    vend = {}
    for e in g["edges"]:
        if e["rel"] == "적용":
            vend.setdefault(e["src"].split(":")[1], []).append(e["dst"].split(":")[1])
    opt = d.get("options") or {}
    d["_opt"] = {"controls": opt.get("controls", True), "evidence": opt.get("evidence", True),
                 "penalties": opt.get("penalties", True), "laws": opt.get("laws", True),
                 "extras": opt.get("extras", [])}
    evname = {n["id"]: n.get("name", "") for n in g["nodes"] if n["type"] == "evidence"}
    artn = {n["id"]: n for n in g["nodes"] if n["type"] == "article"}
    penn = {n["id"]: n for n in g["nodes"] if n["type"] == "penalty"}
    ev_by, art_by, pen_by = {}, {}, {}
    for e in g["edges"]:
        if e["rel"] == "입증":
            ev_by.setdefault(e["dst"], []).append(evname.get(e["src"], ""))
        elif e["rel"] == "근거":
            art_by.setdefault(e["dst"], []).append(e)
        elif e["rel"] == "제재":
            pen_by.setdefault(e["src"], []).append(e["dst"])
    bodies = heads = None
    if d["_opt"]["laws"]:
        import viz
        bodies, heads = viz.load_bodies()
    rows = []
    for c in d.get("codes", []):
        cid = f"control:{c}"
        n = cmap.get(c, {})
        arts = {}
        if d["_opt"]["laws"]:
            import viz
            for e in sorted(art_by.get(cid, []), key=lambda x: x["src"]):
                an = artn.get(e["src"])
                if not an:
                    continue
                law = an["law"]
                head = an["article"] + (f"({an['title']})" if an.get("title") else "")
                body = viz.body_of(bodies, heads, law, an["article"]) or ""
                ex = law_excerpt(body, set(e.get("paras") or []), set(e.get("items") or []))
                arts.setdefault(law, []).append(ex if ex.startswith(an["article"]) else
                                                (head + ("\n" + ex if ex else "")))
        rows.append({"code": c, "item": n.get("item", ""), "area": n.get("area", ""),
                     "chips": sorted(set(vend.get(c, []))), "extra": n.get("extra") or {},
                     "evid": sorted(set(ev_by.get(cid, []))),
                     "arts": arts,
                     "pens": sorted({f"{penn[p0]['law']} {penn[p0]['article']}({penn[p0].get('title','')})"
                                     for p0 in pen_by.get(cid, []) if p0 in penn})})
    d["controls"] = rows
    d["_laws_present"] = sorted({law for r in rows for law in r["arts"]})
    laws = []
    if d["_opt"]["laws"]:
        import viz
        bodies, heads = viz.load_bodies()
        for a in d.get("articles", []):
            law, art = a["id"].split("#", 1)
            body = viz.body_of(bodies, heads, law, art) or ""
            laws.append({"title": a.get("full", a["id"]), "body": body})
    d["_laws"] = laws
    return d


def _extra_lines(c, extras):
    return [(lab, c["extra"][lab]) for lab in extras if c["extra"].get(lab)]


def export_xlsx(d):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    opt = d["_opt"]; extras = opt["extras"]; laws = d["_laws_present"]
    wb = Workbook(); ws = wb.active; ws.title = "재점검 범위"
    heads = ["NO", "항목\nCODE", "영역", "점검항목", *extras]
    if opt["evidence"]:
        heads.append("요구 증적")
    heads.append("적용 수탁사")
    if opt["laws"]:
        heads += laws
    if opt["penalties"]:
        heads.append("노출 제재")
    ws.append(heads)
    for i, c in enumerate(d["controls"], 1):
        row = [i, c["code"], c.get("area", ""), c["item"],
               *[c["extra"].get(lab, "") for lab in extras]]
        if opt["evidence"]:
            row.append("\n".join(f"- {e}" for e in c["evid"]))
        row.append(", ".join(c["chips"]))
        if opt["laws"]:
            row += ["\n\n".join(c["arts"].get(law, []))[:30000] for law in laws]
        if opt["penalties"]:
            row.append("\n".join(c["pens"]))
        ws.append(row)
    # 체크리스트풍 서식: 헤더 음영·굵게, 전체 줄바꿈, 열 너비, 틀 고정
    paper = PatternFill("solid", fgColor="F4EFE3")
    for cell in ws[1]:
        cell.font = Font(bold=True); cell.fill = paper
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    for r0 in ws.iter_rows(min_row=2):
        for cell in r0:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    from openpyxl.utils import get_column_letter
    widths = [5, 10, 12, 42, *[36] * len(extras)]
    if opt["evidence"]:
        widths.append(38)
    widths.append(13)
    if opt["laws"]:
        widths += [60] * len(laws)
    if opt["penalties"]:
        widths.append(30)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "C2"
    ws.append([]); ws.append(["", f"영향도 影響圖 · {d['label']} · 기준일 {d.get('asof', '')}"])
    buf = io.BytesIO(); wb.save(buf); buf.seek(0)
    return buf, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def export_docx(d):
    from docx import Document
    doc = Document()
    doc.add_heading(f"재점검 범위 — {d['label']}", 1)
    doc.add_paragraph(f"기준일 {d.get('asof', '')} · ConsulT34M 영향도엔진")
    opt = d["_opt"]
    if opt["controls"]:
        doc.add_heading(f"영향 통제항목 {len(d['controls'])}개", 2)
        for c in d["controls"]:
            t = f"{c['code']} — {c['item']}"
            if c.get("chips"):
                t += f" (수탁사: {', '.join(c['chips'])})"
            doc.add_paragraph(t, style="List Bullet")
            for lab, v in _extra_lines(c, opt["extras"]):
                doc.add_paragraph(f"{lab}: {v}", style="List Bullet 2")
    if opt["evidence"]:
        doc.add_heading(f"재확인 증적 {len(d['evidence'])}종", 2)
        for e in d["evidence"]:
            doc.add_paragraph(e, style="List Bullet")
    if opt["penalties"]:
        doc.add_heading(f"노출 제재 {len(d['penalties'])}건", 2)
        for e in d["penalties"]:
            doc.add_paragraph(e, style="List Bullet")
    if opt["laws"] and d["_laws"]:
        doc.add_heading(f"법조문 원문 {len(d['_laws'])}건", 2)
        for L in d["_laws"]:
            doc.add_heading(L["title"], 3)
            doc.add_paragraph(L["body"])
    buf = io.BytesIO(); doc.save(buf); buf.seek(0)
    return buf, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def export_pdf(d):
    if not CHROME:
        raise RuntimeError("Chrome 미발견 — PDF 생성 불가")
    def li(xs):
        return "".join(f"<li>{x}</li>" for x in xs)
    opt = d["_opt"]
    def esc(t):
        return str(t).replace("&", "&amp;").replace("<", "&lt;")
    def rowx(c):
        ex = "".join(f"<div class='ex'><b>{esc(lab)}</b> {esc(v)}</div>"
                     for lab, v in _extra_lines(c, opt["extras"]))
        return (f"<tr><td class='c'>{c['code']}</td><td>{esc(c['item'])}{ex}</td>"
                f"<td>{esc(c.get('area', ''))}</td><td class='c'>{', '.join(c.get('chips', []))}</td></tr>")
    rows = "".join(rowx(c) for c in d["controls"])
    html = f"""<!doctype html><meta charset="utf-8"><style>
  @page{{margin:18mm 15mm}}
  body{{font-family:'Apple SD Gothic Neo','Malgun Gothic',sans-serif;color:#1E2433;font-size:11px;line-height:1.55}}
  h1{{font-size:19px;border-bottom:2px solid #C9A961;padding-bottom:6px;color:#1F3864}}
  h2{{font-size:13px;color:#1F3864;margin:16px 0 6px}}
  .meta{{color:#6E6656;font-size:10px}}
  table{{border-collapse:collapse;width:100%}}
  td,th{{border:1px solid #D9CFBB;padding:3px 7px;vertical-align:top}}
  th{{background:#F4EFE3;text-align:left}}
  .c{{font-family:Menlo,monospace;font-size:10px;white-space:nowrap}}
  .ex{{margin-top:3px;padding:3px 6px;background:#F7F3E9;font-size:10px;white-space:pre-wrap}}
  .law{{white-space:pre-wrap;border:1px solid #D9CFBB;border-left:3px solid #C9A961;
        padding:6px 9px;margin:6px 0;font-size:10px}}
  ul{{margin:4px 0;padding-left:18px}}</style>
  <h1>재점검 범위 — {d['label']}</h1>
  <p class="meta">기준일 {d.get('asof', '')} · ConsulT34M 영향도엔진 · 본 문서는 교육용 산출물로 법률 자문이 아닙니다.</p>
  {f"<h2>영향 통제항목 {len(d['controls'])}개</h2><table><tr><th>코드</th><th>점검항목</th><th>영역</th><th>수탁사</th></tr>{rows}</table>" if opt["controls"] else ""}
  {f"<h2>재확인 증적 {len(d['evidence'])}종</h2><ul>{li(d['evidence'])}</ul>" if opt["evidence"] else ""}
  {f"<h2>노출 제재 {len(d['penalties'])}건</h2><ul>{li(d['penalties'])}</ul>" if opt["penalties"] else ""}
  {"<h2>법조문 원문 " + str(len(d["_laws"])) + "건</h2>" + "".join(f"<h3>{esc(L['title'])}</h3><div class='law'>{esc(L['body'])}</div>" for L in d["_laws"]) if opt["laws"] and d["_laws"] else ""}"""
    EXPORTS.mkdir(exist_ok=True)
    src = EXPORTS / f"_tmp_{time.time_ns()}.html"
    out = EXPORTS / f"_tmp_{time.time_ns()}.pdf"
    src.write_text(html)
    try:
        subprocess.run([CHROME, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                        f"--print-to-pdf={out}", f"file://{src}"],
                       capture_output=True, timeout=60, check=True)
        buf = io.BytesIO(out.read_bytes()); buf.seek(0)
    finally:
        src.unlink(missing_ok=True); out.unlink(missing_ok=True)
    return buf, "application/pdf"


@app.post("/api/export")
def export():
    d = request.get_json(force=True)
    fmt = d.get("fmt")
    try:
        enrich_export(d)
        buf, mime = {"xlsx": export_xlsx, "docx": export_docx, "pdf": export_pdf}[fmt](d)
    except KeyError:
        return jsonify(ok=False, log=f"지원하지 않는 형식: {fmt}"), 400
    except Exception as e:
        return jsonify(ok=False, log=str(e)), 500
    audit("export", fmt=fmt, label=d.get("label", ""),
          controls=len(d.get("controls", [])))
    name = re.sub(r"[^\w가-힣·-]+", "_", f"재점검범위_{d.get('label', '')}")[:60] + f".{fmt}"
    from flask import send_file as sf
    return sf(buf, mimetype=mime, as_attachment=True, download_name=name)


def expand_patterns(pat, codes):
    """'PR-*, PT-009~013, PW-001' → 현재 그래프에 있는 코드 목록."""
    out = set()
    for tok in re.split(r"[,\s]+", (pat or "").strip()):
        if not tok:
            continue
        m = re.match(r"^([A-Z]+-)(\d+)~(\d+)$", tok)
        if tok.endswith("*"):
            out |= {c for c in codes if c.startswith(tok[:-1])}
        elif m:
            w = len(m.group(2))
            for n in range(int(m.group(2)), int(m.group(3)) + 1):
                c = m.group(1) + str(n).zfill(w)
                if c in codes:
                    out.add(c)
        elif tok in codes:
            out.add(tok)
    return sorted(out)


def graph_codes():
    g = json.loads((ROOT / "data/graph.json").read_text())
    return {n["id"].split(":")[1] for n in g["nodes"] if n["type"] == "control"}


def vendors_path():
    return ROOT / "vendors.json"


def rebuild_apply(v):
    codes = graph_codes()
    apply = {}
    for vid, info in v["vendors"].items():
        for c in expand_patterns(info.get("apply_patterns", ""), codes):
            apply.setdefault(c, [])
            if vid not in apply[c]:
                apply[c].append(vid)
    v["apply"] = dict(sorted(apply.items()))
    return v


@app.get("/api/vendors")
def vendors_get():
    return jsonify(json.loads(vendors_path().read_text()))


@app.post("/api/vendors")
def vendors_post():
    req = request.get_json(force=True)
    v = json.loads(vendors_path().read_text())
    act, vid = req.get("action"), (req.get("id") or "").strip()
    if act == "add":
        if not vid or vid in v["vendors"]:
            return jsonify(ok=False, log="수탁사 ID가 비었거나 이미 있어요")
        v["vendors"][vid] = {"name": req.get("name", vid) or vid,
                             "services": [x.strip() for x in (req.get("services") or "").split(",") if x.strip()],
                             "tags": [x.strip() for x in (req.get("tags") or "").split(",") if x.strip()],
                             "apply_patterns": req.get("patterns", "")}
    elif act == "update":
        if vid not in v["vendors"]:
            return jsonify(ok=False, log="수탁사 없음")
        v["vendors"][vid]["apply_patterns"] = req.get("patterns", "")
    elif act == "remove":
        v["vendors"].pop(vid, None)
    else:
        return jsonify(ok=False, log=f"알 수 없는 동작: {act}")
    rebuild_apply(v)
    vendors_path().write_text(json.dumps(v, ensure_ascii=False, indent=2))
    audit("vendor_" + act, id=vid)
    ok, log = rebuild()
    return jsonify(ok=ok, log=log, reload=ok)


@app.get("/api/audit")
def audit_list():
    al = ROOT / "data/audit.log"
    rows = []
    if al.exists():
        for line in al.read_text().strip().splitlines()[-30:]:
            try:
                rows.append(json.loads(line))
            except Exception:
                pass
    return jsonify(rows=rows[::-1])


@app.get("/api/feed")
def feed():
    import viz
    return jsonify(feed=viz.build_feed())


@app.get("/api/laws")
def laws():
    return jsonify(sorted(p.stem for p in (ROOT / "data/lawbase").glob("*.json")))


def rebuild():
    ok1, log1 = run("parse.py")
    logs = [log1]
    if ok1 and read_cfg().get("auto_fetch_laws", True):
        _, logf = run("lawfetch.py", "--auto")
        logs.append(logf)
    ok2, log2 = run("viz.py")
    logs.append(log2)
    return ok1 and ok2, "\n".join(l for l in logs if l).strip()


def read_cfg():
    return json.loads((ROOT / "config.json").read_text())


def write_cfg(cfg):
    (ROOT / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2))


@app.get("/api/sources")
def sources_get():
    conf_p = ROOT / "data/conflicts.json"
    conf = json.loads(conf_p.read_text()) if conf_p.exists() else {"duplicates": [], "conflicts": []}
    ovr = json.loads((ROOT / "data/source_overrides.json").read_text()) \
        if (ROOT / "data/source_overrides.json").exists() else {}
    dc = ROOT / "data/dup_candidates.json"
    return jsonify(sources=read_cfg()["sources"], duplicates=conf["duplicates"],
                   conflicts=conf["conflicts"], overrides=ovr,
                   auto_fetch=read_cfg().get("auto_fetch_laws", True),
                   dup_candidates=json.loads(dc.read_text()) if dc.exists() else [])


@app.post("/api/sources")
def sources_post():
    req = request.get_json(force=True)
    cfg = read_cfg()
    if req.get("action") == "autofetch":
        cfg["auto_fetch_laws"] = not cfg.get("auto_fetch_laws", True)
        write_cfg(cfg)
        audit("autofetch_toggle", on=cfg["auto_fetch_laws"])
        ok, log = rebuild()
        return jsonify(ok=ok, log=log, reload=ok)
    srcs = cfg["sources"]
    i = next((k for k, s in enumerate(srcs) if s["id"] == req.get("id")), None)
    act = req.get("action")
    if i is None:
        return jsonify(ok=False, log="소스 없음")
    if act == "toggle":
        srcs[i]["enabled"] = not srcs[i].get("enabled", True)
    elif act == "remove":
        if len([s for s in srcs if s.get("enabled", True)]) <= 1 and srcs[i].get("enabled", True):
            return jsonify(ok=False, log="마지막 활성 소스는 삭제할 수 없음")
        srcs.pop(i)
    elif act == "up" and i > 0:
        srcs[i - 1], srcs[i] = srcs[i], srcs[i - 1]
    elif act == "down" and i < len(srcs) - 1:
        srcs[i + 1], srcs[i] = srcs[i], srcs[i + 1]
    write_cfg(cfg)
    ok, log = rebuild()
    return jsonify(ok=ok, log=log, reload=ok)


@app.get("/api/stars")
def stars_get():
    sp = ROOT / "data/stars.json"
    return jsonify(stars=json.loads(sp.read_text()) if sp.exists() else [])


@app.post("/api/stars")
def stars_post():
    req = request.get_json(force=True)
    stars = sorted(set(req.get("stars", [])))
    (ROOT / "data/stars.json").write_text(json.dumps(stars, ensure_ascii=False, indent=0))
    audit("stars", count=len(stars))
    return jsonify(ok=True)


@app.post("/api/alias")
def alias():
    """유사 증적 병합 승인: 묶음의 다른 표기들을 대표 표기로 매핑."""
    req = request.get_json(force=True)
    to, names = req.get("to"), req.get("names", [])
    ap = ROOT / "data/aliases.json"
    al = json.loads(ap.read_text()) if ap.exists() else {}
    for nm in names:
        if nm != to:
            al[nm] = to
    ap.write_text(json.dumps(al, ensure_ascii=False, indent=1))
    audit("alias_merge", to=to, merged=len([n for n in names if n != to]))
    ok, log = rebuild()
    return jsonify(ok=ok, log=log, reload=ok)


@app.post("/api/resolve")
def resolve():
    req = request.get_json(force=True)
    ovr_p = ROOT / "data/source_overrides.json"
    prev_p = ROOT / "data/source_overrides.prev.json"
    ovr = json.loads(ovr_p.read_text()) if ovr_p.exists() else {}
    if req.get("undo"):
        if not prev_p.exists():
            return jsonify(ok=False, log="취소할 이전 상태가 없어요", reload=False)
        prev = json.loads(prev_p.read_text())
        prev_p.write_text(json.dumps(ovr, ensure_ascii=False, indent=1))   # 스왑 → 한 번 더 누르면 되돌리기
        ovr_p.write_text(json.dumps(prev, ensure_ascii=False, indent=1))
        audit("resolve_undo")
        ok, log = rebuild()
        return jsonify(ok=ok, log="직전 적용을 취소했어요\n" + log, reload=ok)
    changes = req.get("changes") or {req.get("code"): req.get("source")}
    prev_p.write_text(json.dumps(ovr, ensure_ascii=False, indent=1))
    for code, srcv in changes.items():
        if srcv:
            ovr[code] = srcv
        else:
            ovr.pop(code, None)
    ovr_p.write_text(json.dumps(ovr, ensure_ascii=False, indent=1))
    audit("resolve", changes=changes)
    ok, log = rebuild()
    return jsonify(ok=ok, log=log, reload=ok)


@app.post("/api/upload")
def upload():
    f = request.files["file"]
    kind = request.form.get("kind", "")
    UPLOADS.mkdir(exist_ok=True)
    dest = UPLOADS / f"{time.strftime('%Y%m%d_%H%M%S')}_{pathlib.Path(f.filename).name}"
    f.save(dest)
    audit("upload", kind=kind, file=pathlib.Path(f.filename).name, bytes=dest.stat().st_size)

    if kind == "checklist":
        cfg = json.loads((ROOT / "config.json").read_text())
        sid = f"src_{time.strftime('%m%d%H%M%S')}"
        cfg["sources"].append({"id": sid, "label": pathlib.Path(f.filename).name,
                               "workbook": str(dest), "enabled": True})
        (ROOT / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2))
        ok, log = rebuild()
        if not ok:  # 파싱 실패 시 소스 롤백
            cfg["sources"] = [x for x in cfg["sources"] if x["id"] != sid]
            (ROOT / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2))
            return jsonify(ok=False, reload=False,
                           log="파싱 실패 — 열 배치가 config.json과 다른 파일인지 확인:\n" + log)
        return jsonify(ok=True, reload=True,
                       log=f"[소스 추가됨: {pathlib.Path(f.filename).name}]\n" + log
                           + "\n겹침·충돌은 ⚙설정에서 확인·조정")

    if kind == "law":
        law = request.form.get("law", "")
        ok, log = run("lawdiff.py", "diff", str(dest), "--law", law, "--update")
        run("viz.py")
        return jsonify(ok=ok, log=log, reload=ok and "영향 있음" in log)

    if kind == "evidence":
        h = hashlib.sha256(dest.read_bytes()).hexdigest()
        reg_path = ROOT / "data/evidence_registry.json"
        reg = json.loads(reg_path.read_text()) if reg_path.exists() else []
        reg.append({"file": dest.name, "sha256": h, "bytes": dest.stat().st_size,
                    "registered": time.strftime("%Y-%m-%d %H:%M:%S")})
        reg_path.write_text(json.dumps(reg, ensure_ascii=False, indent=1))
        return jsonify(ok=True, reload=False,
                       log=f"증빙 등록 완료 (원본은 uploads/ 로컬 보관, 외부 전송 없음)\n"
                           f"sha256: {h}\n등록 건수: {len(reg)}")

    return jsonify(ok=False, log=f"알 수 없는 종류: {kind}", reload=False)


if __name__ == "__main__":
    threading.Timer(0.8, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}/")).start()
    print(f"영향도 맵 서버: http://127.0.0.1:{PORT}  (중지: Ctrl+C)")
    app.run(host="127.0.0.1", port=PORT)

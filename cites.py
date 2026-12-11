"""법령 인용 셀 → 조항 참조 추출기.

셀 본문은 '제N조(제목)' 머리말 + ①②항 + '1.' 호 줄로 구성된다.
여기서 하는 일은 문구 해석이 아니라 *어느 조문이 인용됐는지* 구조만 뽑는 것.
실패한 줄은 숨기지 않고 unresolved로 돌려준다(제안서 §5.1 원칙).
"""
import re

# 머리말: 줄 시작의 '제N조' 또는 '제N조의M' + (제목). 제목 괄호가 있어야 머리말로 인정
# (괄호 없는 '제25조제6항에 따른…' 같은 본문 내 상호참조 오인 방지)
ART_HEAD = re.compile(r"^제(\d+)조(?:의(\d+))?\s*\(([^)]+)\)")
BYL_HEAD = re.compile(r"^\[별표\s*(\d+)\]\s*(.*)")
LAW_LABEL = re.compile(r"^\[([^\]\d][^\]]*)\]$")  # AD열의 [개인정보보호법] 라벨
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
ITEM_LINE = re.compile(r"^(\d+)\.\s")


def article_no(m):
    n = f"제{m.group(1)}조"
    if m.group(2):
        n += f"의{m.group(2)}"
    return n


def parse_cell(text):
    """법령 열 셀 하나 → (citations, unresolved_lines).

    citation = {article, title, paras, items, lines}
    paras: 줄 머리(또는 머리말 직후)에 나타난 항 번호 ①②…
    items: '1.' 꼴 호 번호
    """
    cites, unresolved = [], []
    cur = None
    for raw in str(text).split("\n"):
        line = raw.strip().lstrip("'").strip()
        if not line or not re.search(r"[가-힣A-Za-z0-9]", line):
            continue  # 빈 줄·문장부호만 남은 줄(취소선 런 제거 잔여물)
        m = ART_HEAD.match(line)
        if m:
            cur = {"article": article_no(m), "title": m.group(3).replace("ㆍ", "·"),
                   "paras": [], "items": [], "lines": 1}
            cites.append(cur)
            rest = line[m.end():].lstrip()
            if rest and rest[0] in CIRCLED:
                cur["paras"].append(rest[0])
            continue
        b = BYL_HEAD.match(line)
        if b:
            cur = {"article": f"별표{b.group(1)}", "title": b.group(2).strip(),
                   "paras": [], "items": [], "lines": 1}
            cites.append(cur)
            continue
        if cur is None:
            unresolved.append(line)
            continue
        cur["lines"] += 1
        if line[0] in CIRCLED:
            cur["paras"].append(line[0])
        else:
            i = ITEM_LINE.match(line)
            if i:
                cur["items"].append(i.group(1))
    return cites, unresolved


def parse_penalty_cell(text):
    """AD열: [법령명] 라벨 블록별 벌칙 조항 추출 → (law, citation) 목록."""
    out, unresolved = [], []
    law = None
    cur = None
    for raw in str(text).split("\n"):
        line = raw.strip()
        if not line:
            continue
        lab = LAW_LABEL.match(line)
        if lab and not BYL_HEAD.match(line):
            law = lab.group(1).strip()
            cur = None
            continue
        m = ART_HEAD.match(line)
        if m:
            cur = {"article": article_no(m), "title": m.group(3), "paras": [], "items": [],
                   "excerpt": line[:80]}
            out.append((law, cur))
            rest = line[m.end():].lstrip()
            if rest and rest[0] in CIRCLED:
                cur["paras"].append(rest[0])
            continue
        if cur is None:
            # ※준용·양벌 등 부가문 — 조항 아님, 보존만
            unresolved.append(line)
            continue
        if line[0] in CIRCLED:
            cur["paras"].append(line[0])
        else:
            i = ITEM_LINE.match(line)
            if i:
                cur["items"].append(i.group(1))
    return out, unresolved

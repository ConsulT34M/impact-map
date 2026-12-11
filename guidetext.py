"""가이드(주통기·금취분평) 전문 md → 항목별 본문 저장 (툴팁 폴백용, data/lawtext/*.json).

법령과 달리 조문이 아니라 항목 코드 체계라 전용 추출기를 쓴다:
  주통기 2026  : 'WEB-01 …' 같은 줄머리 코드([A-Z]+-NN) 단위
  금취분평 2026: 웹·모바일·HTS 섹션의 ID 표(1~18=전금, 19~66=웹·앱) — 표가 줄바꿈으로
                흐트러져 있어 best-effort(제목+설명 묶음)로 담는다
실행: guidetext.py  (두 md가 ~/Downloads에 있어야 함)
"""
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).parent
OUT = ROOT / "data/lawtext"
DL = pathlib.Path.home() / "Downloads"
JUTONGGI = DL / "주통기_2026_기술적취약점_상세가이드_전문.md"
GEUMCHWI = DL / "금취분평_2026_취약점평가기준_안내서_전문.md"

ITEM_HEAD = re.compile(r"(?m)^([A-Z]{1,4}-\d{2})\b")
CLIP = 4000


def clip(t):
    t = t.strip()
    return t if len(t) <= CLIP else t[:CLIP].rstrip() + " …(이하 생략)"


def jutonggi():
    text = JUTONGGI.read_text()
    arts, ms = {}, list(ITEM_HEAD.finditer(text))
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else min(len(text), m.start() + 20000)
        arts.setdefault(m.group(1), clip(text[m.start():end]))
    return arts


def geumchwi():
    text = GEUMCHWI.read_text()
    start = text.find("웹･모바일･HTS 애플리케이션")
    sec = text[start:] if start >= 0 else text
    # ID 줄: '45 평가항목 … 5' 꼴(끝의 한 자리=위험도). 표 줄바꿈이 어긋난 행은 직전 ID에 붙는다.
    arts, cur, buf = {}, None, []
    idline = re.compile(r"^(\d{1,2})\s+(\S.*)$")
    for line in sec.split("\n"):
        line = line.strip()
        if not line or line.startswith(("## [p.", "- ")) or line in ("INSTITUTE", "FINANCIAL", "SECURITY"):
            continue
        m = idline.match(line)
        if m and 1 <= int(m.group(1)) <= 66:
            if cur is not None:
                arts[cur] = clip("\n".join(buf))
            n = int(m.group(1))
            cur = f"전금 {n}" if n <= 18 else f"웹·앱 {n}"
            buf = [m.group(2)]
        elif cur is not None:
            buf.append(line)
    if cur is not None:
        arts[cur] = clip("\n".join(buf))
    return arts


def save(law, arts, src):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{law}.json").write_text(json.dumps(
        {"law": law, "source": src, "articles": arts}, ensure_ascii=False, indent=0))
    print(f"{law}: 항목 {len(arts)}개 저장")


if __name__ == "__main__":
    if JUTONGGI.exists():
        save("주통기 2026", jutonggi(), JUTONGGI.name)
    else:
        print("주통기 md 없음 — 건너뜀")
    if GEUMCHWI.exists():
        save("금취분평 2026", geumchwi(), GEUMCHWI.name)
    else:
        print("금취분평 md 없음 — 건너뜀")

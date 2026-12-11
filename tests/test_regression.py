"""회귀 테스트 — 이 엔진이 실제로 잡았던 버그들을 박제한다.

각 테스트의 이름이 곧 사건 기록이다: 깨지면 그 결함이 되살아난 것.
실행: .venv/bin/python -m pytest tests -q
"""
import pathlib
import sys

import pytest
from openpyxl import Workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cites
import lawdiff
import parse


def test_취소선_런은_유령_인용이_되지_않는다():
    """12-11: 삭제 조문 시행령 제48조의2가 취소선 런으로 남아 9개 행에 유령 엣지를 만들었다."""
    rt = CellRichText(
        TextBlock(InlineFont(strike=True), "제48조의2(안전성 확보 조치에 대한 특례) ① 유령 문구"),
        "제30조(개인정보의 안전성 확보 조치) ① 현행 문구",
    )
    t = parse.cell_text(rt)
    assert "제48조의2" not in t
    assert "제30조" in t


def test_머리말_뒤_인라인_항번호를_잡는다():
    """12-11: 'T열 제16조(…)①' 처럼 붙은 항이 누락됐던 건."""
    cs, bad = cites.parse_cell("제16조(기술적·물리적·관리적 보안대책의 수립)① 법 제19조에 따라\n2. 침입차단시스템")
    assert cs[0]["article"] == "제16조"
    assert "①" in cs[0]["paras"] and "2" in cs[0]["items"]
    assert bad == []


def test_문장부호만_남은_줄은_잔여물로_무시한다():
    """12-11: 취소선 런 제거 후 남은 고아 마침표가 미해결로 올라왔던 건."""
    cs, bad = cites.parse_cell("제6조(접근통제) ③ 본문\n.\n")
    assert bad == []


def test_제_누락_오타는_조용히_넘기지_않는다():
    """12-11: 팀 최종본 PM-007·PR-008의 '17조(' 오타 — 관대하게 받지 말고 미해결로 노출(§5.1)."""
    cs, bad = cites.parse_cell("17조(개인정보 보호 조치의무) 수탁자는 조치를 하여야 한다.")
    assert cs == []
    assert len(bad) == 1


def test_벌칙셀_머리말_인라인_항과_호를_잡는다():
    """12-11: 제75조② 가 머리말 뒤 인라인이라 ②를 놓치고 5호만 잡혔던 건."""
    pens, _ = cites.parse_penalty_cell("[개인정보보호법]\n제75조(과태료) ② 다음 각 호의 어느 하나\n5. 안전조치 위반")
    law, ct = pens[0]
    assert law == "개인정보보호법" and ct["article"] == "제75조"
    assert "②" in ct["paras"] and "5" in ct["items"]


def test_레이아웃_자동인식_v21형과_Q열삭제형():
    """12-11: 팀 최종본(Q열삭제판)을 v21.1 고정 매핑으로 읽어 법령이 한 칸씩 어긋났던 건."""
    wb = Workbook(); ws = wb.active
    v21 = {"C": "항목\nCODE", "D": "영역", "G": "점검항목", "K": "관련 증적",
           "N": "개인정보보호법\n('26. 09. 11 시행)", "Q": "개인정보의 기술적 관리적 보호조치 기준",
           "R": "표준 개인정보보호지침", "U": "신용정보업감독규정", "AD": "과징금, 벌금, 과태료"}
    for col, v in v21.items():
        ws[f"{col}4"] = v
    lay = parse.detect_layout(ws)
    assert lay["columns"]["penalty"] == "AD"
    assert lay["law_columns"]["R"]["law"] == "표준개인정보보호지침"
    assert "Q" not in lay["law_columns"]          # 폐지 고시는 제외

    wb2 = Workbook(); ws2 = wb2.active
    new = {"C": "항목", "D": "영역", "G": "점검항목", "K": "관련 증적",
           "N": "개인정보보호법", "Q": "표준 개인정보보호지침",
           "T": "신용정보업감독규정", "AC": "과징금, 벌금, 과태료"}
    for col, v in new.items():
        ws2[f"{col}7"] = v
    lay2 = parse.detect_layout(ws2)
    assert lay2["columns"]["penalty"] == "AC"
    assert lay2["law_columns"]["Q"]["law"] == "표준개인정보보호지침"
    assert lay2["law_columns"]["T"]["law"] == "신용정보업감독규정"


def _mk_checklist(path, item):
    wb = Workbook(); ws = wb.active
    for col, v in {"C": "항목", "D": "영역", "G": "점검항목", "K": "관련 증적",
                   "N": "개인정보보호법", "AD": "과징금, 벌금, 과태료"}.items():
        ws[f"{col}4"] = v
    ws["C5"] = "PT-001"; ws["G5"] = item; ws["D5"] = "기술적 영역"
    ws["N5"] = "제29조(안전조치의무) 본문"
    wb.save(path)


def test_충돌은_우선순위가_이기고_오버라이드로_뒤집는다(tmp_path):
    """12-11: 다중 소스 병합 — 같은 코드·다른 내용은 충돌, 위 소스 승, 코드별 뒤집기."""
    a, b = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    _mk_checklist(a, "문구A"); _mk_checklist(b, "문구B")
    srcs = [{"id": "A", "workbook": str(a), "enabled": True},
            {"id": "B", "workbook": str(b), "enabled": True}]
    rec, dups, conf = parse.merge_sources(srcs, {}, [])
    assert conf[0]["kept"] == "A" and rec["PT-001"]["item"] == "문구A"
    rec2, _, _ = parse.merge_sources(srcs, {"PT-001": "B"}, [])
    assert rec2["PT-001"]["item"] == "문구B"


def test_겹침은_충돌이_아니다(tmp_path):
    a, b = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    _mk_checklist(a, "같은 문구"); _mk_checklist(b, "같은 문구")
    srcs = [{"id": "A", "workbook": str(a), "enabled": True},
            {"id": "B", "workbook": str(b), "enabled": True}]
    _, dups, conf = parse.merge_sources(srcs, {}, [])
    assert len(dups) == 1 and conf == []


PDF_2026_9 = pathlib.Path.home() / ("Downloads/국가법령정보센터/"
    "개인정보의 안전성 확보조치 기준(개인정보보호위원회고시)(제2026-9호)(20260701).pdf")


@pytest.mark.skipif(not PDF_2026_9.exists(), reason="원본 PDF 없음")
def test_lawdiff는_목차_런이_아니라_본문_런을_고른다():
    """12-11: 목차 런과 본문 런의 조문 수가 같아 max()가 목차를 집었던 함정."""
    arts = lawdiff.pdf_articles(PDF_2026_9)
    assert arts["제15조"].startswith("제15조(")
    assert len(arts["제15조"]) > 80       # 목차 런이면 머리말 한 줄뿐
    assert "제19조" in arts               # 2026-9호에서 재검토기한이 제19조로 밀림


def test_엑셀_법령열은_인용_항호만_발췌한다():
    """12-11: 제2조 전문(정의 전체)이 통째로 들어가던 건 — 인용 호만, 연속줄 포함."""
    import app
    t = "제2조(정의) 용어의 뜻은 다음과 같다.\n1. 하나.\n3. \"접속기록\"이란 기록. 이 경우\n이어지는 설명.\n4. 넷."
    out = app.law_excerpt(t, set(), {"3"})
    assert "3." in out and "이어지는 설명" in out
    assert "1. 하나" not in out and "4. 넷" not in out
    t2 = "제30조(조치) ① 머리문장.\n2. 통제\n4. 보관\n② 고시.\n③ 기타."
    out2 = app.law_excerpt(t2, {"①", "③"}, {"4"})
    assert "① 머리문장" in out2 and "4. 보관" in out2 and "③ 기타" in out2
    assert "2. 통제" not in out2 and "② 고시" not in out2


def test_조문_본문에서_md_장절제목과_구분선을_제거한다():
    """12-11: 엑셀 법령 열에 '## 제3절 …'이 섞여 나오던 건."""
    import viz
    t = "제17조(의무) 본문이다.\n## 제3절 개인정보 처리방침 작성\n---\n계속되는 문장."
    out = viz.clean_body(t)
    assert "##" not in out and "---" not in out and "계속되는 문장" in out

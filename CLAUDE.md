# 영향도 影響圖 (영향도엔진)

법규 개정 영향 전파 엔진 — 범용 서비스, 현재 적용 사례는 RKX 수탁사 점검. 구조·실행법은 README.md 참조.
체크리스트 xlsx는 **읽기 전용**(openpyxl 저장 금지 — 표지 시트 도형 손실).

## 디자인 규칙 (맵 UI — viz_template.html)

테마: **"서가에 꽂힌 법전"** — 묵은 종이 위 네이비 장정, 레이어별 장정색, 금박 강조.
기능 추가 시에도 아래 규칙을 지킨다. 색·폰트는 반드시 `:root` 토큰으로만 쓴다(하드코딩 금지).

### 토큰 (라이트 / 다크)

| 토큰 | 의미 | 라이트 | 다크 |
|---|---|---|---|
| `--paper` | 배경(묵은 종이) | #F4EFE3 | #14171F |
| `--card` | 카드·패널 | #FFFDF8 | #1C202B |
| `--rule` | 테두리·구분선 | #D9CFBB | #39404F |
| `--ink` / `--ink-muted` | 본문 / 보조 | #1E2433 / #6E6656 | #E9E3D3 / #A09781 |
| `--law` | 법령 조항(네이비 장정) | #1F3864 | #8CA9D9 |
| `--control` | 통제항목(잉크 차콜) | #2B2B2B | #C2C6CF |
| `--evidence` | 요구 증적(도서관 그린) | #2F5D50 | #7FAE9D |
| `--sanction` | 제재 조항(옥스블러드) | #7B2232 | #C9717F |
| `--gilt` / `--gilt-text` / `--gilt-on-navy` | 금박(선택·강조·책갈피) | #A8843C / #8C6D2C / #C9A961 | #C9A961 (공통) |
| `--navy` / `--ivory` | 표지 띠·선택 탭 | #1F3864 / #F4EFE3 | #20355C / #F4EFE3 |

- 색 = 레이어 의미. 엣지 하이라이트: 근거→`--law`, 입증→`--evidence`, 제재→`--sanction`, 가상→`--gilt`.
- 선택/즐겨찾기 강조는 항상 금박(`--gilt`). 비활성은 opacity 0.3.
- 다크 값은 두 곳에 동일하게: `@media (prefers-color-scheme: dark){:root:not([data-theme="light"])}` + `:root[data-theme="dark"]`.
  테마 선택(라이트/다크/시스템)은 ⚙설정 → `data-theme` + localStorage `impactmap_theme`.

### 타이포

- 로드: Hahmlet 400/600 + IBM Plex Sans KR 400/500 + IBM Plex Mono 500 (Google Fonts 한 줄).
- 제목·열 제목·조항명(법령·제재 노드 라벨): **Hahmlet 600**, letter-spacing -0.01em.
- 본문·버튼·UI: IBM Plex Sans KR 400/500. **본문에 세리프 금지.** Pretendard·Noto Serif KR 금지.
- 통제 코드(PT-009)·숫자·수탁사 칩: IBM Plex Mono 500. 요약 숫자는 `tabular-nums`.

### 금지

- 오렌지·테라코타·코랄 계열 전부
- pill 버튼, 4px 초과 border-radius (카드는 직각 0)
- 그라데이션, 큰 그림자, 이모지 아이콘 (책갈피는 인라인 SVG)

### 레이아웃 시그니처

- **왼쪽 사이드바**(진단영역·수탁사·시나리오): 월넛 패널 `--wood`(라이트 #3F2E26 / 다크 #221A15),
  글자 `--wood-ink`/`--wood-mut`, 섹션 라벨 = Hahmlet 소형 대문자풍 + 금박 밑줄,
  활성 항목 = 왼쪽 3px 황동 바(`--gilt-on-navy`) + 금박 워시. 1000px 이하에선 상단 가로 랩.
- 보기 도구(책갈피만·포커스·설정)는 본문 상단 툴바(#tools); 검색은 헤더 밴드 우측(#hsearch).
- **영문 아이브로**: 섹션·열 제목 위 8~9px 레터스페이싱 영문 캡(SCOPE/VENDORS/SCENARIOS,
  STATUTES & STANDARDS/CONTROLS/EVIDENCE/SANCTIONS, 피드 WATCH/DIFF/AUDIT) — 한글 본문과 이중 구조.
- **헤더 스탯 밴드**: Hahmlet 대형 숫자 카운트업(700ms, prefers-reduced-motion 시 즉시) + "기준일" 명기 필수.
- 맵 아래: 수탁사 프로필 카드(#vendrow — 클릭=수탁사 필터, 미지정 카드로 매핑 공백 노출) ·
  개정 동향 피드(#feed — viz build_feed 스냅샷, 서버 모드면 /api/feed로 갱신) ·
  격식 푸터(#legalfoot — 면책·데이터 기준일·서명, 이중선 상단 괘선).

- 타이틀 = 네이비 표지 띠(아이보리 Hahmlet 제목 + 하단 금색 선)
- 버튼 = 책갈피 탭: radius 2px, 선택 시 네이비 채움 + 아이보리 글씨 + 금색 밑줄
- 열 제목 "Ⅰ~Ⅳ …" + `border-bottom: 3px double`
- 카드: 직각, 왼쪽 3px 레이어 색 바. 선택 카드는 금색 테두리
- 요약 바: 왼쪽 버건디 바, '제재' 숫자만 `--sanction`
- 드롭 영역: 1px 금색 점선, 조용하게

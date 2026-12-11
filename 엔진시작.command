#!/bin/zsh
# 영향도 엔진 시작: 그래프 재생성 → 개정 감시 1회 → 맵 서버(드롭 입력 가능) 시작
export LANG="${LANG:-ko_KR.UTF-8}"   # Finder 더블클릭 실행 시 한글 깨짐 방지
cd "$(dirname "$0")"
echo "① 체크리스트 → 그래프"
.venv/bin/python parse.py || { echo "파싱 실패"; read -k 1; exit 1 }
.venv/bin/python viz.py
echo "② 법령 개정 감시 (법제처 Open API)"
.venv/bin/python lawwatch.py
if [ $? -eq 1 ]; then
  echo "\n★ 개정 감지됨! 크롬으로 새 PDF 받아 아래 서버 화면에 끌어다 놓으면 됩니다."
fi
echo "③ 맵 서버 시작 — 브라우저가 자동으로 열립니다. 창에 파일을 끌어다 놓아 갱신하세요."
echo "   (이 터미널 창을 닫거나 Ctrl+C 하면 서버가 꺼집니다)"
.venv/bin/python app.py

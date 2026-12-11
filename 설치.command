#!/bin/zsh
# 영향도 影響圖 — 최초 1회 설치(파이썬 가상환경 구성). 이후엔 '엔진시작.command'만 쓰면 됩니다.
export LANG="${LANG:-ko_KR.UTF-8}"
cd "$(dirname "$0")"
echo "영향도 影響圖 — 환경 설치를 시작합니다 (1~2분)"
python3 -m venv .venv && .venv/bin/pip install --quiet -r requirements.txt \
  && echo "\n✓ 설치 완료 — 이제 '엔진시작.command'를 더블클릭하세요." \
  || echo "\n✗ 설치 실패 — python3 설치 여부를 확인하세요 (macOS: xcode-select --install)"
echo "아무 키나 누르면 닫힙니다."; read -k 1

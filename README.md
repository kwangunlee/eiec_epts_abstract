# EPIC · EPTS 초록 작성 도구

Streamlit의 작업 유형에서 EPIC 정부 보도자료, EPTS 대책자료, EPTS 편집실을 선택합니다.
기존 EPTS는 기존 프롬프트로 작성하며 기본 모델은 `gpt-6.2-sol`입니다.

[EPTS 편집실 열기](https://eiec-epts-abstract.streamlit.app/?tool=studio)

편집실에서는 PDF 원문 추출과 재검증 후 정책배경과 주요내용을 생성합니다. 단락의 **다시 작성**에서 지시를 이어가고, 원하는 버전에서 **적용**을 누릅니다. 세션을 종료하기 전에 적용본 TXT와 추출·편집 기록 JSON을 내려받을 수 있습니다.

로컬 실행은 `python -m pip install -r requirements.txt` 후 `python -m streamlit run app.py`를 사용합니다. 배포 앱은 Streamlit Secrets의 `OPENAI_API_KEY`를 사용합니다.
 

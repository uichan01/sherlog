# ProgressBar

끝을 아는 작업의 진행. 로그 파싱, 파일 병합, LLM 요약 요청에 쓴다. `sl-progress` 안 `<i>`의 width로 진행률.

- 트랙 `fill-weak`, 채움 `accent`. 오른쪽에 `caption` tabular 숫자.
- 화면을 덮는 진행 팝업을 띄우지 않는다(One UI). 진행 막대는 해당 패널 머리나 앱 바 아래에 둔다.
- 끝을 모르는 대기(LLM 응답)는 막대 대신 패널 안 3점 로더 + "요약을 만들고 있어요".

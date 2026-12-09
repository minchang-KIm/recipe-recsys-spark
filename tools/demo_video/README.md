# 시연 영상 만들기

`assets/demo-video.mp4`(2분 18초)를 만든 스크립트다. 웹 데모를 헤드리스 Chrome에서 Playwright로 조작하고,
Chrome 화면 전송(Page.startScreencast)으로 받은 JPEG 프레임을 타임스탬프대로 이어 30fps H.264 영상으로 만든다.
자막 띠와 마우스 표시는 녹화할 때 페이지에 덧붙인 요소이고, 데모의 계산에는 손대지 않는다.

```bash
python3 capture.py https://minchang-kim.github.io/recipe-recsys-spark/ out        # 장면 8개 녹화 (약 2분 10초)
python3 encode.py out first hide want more cook evidence month visit             # 장면별 30fps 영상
# 표지와 끝 화면: cards/title.html, cards/end.html을 1920x1080으로 캡처해 cards/title.png, cards/end.png로 저장
python3 compose.py out demo-video.mp4 card:cards/title.png:3.5 first hide want more cook evidence month visit card:cards/end.png:3
```

장면 순서와 자막은 다음과 같다.

| 장면 | 보여 주는 것 |
|---|---|
| first | 기록 0건: 인기 기반, 지금 냉장고 재료로 만들 수 있는 요리 |
| hide | 안 먹어요: 숨긴 요리는 어디에도 다시 나오지 않음 |
| want | 이 재료가 있으면: 고른 재료까지 있을 때 만들 수 있는 요리로 순위가 바뀜 |
| more | 재료 1\~2개 모자라도 보기: 모자란 재료와 4점 이상 준 사람 수 |
| cook | 별점 하나: 표의 내 칸이 같은 날, 1\~3건으로 옮겨 가고 콘텐츠 기반이 쓰임 |
| evidence | 표를 누르면 나오는 실험 결과 |
| month | 평가 6건, 7일 뒤: 협업 필터링, 사람 지도와 비슷한 6명 |
| visit | 다시 온 날 바꾸기: 1\~1,129일 뒤는 협업 필터링, 1,130일 이상 뒤는 인기 기반 |

필요한 것: Python 3, Playwright, Google Chrome, ffmpeg.

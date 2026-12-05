# 시연 영상 만들기

`assets/demo-video.mp4`를 만든 스크립트다. 배포된 웹 데모를 헤드리스 Chrome에서 Playwright로 조작하고,
Chrome 화면 전송(Page.startScreencast)으로 받은 JPEG 프레임을 타임스탬프대로 이어 30fps H.264 영상으로 만든다.
자막 띠와 마우스 표시는 녹화할 때 페이지에 덧붙인 요소이고, 데모의 계산에는 손대지 않는다.

```bash
python3 capture.py https://minchang-kim.github.io/recipe-recsys-spark/ out          # 장면 5개 녹화 (약 2분)
# 표지와 끝 화면: cards/title.html, cards/end.html을 1920x1080으로 캡처해 cards/*.png로 저장
python3 compose.py out demo-video.mp4 card:cards/title.png:5 first preset cook edit compare card:cards/end.png:6
```

필요한 것: Python 3, Playwright, Google Chrome, ffmpeg.

# 세탁 라벨 읽기

옷의 세탁 라벨 사진을 올리면 기호를 하나씩 읽어 한국 표준(KS K 0021:2024)과 대조하고, 세탁법을 문장으로 알려주는 웹 앱입니다. 휴대폰 카메라로 바로 찍어 쓸 수도 있습니다.

```
사진 → Gemini로 기호 읽기 → 라벨 DB(59개)와 대조 → 세탁법 문장 생성
```

모델을 따로 학습시키지 않습니다. 온도와 금지 사항은 DB에서 가져오고, 읽지 못한 기호는 추측하지 않고 "확인 필요"로 표시합니다.

> **인식은 아직 자주 틀립니다.** 실제 라벨 사진 3장(기호 14개)으로 시험했을 때 `gemini-3.1-flash-lite`가 8개를 맞혔습니다. 세탁하기 전에 라벨을 직접 확인하세요.

## 실행 (Windows)

Python 3.9 이상이 필요하고, 따로 설치할 패키지는 없습니다.

1. `run.bat`을 실행하면 브라우저에서 http://127.0.0.1:8000 이 열립니다.
2. [Google AI Studio](https://aistudio.google.com/apikey)에서 API 키를 만듭니다.
3. 처음 실행할 때 생긴 `.env`를 메모장으로 열어 `GEMINI_API_KEY=` 뒤에 붙여넣습니다.

키가 없으면 예시 결과만 보여주는 mock으로 동작합니다. 모델은 `.env`의 `GEMINI_MODEL`에서 바꿉니다. 무료 등급에서는 보낸 사진이 Google 제품 개선에 쓰일 수 있습니다.

macOS나 Linux에서는 `.env.example`을 `.env`로 복사하고 `python3 src/app.py`를 실행하세요.

## 휴대폰에서 쓰기

PC와 휴대폰에 [Tailscale](https://tailscale.com)이 켜져 있고 같은 계정이면 됩니다.

1. PC에서 `run.bat`을 실행해 둡니다.
2. `phone.bat`을 실행합니다. HTTPS를 켜라는 링크가 나오면 허용한 뒤 다시 실행하세요.
3. 나온 `https://...ts.net` 주소를 휴대폰 Chrome에서 열고, 메뉴에서 "홈 화면에 추가"를 누릅니다.

내 Tailscale 기기에서만 열립니다. 끄려면 명령 창에서 `phone.bat off`를 실행하세요.

## Gradio 화면으로 쓰기

`gradio.bat`을 실행하면 Gradio 화면이 http://127.0.0.1:7860 에 열립니다. 카메라 촬영 화면만 Gradio이고, 분석은 위와 같은 코드가 합니다. 처음 실행할 때 `gradio` 패키지를 설치합니다.

- 같은 와이파이의 휴대폰에서는 `http://PC의IP:7860`으로 열립니다. 다만 http 주소에서는 휴대폰 브라우저가 웹캠 버튼을 막으므로, 업로드 버튼을 눌러 카메라로 찍어야 합니다.
- `gradio.bat --share`로 실행하면 `https://....gradio.live` 주소가 생겨 어디서나 웹캠 버튼까지 쓸 수 있습니다. 대신 링크를 아는 사람은 누구나 열 수 있고, 분석할 때마다 내 API 키 사용량이 나갑니다.

## 폴더 구성

| 위치 | 내용 |
|---|---|
| `src/app.py` | 웹 서버 |
| `src/pipeline.py` | 기호 읽기 → DB 대조 → 세탁법 생성, 프롬프트 |
| `src/gemini.py` | Gemini API 호출 |
| `src/gradio_app.py` | Gradio 화면 (카메라 촬영) |
| `src/build_db.py` | `labels.json`으로 `labels.db` 만들기 |
| `web/` | 화면, 앱 아이콘 |
| `data/labels.json`, `labels.db` | 라벨 데이터와 DB |
| `data/symbols/`, `symbols_all.png` | 기호 이미지. 파일 이름이 KS 번호 |
| `test_photos/` | 인식 테스트용 정답 |
| `logs/` | 최근 실행 로그와 테스트 결과 (자동 생성) |

라벨 내용을 고치려면 `data/labels.json`을 수정하고 `python src/build_db.py`를 실행합니다.

## 인식 테스트

`test_photos/expected.json`에 사진 이름과 정답 KS 번호를 적고, 같은 폴더에 사진을 넣은 뒤 `test.bat`을 실행합니다. 처음 시험에 쓴 사진은 저작권 때문에 저장소에 없습니다.

## 라벨 데이터

기준은 KS K 0021:2024 「섬유 제품의 취급에 관한 표시 기호 및 그 표시 방법」 4.2절입니다. ([e나라 표준인증 원문](https://www.standard.go.kr/KSCI/api/std/viewMachine.do?reformNo=14&tmprKsNo=KSK0021&formType=STD))

- 표준 원문은 저작권 보호 대상이고 상업적 활용이 금지되어 있습니다. 세탁법 문장은 새로 풀어 썼고, 기호 이미지는 모양을 보고 새로 그렸습니다.
- 해외 라벨(ISO 3758) 기호는 들어 있지 않습니다. 물통 그림이 KS에서는 손세탁이지만 ISO에서는 일반 물세탁을 뜻하므로, 추가할 때는 따로 구분해야 합니다.

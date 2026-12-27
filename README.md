# Velvet Studio

가상 성인 모델의 패션 화보를 만드는 개인용 스튜디오입니다. 이미지 생성과 모델 고정 촬영에 Grok Imagine 2.0을 씁니다. Python 3.11 이상과 이미지 생성 권한이 있는 Grok CLI 계정이 필요합니다.

## 실행

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
grok login
python app.py
```

[로컬 스튜디오](http://127.0.0.1:8768/)에서 콘셉트를 고르고 포즈와 의상 색을 정합니다. 섹시 강도는 시선과 자세, 윤곽광을 조절하고 노출 강도는 하이넥부터 불투명한 하이컷 비키니까지 의상 디자인을 조절합니다. 기본값은 두 항목 모두 10입니다. 세부 설정에서 모델, 구도, 사진 톤, 해상도와 최종 프롬프트를 확인할 수 있습니다.

첫 촬영 시 성인 여부와 사용량 차감에 동의하면 한 번에 한 장씩 요청합니다. Grok의 정책으로 결과가 차단될 수 있고 이 경우에도 사용량이 기록될 수 있습니다. 차단된 작업은 자동 재전송하지 않습니다. 완성한 화보는 보관함에서 다운로드하거나 다음 촬영의 얼굴 참조로 선택할 수 있습니다.

## 개인용 설치

서버는 127.0.0.1에 바인딩됩니다. Grok 인증에는 Mac의 기존 CLI 세션을 사용합니다. 사진과 설정, 즐겨찾기는 전용 SQLite 파일에 저장합니다. 한 사용자가 한 프로세스로 실행하는 구조입니다.

| 환경 변수 | 용도 |
|---|---|
| `VELVET_PORT` | 로컬 HTTP 포트. 기본값은 8768 |
| `VELVET_DATA` | 보관함과 콘셉트 예시 경로. 기본값은 프로젝트의 `output` |
| `VELVET_SITE` | 링크 미리보기와 요청 검증에 사용하는 서비스 주소 |
| `VELVET_OWNER` | Tailscale Serve를 사용하는 경우 접속할 소유자의 로그인 이름 |

비공개 HTTPS로 사용할 때는 `VELVET_SITE`와 `VELVET_OWNER`를 설정하고 Tailscale Serve가 사용자 정보를 전달하도록 구성하세요. 외부 접속에 사용할 때는 신뢰하는 프록시를 통해서만 이 Mac의 세션에 접근할 수 있도록 설정합니다.

개인 사진과 보관함은 Git에서 제외합니다. 설치본마다 선택적으로 `VELVET_DATA/looks/`에 `pool.jpg`, `light.jpg`, `city.jpg`, `coast.jpg`, `court.jpg`, `noir.jpg`, `loft.jpg`, `island.jpg`를 두면 콘셉트 카드에 표시됩니다. 이 파일은 화면 예시로만 씁니다.

## 로컬 테스트

```sh
python -m pip install httpx2
python -m unittest discover -s tests -v
```

테스트는 임시 보관함과 모의 HTTP 응답을 사용합니다. 800개 강도 조합, 생성 요청, 모델 고정, 중복 방지, 차단과 오류 처리, 저장 및 다운로드를 검증합니다.

서체는 Pretendard와 Bodoni Moda를 사용합니다. 라이선스는 `static/fonts`에 포함돼 있습니다.

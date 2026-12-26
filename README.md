# 한이룸의 모델 스튜디오

로컬 전용 AI 모델 이미지 스튜디오입니다.
**Grok CLI 로그인만** 되어 있으면 바로 쓸 수 있습니다. (`XAI_API_KEY` 불필요)

- 인물 유지 (Identity Lock) — 스튜디오에서 생성한 가상 얼굴만 고정
- 프리셋 장면 프롬프트
- 커스텀 슬롯 빌더 (표정·포즈·헤어·의상·조명 등)
- 섹시 강도 / 노출 강도 조절
- 생성 결과는 내 PC `output/` 에만 저장
- 만 18세 이상 확인 후에만 생성

## 사전 준비

1. [Grok CLI](https://docs.x.ai/) 설치 후 로그인

```bash
grok login
```

로그인 정보는 **내 컴퓨터의** `~/.grok/auth.json` 에만 저장됩니다. 이 저장소에는 포함되지 않습니다.

2. Python 3.10+

## 설치 & 실행

```bash
git clone https://github.com/IrumHahn/hanirum-model-studio.git
cd hanirum-model-studio

python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python app.py
```

브라우저: [http://127.0.0.1:8766](http://127.0.0.1:8766)

상단 인증 배지에 본인 Grok 계정이 보이면 준비 완료입니다.

## 사용 흐름

1. 성인 확인
2. 프리셋 선택 또는 커스텀 빌더 조합
3. 섹시 강도와 노출 강도를 조절하고 미리보기로 확인한 뒤 생성
4. 갤러리에서 확인 · 「이 인물로 고정」으로 가상 캐릭터 등록

### 스타일 컨트롤

두 게이지를 1~10단계로 조절할 수 있습니다. **둘 다 10으로**를 눌러도 자동으로 생성되지는 않습니다.

- 섹시 강도는 자연스러운 스냅에서 강한 시선과 윤곽광을 강조한 표지 화보까지 표정과 자세, 명암을 바꿉니다.
- 노출 강도는 하이넥 긴소매에서 불투명한 투피스 수영복까지 옷의 재단을 바꿉니다. 프리셋이나 의상 슬롯은 색상과 소재의 기준입니다. 얼굴 위주 구도에서는 옷의 변화가 잘 보이지 않을 수 있습니다.
- 프리셋과 빌더의 미리보기는 Grok에 요청을 보내지 않습니다. 추가 지시는 그대로 반영되므로 의상이나 표정 지시가 서로 충돌하는지 확인하세요.
- Grok이 차단한 요청은 자동으로 다시 보내지 않습니다. 로그인 만료 및 모델 접근 오류는 별도로 안내합니다.

## 인증 방식

| 항목 | 설명 |
|------|------|
| 방식 | Grok CLI OIDC (`~/.grok/auth.json`) |
| API 키 | 필요 없음 |
| 토큰 갱신 | 만료 임박 시 `grok models`로 CLI 세션 갱신 후 유효기간 확인 |
| 저장소 | 토큰·개인 이미지는 **커밋하지 않음** |

## 로컬에만 남는 것

다음 경로는 `.gitignore` 로 제외됩니다.

- `output/` — 생성 이미지 · 갤러리
- `references/` — 인물 고정용 참조 이미지
- `data/characters.json` — 내 캐릭터 목록
- `data/adult_consent.json` — 기기의 성인 확인 여부
- `data/active_character.json` — 활성 인물

클론 직후에는 빈 상태로 시작됩니다.

## 모델

- `grok-imagine-image-2.0` (기본)
- `grok-imagine-image`

## 콘텐츠 정책

성인 가상 인물의 패션·글램·수영복 화보를 다룹니다. 모든 단계에 불투명한 의상을 지정합니다.
성행위, 미성년, 실존 인물 사진의 노출·성적 편집은 지원하지 않습니다.
고노출은 xAI 정책에 의해 차단될 수 있습니다.
생성·사용 책임은 사용자에게 있습니다.

## 폴더 구조

```
hanirum-model-studio/
├── app.py                 # FastAPI 서버 (port 8766)
├── auth.py                # ~/.grok/auth.json 리더
├── imagine.py             # Grok Imagine API
├── characters.py          # 로컬 인물 레지스트리
├── prompt_engine.py
├── data/
│   ├── presets.json       # 공유 프리셋
│   └── principles.json    # 공유 원칙 데이터
├── templates/
├── static/
├── references/            # (로컬) 참조 사진
└── output/                # (로컬) 생성 결과
```

## 로컬 검증

`python -m unittest discover -s tests -v`로 프리셋별 100개 게이지 조합, 미리보기와 생성의 일치, 로그인 및 차단 응답을 검사합니다. 실제 이미지를 생성하지 않습니다.

## 라이선스

MIT — 자유롭게 포크·수정·배포하세요.
Grok / xAI 서비스 이용은 각 서비스 약관을 따릅니다.

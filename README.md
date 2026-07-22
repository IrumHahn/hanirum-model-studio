# 한이룸의 모델 스튜디오

로컬 전용 AI 모델 이미지 스튜디오입니다.  
**Grok CLI 로그인만** 되어 있으면 바로 쓸 수 있습니다. (`XAI_API_KEY` 불필요)

- 인물 유지 (Identity Lock) — 참조 사진/갤러리 얼굴 고정 후 동일 인물로 장면 변경  
- 프리셋 장면 프롬프트  
- 커스텀 슬롯 빌더 (표정·포즈·헤어·의상·조명 등)  
- 섹시 강도 / 노출 강도 조절  
- 생성 결과는 내 PC `output/` 에만 저장  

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

1. (선택) 참조 사진 업로드 → 인물 고정  
2. 프리셋 선택 또는 커스텀 빌더 조합  
3. 섹시/노출 강도 조절 후 생성  
4. 갤러리에서 확인 · 「이 인물로 고정」으로 캐릭터 등록  

## 인증 방식

| 항목 | 설명 |
|------|------|
| 방식 | Grok CLI OIDC (`~/.grok/auth.json`) |
| API 키 | 필요 없음 |
| 토큰 갱신 | 만료 임박 시 refresh token 자동 시도 |
| 저장소 | 토큰·개인 이미지는 **커밋하지 않음** |

## 로컬에만 남는 것

다음 경로는 `.gitignore` 로 제외됩니다.

- `output/` — 생성 이미지 · 갤러리  
- `references/` — 업로드한 참조 사진  
- `data/characters.json` — 내 캐릭터 목록  
- `data/active_character.json` — 활성 인물  

클론 직후에는 빈 상태로 시작됩니다.

## 모델

- `grok-imagine-image-quality` (기본)  
- `grok-imagine-image`  

## 콘텐츠 정책

가이드 원칙: **노출이 아니라 긴장감(텐션)·표정·질감**.  
xAI 정책에 의해 차단될 수 있는 명시적 콘텐츠는 의도적으로 다루지 않습니다.  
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

## 라이선스

MIT — 자유롭게 포크·수정·배포하세요.  
Grok / xAI 서비스 이용은 각 서비스 약관을 따릅니다.

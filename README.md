# pickle-miniapps

피클(Pickle) 미니앱 소스 코드 모음입니다. 개인 계좌·보유 수량·예수금·실명 등 민감 정보는 모두 제거하고 샘플 데이터로 분리해 공개합니다.

## 🔗 라이브 데모

### 👉 **https://pickle-miniapps.onrender.com/**

Render에 배포된 `my-portfolio` 앱을 브라우저에서 바로 사용해 볼 수 있습니다.
(무료 플랜이라 오랜만에 접속하면 인스턴스가 깨어나는 데 잠시 걸릴 수 있습니다.)

## 포함 앱

### `my-portfolio/` — 내 포트폴리오 (차트 탭 포함)

- 계좌별·종목 합산 평가금액, 비중, 수익률, 매매 원칙(최대 비중 상한·손절 기준) 점검
- **매매 원칙 프롬프트 바** (포트폴리오 탭 상단)
  - 한국어·영어 한 줄 입력으로 매매 원칙을 숫자 규칙으로 바꿔 바로 점검합니다. 외부 API·키 없이 브라우저에서만 동작합니다.
  - 예시: `종목당 비중 20% 이하, 손절 -10%, 현금 비중 30% 이상, RSI 30 이하 관심`
  - 지원 규칙
    - 종목당 최대 비중 상한: `비중 20%`, `종목당 15% 이하`, `max weight 20%`
    - 손절 점검 기준: `손절 -10%`, `손절선 7%`, `stop loss 8%`
    - 최소 현금·CMA 비중 목표: `현금 30% 이상`, `cash 25%`
    - 익절 점검 기준: `익절 +20%`, `목표 수익률 15%`, `take profit 25%`
    - 미국 밴드 RSI·MFI 관심 기준: `RSI 25 이하`, `MFI 15 이하`
    - 숫자 기준으로 바꿀 수 없는 문구는 **메모 규칙**으로 남겨 입력 내용을 버리지 않습니다.
  - `적용` 버튼 또는 Enter로 반영하고, 바로 누를 수 있는 예시 칩도 함께 제공합니다.
  - 활성 규칙은 삭제 가능한 칩으로 보이며, 현재 포트폴리오 기준 실시간 점검 결과를 함께 표시합니다.
    (예: `비중 초과 1건`, `손절 점검 0건`, `현금 비중 35.1% (목표 30% 이상 충족)`, `익절 점검 1건`)
  - 입력한 규칙은 브라우저 `localStorage`에 저장됩니다.
    (`custom_rules_v1`, `rule_max_weight`, `rule_stop_loss`, `rule_min_cash`, `rule_take_profit`, `rule_rsi_buy`, `rule_mfi_buy`)
- **차트 탭**: HTML5 Canvas 기반 캔들스틱 차트 + 거래량 + 기술적 지표
  - 지원 시간봉: 일봉(`1d`), 주봉(`1w`), 4시간(`4h`), 1시간(`1h`)
  - 지표: 볼린저밴드(20, 2), 엔벨로프(20, ±10%), 이동평균(SMA 20), RSI(14), MFI(14), 거래량
  - **⚙ 커스텀 지표 패널**: 지표 칩 옆 `⚙ 커스텀` 버튼으로 펼치는 인라인 설정 패널
    - 볼린저밴드: 기간 · 표준편차 승수
    - 엔벨로프: 기간 · 폭(%)
    - 이동평균선: SMA·EMA를 자유롭게 추가·삭제 (빠른 추가 `SMA 5`, `SMA 60`, `EMA 12`, `EMA 26`, 직접 입력)
    - RSI: 기간 · 과매도선 · 과매수선
    - MFI: 기간 · 하단 신호선
    - 종목별 커스텀 가격선: 라벨 + 가격을 추가·삭제하면 캔버스에 함께 표시 (예: `목표가`, `손절선`, `지지선`)
    - `기본값 복원` 버튼으로 `@mr_mam_stock` 기본값(BB 20/2, ENV 20/±10%, SMA 20, RSI 14/30/70, MFI 14/10)으로 되돌립니다.
    - 모든 지표는 `chartData.bars`로부터 브라우저에서 즉시 다시 계산되므로, 값을 바꾸면 백엔드 요청 없이 바로 차트에 반영됩니다.
    - 설정은 `localStorage`(`chart_cfg_v1`), 종목별 가격선은 `localStorage`(`chart_lines_v1`, `시장:코드` 키)에 저장됩니다.
  - 조작: 좌우 드래그(과거 이동), 확대/축소, 최신 이동, 탭/호버 십자선 수치 조회
  - 기준선: 보유 종목 평균 단가(`내 평단`), 사용자 지정 가격선(`custom_lines`), 차트 탭에서 추가한 커스텀 가격선
- **종목 검색**: 국내(네이버 증권 자동완성) · 미국(Yahoo Finance 검색)
- **데이터 소스**: 네이버 증권 API / fchart(국내), Yahoo Finance Chart API(미국·환율)

## 로컬에서 직접 실행하기

```bash
cd my-portfolio
pip install -r requirements.txt
python app.py
```

브라우저에서 `http://localhost:5000`으로 접속하면 바로 사용할 수 있습니다.

## 무료 클라우드 배포 (Render / Railway 등)

- **Root Directory**: `my-portfolio`
- **Build Command**: `pip install -r requirements.txt`
- **Start Command**: `gunicorn app:app`
- 배포 주소: https://pickle-miniapps.onrender.com/

## 개인 데이터 분리 방법

`my-portfolio/data.sample.json`을 `my-portfolio/portfolio_data.json`으로 복사해 실제 계좌·보유 종목을 입력하세요. `portfolio_data.json`은 `.gitignore`에 등록되어 있어 Git에 커밋되지 않습니다.

## 파일 구조

```text
pickle-miniapps/
├── .gitignore
├── README.md
└── my-portfolio/
    ├── app.py              # Flask 백엔드 (정적 화면 + 시세·차트·검색 API)
    ├── index.html          # 프런트엔드 (포트폴리오 + 차트 탭, 프롬프트 규칙·커스텀 지표 엔진 포함)
    ├── data.sample.json    # 샘플 포트폴리오 데이터
    └── requirements.txt    # Python 의존성
```

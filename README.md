# pickle-miniapps

피클(Pickle) 미니앱 소스 코드 모음입니다. 개인 계좌·보유 수량·예수금·실명 등 민감 정보는 모두 제거하고 샘플 데이터로 분리해 공개합니다.

## 포함 앱

### `my-portfolio/` — 내 포트폴리오 (차트 탭 포함)
- 계좌별·종목 합산 평가금액, 비중, 수익률, 매매 원칙(최대 비중 상한·손절 기준) 점검
- **차트 탭**: HTML5 Canvas 기반 캔들스틱 차트 + 거래량 + 기술적 지표
  - 지원 시간봉: 일봉(`1d`), 주봉(`1w`), 4시간(`4h`), 1시간(`1h`)
  - 지표: 볼린저밴드(20, 2), 엔벨로프(20, ±10%), 20선(SMA), RSI(14), MFI(14)
  - 조작: 좌우 드래그(과거 이동), 확대/축소, 최신 이동, 탭/호버 십자선 수치 조회
  - 기준선: 보유 종목 평균 단가(`내 평단`) 및 사용자 지정 가격선(`custom_lines`)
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

## 개인 데이터 분리 방법

`my-portfolio/data.sample.json`을 `my-portfolio/portfolio_data.json`으로 복사해 실제 계좌·보유 종목을 입력하세요. `portfolio_data.json`은 `.gitignore`에 등록되어 있어 Git에 커밋되지 않습니다.

## 파일 구조

```text
pickle-miniapps/
├── .gitignore
├── README.md
└── my-portfolio/
    ├── app.py              # Flask 백엔드 (정적 화면 + 시세·차트·검색 API)
    ├── index.html          # 프런트엔드 (포트폴리오 + 차트 탭)
    ├── data.sample.json    # 샘플 포트폴리오 데이터
    └── requirements.txt    # Python 의존성
```

# 🕷️ WebScraper Pro

Listly 스타일 웹 크롤링 도구 — Python + GitHub

## 주요 기능

| 기능 | Listly | 이 프로젝트 |
|------|--------|------------|
| 전체 페이지 수집 | ✅ Whole | ✅ `scrape_whole()` |
| 부분 수집 | ✅ Part | ✅ `scrape_part(selector)` |
| 멀티 URL 동시 수집 | ✅ Multi-tab | ✅ `MultiScraper` |
| 동적 페이지(JS) | ✅ | ✅ `DynamicScraper` (Playwright) |
| Auto-Scroll | ✅ | ✅ `auto_scroll()` |
| Auto-Click (더보기) | ✅ | ✅ `auto_click()` |
| 스케줄러 | ✅ | ✅ `ScraperScheduler` |
| Excel 내보내기 | ✅ | ✅ openpyxl |
| CSV/JSON 내보내기 | ✅ | ✅ pandas |
| 프록시 지원 | ✅ | ✅ 프록시 로테이션 |
| 이메일 알림 | ✅ | ✅ SMTP |
| REST API | ✅ | ✅ FastAPI |
| 웹 UI | ✅ | ✅ Streamlit |

---

## 설치

```bash
git clone https://github.com/your-id/webscraper-pro
cd webscraper-pro

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 동적 페이지 지원용 브라우저 설치
playwright install chromium

# 환경변수 설정
cp .env.example .env
```

---

## 빠른 시작

### Phase 1 — 기본 스크래핑

```python
from scraper.base import BaseScraper

with BaseScraper() as scraper:
    # 전체 페이지 수집
    result = scraper.scrape_whole("https://quotes.toscrape.com")
    print(result.data[:3])

    # 부분 수집 (CSS 셀렉터)
    result = scraper.scrape_part(
        "https://quotes.toscrape.com",
        selector=".quote"
    )
    print(f"{len(result.data)}개 인용구 수집")
```

### Phase 2 — 동적 페이지 (JS, 무한 스크롤)

```python
import asyncio
from scraper.dynamic import DynamicScraper

async def main():
    async with DynamicScraper() as scraper:
        result = await scraper.scrape_part(
            url="https://infinite-scroll-example.com",
            selector=".item",
            auto_scroll=True,
            load_more_selector="button.load-more",
        )
        print(f"{len(result.data)}개 아이템")

asyncio.run(main())
```

### Phase 3 — 멀티 URL 병렬 수집

```python
from scraper.multi import MultiScraper

urls = MultiScraper.paginate_url("https://books.toscrape.com/catalogue/page", 1, 5, "page")
scraper = MultiScraper(max_concurrent=3)
results = scraper.run(urls, selector=".product_pod")

from exporters.exporter import multi_results_to_excel
path = multi_results_to_excel(results)
print(f"저장됨: {path}")
```

### Phase 4 — 스케줄러

```python
from scheduler.scheduler import ScraperScheduler, ScrapeJob

job = ScrapeJob(
    job_id="daily_prices",
    urls=["https://example.com/prices"],
    selector=".price",
    export_format="excel",
    notify_email=True,
)

scheduler = ScraperScheduler()
scheduler.add_cron_job(job, "0 9 * * *")  # 매일 오전 9시
scheduler.start()
```

### Phase 5 — API 서버 & UI

```bash
# API 서버 실행
uvicorn api.main:app --reload --host 0.0.0.0 --port 8000

# Streamlit UI 실행
streamlit run app.py
```

---

## 프로젝트 구조

```
webscraper_pro/
├── scraper/
│   ├── base.py        # Phase 1: 정적 HTTP 스크래퍼
│   ├── dynamic.py     # Phase 2: Playwright 동적 스크래퍼
│   └── multi.py       # Phase 3: 비동기 멀티 URL
├── exporters/
│   └── exporter.py    # CSV / JSON / Excel 내보내기
├── scheduler/
│   └── scheduler.py   # Phase 4: 자동 스케줄 수집
├── api/
│   └── main.py        # Phase 5: FastAPI REST API
├── utils/
│   ├── config.py      # 환경변수 설정
│   └── logger.py      # loguru 로거
├── tests/
│   └── test_base.py   # pytest 단위 테스트
├── app.py             # Streamlit 웹 UI
├── requirements.txt
└── .env.example
```

---

## 테스트

```bash
pytest tests/ -v
```

---

## GitHub Actions CI

`.github/workflows/ci.yml` 자동 생성 권장:
- push 시 `pytest` 자동 실행
- Python 3.11 환경

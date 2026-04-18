"""
api/main.py — Phase 5: FastAPI REST API 서버
모든 스크래퍼 기능을 HTTP API로 노출합니다.

엔드포인트:
  POST /scrape/whole        — 단일 URL 전체 수집
  POST /scrape/part         — 단일 URL 부분 수집 (셀렉터)
  POST /scrape/multi        — 멀티 URL 수집
  GET  /jobs                — 스케줄 작업 목록
  POST /jobs                — 스케줄 작업 등록
  DELETE /jobs/{job_id}     — 스케줄 작업 삭제
  GET  /health              — 헬스체크
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, HttpUrl, Field

from scraper.base import BaseScraper, ScrapeResult
from scraper.multi import MultiScraper
from exporters.exporter import to_csv, to_json, to_excel, multi_results_to_excel
from scheduler.scheduler import ScraperScheduler, ScrapeJob
from utils.config import config
from utils.logger import logger

app = FastAPI(
    title="WebScraper Pro API",
    description="Listly 유사 웹 크롤링 REST API",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_scheduler = ScraperScheduler()
_scheduler.start()

# ── 요청/응답 스키마 ──────────────────────────────────────────────────────────

class ScrapeWholeRequest(BaseModel):
    url: HttpUrl
    export: str = Field("json", description="json | csv | excel")

class ScrapePartRequest(BaseModel):
    url: HttpUrl
    selector: str = Field(..., description="CSS 셀렉터 (예: '.product-card')")
    export: str = "json"

class MultiScrapeRequest(BaseModel):
    urls: list[HttpUrl]
    selector: str | None = None
    max_concurrent: int = Field(5, ge=1, le=20)
    export: str = "excel"

class JobCreateRequest(BaseModel):
    job_id: str
    urls: list[HttpUrl]
    selector: str | None = None
    export_format: str = "excel"
    schedule_type: str = Field("interval", description="interval | cron")
    interval_minutes: int = 60
    cron_expr: str = "0 9 * * *"
    notify_email: bool = False
    description: str = ""

class ScrapeResponse(BaseModel):
    url: str
    status_code: int
    row_count: int
    elapsed_ms: float
    data: list[dict[str, Any]] | None = None
    export_path: str | None = None
    error: str | None = None


# ── 헬퍼 ─────────────────────────────────────────────────────────────────────

def _export(data: list[dict], fmt: str, results: list[ScrapeResult] | None = None) -> str:
    config.ensure_output_dir()
    if fmt == "csv":
        return str(to_csv(data))
    elif fmt == "excel":
        if results:
            return str(multi_results_to_excel(results))
        return str(to_excel(data))
    else:
        return str(to_json(data))


# ── 엔드포인트 ────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok", "version": "1.0.0"}


@app.post("/scrape/whole", response_model=ScrapeResponse)
def scrape_whole(req: ScrapeWholeRequest):
    with BaseScraper() as scraper:
        result = scraper.scrape_whole(str(req.url))

    export_path = None
    if req.export != "none":
        export_path = _export(result.data, req.export)

    return ScrapeResponse(
        url=result.url,
        status_code=result.status_code,
        row_count=len(result.data),
        elapsed_ms=round(result.elapsed_ms, 1),
        data=result.data if req.export == "none" else None,
        export_path=export_path,
        error=result.error,
    )


@app.post("/scrape/part", response_model=ScrapeResponse)
def scrape_part(req: ScrapePartRequest):
    with BaseScraper() as scraper:
        result = scraper.scrape_part(str(req.url), req.selector)

    export_path = None
    if req.export != "none":
        export_path = _export(result.data, req.export)

    return ScrapeResponse(
        url=result.url,
        status_code=result.status_code,
        row_count=len(result.data),
        elapsed_ms=round(result.elapsed_ms, 1),
        data=result.data if req.export == "none" else None,
        export_path=export_path,
        error=result.error,
    )


@app.post("/scrape/multi")
def scrape_multi(req: MultiScrapeRequest, background_tasks: BackgroundTasks):
    urls = [str(u) for u in req.urls]
    scraper = MultiScraper(max_concurrent=req.max_concurrent)
    results = scraper.run(urls, selector=req.selector, show_progress=False)

    all_data = [row for r in results for row in r.data]
    export_path = _export(all_data, req.export, results)

    return {
        "total_urls": len(urls),
        "success_count": sum(1 for r in results if r.success),
        "total_rows": len(all_data),
        "export_path": export_path,
        "results": [
            {
                "url": r.url,
                "status": r.status_code,
                "rows": len(r.data),
                "error": r.error,
            }
            for r in results
        ],
    }


@app.get("/jobs")
def list_jobs():
    return {"jobs": _scheduler.list_jobs()}


@app.post("/jobs", status_code=201)
def create_job(req: JobCreateRequest):
    job = ScrapeJob(
        job_id=req.job_id,
        urls=[str(u) for u in req.urls],
        selector=req.selector,
        export_format=req.export_format,
        notify_email=req.notify_email,
        description=req.description,
    )
    try:
        if req.schedule_type == "cron":
            _scheduler.add_cron_job(job, req.cron_expr)
        else:
            _scheduler.add_interval_job(job, minutes=req.interval_minutes)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return {"message": f"작업 '{req.job_id}' 등록 완료"}


@app.delete("/jobs/{job_id}")
def delete_job(job_id: str):
    try:
        _scheduler.remove_job(job_id)
    except Exception as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {"message": f"작업 '{job_id}' 삭제 완료"}


@app.get("/download/{filename}")
def download_file(filename: str):
    """내보낸 파일 다운로드"""
    path = config.OUTPUT_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="파일 없음")
    return FileResponse(path, filename=filename)

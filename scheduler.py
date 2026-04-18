"""
scheduler/scheduler.py — Phase 4: 자동 수집 스케줄러
APScheduler 기반. Listly '스케줄러' 기능 구현.

기능:
  - 주기적 자동 수집 (cron / interval)
  - 완료 시 이메일 알림
  - 작업 상태 조회
"""
from __future__ import annotations

import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Callable

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from utils.config import config
from utils.logger import logger


@dataclass
class ScrapeJob:
    """스케줄 작업 정의"""
    job_id: str
    urls: list[str]
    selector: str | None = None
    export_format: str = "excel"          # "csv" | "json" | "excel"
    output_dir: Path = field(default_factory=lambda: config.OUTPUT_DIR)
    notify_email: bool = False
    description: str = ""


class ScraperScheduler:
    """
    스케줄 기반 자동 수집 관리자

    사용 예:
        scheduler = ScraperScheduler()
        scheduler.add_interval_job(job, hours=1)
        scheduler.start()
    """

    def __init__(self) -> None:
        self._scheduler = BackgroundScheduler(
            job_defaults={"coalesce": True, "max_instances": 1}
        )
        self._jobs: dict[str, ScrapeJob] = {}

    # ── 작업 등록 ──────────────────────────────────────────────────────────

    def add_interval_job(
        self,
        job: ScrapeJob,
        hours: int = 0,
        minutes: int = 0,
        seconds: int = 0,
    ) -> None:
        """
        일정 간격으로 반복 실행

        예: 1시간마다 → add_interval_job(job, hours=1)
        """
        if not (hours or minutes or seconds):
            raise ValueError("최소 하나의 시간 단위를 지정하세요")

        self._jobs[job.job_id] = job
        self._scheduler.add_job(
            func=self._execute_job,
            trigger=IntervalTrigger(hours=hours, minutes=minutes, seconds=seconds),
            id=job.job_id,
            args=[job],
            name=job.description or job.job_id,
            replace_existing=True,
        )
        logger.info(
            f"[scheduler] 인터벌 작업 등록: {job.job_id} "
            f"(매 {hours}h {minutes}m {seconds}s)"
        )

    def add_cron_job(
        self,
        job: ScrapeJob,
        cron_expr: str,
    ) -> None:
        """
        Cron 표현식으로 실행 시각 지정

        예: 매일 오전 9시 → cron_expr="0 9 * * *"
        """
        h, m, dom, month, dow = cron_expr.strip().split()
        self._jobs[job.job_id] = job
        self._scheduler.add_job(
            func=self._execute_job,
            trigger=CronTrigger(
                hour=h, minute=m, day=dom, month=month, day_of_week=dow
            ),
            id=job.job_id,
            args=[job],
            name=job.description or job.job_id,
            replace_existing=True,
        )
        logger.info(f"[scheduler] Cron 작업 등록: {job.job_id} ({cron_expr})")

    def remove_job(self, job_id: str) -> None:
        self._scheduler.remove_job(job_id)
        self._jobs.pop(job_id, None)
        logger.info(f"[scheduler] 작업 제거: {job_id}")

    def list_jobs(self) -> list[dict[str, Any]]:
        return [
            {
                "id": j.id,
                "name": j.name,
                "next_run": str(j.next_run_time),
                "trigger": str(j.trigger),
            }
            for j in self._scheduler.get_jobs()
        ]

    # ── 스케줄러 제어 ──────────────────────────────────────────────────────

    def start(self) -> None:
        self._scheduler.start()
        logger.info("[scheduler] 스케줄러 시작")

    def stop(self) -> None:
        self._scheduler.shutdown(wait=False)
        logger.info("[scheduler] 스케줄러 중지")

    # ── 실행 로직 ──────────────────────────────────────────────────────────

    def _execute_job(self, job: ScrapeJob) -> None:
        """스케줄 작업 실행 — 수집 → 내보내기 → (선택) 이메일 알림"""
        from scraper.multi import MultiScraper
        from exporters.exporter import to_csv, to_json, to_excel, multi_results_to_excel

        logger.info(f"[scheduler] 작업 실행: {job.job_id} ({len(job.urls)} URLs)")

        scraper = MultiScraper()
        results = scraper.run(job.urls, selector=job.selector, show_progress=False)

        all_data = [row for r in results for row in r.data]

        # 내보내기
        fmt = job.export_format.lower()
        if fmt == "csv":
            path = to_csv(all_data, output_dir=job.output_dir)
        elif fmt == "json":
            path = to_json(all_data, output_dir=job.output_dir)
        else:
            path = multi_results_to_excel(results, output_dir=job.output_dir)

        logger.info(f"[scheduler] 작업 완료: {job.job_id} → {path}")

        if job.notify_email:
            self._send_notification(job, path, len(all_data))

    # ── 이메일 알림 ───────────────────────────────────────────────────────

    @staticmethod
    def _send_notification(job: ScrapeJob, output_path: Path, row_count: int) -> None:
        if not all([config.SMTP_USER, config.SMTP_PASS, config.NOTIFY_TO]):
            logger.warning("[scheduler] 이메일 설정 없음 — 알림 건너뜀")
            return

        msg = EmailMessage()
        msg["Subject"] = f"[WebScraper] '{job.job_id}' 수집 완료"
        msg["From"] = config.SMTP_USER
        msg["To"] = config.NOTIFY_TO
        msg.set_content(
            f"작업 ID : {job.job_id}\n"
            f"수집 URL 수 : {len(job.urls)}\n"
            f"총 수집 행 수 : {row_count}\n"
            f"저장 파일 : {output_path}\n"
        )

        try:
            with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT) as smtp:
                smtp.starttls()
                smtp.login(config.SMTP_USER, config.SMTP_PASS)
                smtp.send_message(msg)
            logger.info(f"[scheduler] 이메일 발송 완료 → {config.NOTIFY_TO}")
        except Exception as exc:
            logger.error(f"[scheduler] 이메일 발송 실패: {exc}")

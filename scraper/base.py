"""
scraper/base.py — Phase 1: 기본 HTTP 스크래퍼
requests + BeautifulSoup4 기반. 정적 페이지 대상.

기능:
  - 전체 페이지 수집 (whole)
  - CSS 셀렉터 기반 부분 수집 (part)
  - User-Agent 로테이션
  - 재시도 로직 (tenacity)
  - 프록시 지원
"""
from __future__ import annotations

import time
import random
from dataclasses import dataclass, field
from typing import Any

import requests
from bs4 import BeautifulSoup
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
)

from utils.config import config
from utils.logger import logger

# ── 기본 User-Agent 풀 ─────────────────────────────────────────────────────
_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1",
]


@dataclass
class ScrapeResult:
    """스크래핑 결과 단위"""
    url: str
    status_code: int
    data: list[dict[str, Any]]
    error: str | None = None
    elapsed_ms: float = 0.0

    @property
    def success(self) -> bool:
        return self.error is None and self.status_code == 200

    def __repr__(self) -> str:
        return (
            f"ScrapeResult(url={self.url!r}, "
            f"rows={len(self.data)}, ok={self.success})"
        )


class BaseScraper:
    """
    정적 HTML 페이지 스크래퍼

    Parameters
    ----------
    delay : float
        요청 간 딜레이(초). 서버 부하 방지.
    timeout : int
        요청 타임아웃(초).
    use_proxy : bool
        .env의 프록시 설정 사용 여부.
    rotate_ua : bool
        User-Agent 랜덤 로테이션 여부.
    """

    def __init__(
        self,
        delay: float = config.REQUEST_DELAY,
        timeout: int = config.REQUEST_TIMEOUT,
        use_proxy: bool = False,
        rotate_ua: bool = True,
    ) -> None:
        self.delay = delay
        self.timeout = timeout
        self.proxies = config.proxies if use_proxy else None
        self.rotate_ua = rotate_ua
        self._session = requests.Session()

    # ── 내부 헬퍼 ──────────────────────────────────────────────────────────

    def _headers(self) -> dict[str, str]:
        ua = random.choice(_USER_AGENTS) if self.rotate_ua else _USER_AGENTS[0]
        return {
            "User-Agent": ua,
            "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type((requests.ConnectionError, requests.Timeout)),
        reraise=True,
    )
    def _get(self, url: str) -> requests.Response:
        resp = self._session.get(
            url,
            headers=self._headers(),
            proxies=self.proxies,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp

    # ── Public API ─────────────────────────────────────────────────────────

    def scrape_whole(self, url: str) -> ScrapeResult:
        """
        전체 페이지 수집 (Listly 'Whole' 기능)
        페이지 내 모든 텍스트·링크·이미지를 구조화하여 반환합니다.
        """
        t0 = time.perf_counter()
        try:
            resp = self._get(url)
            soup = BeautifulSoup(resp.text, "lxml")
            data = self._extract_whole(soup, url)
            elapsed = (time.perf_counter() - t0) * 1000
            logger.info(f"[whole] {url} → {len(data)} rows ({elapsed:.0f}ms)")
            time.sleep(self.delay)
            return ScrapeResult(url=url, status_code=resp.status_code,
                                data=data, elapsed_ms=elapsed)
        except Exception as exc:
            logger.error(f"[whole] {url} failed: {exc}")
            return ScrapeResult(url=url, status_code=0, data=[], error=str(exc))

    def scrape_part(self, url: str, selector: str) -> ScrapeResult:
        """
        부분 수집 (Listly 'Part' 기능)
        CSS 셀렉터로 특정 영역만 추출합니다.

        Parameters
        ----------
        selector : str
            CSS 셀렉터 (예: ".product-card", "table.price-list")
        """
        t0 = time.perf_counter()
        try:
            resp = self._get(url)
            soup = BeautifulSoup(resp.text, "lxml")
            elements = soup.select(selector)
            if not elements:
                logger.warning(f"[part] selector '{selector}' matched 0 elements on {url}")
            data = [self._element_to_dict(el, idx) for idx, el in enumerate(elements)]
            elapsed = (time.perf_counter() - t0) * 1000
            logger.info(f"[part] {url} selector='{selector}' → {len(data)} items ({elapsed:.0f}ms)")
            time.sleep(self.delay)
            return ScrapeResult(url=url, status_code=resp.status_code,
                                data=data, elapsed_ms=elapsed)
        except Exception as exc:
            logger.error(f"[part] {url} failed: {exc}")
            return ScrapeResult(url=url, status_code=0, data=[], error=str(exc))

    def scrape_table(self, url: str, table_index: int = 0) -> ScrapeResult:
        """
        HTML <table> 추출 — pandas read_html 활용
        """
        import pandas as pd
        t0 = time.perf_counter()
        try:
            resp = self._get(url)
            tables = pd.read_html(resp.text)
            if table_index >= len(tables):
                raise IndexError(f"table_index={table_index} but page has {len(tables)} tables")
            df = tables[table_index]
            data = df.to_dict(orient="records")
            elapsed = (time.perf_counter() - t0) * 1000
            logger.info(f"[table] {url} table[{table_index}] → {len(data)} rows ({elapsed:.0f}ms)")
            time.sleep(self.delay)
            return ScrapeResult(url=url, status_code=resp.status_code,
                                data=data, elapsed_ms=elapsed)
        except Exception as exc:
            logger.error(f"[table] {url} failed: {exc}")
            return ScrapeResult(url=url, status_code=0, data=[], error=str(exc))

    # ── 데이터 파싱 헬퍼 ───────────────────────────────────────────────────

    @staticmethod
    def _extract_whole(soup: BeautifulSoup, base_url: str) -> list[dict]:
        """전체 페이지에서 의미있는 텍스트 블록을 행 단위로 추출"""
        rows: list[dict] = []
        tags = ["h1", "h2", "h3", "h4", "p", "li", "td", "th", "span", "a"]
        for tag in soup.find_all(tags):
            text = tag.get_text(separator=" ", strip=True)
            if not text or len(text) < 3:
                continue
            rows.append({
                "tag": tag.name,
                "text": text,
                "href": tag.get("href", ""),
                "class": " ".join(tag.get("class", [])),
                "source_url": base_url,
            })
        return rows

    @staticmethod
    def _element_to_dict(el: Any, idx: int) -> dict:
        """BeautifulSoup 요소 → dict"""
        return {
            "index": idx,
            "tag": el.name,
            "text": el.get_text(separator=" ", strip=True),
            "html": str(el),
            "href": el.get("href", el.find("a")["href"] if el.find("a") else ""),
            "src": el.get("src", el.find("img")["src"] if el.find("img") else ""),
            "class": " ".join(el.get("class", [])),
        }

    def close(self) -> None:
        self._session.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

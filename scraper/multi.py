"""
scraper/multi.py — Phase 3: 멀티 URL 병렬 수집
asyncio + aiohttp 기반. Listly '멀티탭/그룹 추출' 기능 구현.

기능:
  - URL 목록 비동기 병렬 처리
  - 동시 요청 수 제한 (Semaphore)
  - 진행 상황 tqdm 표시
  - 프록시 로테이션
"""
from __future__ import annotations

import asyncio
import time
from typing import Callable

import aiohttp
from bs4 import BeautifulSoup
from tqdm.asyncio import tqdm_asyncio

from scraper.base import ScrapeResult, BaseScraper
from utils.config import config
from utils.logger import logger


class MultiScraper:
    """
    여러 URL을 비동기로 병렬 수집

    Parameters
    ----------
    max_concurrent : int
        동시 요청 최대 수 (기본 config 값)
    delay : float
        각 요청 후 딜레이(초)
    proxy_list : list[str] | None
        프록시 URL 목록. 순환 로테이션.
        예: ["http://proxy1:8080", "http://proxy2:8080"]
    """

    def __init__(
        self,
        max_concurrent: int = config.MAX_CONCURRENT,
        delay: float = config.REQUEST_DELAY,
        proxy_list: list[str] | None = None,
    ) -> None:
        self.max_concurrent = max_concurrent
        self.delay = delay
        self.proxy_list = proxy_list or []
        self._proxy_idx = 0

    def _next_proxy(self) -> str | None:
        if not self.proxy_list:
            return None
        proxy = self.proxy_list[self._proxy_idx % len(self.proxy_list)]
        self._proxy_idx += 1
        return proxy

    # ── 단일 URL 비동기 fetch ──────────────────────────────────────────────

    async def _fetch(
        self,
        session: aiohttp.ClientSession,
        url: str,
        selector: str | None,
        semaphore: asyncio.Semaphore,
    ) -> ScrapeResult:
        async with semaphore:
            t0 = time.perf_counter()
            proxy = self._next_proxy()
            try:
                async with session.get(url, proxy=proxy, timeout=aiohttp.ClientTimeout(total=config.REQUEST_TIMEOUT)) as resp:
                    html = await resp.text()
                    soup = BeautifulSoup(html, "lxml")

                    if selector:
                        elements = soup.select(selector)
                        data = [BaseScraper._element_to_dict(el, i) for i, el in enumerate(elements)]
                    else:
                        data = BaseScraper._extract_whole(soup, url)

                    elapsed = (time.perf_counter() - t0) * 1000
                    await asyncio.sleep(self.delay)
                    return ScrapeResult(
                        url=url,
                        status_code=resp.status,
                        data=data,
                        elapsed_ms=elapsed,
                    )
            except Exception as exc:
                logger.error(f"[multi] {url} failed: {exc}")
                return ScrapeResult(url=url, status_code=0, data=[], error=str(exc))

    # ── Public API ─────────────────────────────────────────────────────────

    async def scrape_all(
        self,
        urls: list[str],
        selector: str | None = None,
        on_result: Callable[[ScrapeResult], None] | None = None,
        show_progress: bool = True,
    ) -> list[ScrapeResult]:
        """
        URL 목록 전체를 비동기 병렬 수집

        Parameters
        ----------
        urls : list[str]
            수집할 URL 목록
        selector : str | None
            None이면 전체 수집, CSS 셀렉터 지정 시 부분 수집
        on_result : callable | None
            각 결과 수신 시 호출되는 콜백 함수
        show_progress : bool
            tqdm 진행바 표시 여부
        Returns
        -------
        list[ScrapeResult] : URL 순서 보존
        """
        semaphore = asyncio.Semaphore(self.max_concurrent)
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 Chrome/124.0 Safari/537.36"
            )
        }

        connector = aiohttp.TCPConnector(limit=self.max_concurrent, ssl=False)
        async with aiohttp.ClientSession(headers=headers, connector=connector) as session:
            tasks = [
                self._fetch(session, url, selector, semaphore)
                for url in urls
            ]

            results: list[ScrapeResult] = []
            if show_progress:
                async for result in tqdm_asyncio.as_completed(
                    tasks, total=len(tasks), desc="수집 중"
                ):
                    r = await result
                    results.append(r)
                    if on_result:
                        on_result(r)
            else:
                gathered = await asyncio.gather(*tasks)
                results = list(gathered)
                if on_result:
                    for r in results:
                        on_result(r)

        success = sum(1 for r in results if r.success)
        logger.info(f"[multi] 완료 {success}/{len(urls)} 성공")
        return results

    def run(
        self,
        urls: list[str],
        selector: str | None = None,
        on_result: Callable[[ScrapeResult], None] | None = None,
        show_progress: bool = True,
    ) -> list[ScrapeResult]:
        """동기 인터페이스 — asyncio.run() 래퍼"""
        return asyncio.run(
            self.scrape_all(urls, selector, on_result, show_progress)
        )

    # ── 유틸: URL 목록 파일 로드 ──────────────────────────────────────────

    @staticmethod
    def load_urls_from_file(path: str) -> list[str]:
        """
        텍스트 파일에서 URL 목록 로드
        한 줄에 URL 하나. # 으로 시작하는 줄은 무시.
        """
        with open(path, encoding="utf-8") as f:
            urls = [
                line.strip()
                for line in f
                if line.strip() and not line.startswith("#")
            ]
        logger.info(f"URL 목록 로드: {len(urls)}개 from {path}")
        return urls

    @staticmethod
    def paginate_url(
        base_url: str,
        start: int = 1,
        end: int = 10,
        param: str = "page",
    ) -> list[str]:
        """
        페이지네이션 URL 자동 생성
        예: paginate_url("https://example.com/items", 1, 5, "page")
            → ["https://example.com/items?page=1", ..., "?page=5"]
        """
        from urllib.parse import urlencode, urlparse, parse_qs, urlunparse
        parsed = urlparse(base_url)
        urls = []
        for i in range(start, end + 1):
            qs = parse_qs(parsed.query)
            qs[param] = [str(i)]
            new_query = "&".join(f"{k}={v[0]}" for k, v in qs.items())
            urls.append(urlunparse(parsed._replace(query=new_query)))
        return urls

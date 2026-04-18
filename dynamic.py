"""
scraper/dynamic.py — Phase 2: 동적 페이지 스크래퍼
Playwright 기반 — JS 렌더링, Auto-Scroll, Auto-Click 지원

사용 전 필수: playwright install chromium

기능:
  - JS 렌더링된 SPA 크롤링
  - auto_scroll(): 무한 스크롤 자동화
  - auto_click(): "더보기" 버튼 반복 클릭
  - 스크린샷 캡처
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

from playwright.async_api import async_playwright, Page, Browser

from scraper.base import ScrapeResult, BaseScraper
from utils.config import config
from utils.logger import logger


class DynamicScraper:
    """
    Playwright 기반 동적 페이지 스크래퍼

    Parameters
    ----------
    headless : bool
        브라우저 헤드리스 모드 여부 (기본 True)
    slow_mo : int
        각 동작 사이 딜레이(ms) — 디버그용
    """

    def __init__(
        self,
        headless: bool = True,
        slow_mo: int = 0,
        timeout: int = config.REQUEST_TIMEOUT * 1000,
    ) -> None:
        self.headless = headless
        self.slow_mo = slow_mo
        self.timeout = timeout
        self._playwright = None
        self._browser: Browser | None = None

    # ── 브라우저 라이프사이클 ──────────────────────────────────────────────

    async def start(self) -> None:
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=self.headless,
            slow_mo=self.slow_mo,
            args=["--no-sandbox", "--disable-setuid-sandbox"],
        )
        logger.info("Playwright browser started")

    async def stop(self) -> None:
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        logger.info("Playwright browser stopped")

    async def __aenter__(self):
        await self.start()
        return self

    async def __aexit__(self, *_):
        await self.stop()

    # ── 내부 헬퍼 ──────────────────────────────────────────────────────────

    async def _new_page(self) -> Page:
        context = await self._browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1920, "height": 1080},
        )
        page = await context.new_page()
        page.set_default_timeout(self.timeout)
        return page

    # ── Auto-Scroll (무한 스크롤 대응) ────────────────────────────────────

    async def auto_scroll(
        self,
        page: Page,
        max_scrolls: int = 20,
        scroll_delay_ms: int = 800,
        stop_selector: str | None = None,
    ) -> int:
        """
        페이지를 자동으로 아래로 스크롤.
        새로운 콘텐츠가 로드되지 않거나 max_scrolls에 도달하면 정지.

        Returns
        -------
        int : 실제 스크롤 횟수
        """
        prev_height = 0
        scroll_count = 0

        for i in range(max_scrolls):
            # 페이지 전체 높이 확인
            current_height = await page.evaluate("document.body.scrollHeight")

            if stop_selector and await page.query_selector(stop_selector):
                logger.debug(f"auto_scroll: stop_selector '{stop_selector}' found at scroll {i}")
                break

            if current_height == prev_height:
                logger.debug(f"auto_scroll: no new content after scroll {i}, stopping")
                break

            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await page.wait_for_timeout(scroll_delay_ms)
            prev_height = current_height
            scroll_count += 1
            logger.debug(f"auto_scroll: {i+1}/{max_scrolls} height={current_height}")

        return scroll_count

    # ── Auto-Click ("더보기" 버튼 반복 클릭) ─────────────────────────────

    async def auto_click(
        self,
        page: Page,
        button_selector: str,
        max_clicks: int = 10,
        click_delay_ms: int = 1500,
    ) -> int:
        """
        지정 셀렉터 버튼을 사라질 때까지 반복 클릭.

        Parameters
        ----------
        button_selector : str
            클릭할 버튼 CSS 셀렉터 (예: "button.load-more", "a[data-action='next']")
        Returns
        -------
        int : 실제 클릭 횟수
        """
        click_count = 0
        for _ in range(max_clicks):
            btn = await page.query_selector(button_selector)
            if not btn:
                logger.debug(f"auto_click: button '{button_selector}' not found, stopping")
                break
            try:
                await btn.scroll_into_view_if_needed()
                await btn.click()
                await page.wait_for_timeout(click_delay_ms)
                click_count += 1
                logger.debug(f"auto_click: clicked {click_count}x")
            except Exception as exc:
                logger.warning(f"auto_click: click failed — {exc}")
                break
        return click_count

    # ── Public API ─────────────────────────────────────────────────────────

    async def scrape_whole(
        self,
        url: str,
        auto_scroll: bool = False,
        scroll_kwargs: dict | None = None,
    ) -> ScrapeResult:
        """동적 페이지 전체 수집"""
        t0 = time.perf_counter()
        page = await self._new_page()
        try:
            await page.goto(url, wait_until="networkidle")

            if auto_scroll:
                scrolls = await self.auto_scroll(page, **(scroll_kwargs or {}))
                logger.info(f"[dynamic/whole] auto_scroll {scrolls}x on {url}")

            html = await page.content()
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(html, "lxml")
            data = BaseScraper._extract_whole(soup, url)

            elapsed = (time.perf_counter() - t0) * 1000
            logger.info(f"[dynamic/whole] {url} → {len(data)} rows ({elapsed:.0f}ms)")
            return ScrapeResult(url=url, status_code=200, data=data, elapsed_ms=elapsed)
        except Exception as exc:
            logger.error(f"[dynamic/whole] {url} failed: {exc}")
            return ScrapeResult(url=url, status_code=0, data=[], error=str(exc))
        finally:
            await page.context.close()

    async def scrape_part(
        self,
        url: str,
        selector: str,
        auto_scroll: bool = False,
        load_more_selector: str | None = None,
        scroll_kwargs: dict | None = None,
    ) -> ScrapeResult:
        """동적 페이지 부분 수집 — 셀렉터 + 선택적 Auto-Scroll/Click"""
        t0 = time.perf_counter()
        page = await self._new_page()
        try:
            await page.goto(url, wait_until="networkidle")

            if auto_scroll:
                await self.auto_scroll(page, **(scroll_kwargs or {}))

            if load_more_selector:
                await self.auto_click(page, load_more_selector)

            # 셀렉터 요소 대기 후 추출
            await page.wait_for_selector(selector, timeout=10_000)
            elements = await page.query_selector_all(selector)

            data: list[dict[str, Any]] = []
            for idx, el in enumerate(elements):
                text = (await el.inner_text()).strip()
                href = await el.get_attribute("href") or ""
                src = await el.get_attribute("src") or ""
                cls = await el.get_attribute("class") or ""
                tag = await el.evaluate("el => el.tagName.toLowerCase()")
                data.append({
                    "index": idx,
                    "tag": tag,
                    "text": text,
                    "href": href,
                    "src": src,
                    "class": cls,
                })

            elapsed = (time.perf_counter() - t0) * 1000
            logger.info(
                f"[dynamic/part] {url} selector='{selector}' → {len(data)} items ({elapsed:.0f}ms)"
            )
            return ScrapeResult(url=url, status_code=200, data=data, elapsed_ms=elapsed)
        except Exception as exc:
            logger.error(f"[dynamic/part] {url} failed: {exc}")
            return ScrapeResult(url=url, status_code=0, data=[], error=str(exc))
        finally:
            await page.context.close()

    async def screenshot(self, url: str, save_path: str = "screenshot.png") -> str:
        """페이지 스크린샷 저장"""
        page = await self._new_page()
        try:
            await page.goto(url, wait_until="networkidle")
            await page.screenshot(path=save_path, full_page=True)
            logger.info(f"Screenshot saved: {save_path}")
            return save_path
        finally:
            await page.context.close()


# ── 동기 래퍼 (편의용) ────────────────────────────────────────────────────

def scrape_dynamic_sync(
    url: str,
    selector: str | None = None,
    auto_scroll: bool = False,
    load_more_selector: str | None = None,
) -> ScrapeResult:
    """asyncio.run()을 통한 동기 호출 편의 함수"""
    async def _run():
        async with DynamicScraper() as scraper:
            if selector:
                return await scraper.scrape_part(
                    url, selector,
                    auto_scroll=auto_scroll,
                    load_more_selector=load_more_selector,
                )
            return await scraper.scrape_whole(url, auto_scroll=auto_scroll)

    return asyncio.run(_run())

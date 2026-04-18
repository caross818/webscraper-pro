"""
tests/test_base.py — BaseScraper 단위 테스트
responses 라이브러리로 실제 HTTP 요청 없이 모킹.
"""
import pytest
import responses as resp_mock
from bs4 import BeautifulSoup

from scraper.base import BaseScraper, ScrapeResult


SAMPLE_HTML = """
<!DOCTYPE html>
<html>
<head><title>Test Page</title></head>
<body>
  <h1>상품 목록</h1>
  <div class="product-card">
    <a href="/item/1">노트북</a>
    <span class="price">1,200,000원</span>
  </div>
  <div class="product-card">
    <a href="/item/2">마우스</a>
    <span class="price">45,000원</span>
  </div>
  <table>
    <tr><th>이름</th><th>가격</th></tr>
    <tr><td>노트북</td><td>1200000</td></tr>
  </table>
</body>
</html>
"""


class TestBaseScraper:

    @resp_mock.activate
    def test_scrape_whole_success(self):
        resp_mock.add(resp_mock.GET, "https://example.com", body=SAMPLE_HTML, status=200)
        with BaseScraper(delay=0) as scraper:
            result = scraper.scrape_whole("https://example.com")
        assert result.success
        assert result.status_code == 200
        assert len(result.data) > 0
        # 텍스트 필드 확인
        texts = [row["text"] for row in result.data]
        assert any("상품 목록" in t for t in texts)

    @resp_mock.activate
    def test_scrape_part_selector(self):
        resp_mock.add(resp_mock.GET, "https://example.com/p", body=SAMPLE_HTML, status=200)
        with BaseScraper(delay=0) as scraper:
            result = scraper.scrape_part("https://example.com/p", ".product-card")
        assert result.success
        assert len(result.data) == 2
        assert result.data[0]["index"] == 0
        assert result.data[1]["index"] == 1

    @resp_mock.activate
    def test_scrape_part_empty_selector(self):
        resp_mock.add(resp_mock.GET, "https://example.com/p", body=SAMPLE_HTML, status=200)
        with BaseScraper(delay=0) as scraper:
            result = scraper.scrape_part("https://example.com/p", ".nonexistent")
        assert result.success
        assert len(result.data) == 0

    @resp_mock.activate
    def test_scrape_failure(self):
        resp_mock.add(resp_mock.GET, "https://example.com/fail", status=404)
        with BaseScraper(delay=0) as scraper:
            result = scraper.scrape_whole("https://example.com/fail")
        assert not result.success
        assert result.error is not None

    def test_extract_whole_parsing(self):
        soup = BeautifulSoup(SAMPLE_HTML, "lxml")
        data = BaseScraper._extract_whole(soup, "https://test.com")
        assert isinstance(data, list)
        assert all("text" in row for row in data)
        assert all("tag" in row for row in data)

    def test_scrape_result_repr(self):
        r = ScrapeResult(url="https://x.com", status_code=200, data=[{"a": 1}])
        assert "x.com" in repr(r)
        assert "rows=1" in repr(r)


class TestMultiScraper:

    @resp_mock.activate
    def test_paginate_url(self):
        from scraper.multi import MultiScraper
        urls = MultiScraper.paginate_url("https://example.com/items", 1, 3, "page")
        assert len(urls) == 3
        assert "page=1" in urls[0]
        assert "page=3" in urls[2]

    @resp_mock.activate
    def test_run_multi(self):
        from scraper.multi import MultiScraper
        urls = [f"https://example.com/page{i}" for i in range(3)]
        for u in urls:
            resp_mock.add(resp_mock.GET, u, body=SAMPLE_HTML, status=200)

        scraper = MultiScraper(max_concurrent=2, delay=0)
        results = scraper.run(urls, show_progress=False)
        assert len(results) == 3
        assert all(r.success for r in results)

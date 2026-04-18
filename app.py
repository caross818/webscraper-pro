"""
app.py — Streamlit 웹 UI
WebScraper Pro의 노코드 인터페이스. Listly처럼 URL 입력 → 클릭 → 다운로드.

실행: streamlit run app.py
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import streamlit as st
import pandas as pd

# 프로젝트 루트 경로 추가
sys.path.insert(0, str(Path(__file__).parent))

from scraper.base import BaseScraper
from scraper.multi import MultiScraper
from exporters.exporter import to_csv, to_json, to_excel, multi_results_to_excel
from utils.config import config

# ── 페이지 설정 ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="WebScraper Pro",
    page_icon="🕷️",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.title("🕷️ WebScraper Pro")
st.caption("Listly 스타일 웹 데이터 수집 도구 — 코딩 없이 데이터를 수집하세요")

# ── 사이드바 설정 ─────────────────────────────────────────────────────────────
with st.sidebar:
    st.header("⚙️ 설정")
    mode = st.radio(
        "수집 모드",
        ["단일 URL (전체)", "단일 URL (부분)", "멀티 URL", "테이블 추출"],
        index=0,
    )
    st.divider()
    delay = st.slider("요청 딜레이 (초)", 0.0, 5.0, 1.0, 0.5)
    export_fmt = st.selectbox("내보내기 형식", ["Excel (.xlsx)", "CSV (.csv)", "JSON (.json)"])
    fmt_map = {"Excel (.xlsx)": "excel", "CSV (.csv)": "csv", "JSON (.json)": "json"}
    export_key = fmt_map[export_fmt]
    st.divider()
    st.markdown("**GitHub**: [webscraper-pro](https://github.com)")

# ── 메인 영역 ─────────────────────────────────────────────────────────────────

# ── 1. 단일 URL 전체 수집 ─────────────────────────────────────────────────────
if mode == "단일 URL (전체)":
    st.subheader("📄 전체 페이지 수집")
    url = st.text_input("URL 입력", placeholder="https://example.com")

    col1, col2 = st.columns([1, 4])
    run_btn = col1.button("🚀 수집 시작", use_container_width=True)

    if run_btn and url:
        with st.spinner("수집 중..."):
            scraper = BaseScraper(delay=delay)
            result = scraper.scrape_whole(url)
            scraper.close()

        if result.success:
            st.success(f"✅ {len(result.data)}개 행 수집 완료 ({result.elapsed_ms:.0f}ms)")
            df = pd.DataFrame(result.data)
            st.dataframe(df, use_container_width=True, height=400)

            # 다운로드
            config.ensure_output_dir()
            if export_key == "csv":
                path = to_csv(result.data)
            elif export_key == "json":
                path = to_json(result.data)
            else:
                path = to_excel(result.data)

            with open(path, "rb") as f:
                st.download_button(
                    label=f"⬇️ {export_fmt} 다운로드",
                    data=f,
                    file_name=path.name,
                    mime="application/octet-stream",
                )
        else:
            st.error(f"❌ 수집 실패: {result.error}")

# ── 2. 단일 URL 부분 수집 ─────────────────────────────────────────────────────
elif mode == "단일 URL (부분)":
    st.subheader("🎯 부분 수집 (CSS 셀렉터)")
    url = st.text_input("URL 입력", placeholder="https://example.com/products")
    selector = st.text_input(
        "CSS 셀렉터",
        placeholder=".product-card  또는  table.price-list  또는  h2.title",
    )
    st.caption("💡 Chrome DevTools → 요소 우클릭 → 'Copy → Copy selector' 사용 가능")

    if st.button("🚀 수집 시작") and url and selector:
        with st.spinner("수집 중..."):
            scraper = BaseScraper(delay=delay)
            result = scraper.scrape_part(url, selector)
            scraper.close()

        if result.success:
            st.success(f"✅ {len(result.data)}개 요소 수집")
            df = pd.DataFrame(result.data).drop(columns=["html"], errors="ignore")
            st.dataframe(df, use_container_width=True)
        else:
            st.error(f"❌ 실패: {result.error}")

# ── 3. 멀티 URL 수집 ──────────────────────────────────────────────────────────
elif mode == "멀티 URL":
    st.subheader("📦 멀티 URL 동시 수집")
    urls_text = st.text_area(
        "URL 목록 (한 줄에 하나씩)",
        placeholder="https://example.com/page1\nhttps://example.com/page2\nhttps://example.com/page3",
        height=180,
    )
    selector = st.text_input("CSS 셀렉터 (선택 — 비워두면 전체 수집)", "")
    max_concurrent = st.slider("동시 요청 수", 1, 10, 3)

    # 페이지네이션 자동 생성 도우미
    with st.expander("📖 페이지네이션 URL 자동 생성"):
        base_url = st.text_input("기본 URL", "https://example.com/list")
        col_a, col_b, col_c = st.columns(3)
        pg_start = col_a.number_input("시작 페이지", 1, value=1)
        pg_end = col_b.number_input("끝 페이지", 2, value=10)
        pg_param = col_c.text_input("파라미터명", "page")
        if st.button("URL 생성"):
            generated = MultiScraper.paginate_url(base_url, pg_start, pg_end, pg_param)
            st.code("\n".join(generated))

    if st.button("🚀 수집 시작") and urls_text.strip():
        urls = [u.strip() for u in urls_text.strip().splitlines() if u.strip()]
        progress = st.progress(0, text="수집 준비 중...")
        status_area = st.empty()
        results_holder = []

        def on_result(r):
            results_holder.append(r)
            done = len(results_holder)
            progress.progress(done / len(urls), text=f"{done}/{len(urls)} 완료")
            status_area.text(f"최근: {r.url} → {len(r.data)}행")

        scraper = MultiScraper(max_concurrent=max_concurrent, delay=delay)
        import asyncio
        results = asyncio.run(
            scraper.scrape_all(
                urls,
                selector=selector or None,
                on_result=on_result,
                show_progress=False,
            )
        )

        all_data = [row for r in results for row in r.data]
        st.success(f"✅ 총 {len(all_data)}행 수집 완료")

        # 요약 테이블
        summary_df = pd.DataFrame([
            {"URL": r.url, "행 수": len(r.data), "상태": r.status_code, "오류": r.error or ""}
            for r in results
        ])
        st.dataframe(summary_df, use_container_width=True)

        # 다운로드
        config.ensure_output_dir()
        path = multi_results_to_excel(results)
        with open(path, "rb") as f:
            st.download_button("⬇️ Excel 다운로드", f, path.name)

# ── 4. 테이블 추출 ────────────────────────────────────────────────────────────
elif mode == "테이블 추출":
    st.subheader("📊 HTML 테이블 추출")
    url = st.text_input("URL 입력", placeholder="https://example.com/stats")
    table_idx = st.number_input("테이블 인덱스 (0부터)", 0, value=0)

    if st.button("🚀 추출") and url:
        with st.spinner("추출 중..."):
            scraper = BaseScraper(delay=delay)
            result = scraper.scrape_table(url, table_index=table_idx)
            scraper.close()

        if result.success:
            st.success(f"✅ {len(result.data)}행")
            st.dataframe(pd.DataFrame(result.data), use_container_width=True)
        else:
            st.error(f"❌ {result.error}")

# ── 하단 정보 ─────────────────────────────────────────────────────────────────
st.divider()
st.markdown(
    "<small>WebScraper Pro — Python + Playwright + FastAPI + Streamlit | "
    "개발: Phase 1-5 완료</small>",
    unsafe_allow_html=True,
)

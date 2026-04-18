"""
exporters/exporter.py — 데이터 내보내기 모듈
CSV · JSON · Excel(xlsx) 포맷 지원. Listly 내보내기 기능 구현.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from utils.config import config
from utils.logger import logger


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _prepare_df(data: list[dict[str, Any]]) -> pd.DataFrame:
    if not data:
        return pd.DataFrame()
    df = pd.DataFrame(data)
    # 불필요한 HTML 컬럼 제거 (기본)
    if "html" in df.columns:
        df = df.drop(columns=["html"])
    return df


# ── CSV ───────────────────────────────────────────────────────────────────────

def to_csv(
    data: list[dict],
    filename: str | None = None,
    output_dir: Path | None = None,
) -> Path:
    """
    데이터를 CSV로 저장

    Returns
    -------
    Path : 저장된 파일 경로
    """
    out_dir = output_dir or config.OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    name = filename or f"scrape_{_timestamp()}.csv"
    path = out_dir / name

    df = _prepare_df(data)
    df.to_csv(path, index=False, encoding="utf-8-sig")  # utf-8-sig: Excel 한글 호환
    logger.info(f"CSV 저장: {path} ({len(data)} rows)")
    return path


# ── JSON ──────────────────────────────────────────────────────────────────────

def to_json(
    data: list[dict],
    filename: str | None = None,
    output_dir: Path | None = None,
    indent: int = 2,
) -> Path:
    out_dir = output_dir or config.OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    name = filename or f"scrape_{_timestamp()}.json"
    path = out_dir / name

    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=indent, default=str)
    logger.info(f"JSON 저장: {path} ({len(data)} rows)")
    return path


# ── Excel ─────────────────────────────────────────────────────────────────────

def to_excel(
    data: list[dict],
    filename: str | None = None,
    output_dir: Path | None = None,
    sheet_name: str = "데이터",
) -> Path:
    """
    데이터를 Excel xlsx로 저장 — 헤더 강조, 열 너비 자동 조정 포함

    Returns
    -------
    Path : 저장된 파일 경로
    """
    out_dir = output_dir or config.OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    name = filename or f"scrape_{_timestamp()}.xlsx"
    path = out_dir / name

    df = _prepare_df(data)

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name=sheet_name)
        ws = writer.sheets[sheet_name]
        _format_worksheet(ws, df)

    logger.info(f"Excel 저장: {path} ({len(data)} rows)")
    return path


def _format_worksheet(ws, df: pd.DataFrame) -> None:
    """헤더 스타일 + 열 너비 자동 조정"""
    from openpyxl.styles import Font, PatternFill, Alignment

    header_fill = PatternFill("solid", fgColor="2563EB")  # 파란 헤더
    header_font = Font(color="FFFFFF", bold=True, name="맑은 고딕", size=11)

    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    # 열 너비 자동 조정
    for col in ws.columns:
        max_len = max(
            (len(str(cell.value)) if cell.value else 0 for cell in col),
            default=10,
        )
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 60)

    # 행 높이
    ws.row_dimensions[1].height = 22


# ── 멀티 URL 결과 통합 저장 ───────────────────────────────────────────────────

def multi_results_to_excel(
    results: list,  # list[ScrapeResult]
    filename: str | None = None,
    output_dir: Path | None = None,
) -> Path:
    """
    MultiScraper 결과(여러 URL) → 시트별 Excel 저장
    각 URL이 별도 시트로 구분됩니다.
    """
    out_dir = output_dir or config.OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    name = filename or f"multi_scrape_{_timestamp()}.xlsx"
    path = out_dir / name

    from openpyxl.styles import Font, PatternFill, Alignment

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        # 요약 시트
        summary = [
            {
                "URL": r.url,
                "상태": r.status_code,
                "수집 행 수": len(r.data),
                "소요 시간(ms)": round(r.elapsed_ms),
                "오류": r.error or "",
            }
            for r in results
        ]
        pd.DataFrame(summary).to_excel(writer, index=False, sheet_name="요약")

        # 개별 URL 시트
        for i, result in enumerate(results):
            if not result.data:
                continue
            sheet_name = f"URL_{i+1}"[:31]  # Excel 시트명 31자 제한
            df = _prepare_df(result.data)
            df.to_excel(writer, index=False, sheet_name=sheet_name)
            _format_worksheet(writer.sheets[sheet_name], df)

    logger.info(f"멀티 Excel 저장: {path} ({len(results)} URLs)")
    return path

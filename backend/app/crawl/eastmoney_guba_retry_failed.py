#!/usr/bin/env python3
"""Retry failed Eastmoney Guba detail fetches from a saved errors JSONL file.

This script is intentionally narrow in scope:
- It only replays previously failed records from `.errors.jsonl`
- It reuses the main crawler's detail fetching logic
- It writes retry results into new files instead of modifying the original dataset
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from eastmoney_guba_crawler import (
    OUTPUT_FIELDS,
    BASE_GUBA_URL,
    CrawlerConfig,
    EastmoneyGubaCrawler,
    ListPost,
    build_parser as build_main_parser,
    parse_datetime,
    subtract_years,
)


@dataclass(slots=True)
class RetryPaths:
    """All retry output paths derived from one source error file."""

    source_error_jsonl: Path
    success_jsonl: Path
    success_csv: Path
    error_jsonl: Path


def derive_retry_paths(source_error_jsonl: Path, output_dir: Path | None = None) -> RetryPaths:
    """Build deterministic retry output file names from the original error file name."""

    base_dir = output_dir or source_error_jsonl.parent
    name = source_error_jsonl.name
    if name.endswith(".retry_errors.jsonl"):
        prefix = name[: -len(".retry_errors.jsonl")]
    elif name.endswith(".retry_success.jsonl"):
        prefix = name[: -len(".retry_success.jsonl")]
    elif name.endswith(".errors.jsonl"):
        prefix = name[: -len(".errors.jsonl")]
    elif name.endswith(".jsonl"):
        prefix = source_error_jsonl.stem
    else:
        prefix = name
    return RetryPaths(
        source_error_jsonl=source_error_jsonl,
        success_jsonl=base_dir / f"{prefix}.retry_success.jsonl",
        success_csv=base_dir / f"{prefix}.retry_success.csv",
        error_jsonl=base_dir / f"{prefix}.retry_errors.jsonl",
    )


def parse_window_from_filename(path: Path) -> tuple[date, date]:
    """Extract the original date window from the dataset file name when possible."""

    match = re.search(r"_(\d{8})_(\d{8})(?:\.errors)?\.jsonl$", path.name)
    if not match:
        today = date.today()
        return subtract_years(today, 5), today
    start = datetime.strptime(match.group(1), "%Y%m%d").date()
    end = datetime.strptime(match.group(2), "%Y%m%d").date()
    return start, end


def infer_stockbar_code(url: str, fallback_symbol: str) -> str:
    """Infer the bar code used by the detail request from a URL."""

    match = re.search(r"/news,([^,]+),\d+\.html", url)
    if match:
        return match.group(1)
    return fallback_symbol


def infer_post_type(url: str) -> int | None:
    """Infer post type conservatively from URL shape.

    `caifuhao` articles are handled differently from normal guba posts.
    Unknown formats fall back to None so the main crawler can use its generic path.
    """

    if "caifuhao.eastmoney.com" in url:
        return 20
    if f"{BASE_GUBA_URL}/news," in url:
        return 0
    return None


def build_list_post(record: dict[str, Any], fallback_symbol: str) -> ListPost:
    """Convert one failed record back into the main crawler's list-post shape."""

    url = str(record.get("url") or "").strip()
    return ListPost(
        post_id=str(record.get("post_id") or "").strip(),
        title=str(record.get("title") or "").strip(),
        author=str(record.get("author") or "").strip(),
        read_count=to_int(record.get("read_count")),
        comment_count=to_int(record.get("comment_count")),
        url=url,
        list_page_url=str(record.get("list_page_url") or "").strip(),
        raw_update_text=str(record.get("raw_update_text") or "").strip(),
        publish_time=str(record.get("publish_time") or "").strip(),
        stockbar_code=infer_stockbar_code(url, fallback_symbol),
        stockbar_name="",
        post_type=infer_post_type(url),
        post_source_id="",
    )


def to_int(value: Any) -> int | None:
    """Convert loose numeric values back into integers."""

    if value is None:
        return None
    text = str(value).strip().replace(",", "")
    if not text or text in {"-", "--", "None"}:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def load_jsonl_records(path: Path) -> list[dict[str, Any]]:
    """Read a jsonl file into memory, skipping malformed lines."""

    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                logging.warning("skip malformed JSON line in %s", path)
    return records


def load_processed_post_ids(*paths: Path) -> set[str]:
    """Collect already processed post IDs from previous retry outputs for resume support."""

    processed: set[str] = set()
    for path in paths:
        if not path.exists():
            continue
        for record in load_jsonl_records(path):
            post_id = str(record.get("post_id") or "").strip()
            if post_id:
                processed.add(post_id)
    return processed


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    """Append one normalized record to jsonl."""

    ordered = {field: record.get(field, "") for field in OUTPUT_FIELDS}
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(ordered, ensure_ascii=False) + "\n")


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    """Rewrite a jsonl file with normalized records."""

    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            ordered = {field: record.get(field, "") for field in OUTPUT_FIELDS}
            handle.write(json.dumps(ordered, ensure_ascii=False) + "\n")


def rewrite_sorted_success_jsonl(path_jsonl: Path) -> None:
    """Rewrite retry success JSONL in publish_time order instead of pure append order."""

    if not path_jsonl.exists():
        return

    rows_by_post_id: dict[str, dict[str, Any]] = {}
    fallback_rows: list[dict[str, Any]] = []
    for record in load_jsonl_records(path_jsonl):
        if record.get("detail_fetch_status") != "success":
            continue
        row = {field: record.get(field, "") for field in OUTPUT_FIELDS}
        post_id = str(row.get("post_id") or "").strip()
        if not post_id:
            fallback_rows.append(row)
            continue
        rows_by_post_id[post_id] = row

    def sort_key(row: dict[str, Any]) -> tuple[int, datetime, str]:
        publish_dt = parse_datetime(row.get("publish_time"))
        if publish_dt is None:
            return (1, datetime.max, str(row.get("post_id") or row.get("url") or ""))
        return (0, publish_dt, str(row.get("post_id") or row.get("url") or ""))

    ordered_rows = sorted(rows_by_post_id.values(), key=sort_key) + sorted(
        fallback_rows,
        key=sort_key,
    )
    with path_jsonl.open("w", encoding="utf-8", newline="\n") as handle:
        for row in ordered_rows:
            ordered = {field: row.get(field, "") for field in OUTPUT_FIELDS}
            handle.write(json.dumps(ordered, ensure_ascii=False) + "\n")


def export_success_csv(path_jsonl: Path, path_csv: Path) -> None:
    """Regenerate the retry success CSV from the retry success JSONL."""

    rows_by_post_id: dict[str, dict[str, Any]] = {}
    if not path_jsonl.exists():
        return
    for record in load_jsonl_records(path_jsonl):
        if record.get("detail_fetch_status") != "success":
            continue
        row = {field: record.get(field, "") for field in OUTPUT_FIELDS}
        post_id = str(row.get("post_id") or "").strip()
        if not post_id:
            continue
        rows_by_post_id[post_id] = row
    with path_csv.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        writer.writerows(rows_by_post_id.values())


def infer_identity(records: list[dict[str, Any]], fallback_symbol: str) -> tuple[str, str, str]:
    """Infer symbol, stock_name and keyword from the source error file when possible."""

    symbol = fallback_symbol
    stock_name = ""
    keyword = ""
    for record in records:
        symbol = str(record.get("symbol") or symbol or "").strip() or symbol
        stock_name = str(record.get("stock_name") or stock_name or "").strip()
        keyword = str(record.get("keyword") or keyword or "").strip()
        if symbol and stock_name and keyword:
            break
    return symbol, stock_name, keyword or stock_name


def build_retry_config(
    args: argparse.Namespace,
    identity: tuple[str, str, str],
    output_dir: Path,
    source_error_jsonl: Path,
) -> CrawlerConfig:
    """Create a crawler config dedicated to detail retry work."""

    start_date, end_date = parse_window_from_filename(Path(args.errors_jsonl))
    symbol, stock_name, keyword = identity
    return CrawlerConfig(
        symbol=symbol,
        stock_name=stock_name,
        keyword=keyword,
        start_date=start_date,
        end_date=end_date,
        per_day=999999,
        max_pages=1,
        output_dir=output_dir,
        sleep_min=args.sleep_min,
        sleep_max=args.sleep_max,
        list_sleep_min=0.0,
        list_sleep_max=0.0,
        retries=args.retries,
        timeout=args.timeout,
        resume=False,
        stop_no_new_pages=1,
        stop_old_pages=1,
        failure_pause_threshold=args.failure_pause_threshold,
        failure_pause_seconds=args.failure_pause_seconds,
        user_agent=args.user_agent,
    )


def build_parser() -> argparse.ArgumentParser:
    """CLI for retrying previously failed detail fetches."""

    main_parser = build_main_parser()
    parser = argparse.ArgumentParser(
        description="Retry failed Eastmoney Guba detail fetches from an errors JSONL."
    )
    parser.add_argument(
        "--errors-jsonl",
        required=True,
        type=Path,
        help="source .errors.jsonl file produced by eastmoney_guba_crawler.py",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="directory for retry result files; defaults to the source error file directory",
    )
    parser.add_argument(
        "--symbol",
        default="000001",
        help="fallback symbol when the source error file does not carry one",
    )
    parser.add_argument(
        "--sleep-min",
        type=float,
        default=main_parser.get_default("sleep_min"),
    )
    parser.add_argument(
        "--sleep-max",
        type=float,
        default=main_parser.get_default("sleep_max"),
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=main_parser.get_default("retries"),
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=main_parser.get_default("timeout"),
    )
    parser.add_argument(
        "--failure-pause-threshold",
        type=int,
        default=main_parser.get_default("failure_pause_threshold"),
    )
    parser.add_argument(
        "--failure-pause-seconds",
        type=float,
        default=main_parser.get_default("failure_pause_seconds"),
    )
    parser.add_argument(
        "--user-agent",
        default=main_parser.get_default("user_agent"),
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="reprocess records even if they were already written to retry outputs",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the retry flow and print a compact JSON summary."""

    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s %(message)s",
    )

    source_error_jsonl = Path(args.errors_jsonl)
    if not source_error_jsonl.exists():
        parser.error(f"--errors-jsonl not found: {source_error_jsonl}")

    retry_paths = derive_retry_paths(source_error_jsonl, args.output_dir)
    retry_paths.success_jsonl.parent.mkdir(parents=True, exist_ok=True)

    error_records = load_jsonl_records(source_error_jsonl)
    symbol, stock_name, keyword = infer_identity(error_records, args.symbol)
    config = build_retry_config(
        args,
        (symbol, stock_name, keyword),
        retry_paths.success_jsonl.parent,
        source_error_jsonl,
    )
    crawler = EastmoneyGubaCrawler(config)

    processed_post_ids: set[str] = set()
    if not args.no_resume:
        processed_paths = [retry_paths.success_jsonl]
        if retry_paths.error_jsonl.resolve() != source_error_jsonl.resolve():
            processed_paths.append(retry_paths.error_jsonl)
        processed_post_ids = load_processed_post_ids(*processed_paths)

    total = len(error_records)
    skipped_existing = 0
    success_count = 0
    failed_count = 0
    retried = 0
    failed_records_for_output: list[dict[str, Any]] = []

    for raw_record in error_records:
        post_id = str(raw_record.get("post_id") or "").strip()
        if not post_id:
            failed_count += 1
            failed_records_for_output.append(
                {
                    **raw_record,
                    "detail_fetch_status": "parse_error",
                    "detail_fetch_error": "retry skipped: missing post_id in source error record",
                }
            )
            continue

        if post_id in processed_post_ids:
            skipped_existing += 1
            continue

        retried += 1
        list_post = build_list_post(raw_record, symbol)
        record = crawler.fetch_detail(list_post)
        if parse_datetime(record.get("publish_time")) is None:
            # Retry outputs are for post-level补爬，不再按时间窗口过滤；
            # 这里只要求详情结果可用，但 publish_time 依旧必须存在。
            record["detail_fetch_status"] = "parse_error"
            error_message = str(record.get("detail_fetch_error") or "").strip()
            if not error_message:
                record["detail_fetch_error"] = "retry failed: empty or invalid publish_time"

        if record.get("detail_fetch_status") == "success":
            append_jsonl(retry_paths.success_jsonl, record)
            success_count += 1
        else:
            failed_records_for_output.append(record)
            failed_count += 1

    rewrite_sorted_success_jsonl(retry_paths.success_jsonl)
    export_success_csv(retry_paths.success_jsonl, retry_paths.success_csv)
    write_jsonl(retry_paths.error_jsonl, failed_records_for_output)

    summary = {
        "source_error_jsonl": str(retry_paths.source_error_jsonl),
        "retry_success_jsonl": str(retry_paths.success_jsonl),
        "retry_success_csv": str(retry_paths.success_csv),
        "retry_error_jsonl": str(retry_paths.error_jsonl),
        "source_error_count": total,
        "retried_count": retried,
        "skipped_existing_count": skipped_existing,
        "retry_success_count": success_count,
        "retry_failed_count": failed_count,
        "symbol": symbol,
        "stock_name": stock_name,
        "keyword": keyword,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

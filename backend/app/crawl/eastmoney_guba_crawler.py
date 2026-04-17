#!/usr/bin/env python3
"""Crawl Eastmoney Guba posts for stock prediction datasets."""

from __future__ import annotations

import argparse
import csv
import html
import json
import logging
import random
import re
import time
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup


BASE_GUBA_URL = "https://guba.eastmoney.com"
BASE_CAIFUHAO_URL = "https://caifuhao.eastmoney.com"
BASE_GBCDN_URL = "https://gbcdn.dfcfw.com"
BASE_MGUBA_URL = "https://mguba.eastmoney.com"

OUTPUT_FIELDS = [
    "symbol",
    "stock_name",
    "keyword",
    "title",
    "content",
    "merged_text",
    "publish_time",
    "author",
    "read_count",
    "comment_count",
    "url",
    "post_id",
    "crawl_time",
    "list_page_url",
    "raw_update_text",
    "detail_fetch_status",
    "detail_fetch_error",
]


class ParseError(RuntimeError):
    pass


@dataclass(slots=True)
class CrawlerConfig:
    symbol: str
    stock_name: str
    keyword: str
    start_date: date
    end_date: date
    per_day: int
    max_pages: int
    output_dir: Path
    sleep_min: float
    sleep_max: float
    list_sleep_min: float
    list_sleep_max: float
    retries: int
    timeout: float
    resume: bool
    stop_no_new_pages: int
    stop_old_pages: int
    failure_pause_threshold: int
    failure_pause_seconds: float
    user_agent: str

    @property
    def jsonl_path(self) -> Path:
        return self.output_dir / (
            f"eastmoney_guba_{self.symbol}_{self.start_date:%Y%m%d}_"
            f"{self.end_date:%Y%m%d}.jsonl"
        )

    @property
    def csv_path(self) -> Path:
        return self.output_dir / (
            f"eastmoney_guba_{self.symbol}_{self.start_date:%Y%m%d}_"
            f"{self.end_date:%Y%m%d}.csv"
        )

    @property
    def error_jsonl_path(self) -> Path:
        return self.output_dir / (
            f"eastmoney_guba_{self.symbol}_{self.start_date:%Y%m%d}_"
            f"{self.end_date:%Y%m%d}.errors.jsonl"
        )


@dataclass(slots=True)
class ListPost:
    post_id: str
    title: str
    author: str
    read_count: int | None
    comment_count: int | None
    url: str
    list_page_url: str
    raw_update_text: str
    publish_time: str
    stockbar_code: str
    stockbar_name: str
    post_type: int | None
    post_source_id: str


@dataclass(slots=True)
class DetailData:
    post_id: str
    title: str
    content: str
    publish_time: str
    author: str
    read_count: int | None
    comment_count: int | None


def to_int(value: Any) -> int | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", "")
    if not text or text in {"-", "--"}:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    value = html.unescape(str(value))
    if "<" in value and ">" in value:
        soup = BeautifulSoup(value, "html.parser")
        for tag in soup(["script", "style", "iframe"]):
            tag.decompose()
        value = soup.get_text("\n", strip=True)
    lines = []
    for line in value.replace("\r", "\n").split("\n"):
        line = re.sub(r"[ \t\u00a0]+", " ", line).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def normalize_datetime_text(value: str | None) -> str:
    if not value:
        return ""
    text = html.unescape(str(value)).strip()
    text = re.sub(r"\s+", " ", text)
    match = re.search(
        r"(?P<y>\d{4})年(?P<m>\d{1,2})月(?P<d>\d{1,2})日\s+"
        r"(?P<h>\d{1,2}):(?P<mi>\d{1,2})(?::(?P<s>\d{1,2}))?",
        text,
    )
    if match:
        second = int(match.group("s") or 0)
        return (
            f"{int(match.group('y')):04d}-{int(match.group('m')):02d}-"
            f"{int(match.group('d')):02d} {int(match.group('h')):02d}:"
            f"{int(match.group('mi')):02d}:{second:02d}"
        )
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass
    return text


def parse_datetime(value: str | None) -> datetime | None:
    text = normalize_datetime_text(value)
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    return None


def subtract_years(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year - years)
    except ValueError:
        return day.replace(month=2, day=28, year=day.year - years)


def iter_days(start: date, end: date) -> Iterable[date]:
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def normalize_url(href: str | None, base: str = BASE_GUBA_URL) -> str:
    if not href:
        return ""
    href = html.unescape(href.strip())
    if href.startswith("//"):
        return "https:" + href
    if href.startswith(("http://", "https://")):
        return href
    return urljoin(base + "/", href)


def extract_balanced_object(text: str, marker: str) -> str:
    start = text.find(marker)
    if start < 0:
        raise ParseError(f"marker not found: {marker}")
    brace_start = text.find("{", start + len(marker))
    if brace_start < 0:
        raise ParseError(f"object start not found after marker: {marker}")

    depth = 0
    in_string = False
    quote = ""
    escaped = False
    for index in range(brace_start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                in_string = False
        else:
            if char in {"'", '"'}:
                in_string = True
                quote = char
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    return text[brace_start : index + 1]
    raise ParseError(f"object end not found after marker: {marker}")


def parse_json_var(page_html: str, var_name: str) -> dict[str, Any]:
    raw = extract_balanced_object(page_html, f"var {var_name}=")
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ParseError(f"invalid JSON in var {var_name}: {exc}") from exc


def parse_account_info(page_html: str) -> dict[str, str]:
    raw = extract_balanced_object(page_html, "var accountInfo =")
    result: dict[str, str] = {}
    for key in ("articleid", "articletitle", "id", "uid", "nickname", "postId"):
        match = re.search(rf"{key}\s*:\s*\"([^\"]*)\"", raw)
        if match:
            result[key] = html.unescape(match.group(1))
    return result


def extract_table_rows(page_html: str, list_page_url: str) -> dict[str, dict[str, Any]]:
    soup = BeautifulSoup(page_html, "html.parser")
    rows: dict[str, dict[str, Any]] = {}
    for tr in soup.select("tr.listitem"):
        title_link = tr.select_one(".title a")
        if not title_link:
            continue
        post_id = str(title_link.get("data-postid") or "").strip()
        href = normalize_url(title_link.get("href"))
        if not post_id:
            match = re.search(r",(\d+)\.html(?:$|\?)", href)
            if match:
                post_id = match.group(1)
        if not post_id:
            continue
        read_node = tr.select_one(".read")
        reply_node = tr.select_one(".reply")
        author_node = tr.select_one(".author")
        update_node = tr.select_one(".update")
        rows[post_id] = {
            "post_id": post_id,
            "title": clean_text(title_link.get_text(" ", strip=True)),
            "href": href,
            "read_count": to_int(read_node.get_text(strip=True) if read_node else None),
            "comment_count": to_int(
                reply_node.get_text(strip=True) if reply_node else None
            ),
            "author": clean_text(
                author_node.get_text(" ", strip=True) if author_node else ""
            ),
            "raw_update_text": clean_text(
                update_node.get_text(" ", strip=True) if update_node else ""
            ),
            "list_page_url": list_page_url,
        }
    return rows


def build_detail_url(item: dict[str, Any], symbol: str) -> str:
    post_type = to_int(item.get("post_type"))
    post_id = str(item.get("post_id") or "").strip()
    stockbar_code = str(item.get("stockbar_code") or symbol).strip()
    post_source_id = str(item.get("post_source_id") or "").strip()
    art_unique_url = str(item.get("art_unique_url") or "").strip()
    if post_type == 20:
        if art_unique_url:
            return normalize_url(art_unique_url, BASE_CAIFUHAO_URL)
        if post_source_id:
            return f"{BASE_CAIFUHAO_URL}/news/{post_source_id}"
    if not post_id:
        return ""
    return f"{BASE_GUBA_URL}/news,{stockbar_code},{post_id}.html"


def parse_list_page(page_html: str, list_page_url: str, symbol: str) -> list[ListPost]:
    table_rows = extract_table_rows(page_html, list_page_url)
    posts: list[ListPost] = []
    raw_items = []
    for var_name in (
        "article_list",
        "webarticlelist_api_Article_Articlelist",
        "webarticlelist_api_article_WebArticleList",
    ):
        try:
            raw_items = parse_json_var(page_html, var_name).get("re") or []
            if raw_items:
                break
        except ParseError:
            continue

    if raw_items:
        for item in raw_items:
            post_id = str(item.get("post_id") or "").strip()
            if not post_id:
                continue
            row = table_rows.get(post_id, {})
            posts.append(
                ListPost(
                    post_id=post_id,
                    title=clean_text(item.get("post_title") or row.get("title") or ""),
                    author=clean_text(
                        item.get("user_nickname")
                        or (item.get("post_user") or {}).get("user_nickname")
                        or row.get("author")
                        or ""
                    ),
                    read_count=to_int(
                        item.get("post_click_count")
                        if item.get("post_click_count") is not None
                        else row.get("read_count")
                    ),
                    comment_count=to_int(
                        item.get("post_comment_count")
                        if item.get("post_comment_count") is not None
                        else row.get("comment_count")
                    ),
                    url=row.get("href") or build_detail_url(item, symbol),
                    list_page_url=list_page_url,
                    raw_update_text=clean_text(
                        row.get("raw_update_text") or item.get("post_last_time") or ""
                    ),
                    publish_time=normalize_datetime_text(item.get("post_publish_time")),
                    stockbar_code=str(item.get("stockbar_code") or symbol),
                    stockbar_name=clean_text(item.get("stockbar_name") or ""),
                    post_type=to_int(item.get("post_type")),
                    post_source_id=str(item.get("post_source_id") or ""),
                )
            )
    else:
        for row in table_rows.values():
            href = row.get("href") or ""
            code_match = re.search(r"/news,([^,]+),\d+\.html", href)
            posts.append(
                ListPost(
                    post_id=row["post_id"],
                    title=row.get("title", ""),
                    author=row.get("author", ""),
                    read_count=row.get("read_count"),
                    comment_count=row.get("comment_count"),
                    url=href,
                    list_page_url=list_page_url,
                    raw_update_text=row.get("raw_update_text", ""),
                    publish_time="",
                    stockbar_code=code_match.group(1) if code_match else symbol,
                    stockbar_name="",
                    post_type=None,
                    post_source_id="",
                )
            )

    seen: set[str] = set()
    unique_posts: list[ListPost] = []
    for post in posts:
        if post.post_id not in seen:
            seen.add(post.post_id)
            unique_posts.append(post)
    return unique_posts


def parse_normal_detail(page_html: str) -> DetailData:
    try:
        data = parse_json_var(page_html, "post_article")
    except ParseError:
        data = {}

    if data:
        user = data.get("post_user") or {}
        return DetailData(
            post_id=str(data.get("post_id") or ""),
            title=clean_text(data.get("post_title") or ""),
            content=clean_text(data.get("post_content") or ""),
            publish_time=normalize_datetime_text(data.get("post_publish_time")),
            author=clean_text(user.get("user_nickname") or ""),
            read_count=to_int(data.get("post_click_count")),
            comment_count=to_int(data.get("post_comment_count")),
        )

    soup = BeautifulSoup(page_html, "html.parser")
    title = clean_text(soup.title.get_text(" ", strip=True) if soup.title else "")
    if "_" in title:
        title = title.split("_", 1)[0]
    content_node = soup.select_one(".newstext")
    author_node = soup.select_one(".newsauthor .name")
    time_node = soup.select_one(".newsauthor .time")
    post_id_match = re.search(r"news_share_(\d+)", page_html)
    return DetailData(
        post_id=post_id_match.group(1) if post_id_match else "",
        title=title,
        content=clean_text(content_node.decode_contents() if content_node else ""),
        publish_time=normalize_datetime_text(
            time_node.get_text(" ", strip=True) if time_node else ""
        ),
        author=clean_text(author_node.get_text(" ", strip=True) if author_node else ""),
        read_count=None,
        comment_count=None,
    )


def parse_caifuhao_detail(page_html: str) -> DetailData:
    try:
        account_info = parse_account_info(page_html)
    except ParseError:
        account_info = {}

    soup = BeautifulSoup(page_html, "html.parser")
    content_node = (
        soup.select_one(".article-body .xeditor_content")
        or soup.select_one(".article-body")
        or soup.select_one(".article")
    )
    title = clean_text(account_info.get("articletitle") or "")
    if not title and soup.title:
        title = clean_text(soup.title.get_text(" ", strip=True)).split("_", 1)[0]

    time_match = re.search(
        r"\d{4}年\d{1,2}月\d{1,2}日\s+\d{1,2}:\d{1,2}(?::\d{1,2})?",
        page_html,
    )
    read_match = re.search(r"阅读[:：]\s*([0-9,]+)", page_html)
    comment_match = re.search(r"评论[:：]?\s*([0-9,]+)", page_html)
    return DetailData(
        post_id=str(account_info.get("postId") or ""),
        title=title,
        content=clean_text(content_node.decode_contents() if content_node else ""),
        publish_time=normalize_datetime_text(time_match.group(0) if time_match else ""),
        author=clean_text(account_info.get("nickname") or ""),
        read_count=to_int(read_match.group(1) if read_match else None),
        comment_count=to_int(comment_match.group(1) if comment_match else None),
    )


def parse_detail_page(page_html: str, url: str) -> DetailData:
    if "caifuhao.eastmoney.com" in url:
        return parse_caifuhao_detail(page_html)
    return parse_normal_detail(page_html)


def parse_mobile_article_detail(data: dict[str, Any]) -> DetailData:
    post = data.get("post") or {}
    if not isinstance(post, dict) or not post:
        raise ParseError("mobile article response has no post")
    user = post.get("post_user") or {}
    content = (
        post.get("post_content")
        or post.get("post_content2")
        or post.get("post_abstract")
        or ""
    )
    return DetailData(
        post_id=str(post.get("post_id") or ""),
        title=clean_text(post.get("post_title") or ""),
        content=clean_text(content),
        publish_time=normalize_datetime_text(
            post.get("post_publish_time") or post.get("post_display_time")
        ),
        author=clean_text(user.get("user_nickname") or ""),
        read_count=to_int(post.get("post_click_count")),
        comment_count=to_int(post.get("post_comment_count")),
    )


def build_record(
    config: CrawlerConfig,
    post: ListPost,
    detail: DetailData | None,
    status: str,
    error: str = "",
) -> dict[str, Any]:
    trusted_detail = detail if status == "success" else None
    title = trusted_detail.title if trusted_detail and trusted_detail.title else post.title
    content = trusted_detail.content if trusted_detail else ""
    publish_time = (
        trusted_detail.publish_time
        if trusted_detail and trusted_detail.publish_time
        else post.publish_time
    )
    author = trusted_detail.author if trusted_detail and trusted_detail.author else post.author
    read_count = (
        trusted_detail.read_count
        if trusted_detail and trusted_detail.read_count is not None
        else post.read_count
    )
    comment_count = (
        trusted_detail.comment_count
        if trusted_detail and trusted_detail.comment_count is not None
        else post.comment_count
    )
    merged_text = f"{title}\n{content}".strip()
    return {
        "symbol": config.symbol,
        "stock_name": config.stock_name,
        "keyword": config.keyword,
        "title": title,
        "content": content,
        "merged_text": merged_text,
        "publish_time": publish_time,
        "author": author,
        "read_count": read_count,
        "comment_count": comment_count,
        "url": post.url,
        "post_id": post.post_id,
        "crawl_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "list_page_url": post.list_page_url,
        "raw_update_text": post.raw_update_text,
        "detail_fetch_status": status,
        "detail_fetch_error": error,
    }


class EastmoneyGubaCrawler:
    def __init__(self, config: CrawlerConfig):
        self.config = config
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": config.user_agent,
                "Accept": (
                    "text/html,application/xhtml+xml,application/xml;q=0.9,"
                    "image/avif,image/webp,*/*;q=0.8"
                ),
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                "Cache-Control": "no-cache",
                "Pragma": "no-cache",
                "Referer": f"{BASE_GUBA_URL}/list,{config.symbol}.html",
                "Upgrade-Insecure-Requests": "1",
            }
        )
        self.success_post_ids: set[str] = set()
        self.daily_success = Counter()
        self.consecutive_detail_failures = 0
        self.config.output_dir.mkdir(parents=True, exist_ok=True)
        if config.resume:
            self._load_existing_successes()

    def _load_existing_successes(self) -> None:
        path = self.config.jsonl_path
        if not path.exists():
            return
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if record.get("detail_fetch_status") != "success":
                    continue
                post_id = str(record.get("post_id") or "")
                publish_dt = parse_datetime(record.get("publish_time"))
                if not post_id or not publish_dt:
                    continue
                publish_day = publish_dt.date()
                if self.config.start_date <= publish_day <= self.config.end_date:
                    self.success_post_ids.add(post_id)
                    self.daily_success[publish_day] += 1
        logging.info("loaded %d successful posts from %s", len(self.success_post_ids), path)

    def _delay(self, low: float, high: float) -> None:
        if high <= 0:
            return
        sleep_for = random.uniform(max(0, low), max(low, high))
        if sleep_for > 0:
            time.sleep(sleep_for)

    def list_url(self, page: int) -> str:
        return (
            f"{BASE_GBCDN_URL}/gbapi/webarticlelist_api_Article_Articlelist.js"
            f"?code={self.config.symbol}&type=0&p={page}&ps=80&sorttype=0"
        )

    def fetch_text(self, url: str) -> tuple[int, str]:
        response = self.session.get(url, timeout=self.config.timeout)
        response.encoding = response.apparent_encoding or "utf-8"
        return response.status_code, response.text

    def fetch_mobile_article(self, post: ListPost) -> tuple[int, dict[str, Any]]:
        post_type = str(post.post_type if post.post_type is not None else 0)
        url = f"{BASE_MGUBA_URL}/api/getArticle?postid={post.post_id}"
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                "Mobile/15E148 Safari/604.1"
            ),
            "Accept": "application/json, text/plain, */*",
            "Origin": BASE_MGUBA_URL,
            "Referer": f"{BASE_MGUBA_URL}/mguba/article/{post_type}/{post.post_id}",
        }
        payload = {
            "deviceid": "ugc",
            "version": "200",
            "plat": "wap",
            "product": "guba",
            "ctoken": "",
            "utoken": "",
            "postid": post.post_id,
            "type": post_type,
            "cutword": "true",
            "paytext": "true",
            "location": "WAP|Article|wap|TRUE",
            "env": "prod",
            "bizfrom": "ugc",
        }
        response = self.session.post(
            url,
            headers=headers,
            data=payload,
            timeout=self.config.timeout,
        )
        response.encoding = response.apparent_encoding or "utf-8"
        if response.status_code >= 400:
            return response.status_code, {}
        try:
            data = response.json()
        except ValueError as exc:
            raise ParseError(f"mobile article JSON parse failed: {exc}") from exc
        return response.status_code, data

    def detail_url_for_attempt(self, url: str, attempt: int) -> str:
        if attempt <= 1:
            return url
        separator = "&" if "?" in url else "?"
        return f"{url}{separator}_={int(time.time() * 1000)}_{attempt}"

    def fetch_list_page(self, page: int) -> list[ListPost]:
        url = self.list_url(page)
        status_code, text = self.fetch_text(url)
        if status_code >= 400:
            raise RuntimeError(f"list page HTTP {status_code}: {url}")
        return parse_list_page(text, url, self.config.symbol)

    def fetch_detail(self, post: ListPost) -> dict[str, Any]:
        last_status = "parse_error"
        last_error = ""
        last_detail: DetailData | None = None

        for attempt in range(1, self.config.retries + 2):
            self._delay(self.config.sleep_min, self.config.sleep_max)
            try:
                status_code, data = self.fetch_mobile_article(post)
            except requests.RequestException as exc:
                last_status = "http_error"
                last_error = f"mobile request failed on attempt {attempt}: {exc}"
            except ParseError as exc:
                last_status = "parse_error"
                last_error = f"mobile parse failed on attempt {attempt}: {exc}"
            else:
                if status_code in {403, 429}:
                    last_status = "http_error"
                    last_error = f"mobile HTTP {status_code}; throttled or blocked"
                    break
                if status_code >= 400:
                    last_status = "http_error"
                    last_error = f"mobile HTTP {status_code}"
                else:
                    try:
                        detail = parse_mobile_article_detail(data)
                    except Exception as exc:
                        last_status = "parse_error"
                        last_error = f"mobile parse failed on attempt {attempt}: {exc}"
                    else:
                        last_detail = detail
                        if detail.post_id and detail.post_id != post.post_id:
                            last_status = "mismatch"
                            last_error = (
                                f"mobile detail post_id {detail.post_id} "
                                f"!= list post_id {post.post_id}"
                            )
                            self.session.cookies.clear()
                            if attempt <= self.config.retries:
                                time.sleep(min(8.0, 2.0 * attempt))
                            continue
                        if not detail.content:
                            last_status = "parse_error"
                            last_error = "empty mobile detail content"
                        elif not detail.publish_time:
                            last_status = "parse_error"
                            last_error = "empty mobile publish_time"
                        else:
                            self.consecutive_detail_failures = 0
                            return build_record(self.config, post, detail, "success")

            self.session.headers["Referer"] = post.list_page_url
            request_url = self.detail_url_for_attempt(post.url, attempt)
            try:
                status_code, text = self.fetch_text(request_url)
            except requests.RequestException as exc:
                last_status = "http_error"
                last_error = f"pc request failed on attempt {attempt}: {exc}"
                continue

            if status_code in {403, 429}:
                last_status = "http_error"
                last_error = f"pc HTTP {status_code}; throttled or blocked"
                break
            if status_code >= 400:
                last_status = "http_error"
                last_error = f"pc HTTP {status_code}"
                continue

            try:
                detail = parse_detail_page(text, post.url)
            except Exception as exc:
                last_status = "parse_error"
                last_error = f"pc parse failed on attempt {attempt}: {exc}"
                continue

            last_detail = detail
            if detail.post_id and detail.post_id != post.post_id:
                last_status = "mismatch"
                last_error = (
                    f"detail post_id {detail.post_id} != list post_id {post.post_id}"
                )
                self.session.cookies.clear()
                if attempt <= self.config.retries:
                    time.sleep(min(8.0, 2.0 * attempt))
                continue
            if not detail.content:
                last_status = "parse_error"
                last_error = "empty detail content"
                continue
            if not detail.publish_time:
                last_status = "parse_error"
                last_error = "empty publish_time"
                continue

            self.consecutive_detail_failures = 0
            return build_record(self.config, post, detail, "success")

        self.consecutive_detail_failures += 1
        return build_record(self.config, post, last_detail, last_status, last_error)

    def append_record(self, record: dict[str, Any]) -> None:
        ordered = {field: record.get(field, "") for field in OUTPUT_FIELDS}
        with self.config.jsonl_path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(ordered, ensure_ascii=False) + "\n")

    def append_error_record(self, record: dict[str, Any]) -> None:
        ordered = {field: record.get(field, "") for field in OUTPUT_FIELDS}
        with self.config.error_jsonl_path.open(
            "a", encoding="utf-8", newline="\n"
        ) as handle:
            handle.write(json.dumps(ordered, ensure_ascii=False) + "\n")

    def export_csv(self) -> None:
        rows_by_post_id: dict[str, dict[str, Any]] = {}
        fallback_rows: list[dict[str, Any]] = []
        if not self.config.jsonl_path.exists():
            return
        with self.config.jsonl_path.open("r", encoding="utf-8") as handle:
            for line in handle:
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                row = {field: record.get(field, "") for field in OUTPUT_FIELDS}
                if row.get("detail_fetch_status") != "success":
                    continue
                post_id = str(row.get("post_id") or "")
                if not post_id:
                    fallback_rows.append(row)
                    continue
                previous = rows_by_post_id.get(post_id)
                if previous is None:
                    rows_by_post_id[post_id] = row
                    continue
                previous_ok = previous.get("detail_fetch_status") == "success"
                current_ok = row.get("detail_fetch_status") == "success"
                if current_ok or not previous_ok:
                    rows_by_post_id[post_id] = row
        rows = list(rows_by_post_id.values()) + fallback_rows
        with self.config.csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=OUTPUT_FIELDS)
            writer.writeheader()
            writer.writerows(rows)

    def day_is_full(self, day: date) -> bool:
        return self.daily_success[day] >= self.config.per_day

    def record_is_in_window(self, record: dict[str, Any]) -> bool:
        publish_dt = parse_datetime(record.get("publish_time"))
        if not publish_dt:
            return False
        return self.config.start_date <= publish_dt.date() <= self.config.end_date

    def run(self) -> dict[str, Any]:
        no_new_pages = 0
        old_pages = 0
        pages_seen = 0
        candidates_seen = 0
        records_written = 0
        page_fingerprints: set[tuple[str, ...]] = set()

        for page in range(1, self.config.max_pages + 1):
            pages_seen += 1
            self._delay(self.config.list_sleep_min, self.config.list_sleep_max)
            try:
                posts = self.fetch_list_page(page)
            except Exception as exc:
                logging.warning("failed to fetch list page %d: %s", page, exc)
                no_new_pages += 1
                if no_new_pages >= self.config.stop_no_new_pages:
                    break
                continue

            logging.info("page %d: parsed %d list posts", page, len(posts))
            if not posts:
                no_new_pages += 1
                if no_new_pages >= self.config.stop_no_new_pages:
                    break
                continue

            fingerprint = tuple(post.post_id for post in posts[:10])
            if fingerprint in page_fingerprints:
                no_new_pages += 1
                logging.warning("page %d appears duplicated; fingerprint=%s", page, fingerprint)
                if no_new_pages >= self.config.stop_no_new_pages:
                    logging.info("stop: %d repeated or empty pages", no_new_pages)
                    break
                continue
            page_fingerprints.add(fingerprint)
            no_new_pages = 0
            page_dates: list[date] = []

            for post in posts:
                candidates_seen += 1
                list_publish_dt = parse_datetime(post.publish_time)
                if list_publish_dt:
                    page_dates.append(list_publish_dt.date())
                    publish_day = list_publish_dt.date()
                    if publish_day > self.config.end_date:
                        continue
                    if publish_day < self.config.start_date:
                        continue
                    if self.day_is_full(publish_day):
                        continue
                elif post.post_id in self.success_post_ids:
                    continue

                if post.post_id in self.success_post_ids:
                    continue

                record = self.fetch_detail(post)
                if not self.record_is_in_window(record):
                    logging.debug(
                        "skip out-of-window or undated post_id=%s status=%s",
                        post.post_id,
                        record.get("detail_fetch_status"),
                    )
                    continue

                publish_dt = parse_datetime(record.get("publish_time"))
                assert publish_dt is not None
                publish_day = publish_dt.date()
                if record["detail_fetch_status"] == "success":
                    if self.day_is_full(publish_day):
                        continue
                    self.success_post_ids.add(post.post_id)
                    self.daily_success[publish_day] += 1
                    self.append_record(record)
                else:
                    self.append_error_record(record)
                records_written += 1

                if (
                    self.consecutive_detail_failures
                    >= self.config.failure_pause_threshold
                ):
                    logging.warning(
                        "pausing %.1fs after %d consecutive detail failures",
                        self.config.failure_pause_seconds,
                        self.consecutive_detail_failures,
                    )
                    time.sleep(self.config.failure_pause_seconds)
                    self.consecutive_detail_failures = 0

            if page_dates and max(page_dates) < self.config.start_date:
                old_pages += 1
            else:
                old_pages = 0

            if old_pages >= self.config.stop_old_pages:
                logging.info("stop: %d consecutive pages older than start date", old_pages)
                break

        self.export_csv()
        target_days = list(iter_days(self.config.start_date, self.config.end_date))
        complete_days = sum(
            1 for day in target_days if self.daily_success[day] >= self.config.per_day
        )
        return {
            "pages_seen": pages_seen,
            "candidates_seen": candidates_seen,
            "records_written": records_written,
            "success_records_total": len(self.success_post_ids),
            "complete_days": complete_days,
            "target_days": len(target_days),
            "jsonl_path": str(self.config.jsonl_path),
            "csv_path": str(self.config.csv_path),
            "error_jsonl_path": str(self.config.error_jsonl_path),
        }


def parse_date_arg(value: str) -> date:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise argparse.ArgumentTypeError("date must be YYYY-MM-DD") from exc


def build_parser() -> argparse.ArgumentParser:
    today = date.today()
    default_start = subtract_years(today, 5)
    parser = argparse.ArgumentParser(
        description="Crawl Eastmoney Guba posts into JSONL and CSV."
    )
    parser.add_argument("--symbol", default="000001", help="stock symbol")
    parser.add_argument("--stock-name", default="平安银行", help="stock name")
    parser.add_argument(
        "--keyword",
        default=None,
        help="keyword stored in output; defaults to --stock-name",
    )
    parser.add_argument("--start-date", type=parse_date_arg, default=default_start)
    parser.add_argument("--end-date", type=parse_date_arg, default=today)
    parser.add_argument("--per-day", type=int, default=5)
    parser.add_argument("--max-pages", type=int, default=2500)
    parser.add_argument("--output-dir", type=Path, default=Path("data"))
    parser.add_argument("--sleep-min", type=float, default=1.0)
    parser.add_argument("--sleep-max", type=float, default=3.0)
    parser.add_argument("--list-sleep-min", type=float, default=0.5)
    parser.add_argument("--list-sleep-max", type=float, default=1.5)
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--stop-no-new-pages", type=int, default=5)
    parser.add_argument("--stop-old-pages", type=int, default=5)
    parser.add_argument("--failure-pause-threshold", type=int, default=5)
    parser.add_argument("--failure-pause-seconds", type=float, default=60.0)
    parser.add_argument(
        "--user-agent",
        default=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
        ),
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s %(message)s",
    )
    if args.start_date > args.end_date:
        parser.error("--start-date must not be later than --end-date")
    if args.per_day <= 0:
        parser.error("--per-day must be positive")
    if args.max_pages <= 0:
        parser.error("--max-pages must be positive")
    if args.sleep_max < args.sleep_min:
        parser.error("--sleep-max must be >= --sleep-min")

    config = CrawlerConfig(
        symbol=args.symbol,
        stock_name=args.stock_name,
        keyword=args.keyword or args.stock_name,
        start_date=args.start_date,
        end_date=args.end_date,
        per_day=args.per_day,
        max_pages=args.max_pages,
        output_dir=args.output_dir,
        sleep_min=args.sleep_min,
        sleep_max=args.sleep_max,
        list_sleep_min=args.list_sleep_min,
        list_sleep_max=args.list_sleep_max,
        retries=args.retries,
        timeout=args.timeout,
        resume=not args.no_resume,
        stop_no_new_pages=args.stop_no_new_pages,
        stop_old_pages=args.stop_old_pages,
        failure_pause_threshold=args.failure_pause_threshold,
        failure_pause_seconds=args.failure_pause_seconds,
        user_agent=args.user_agent,
    )
    crawler = EastmoneyGubaCrawler(config)
    summary = crawler.run()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

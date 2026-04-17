"""提供固定测试股票 000001 的新闻采集与本地 CSV 读取能力。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.core.config import settings
from app.schemas.news import NewsCollectResponse, NewsListResponse

if TYPE_CHECKING:
    import pandas as pd

NEWS_CSV_FILENAME = "000001_news.csv"


def collect_stock_news() -> NewsCollectResponse:
    """采集固定测试股票 000001 的新闻，并保存到本地 CSV。"""
    pd = _require_pandas()

    try:
        import akshare as ak
    except ImportError as exc:
        raise RuntimeError("未安装 akshare，请先执行 requirements.txt 中的依赖安装。") from exc

    # 优先按股票代码采集；如果接口对代码不兼容，再回退到固定股票名称。
    raw_df = _fetch_news_dataframe(ak)
    normalized_df = _normalize_news_dataframe(raw_df)

    csv_path = _build_news_csv_path()
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    normalized_df.to_csv(csv_path, index=False, encoding="utf-8-sig")

    return NewsCollectResponse(
        symbol=settings.default_stock_symbol,
        stock_name=settings.default_stock_name,
        source="akshare",
        records=len(normalized_df),
        csv_path=str(csv_path),
        columns=list(normalized_df.columns),
    )


def load_stock_news() -> NewsListResponse:
    """读取本地已经保存的新闻 CSV 数据。"""
    pd = _require_pandas()
    csv_path = _build_news_csv_path()
    if not csv_path.exists():
        raise FileNotFoundError("未找到已保存的新闻 CSV，请先调用 /news/collect 进行采集。")

    news_df = pd.read_csv(csv_path, dtype="string")
    records = _dataframe_to_records(news_df)

    return NewsListResponse(
        symbol=settings.default_stock_symbol,
        stock_name=settings.default_stock_name,
        csv_path=str(csv_path),
        records=len(records),
        items=records,
    )


def _fetch_news_dataframe(ak: Any) -> "pd.DataFrame":
    """按固定股票代码获取新闻；若没有结果，再回退到固定股票名称。"""
    try:
        code_df = _call_stock_news_em(ak, settings.default_stock_symbol)
    except Exception as exc:
        raise RuntimeError(f"AKShare 新闻采集失败：{exc}") from exc

    if not code_df.empty:
        return code_df

    try:
        name_df = _call_stock_news_em(ak, settings.default_stock_name)
    except Exception as exc:
        raise RuntimeError(f"AKShare 新闻采集失败，按股票名称回退也失败：{exc}") from exc

    if name_df.empty:
        raise RuntimeError(
            f"AKShare 未返回 {settings.default_stock_symbol} / {settings.default_stock_name} 的新闻数据。"
        )

    return name_df


def _normalize_news_dataframe(raw_df: "pd.DataFrame") -> "pd.DataFrame":
    """统一新闻字段命名，尽量保留后续情绪分析和时间对齐需要的原始信息。"""
    pd = _require_pandas()
    if raw_df.empty:
        raise RuntimeError("AKShare 未返回新闻数据。")

    history_df = raw_df.copy()
    history_df.insert(0, "symbol", settings.default_stock_symbol)
    history_df.insert(1, "stock_name", settings.default_stock_name)

    rename_map = {
        "关键词": "keyword",
        "新闻标题": "title",
        "新闻内容": "content",
        "发布时间": "publish_time",
        "文章来源": "source",
        "新闻链接": "url",
        "摘要": "summary",
        "code": "raw_code",
        "title": "title",
        "content": "content",
        "public_time": "publish_time",
        "url": "url",
    }
    history_df = history_df.rename(columns=rename_map)

    # 优先保留任务要求的核心字段；如果 AKShare 返回额外字段，则一并保留。
    preferred_columns = [
        "symbol",
        "stock_name",
        "keyword",
        "title",
        "publish_time",
        "source",
        "url",
        "content",
        "summary",
    ]
    existing_preferred_columns = [
        column for column in preferred_columns if column in history_df.columns
    ]
    extra_columns = [
        column for column in history_df.columns if column not in existing_preferred_columns
    ]
    history_df = history_df[existing_preferred_columns + extra_columns]

    if "publish_time" in history_df.columns:
        history_df["publish_time"] = (
            pd.to_datetime(history_df["publish_time"], errors="coerce")
            .dt.strftime("%Y-%m-%d %H:%M:%S")
        )

    history_df = history_df.where(pd.notna(history_df), None)
    return history_df


def _dataframe_to_records(news_df: "pd.DataFrame") -> list[dict]:
    """把 DataFrame 安全转换为接口可返回的字典列表。"""
    pd = _require_pandas()
    if news_df.empty:
        return []

    serializable_df = news_df.where(pd.notna(news_df), None)
    return serializable_df.to_dict(orient="records")


def _build_news_csv_path() -> Path:
    """生成固定新闻 CSV 文件路径。"""
    return settings.news_data_dir / NEWS_CSV_FILENAME


def _call_stock_news_em(ak: Any, keyword: str) -> "pd.DataFrame":
    """兼容不同 AKShare 版本的接口参数命名。"""
    try:
        return ak.stock_news_em(stock=keyword)
    except TypeError:
        return ak.stock_news_em(symbol=keyword)


def _require_pandas() -> Any:
    """按需导入 pandas，避免未安装时影响其他接口启动。"""
    try:
        import pandas as pd
    except ImportError as exc:
        raise RuntimeError("未安装 pandas，请先执行 requirements.txt 中的依赖安装。") from exc

    return pd

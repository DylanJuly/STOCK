"""提供固定测试股票 000001 的新闻最小清洗、日级聚合与本地结果读取能力。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.core.config import settings
from app.schemas.news_daily import NewsDailyAggregationResponse, NewsDailyAggregationStats

if TYPE_CHECKING:
    import pandas as pd

SOURCE_NEWS_CSV_FILENAME = "000001_news.csv"


def aggregate_news_daily() -> NewsDailyAggregationResponse:
    """读取本地新闻 CSV，完成最小清洗和按天聚合，并保存结果 CSV。"""
    pd = _require_pandas()
    source_csv_path = _build_source_news_csv_path()
    if not source_csv_path.exists():
        raise FileNotFoundError("未找到新闻源 CSV，请先调用 /news/collect 完成新闻采集。")

    news_df = pd.read_csv(source_csv_path, dtype="string")
    raw_news_count = len(news_df)

    cleaned_df = _clean_news_dataframe(news_df)
    deduplicated_news_count = len(cleaned_df)
    removed_count = raw_news_count - deduplicated_news_count

    daily_df = _aggregate_news_by_date(cleaned_df)
    daily_csv_path = settings.news_daily_csv_path
    daily_csv_path.parent.mkdir(parents=True, exist_ok=True)
    daily_df.to_csv(daily_csv_path, index=False, encoding="utf-8-sig")

    return NewsDailyAggregationResponse(
        symbol=settings.default_stock_symbol,
        stock_name=settings.default_stock_name,
        csv_path=str(daily_csv_path),
        records=len(daily_df),
        stats=NewsDailyAggregationStats(
            raw_news_count=raw_news_count,
            removed_count=removed_count,
            deduplicated_news_count=deduplicated_news_count,
            aggregated_day_count=len(daily_df),
        ),
        items=_dataframe_to_records(daily_df),
    )


def load_news_daily_aggregation() -> NewsDailyAggregationResponse:
    """只读取本地已生成的新闻日级聚合 CSV，不在这里触发重新聚合。"""
    pd = _require_pandas()
    daily_csv_path = settings.news_daily_csv_path
    if not daily_csv_path.exists():
        raise FileNotFoundError(
            "未找到已生成的新闻日级聚合 CSV，请先执行新闻聚合生成步骤。"
        )

    daily_df = pd.read_csv(daily_csv_path, dtype={"symbol": "string", "stock_name": "string", "date": "string"})
    stats = _build_stats_from_source_and_daily()

    return NewsDailyAggregationResponse(
        symbol=settings.default_stock_symbol,
        stock_name=settings.default_stock_name,
        csv_path=str(daily_csv_path),
        records=len(daily_df),
        stats=stats,
        items=_dataframe_to_records(daily_df),
    )


def _clean_news_dataframe(news_df: "pd.DataFrame") -> "pd.DataFrame":
    """完成最小清洗：解析发布时间、提取日期、删除关键空值、执行最小去重。"""
    pd = _require_pandas()
    working_df = news_df.copy()

    if "publish_time" not in working_df.columns:
        raise RuntimeError("新闻 CSV 缺少 publish_time 字段，无法进行日级聚合。")
    if "title" not in working_df.columns:
        raise RuntimeError("新闻 CSV 缺少 title 字段，无法进行最小清洗。")

    # 将发布时间转换为标准时间格式，并提取与日线对齐用的日期字符串。
    working_df["publish_time"] = pd.to_datetime(working_df["publish_time"], errors="coerce")
    working_df["date"] = working_df["publish_time"].dt.strftime("%Y-%m-%d")

    # 去除明显无效的新闻记录，避免后续聚合失真。
    working_df["title"] = working_df["title"].astype("string").str.strip()
    working_df = working_df.dropna(subset=["publish_time", "date"])
    working_df = working_df[working_df["title"].notna() & (working_df["title"] != "")]

    # 优先按 url 去重；url 缺失时，回退到 title + publish_time + source 组合去重。
    working_df["url"] = (
        working_df["url"].astype("string").str.strip()
        if "url" in working_df.columns
        else pd.Series(pd.NA, index=working_df.index, dtype="string")
    )
    working_df["source"] = (
        working_df["source"].astype("string").str.strip()
        if "source" in working_df.columns
        else pd.Series(pd.NA, index=working_df.index, dtype="string")
    )
    working_df["dedup_key"] = working_df["url"]
    fallback_mask = working_df["dedup_key"].isna() | (working_df["dedup_key"] == "")
    working_df.loc[fallback_mask, "dedup_key"] = (
        working_df.loc[fallback_mask, "title"].fillna("")
        + "|"
        + working_df.loc[fallback_mask, "publish_time"].dt.strftime("%Y-%m-%d %H:%M:%S")
        + "|"
        + working_df.loc[fallback_mask, "source"].fillna("")
    )
    working_df = working_df.drop_duplicates(subset=["dedup_key"]).copy()

    return working_df


def _aggregate_news_by_date(news_df: "pd.DataFrame") -> "pd.DataFrame":
    """按日期聚合新闻条数和来源数，并固定输出字段顺序。"""
    pd = _require_pandas()
    if news_df.empty:
        return pd.DataFrame(
            columns=["symbol", "stock_name", "date", "news_count", "source_count"]
        )

    grouped_df = (
        news_df.groupby("date", dropna=False)
        .agg(
            symbol=("symbol", "first"),
            stock_name=("stock_name", "first"),
            news_count=("title", "count"),
            source_count=("source", lambda series: series.dropna().nunique()),
        )
        .reset_index()
    )
    grouped_df["date"] = grouped_df["date"].astype("string")
    grouped_df = grouped_df[["symbol", "stock_name", "date", "news_count", "source_count"]]
    grouped_df = grouped_df.sort_values("date").reset_index(drop=True)
    return grouped_df


def _build_stats_from_source_and_daily() -> NewsDailyAggregationStats:
    """从新闻源 CSV 与聚合 CSV 重建统计信息，便于读取接口直接返回说明数据。"""
    pd = _require_pandas()
    source_csv_path = _build_source_news_csv_path()
    daily_csv_path = settings.news_daily_csv_path

    if not source_csv_path.exists() or not daily_csv_path.exists():
        raise FileNotFoundError("统计信息依赖的新闻 CSV 或聚合 CSV 不存在。")

    source_df = pd.read_csv(source_csv_path, dtype="string")
    cleaned_df = _clean_news_dataframe(source_df)
    daily_df = pd.read_csv(
        daily_csv_path,
        dtype={"symbol": "string", "stock_name": "string", "date": "string"},
    )

    raw_news_count = len(source_df)
    deduplicated_news_count = len(cleaned_df)

    return NewsDailyAggregationStats(
        raw_news_count=raw_news_count,
        removed_count=raw_news_count - deduplicated_news_count,
        deduplicated_news_count=deduplicated_news_count,
        aggregated_day_count=len(daily_df),
    )


def _build_source_news_csv_path() -> Path:
    """生成固定新闻源 CSV 路径。"""
    return settings.news_data_dir / SOURCE_NEWS_CSV_FILENAME


def _dataframe_to_records(dataframe: "pd.DataFrame") -> list[dict]:
    """把聚合结果 DataFrame 转为可直接返回给前端的记录列表。"""
    pd = _require_pandas()
    if dataframe.empty:
        return []

    serializable_df = dataframe.where(pd.notna(dataframe), None)
    return serializable_df.to_dict(orient="records")


def _require_pandas() -> Any:
    """按需导入 pandas，避免未安装时影响不相关接口启动。"""
    try:
        import pandas as pd
    except ImportError as exc:
        raise RuntimeError("未安装 pandas，请先执行 requirements.txt 中的依赖安装。") from exc

    return pd

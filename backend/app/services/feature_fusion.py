"""提供固定测试股票 000001 的行情特征与新闻日级统计最小融合能力。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.core.config import settings
from app.schemas.fused_features import FusedFeatureResponse, FusedFeatureStats

if TYPE_CHECKING:
    import pandas as pd


def generate_fused_features() -> FusedFeatureResponse:
    """读取两张本地特征表，按 symbol + date 左连接并保存融合结果。"""
    pd = _require_pandas()
    market_csv_path = settings.market_features_csv_path
    news_daily_csv_path = settings.news_daily_csv_path

    if not market_csv_path.exists():
        raise FileNotFoundError("未找到行情特征 CSV，请先执行行情特征生成步骤。")
    if not news_daily_csv_path.exists():
        raise FileNotFoundError("未找到新闻日级聚合 CSV，请先执行新闻日级聚合生成步骤。")

    market_df = pd.read_csv(
        market_csv_path,
        dtype={"symbol": "string", "stock_name": "string", "date": "string"},
    )
    news_daily_df = pd.read_csv(
        news_daily_csv_path,
        dtype={"symbol": "string", "stock_name": "string", "date": "string"},
    )

    prepared_market_df = _prepare_market_features_dataframe(market_df)
    prepared_news_df, duplicate_key_count = _prepare_news_daily_dataframe(news_daily_df)
    fused_df = _fuse_feature_tables(prepared_market_df, prepared_news_df)

    fused_csv_path = settings.fused_features_csv_path
    fused_csv_path.parent.mkdir(parents=True, exist_ok=True)
    fused_df.to_csv(fused_csv_path, index=False, encoding="utf-8-sig")

    filled_zero_row_count = int((fused_df["news_count"] == 0).sum())

    return FusedFeatureResponse(
        symbol=settings.default_stock_symbol,
        stock_name=settings.default_stock_name,
        csv_path=str(fused_csv_path),
        records=len(fused_df),
        stats=FusedFeatureStats(
            market_row_count=len(prepared_market_df),
            news_daily_row_count=len(news_daily_df),
            fused_row_count=len(fused_df),
            filled_zero_row_count=filled_zero_row_count,
            duplicate_news_key_exists=duplicate_key_count > 0,
            duplicate_news_key_count=duplicate_key_count,
            fused_columns=list(fused_df.columns),
        ),
        items=_dataframe_to_records(fused_df),
    )


def load_fused_features() -> FusedFeatureResponse:
    """只读取本地已生成的融合特征 CSV，不在这里触发重新计算。"""
    pd = _require_pandas()
    fused_csv_path = settings.fused_features_csv_path
    if not fused_csv_path.exists():
        raise FileNotFoundError("未找到已生成的融合特征 CSV，请先执行特征融合生成步骤。")

    fused_df = pd.read_csv(
        fused_csv_path,
        dtype={"symbol": "string", "stock_name": "string", "date": "string"},
    )
    stats = _build_fusion_stats()

    return FusedFeatureResponse(
        symbol=settings.default_stock_symbol,
        stock_name=settings.default_stock_name,
        csv_path=str(fused_csv_path),
        records=len(fused_df),
        stats=stats,
        items=_dataframe_to_records(fused_df),
    )


def _prepare_market_features_dataframe(market_df: "pd.DataFrame") -> "pd.DataFrame":
    """标准化行情特征表的键字段，确保后续连接稳定。"""
    working_df = market_df.copy()
    working_df["symbol"] = working_df["symbol"].astype("string").str.zfill(6)
    working_df["date"] = working_df["date"].astype("string")
    return working_df


def _prepare_news_daily_dataframe(news_daily_df: "pd.DataFrame") -> tuple["pd.DataFrame", int]:
    """检查并最小处理新闻日级表中的重复键问题。"""
    pd = _require_pandas()
    working_df = news_daily_df.copy()
    working_df["symbol"] = working_df["symbol"].astype("string").str.zfill(6)
    working_df["date"] = working_df["date"].astype("string")

    duplicate_mask = working_df.duplicated(subset=["symbol", "date"], keep=False)
    duplicate_key_count = int(duplicate_mask.sum())

    # 若发现重复键，只保守保留第一条，避免左连接导致行数膨胀。
    if duplicate_key_count > 0:
        working_df = working_df.drop_duplicates(subset=["symbol", "date"], keep="first").copy()

    return working_df, duplicate_key_count


def _fuse_feature_tables(
    market_df: "pd.DataFrame", news_daily_df: "pd.DataFrame"
) -> "pd.DataFrame":
    """以行情特征表为主表，左连接新闻日级统计，并对缺失新闻补 0。"""
    pd = _require_pandas()

    news_columns = ["symbol", "date", "news_count", "source_count"]
    available_news_columns = [column for column in news_columns if column in news_daily_df.columns]
    merge_news_df = news_daily_df[available_news_columns].copy()

    fused_df = market_df.merge(
        merge_news_df,
        how="left",
        on=["symbol", "date"],
    )

    fused_df["news_count"] = pd.to_numeric(fused_df["news_count"], errors="coerce").fillna(0).astype(int)
    fused_df["source_count"] = (
        pd.to_numeric(fused_df["source_count"], errors="coerce").fillna(0).astype(int)
    )

    ordered_columns = [
        "symbol",
        "stock_name",
        "date",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "return_1d",
        "ma5",
        "ma10",
        "news_count",
        "source_count",
    ]
    existing_columns = [column for column in ordered_columns if column in fused_df.columns]
    extra_columns = [column for column in fused_df.columns if column not in existing_columns]
    return fused_df[existing_columns + extra_columns]


def _build_fusion_stats() -> FusedFeatureStats:
    """从源特征表、新闻日级表和融合表重建接口需要返回的统计信息。"""
    pd = _require_pandas()
    market_df = pd.read_csv(
        settings.market_features_csv_path,
        dtype={"symbol": "string", "stock_name": "string", "date": "string"},
    )
    news_daily_df = pd.read_csv(
        settings.news_daily_csv_path,
        dtype={"symbol": "string", "stock_name": "string", "date": "string"},
    )
    fused_df = pd.read_csv(
        settings.fused_features_csv_path,
        dtype={"symbol": "string", "stock_name": "string", "date": "string"},
    )

    _, duplicate_key_count = _prepare_news_daily_dataframe(news_daily_df)

    return FusedFeatureStats(
        market_row_count=len(market_df),
        news_daily_row_count=len(news_daily_df),
        fused_row_count=len(fused_df),
        filled_zero_row_count=int((pd.to_numeric(fused_df["news_count"], errors="coerce") == 0).sum()),
        duplicate_news_key_exists=duplicate_key_count > 0,
        duplicate_news_key_count=duplicate_key_count,
        fused_columns=list(fused_df.columns),
    )


def _dataframe_to_records(dataframe: "pd.DataFrame") -> list[dict]:
    """把融合结果 DataFrame 转为接口可返回的记录列表。"""
    pd = _require_pandas()
    if dataframe.empty:
        return []

    serializable_df = dataframe.astype(object).where(pd.notna(dataframe), None)
    return serializable_df.to_dict(orient="records")


def _require_pandas() -> Any:
    """按需导入 pandas，避免未安装时影响不相关接口启动。"""
    try:
        import pandas as pd
    except ImportError as exc:
        raise RuntimeError("未安装 pandas，请先执行 requirements.txt 中的依赖安装。") from exc

    return pd

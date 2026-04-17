"""提供固定测试股票 000001 的最小行情特征工程与本地结果读取能力。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.core.config import settings
from app.schemas.market_features import MarketFeatureResponse, MarketFeatureStats

if TYPE_CHECKING:
    import pandas as pd

SOURCE_MARKET_CSV_FILENAME = "000001_daily_history.csv"


def generate_market_features() -> MarketFeatureResponse:
    """读取本地行情 CSV，完成最小清洗并生成基础日级特征。"""
    pd = _require_pandas()
    source_csv_path = _build_source_market_csv_path()
    if not source_csv_path.exists():
        raise FileNotFoundError("未找到行情源 CSV，请先调用 /market/history/collect 完成采集。")

    market_df = pd.read_csv(source_csv_path, dtype={"symbol": "string"})
    raw_row_count = len(market_df)

    cleaned_df = _clean_market_dataframe(market_df)
    feature_df = _build_market_features(cleaned_df)

    feature_csv_path = settings.market_features_csv_path
    feature_csv_path.parent.mkdir(parents=True, exist_ok=True)
    feature_df.to_csv(feature_csv_path, index=False, encoding="utf-8-sig")

    return MarketFeatureResponse(
        symbol=settings.default_stock_symbol,
        stock_name=settings.default_stock_name,
        csv_path=str(feature_csv_path),
        records=len(feature_df),
        stats=MarketFeatureStats(
            raw_row_count=raw_row_count,
            cleaned_row_count=len(cleaned_df),
            feature_columns=list(feature_df.columns),
        ),
        items=_dataframe_to_records(feature_df),
    )


def load_market_features() -> MarketFeatureResponse:
    """只读取本地已生成的行情特征 CSV，不在这里触发重新计算。"""
    pd = _require_pandas()
    feature_csv_path = settings.market_features_csv_path
    if not feature_csv_path.exists():
        raise FileNotFoundError(
            "未找到已生成的行情特征 CSV，请先执行行情特征生成步骤。"
        )

    feature_df = pd.read_csv(
        feature_csv_path,
        dtype={"symbol": "string", "stock_name": "string", "date": "string"},
    )
    stats = _build_feature_stats()

    return MarketFeatureResponse(
        symbol=settings.default_stock_symbol,
        stock_name=settings.default_stock_name,
        csv_path=str(feature_csv_path),
        records=len(feature_df),
        stats=stats,
        items=_dataframe_to_records(feature_df),
    )


def _clean_market_dataframe(market_df: "pd.DataFrame") -> "pd.DataFrame":
    """完成最小清洗：标准化日期、排序、去除关键字段缺失记录。"""
    pd = _require_pandas()
    required_columns = ["symbol", "date", "open", "high", "low", "close", "volume"]
    missing_columns = [column for column in required_columns if column not in market_df.columns]
    if missing_columns:
        raise RuntimeError("行情 CSV 缺少必要字段：" + ", ".join(missing_columns))

    working_df = market_df.copy()
    working_df["date"] = pd.to_datetime(working_df["date"], errors="coerce")

    numeric_columns = ["open", "high", "low", "close", "volume"]
    for column in numeric_columns:
        working_df[column] = pd.to_numeric(working_df[column], errors="coerce")

    # 仅去掉关键字段缺失的记录，保留后续滚动特征自然产生的空值。
    working_df = working_df.dropna(subset=["date", "open", "high", "low", "close", "volume"])
    working_df = working_df.sort_values("date").reset_index(drop=True)
    working_df["symbol"] = working_df["symbol"].astype("string").str.zfill(6)
    working_df["stock_name"] = settings.default_stock_name
    working_df["date"] = working_df["date"].dt.strftime("%Y-%m-%d")

    return working_df


def _build_market_features(cleaned_df: "pd.DataFrame") -> "pd.DataFrame":
    """在保留基础行情字段的前提下，生成最小派生特征。"""
    pd = _require_pandas()
    if cleaned_df.empty:
        return pd.DataFrame(
            columns=[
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
            ]
        )

    feature_df = cleaned_df.copy()

    # 先根据原始 CSV 实际列名寻找成交额字段，再最小兼容到 amount。
    amount_source_column = None
    for candidate in ["amount", "turnover", "成交额"]:
        if candidate in feature_df.columns:
            amount_source_column = candidate
            break

    if amount_source_column is not None:
        feature_df["amount"] = pd.to_numeric(feature_df[amount_source_column], errors="coerce")
    else:
        feature_df["amount"] = pd.NA

    # 最基础日级特征：单日收益率和短周期均线。
    feature_df["return_1d"] = feature_df["close"].pct_change()
    feature_df["ma5"] = feature_df["close"].rolling(window=5, min_periods=5).mean()
    feature_df["ma10"] = feature_df["close"].rolling(window=10, min_periods=10).mean()

    output_columns = [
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
    ]
    return feature_df[output_columns]


def _build_feature_stats() -> MarketFeatureStats:
    """从源行情 CSV 和特征 CSV 重建读取接口需要返回的统计信息。"""
    pd = _require_pandas()
    source_csv_path = _build_source_market_csv_path()
    feature_csv_path = settings.market_features_csv_path

    if not source_csv_path.exists() or not feature_csv_path.exists():
        raise FileNotFoundError("统计信息依赖的行情 CSV 或特征 CSV 不存在。")

    source_df = pd.read_csv(source_csv_path, dtype={"symbol": "string"})
    cleaned_df = _clean_market_dataframe(source_df)
    feature_df = pd.read_csv(feature_csv_path, dtype="string")

    return MarketFeatureStats(
        raw_row_count=len(source_df),
        cleaned_row_count=len(cleaned_df),
        feature_columns=list(feature_df.columns),
    )


def _build_source_market_csv_path() -> Path:
    """生成固定行情源 CSV 路径。"""
    return settings.market_data_dir / SOURCE_MARKET_CSV_FILENAME


def _dataframe_to_records(dataframe: "pd.DataFrame") -> list[dict]:
    """把特征结果 DataFrame 转为可直接返回给前端的记录列表。"""
    pd = _require_pandas()
    if dataframe.empty:
        return []

    # 先转成 object，再把 NaN 替换为 None，避免 FastAPI 返回 JSON 时因 NaN 报错。
    serializable_df = dataframe.astype(object).where(pd.notna(dataframe), None)
    return serializable_df.to_dict(orient="records")


def _require_pandas() -> Any:
    """按需导入 pandas，避免未安装时影响不相关接口启动。"""
    try:
        import pandas as pd
    except ImportError as exc:
        raise RuntimeError("未安装 pandas，请先执行 requirements.txt 中的依赖安装。") from exc

    return pd

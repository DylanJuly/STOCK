from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.core.config import settings
from app.schemas.market import MarketCollectResponse, MarketHistoryResponse

if TYPE_CHECKING:
    import pandas as pd

CSV_FILENAME_TEMPLATE = "{symbol}_daily_history.csv"


def collect_market_history() -> MarketCollectResponse:
    pd = _require_pandas()

    try:
        import akshare as ak
    except ImportError as exc:
        raise RuntimeError("未安装 akshare，请先执行 requirements.txt 中的依赖安装。") from exc

    end_date = datetime.now().strftime("%Y%m%d")

    try:
        raw_df = ak.stock_zh_a_hist(
            symbol=settings.default_stock_symbol,
            period="daily",
            start_date=settings.history_start_date,
            end_date=end_date,
            adjust=settings.history_adjust,
        )
    except Exception as exc:
        raise RuntimeError(f"AKShare 行情采集失败：{exc}") from exc

    normalized_df = _normalize_history_dataframe(raw_df, settings.default_stock_symbol)
    csv_path = _build_csv_path(settings.default_stock_symbol)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    normalized_df.to_csv(csv_path, index=False, encoding="utf-8-sig")

    return MarketCollectResponse(
        symbol=settings.default_stock_symbol,
        source="akshare",
        start_date=settings.history_start_date,
        end_date=end_date,
        records=len(normalized_df),
        csv_path=str(csv_path),
        columns=list(normalized_df.columns),
    )


def load_market_history() -> MarketHistoryResponse:
    pd = _require_pandas()
    csv_path = _build_csv_path(settings.default_stock_symbol)
    if not csv_path.exists():
        raise FileNotFoundError(
            f"未找到已保存的行情 CSV，请先调用 /market/history/collect 进行采集。"
        )

    history_df = pd.read_csv(csv_path, dtype={"symbol": "string"})
    records = _dataframe_to_records(history_df)

    return MarketHistoryResponse(
        symbol=settings.default_stock_symbol,
        csv_path=str(csv_path),
        records=len(records),
        items=records,
    )


def _build_csv_path(symbol: str) -> Path:
    return settings.market_data_dir / CSV_FILENAME_TEMPLATE.format(symbol=symbol)


def _normalize_history_dataframe(raw_df: "pd.DataFrame", symbol: str) -> "pd.DataFrame":
    pd = _require_pandas()
    if raw_df.empty:
        raise RuntimeError(f"AKShare 未返回 {symbol} 的历史行情数据。")

    rename_map = {
        "日期": "date",
        "开盘": "open",
        "收盘": "close",
        "最高": "high",
        "最低": "low",
        "成交量": "volume",
        "成交额": "turnover",
        "振幅": "amplitude",
        "涨跌幅": "pct_change",
        "涨跌额": "change",
        "换手率": "turnover_rate",
    }
    missing_columns = [column for column in rename_map if column not in raw_df.columns]
    if missing_columns:
        raise RuntimeError(
            "AKShare 返回字段缺失，无法完成最小原型采集："
            + ", ".join(missing_columns)
        )

    history_df = raw_df.rename(columns=rename_map)[list(rename_map.values())].copy()
    history_df.insert(0, "symbol", symbol)
    history_df["date"] = pd.to_datetime(history_df["date"], errors="coerce")
    history_df = history_df.dropna(subset=["date"]).sort_values("date").reset_index(drop=True)
    history_df["date"] = history_df["date"].dt.strftime("%Y-%m-%d")

    numeric_columns = [
        "open",
        "close",
        "high",
        "low",
        "volume",
        "turnover",
        "amplitude",
        "pct_change",
        "change",
        "turnover_rate",
    ]
    for column in numeric_columns:
        history_df[column] = pd.to_numeric(history_df[column], errors="coerce")

    return history_df


def _dataframe_to_records(history_df: "pd.DataFrame") -> list[dict]:
    pd = _require_pandas()
    if history_df.empty:
        return []

    if "symbol" in history_df.columns:
        history_df = history_df.copy()
        history_df["symbol"] = history_df["symbol"].astype("string").str.zfill(6)

    serializable_df = history_df.where(pd.notna(history_df), None)
    return serializable_df.to_dict(orient="records")


def _require_pandas() -> Any:
    try:
        import pandas as pd
    except ImportError as exc:
        raise RuntimeError("未安装 pandas，请先执行 requirements.txt 中的依赖安装。") from exc

    return pd

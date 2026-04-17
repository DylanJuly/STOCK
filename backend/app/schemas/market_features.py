"""定义行情特征结果与基础统计信息的响应结构。"""

from pydantic import BaseModel


class MarketFeatureRecord(BaseModel):
    symbol: str
    stock_name: str
    date: str
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    volume: float | None = None
    amount: float | None = None
    return_1d: float | None = None
    ma5: float | None = None
    ma10: float | None = None


class MarketFeatureStats(BaseModel):
    raw_row_count: int
    cleaned_row_count: int
    feature_columns: list[str]


class MarketFeatureResponse(BaseModel):
    symbol: str
    stock_name: str
    csv_path: str
    records: int
    stats: MarketFeatureStats
    items: list[MarketFeatureRecord]

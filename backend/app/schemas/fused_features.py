"""定义行情特征与新闻日级统计融合结果的响应结构。"""

from pydantic import BaseModel


class FusedFeatureRecord(BaseModel):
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
    news_count: int
    source_count: int


class FusedFeatureStats(BaseModel):
    market_row_count: int
    news_daily_row_count: int
    fused_row_count: int
    filled_zero_row_count: int
    duplicate_news_key_exists: bool
    duplicate_news_key_count: int
    fused_columns: list[str]


class FusedFeatureResponse(BaseModel):
    symbol: str
    stock_name: str
    csv_path: str
    records: int
    stats: FusedFeatureStats
    items: list[FusedFeatureRecord]

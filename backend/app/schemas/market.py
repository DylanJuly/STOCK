from pydantic import BaseModel
# 负责定义 API 返回的数据长什么样，这能让接口更清晰

class MarketHistoryRecord(BaseModel):
    symbol: str
    date: str
    open: float | None = None
    close: float | None = None
    high: float | None = None
    low: float | None = None
    volume: float | None = None
    turnover: float | None = None
    amplitude: float | None = None
    pct_change: float | None = None
    change: float | None = None
    turnover_rate: float | None = None


class MarketCollectResponse(BaseModel):
    symbol: str
    source: str
    start_date: str
    end_date: str
    records: int
    csv_path: str
    columns: list[str]


class MarketHistoryResponse(BaseModel):
    symbol: str
    csv_path: str
    records: int
    items: list[MarketHistoryRecord]

"""定义新闻清洗统计信息与日级聚合结果的响应结构。"""

from pydantic import BaseModel


class NewsDailyRecord(BaseModel):
    symbol: str
    stock_name: str
    date: str
    news_count: int
    source_count: int


class NewsDailyAggregationStats(BaseModel):
    raw_news_count: int
    removed_count: int
    deduplicated_news_count: int
    aggregated_day_count: int


class NewsDailyAggregationResponse(BaseModel):
    symbol: str
    stock_name: str
    csv_path: str
    records: int
    stats: NewsDailyAggregationStats
    items: list[NewsDailyRecord]

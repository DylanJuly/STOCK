"""定义新闻采集与读取接口使用的响应数据结构。"""

from pydantic import BaseModel


class NewsRecord(BaseModel):
    symbol: str
    stock_name: str
    keyword: str | None = None
    title: str | None = None
    publish_time: str | None = None
    source: str | None = None
    url: str | None = None
    content: str | None = None
    summary: str | None = None


class NewsCollectResponse(BaseModel):
    symbol: str
    stock_name: str
    source: str
    records: int
    csv_path: str
    columns: list[str]


class NewsListResponse(BaseModel):
    symbol: str
    stock_name: str
    csv_path: str
    records: int
    items: list[NewsRecord]

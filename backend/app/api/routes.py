"""定义后端最小 API 路由，包括健康检查、行情采集和新闻采集接口。"""

from fastapi import APIRouter, HTTPException

from app.schemas.fused_features import FusedFeatureResponse
from app.schemas.health import HealthResponse
from app.schemas.market_features import MarketFeatureResponse
from app.schemas.market import MarketCollectResponse, MarketHistoryResponse
from app.schemas.news_daily import NewsDailyAggregationResponse
from app.schemas.news import NewsCollectResponse, NewsListResponse
from app.services.feature_fusion import load_fused_features
from app.services.market_feature_engineering import load_market_features
from app.services.news_daily_aggregator import load_news_daily_aggregation
from app.services.collector.market_collector import (
    collect_market_history,
    load_market_history,
)
from app.services.collector.news_collector import collect_stock_news, load_stock_news

api_router = APIRouter()


@api_router.get("/health", response_model=HealthResponse, tags=["system"])
def health_check() -> HealthResponse:
    # 最小健康检查接口，用于确认 FastAPI 应用是否启动成功。
    return HealthResponse(status="ok", service="backend")


@api_router.post(
    "/market/history/collect",
    response_model=MarketCollectResponse,
    tags=["market"],
)
def collect_market_history_endpoint() -> MarketCollectResponse:
    # 触发固定测试股票的历史行情采集，并保存到本地 CSV。
    try:
        return collect_market_history()
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@api_router.get(
    "/market/history",
    response_model=MarketHistoryResponse,
    tags=["market"],
)
def get_market_history_endpoint() -> MarketHistoryResponse:
    # 读取已经落地到本地 CSV 的历史行情数据。
    try:
        return load_market_history()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@api_router.get("/market/features", response_model=MarketFeatureResponse, tags=["market"])
def get_market_features_endpoint() -> MarketFeatureResponse:
    # 只读取本地已生成的行情特征 CSV，不在接口内触发重新计算。
    try:
        return load_market_features()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@api_router.get("/features/fused", response_model=FusedFeatureResponse, tags=["features"])
def get_fused_features_endpoint() -> FusedFeatureResponse:
    # 只读取本地已生成的融合特征 CSV，不在接口内触发重新计算。
    try:
        return load_fused_features()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@api_router.post("/news/collect", response_model=NewsCollectResponse, tags=["news"])
def collect_stock_news_endpoint() -> NewsCollectResponse:
    # 触发固定测试股票 000001 的新闻采集，并保存到本地 CSV。
    try:
        return collect_stock_news()
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@api_router.get("/news", response_model=NewsListResponse, tags=["news"])
def get_stock_news_endpoint() -> NewsListResponse:
    # 读取已经保存到本地 CSV 的新闻数据。
    try:
        return load_stock_news()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@api_router.get("/news/daily", response_model=NewsDailyAggregationResponse, tags=["news"])
def get_news_daily_endpoint() -> NewsDailyAggregationResponse:
    # 只读取本地已生成的新闻日级聚合 CSV，不在接口内触发重新聚合。
    try:
        return load_news_daily_aggregation()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

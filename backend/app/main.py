from fastapi import FastAPI

from app.api.routes import api_router
from app.core.config import settings


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="股票短期预测系统后端最小项目骨架",
    )
    app.include_router(api_router)
    return app


app = create_app()

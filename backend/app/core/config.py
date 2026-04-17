from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]
# 把默认股票代码、起始日期、数据目录这些配置集中管理，后面扩展时不用到处改硬编码。

class Settings(BaseSettings):
    app_name: str = "Stock Prediction Backend"
    app_version: str = "0.1.0"
    default_stock_symbol: str = "000001"
    history_start_date: str = "20200101"
    history_adjust: str = ""
    market_data_dir: Path = BASE_DIR / "data" / "market"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()

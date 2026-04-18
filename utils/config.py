 
from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")


class Config:
    MAX_CONCURRENT: int = int(os.getenv("MAX_CONCURRENT_REQUESTS", 5))
    REQUEST_DELAY: float = float(os.getenv("REQUEST_DELAY_SECONDS", 1.0))
    REQUEST_TIMEOUT: int = int(os.getenv("REQUEST_TIMEOUT_SECONDS", 30))

    PROXY_HTTP: str | None = os.getenv("PROXY_HTTP")
    PROXY_HTTPS: str | None = os.getenv("PROXY_HTTPS")

    @property
    def proxies(self) -> dict | None:
        if self.PROXY_HTTP or self.PROXY_HTTPS:
            return {
                "http": self.PROXY_HTTP,
                "https": self.PROXY_HTTPS,
            }
        return None

    OUTPUT_DIR: Path = Path(os.getenv("OUTPUT_DIR", "./output"))

    SMTP_HOST: str = os.getenv("SMTP_HOST", "smtp.gmail.com")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", 587))
    SMTP_USER: str | None = os.getenv("SMTP_USER")
    SMTP_PASS: str | None = os.getenv("SMTP_PASS")
    NOTIFY_TO: str | None = os.getenv("NOTIFY_TO")

    API_HOST: str = os.getenv("API_HOST", "0.0.0.0")
    API_PORT: int = int(os.getenv("API_PORT", 8000))
    API_SECRET_KEY: str = os.getenv("API_SECRET_KEY", "dev_secret")

    def ensure_output_dir(self) -> Path:
        self.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        return self.OUTPUT_DIR


config = Config()
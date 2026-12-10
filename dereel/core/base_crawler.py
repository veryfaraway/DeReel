from abc import ABC, abstractmethod
from typing import Any, Self

import httpx
from loguru import logger

from dereel.models.price_result import PriceResult
from dereel.models.stock_result import StockResult


class BaseCrawler:

    site_name: str = ""

    async def __aenter__(self) -> Self:
        self._client = httpx.AsyncClient(timeout=30.0)
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self._client.aclose()

    async def _get(self, url: str) -> str:
        logger.debug(f"[{self.site_name}] GET {url}")
        resp = await self._client.get(url)
        resp.raise_for_status()
        return resp.text


class StockCrawler(BaseCrawler, ABC):
    """재고 감시 크롤러 추상 베이스 클래스."""

    @abstractmethod
    async def fetch(self, url: str) -> list[StockResult]:
        """URL을 크롤링해 StockResult 리스트를 반환한다."""


class PriceCrawler(BaseCrawler, ABC):
    """가격 감시 크롤러 추상 베이스 클래스."""

    @abstractmethod
    async def fetch_products(
        self,
        products: list[dict[str, Any]],
        currency: str = "KRW",
    ) -> list[PriceResult]:
        """products 리스트를 받아 가격을 조회한다."""

    @abstractmethod
    def format_message(self, result: PriceResult, target_price: float) -> str:
        """가격 알림 메시지를 생성한다."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from dereel import run as run_module
from dereel.core.base_crawler import PriceCrawler, StockCrawler
from dereel.core.storage import JsonStorage
from dereel.models.price_result import PriceResult
from dereel.models.stock_result import StockResult


class _FakeStockCrawler(StockCrawler):
    site_name = "fake_stock"

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def fetch(self, url: str) -> list[StockResult]:
        return [
            StockResult(
                site=self.site_name,
                product_id="ITEM1",
                name="Fake Item",
                price=100000,
                currency="KRW",
                in_stock=True,
                url=url,
            )
        ]


class _FakePriceCrawler(PriceCrawler):
    site_name = "fake_price"

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def fetch_products(self, products, currency="KRW") -> list[PriceResult]:
        return [
            PriceResult(
                site=self.site_name,
                product_id="6010",
                name="Fake Game",
                original_price=6700,
                current_price=2340,
                currency=currency,
                url="https://example.com/6010",
            )
        ]

    def format_message(self, result: PriceResult, target_price: float) -> str:
        return f"FAKE_MSG:{result.name}:{target_price:.0f}"


class _FailingPriceCrawler(PriceCrawler):
    site_name = "failing_site"

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def fetch_products(self, products, currency="KRW") -> list[PriceResult]:
        raise RuntimeError("boom")

    def format_message(self, result: PriceResult, target_price: float) -> str:
        return ""


@pytest.mark.asyncio
async def test_run_dispatches_stock_and_price_and_respects_enabled_and_interval(
    monkeypatch, tmp_path
):
    data_dir = tmp_path / "data"
    storage = JsonStorage(data_dir=str(data_dir))
    storage.save_crawled_at("skipped_interval", datetime.now(UTC))

    config_file = tmp_path / "targets.yaml"
    config_file.write_text(
        """
targets:
  - site: disabled_site
    type: price
    enabled: false
    products: []
  - site: skipped_interval
    type: price
    interval_hours: 6
    enabled: true
    products: []
  - site: fake_stock
    type: stock
    interval_hours: 4
    url: https://example.com/stock
    enabled: true
    dry_run: false
  - site: fake_price
    type: price
    interval_hours: 3
    currency: KRW
    enabled: true
    dry_run: false
    products:
      - app_id: "6010"
        name: "Fake Game"
        target_price: 2500
""".strip()
    )

    sent_messages: list[str] = []

    class _FakeNotifier:
        async def send(self, message: str, dry_run: bool = False) -> bool:
            sent_messages.append(message)
            return True

    monkeypatch.setattr(
        run_module,
        "get_settings",
        lambda: SimpleNamespace(storage_type="json", data_dir=str(data_dir)),
    )
    monkeypatch.setattr(run_module, "Notifier", _FakeNotifier)
    monkeypatch.setitem(run_module.CRAWLER_REGISTRY, "fake_stock", _FakeStockCrawler)
    monkeypatch.setitem(run_module.CRAWLER_REGISTRY, "fake_price", _FakePriceCrawler)
    monkeypatch.setitem(run_module.CRAWLER_REGISTRY, "skipped_interval", _FailingPriceCrawler)

    await run_module.run(str(config_file))

    assert len(sent_messages) == 2
    assert "Fake Item" in sent_messages[0]
    assert sent_messages[1] == "FAKE_MSG:Fake Game:2500"
    assert storage.load_state("fake_stock") == {"https://example.com/stock": {"ITEM1": True}}
    assert storage.load_state("fake_price") == {"6010": 2340.0}


@pytest.mark.asyncio
async def test_run_alerts_on_three_consecutive_failures(monkeypatch, tmp_path):
    data_dir = tmp_path / "data"
    storage = JsonStorage(data_dir=str(data_dir))
    storage.increment_failures("failing_site", "err1")
    storage.increment_failures("failing_site", "err2")

    config_file = tmp_path / "targets.yaml"
    config_file.write_text(
        """
targets:
  - site: failing_site
    type: price
    interval_hours: 1
    enabled: true
    dry_run: false
    products: []
""".strip()
    )

    mock_send = AsyncMock(return_value=True)

    class _FakeNotifier:
        send = mock_send

    monkeypatch.setattr(
        run_module,
        "get_settings",
        lambda: SimpleNamespace(storage_type="json", data_dir=str(data_dir)),
    )
    monkeypatch.setattr(run_module, "Notifier", _FakeNotifier)
    monkeypatch.setitem(run_module.CRAWLER_REGISTRY, "failing_site", _FailingPriceCrawler)

    await run_module.run(str(config_file))

    assert storage.get_consecutive_failures("failing_site") == 3
    mock_send.assert_awaited_once()
    assert "크롤러 연속 실패" in mock_send.call_args.args[0]


@pytest.mark.asyncio
async def test_run_isolates_failures_per_url_and_includes_url_in_alert(monkeypatch, tmp_path):
    data_dir = tmp_path / "data"
    storage = JsonStorage(data_dir=str(data_dir))
    url_fail = "https://example.com/refurb/fail"
    url_ok = "https://example.com/refurb/ok"
    fail_key = f"mixed_stock:{url_fail}"
    ok_key = f"mixed_stock:{url_ok}"

    storage.increment_failures(fail_key, "err1")
    storage.increment_failures(fail_key, "err2")

    class _MixedStockCrawler(StockCrawler):
        site_name = "mixed_stock"

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def fetch(self, url: str) -> list[StockResult]:
            if url == url_fail:
                raise ValueError(f"HTTP 404 응답 — {url}")
            return [
                StockResult(
                    site=self.site_name,
                    product_id="HOMEPOD1",
                    name="Refurbished HomePod",
                    price=249.0,
                    currency="USD",
                    in_stock=True,
                    url=url,
                )
            ]

    config_file = tmp_path / "targets.yaml"
    config_file.write_text(
        f"""
targets:
  - site: mixed_stock
    type: stock
    interval_hours: 4
    url: {url_fail}
    enabled: true
    dry_run: false
  - site: mixed_stock
    type: stock
    interval_hours: 4
    url: {url_ok}
    enabled: true
    dry_run: false
""".strip()
    )

    sent_messages: list[str] = []

    class _FakeNotifier:
        async def send(self, message: str, dry_run: bool = False) -> bool:
            sent_messages.append(message)
            return True

    monkeypatch.setattr(
        run_module,
        "get_settings",
        lambda: SimpleNamespace(storage_type="json", data_dir=str(data_dir)),
    )
    monkeypatch.setattr(run_module, "Notifier", _FakeNotifier)
    monkeypatch.setitem(run_module.CRAWLER_REGISTRY, "mixed_stock", _MixedStockCrawler)

    await run_module.run(str(config_file))

    assert storage.get_consecutive_failures(fail_key) == 3
    assert storage.get_consecutive_failures(ok_key) == 0
    alert_msgs = [msg for msg in sent_messages if "크롤러 연속 실패" in msg]
    assert len(alert_msgs) == 1
    assert f"🔗 URL: {url_fail}" in alert_msgs[0]
    assert "HTTP 404 응답" in alert_msgs[0]
    assert storage.load_state("mixed_stock") == {url_ok: {"HOMEPOD1": True}}

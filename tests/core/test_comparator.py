from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from dereel.core.alert_history import AlertHistory
from dereel.core.comparator import Comparator
from dereel.core.storage import JsonStorage
from dereel.models.price_result import PriceResult
from dereel.models.stock_result import StockResult


def _make_stock(product_id: str, name: str = "AirPods") -> StockResult:
    return StockResult(
        site="apple_refurb",
        product_id=product_id,
        name=name,
        price=289000,
        currency="KRW",
        in_stock=True,
        url=f"https://www.apple.com/kr/shop/product/{product_id}",
    )


def _make_price(
    product_id: str = "6010",
    current_price: float = 2340.0,
    original_price: float = 6700.0,
) -> PriceResult:
    return PriceResult(
        site="steam",
        product_id=product_id,
        name="Indiana Jones® and the Fate of Atlantis",
        original_price=original_price,
        current_price=current_price,
        currency="KRW",
        url=f"https://store.steampowered.com/app/{product_id}",
        fetched_at=datetime(2026, 11, 1, 0, 0, tzinfo=UTC),
    )


@pytest.mark.asyncio
async def test_compare_stock_isolates_state_by_url_scope(tmp_path):
    storage = JsonStorage(data_dir=str(tmp_path))
    history = AlertHistory(storage)
    notifier = MagicMock()
    notifier.send = AsyncMock(return_value=True)
    comparator = Comparator(storage, history, notifier)

    us_url = "https://www.apple.com/shop/refurbished/airpods"
    kr_url = "https://www.apple.com/kr/shop/refurbished/airpods"

    # 1. US AirPods 입고 감지 → 알림 1회
    await comparator.compare_stock("apple_refurb", [_make_stock("US_1")], state_scope=us_url)
    assert notifier.send.await_count == 1

    # 2. KR 페이지가 빈 결과여도 US 상태는 보존됨
    await comparator.compare_stock("apple_refurb", [], state_scope=kr_url)
    saved = storage.load_state("apple_refurb")
    assert saved[us_url] == {"US_1": True}
    assert saved[kr_url] == {}

    # 3. 쿨다운이 만료되어도 US_1은 이미 입고 상태였으므로 재알림하지 않음
    storage.save_alert_record("apple_refurb:US_1:stock", datetime(2020, 1, 1, tzinfo=UTC))
    await comparator.compare_stock("apple_refurb", [_make_stock("US_1")], state_scope=us_url)
    assert notifier.send.await_count == 1


@pytest.mark.asyncio
async def test_compare_stock_migrates_legacy_flat_state(tmp_path):
    storage = JsonStorage(data_dir=str(tmp_path))
    storage.save_state("apple_refurb", {"OLD_1": True})
    history = AlertHistory(storage)
    notifier = MagicMock()
    notifier.send = AsyncMock(return_value=True)
    comparator = Comparator(storage, history, notifier)

    url = "https://www.apple.com/shop/refurbished/airpods"
    await comparator.compare_stock("apple_refurb", [_make_stock("OLD_1")], state_scope=url)

    notifier.send.assert_not_called()
    assert storage.load_state("apple_refurb") == {url: {"OLD_1": True}}


@pytest.mark.asyncio
async def test_compare_stock_skips_alert_history_when_send_fails(tmp_path):
    storage = JsonStorage(data_dir=str(tmp_path))
    history = AlertHistory(storage)
    notifier = MagicMock()
    notifier.send = AsyncMock(return_value=False)
    comparator = Comparator(storage, history, notifier)

    await comparator.compare_stock("apple_refurb", [_make_stock("P1")])

    assert storage.get_alert_record("apple_refurb:P1:stock") is None


@pytest.mark.asyncio
async def test_compare_price_uses_injected_formatter_and_skips_record_on_send_failure(tmp_path):
    storage = JsonStorage(data_dir=str(tmp_path))
    history = AlertHistory(storage)
    notifier = MagicMock()
    notifier.send = AsyncMock(side_effect=[False, True])
    comparator = Comparator(storage, history, notifier)

    products = [{"app_id": "6010", "name": "Fate of Atlantis", "target_price": 2500}]
    custom_formatter = MagicMock(return_value="CUSTOM FORMATTED MESSAGE")

    # 1차: 발송 실패 시 alert_history에 기록되지 않아야 함
    await comparator.compare_price(
        "steam",
        [_make_price("6010", current_price=2340.0)],
        products,
        formatter=custom_formatter,
    )
    custom_formatter.assert_called_once()
    assert storage.get_alert_record("steam:6010:price") is None

    # 2차: 이전 가격이 목표가 이하로 저장되었으나 무료 전환(0원) 시 재알림 + 기록 성공
    await comparator.compare_price(
        "steam",
        [_make_price("6010", current_price=0.0)],
        products,
        formatter=custom_formatter,
    )
    assert notifier.send.call_args.args[0] == "CUSTOM FORMATTED MESSAGE"
    record = storage.get_alert_record("steam:6010:free")
    assert record is not None
    assert record["last_alerted_price"] == 0.0


@pytest.mark.asyncio
async def test_compare_price_dry_run_and_fallback_formatter(tmp_path):
    storage = JsonStorage(data_dir=str(tmp_path))
    history = AlertHistory(storage)
    notifier = MagicMock()
    notifier.send = AsyncMock(return_value=True)
    comparator = Comparator(storage, history, notifier)

    products = [{"app_id": "6010", "name": "Fate of Atlantis", "target_price": 2500}]
    await comparator.compare_price(
        "steam",
        [_make_price("6010", current_price=2340.0)],
        products,
        dry_run=True,
    )

    notifier.send.assert_awaited_once()
    sent_msg = notifier.send.call_args.args[0]
    assert "[Steam 가격 알림]" in sent_msg
    assert "65% 할인" in sent_msg
    assert notifier.send.call_args.kwargs["dry_run"] is True
    assert storage.get_alert_record("steam:6010:price") is None

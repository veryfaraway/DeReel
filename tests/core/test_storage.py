import json
from datetime import UTC, datetime

import pytest

from dereel.core.storage import JsonStorage, get_storage


def test_state_load_save_roundtrip(tmp_path):
    storage = JsonStorage(data_dir=str(tmp_path))
    assert storage.load_state("steam") == {}

    state = {"6010": 2340.0}
    storage.save_state("steam", state)
    assert storage.load_state("steam") == state


def test_alert_record_save_load_and_legacy_float(tmp_path):
    storage = JsonStorage(data_dir=str(tmp_path))
    assert storage.get_alert_record("steam:6010:price") is None

    now = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    storage.save_alert_record("steam:6010:price", now, price=2340.0)
    record = storage.get_alert_record("steam:6010:price")
    assert record is not None
    assert record["last_sent_at"] == now
    assert record["last_alerted_price"] == 2340.0

    # 레거시 float 타임스탬프 호환성 검증
    legacy_ts = now.timestamp()
    (tmp_path / "gog_alerts.json").write_text(json.dumps({"gog:123:price": legacy_ts}))
    legacy_record = storage.get_alert_record("gog:123:price")
    assert legacy_record is not None
    assert legacy_record["last_sent_at"] == now
    assert legacy_record["last_alerted_price"] is None


def test_schedule_load_save_and_legacy_migration(tmp_path):
    storage = JsonStorage(data_dir=str(tmp_path))
    assert storage.get_last_crawled_at("steam") is None

    # 기존 플랫 구조 마이그레이션 검증
    old_ts = datetime(2026, 10, 1, 0, 0, tzinfo=UTC)
    (tmp_path / "crawl_schedule.json").write_text(json.dumps({"gog": old_ts.timestamp()}))
    assert storage.get_last_crawled_at("gog") == old_ts

    new_ts = datetime(2026, 11, 1, 1, 0, tzinfo=UTC)
    storage.save_crawled_at("steam", new_ts)
    assert storage.get_last_crawled_at("gog") == old_ts
    assert storage.get_last_crawled_at("steam") == new_ts


def test_failures_increment_and_reset(tmp_path):
    storage = JsonStorage(data_dir=str(tmp_path))
    assert storage.get_consecutive_failures("steam") == 0

    assert storage.increment_failures("steam", "timeout") == 1
    assert storage.increment_failures("steam", "502") == 2
    assert storage.get_consecutive_failures("steam") == 2

    storage.reset_failures("steam")
    assert storage.get_consecutive_failures("steam") == 0


def test_get_storage_factory(tmp_path):
    storage = get_storage("json", data_dir=str(tmp_path))
    assert isinstance(storage, JsonStorage)

    with pytest.raises(ValueError, match="지원하지 않는 스토리지 타입"):
        get_storage("sqlite", data_dir=str(tmp_path))

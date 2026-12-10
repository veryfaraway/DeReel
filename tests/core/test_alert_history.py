from datetime import UTC, datetime, timedelta

from dereel.core.alert_history import AlertHistory
from dereel.core.storage import JsonStorage


def test_can_alert_first_time_and_blocks_within_cooldown(tmp_path):
    storage = JsonStorage(data_dir=str(tmp_path))
    history = AlertHistory(storage, cooldown_hours=24)

    assert history.can_alert("steam:6010:price", current_price=2340.0) is True

    history.record("steam:6010:price", current_price=2340.0)
    assert history.can_alert("steam:6010:price", current_price=2340.0) is False


def test_can_alert_allows_after_cooldown_elapsed(tmp_path):
    storage = JsonStorage(data_dir=str(tmp_path))
    history = AlertHistory(storage, cooldown_hours=24)

    old_time = datetime.now(UTC) - timedelta(hours=25)
    storage.save_alert_record("steam:6010:price", old_time, price=2340.0)

    assert history.can_alert("steam:6010:price", current_price=2340.0) is True


def test_can_alert_bypasses_cooldown_only_on_lower_price(tmp_path):
    storage = JsonStorage(data_dir=str(tmp_path))
    history = AlertHistory(storage, cooldown_hours=24)

    history.record("steam:6010:price", current_price=3350.0)

    # 동일/상승 가격은 쿨다운 차단
    assert history.can_alert("steam:6010:price", current_price=3350.0) is False
    assert history.can_alert("steam:6010:price", current_price=4000.0) is False

    # 추가 하락 시 쿨다운 우회
    assert history.can_alert("steam:6010:price", current_price=2340.0) is True

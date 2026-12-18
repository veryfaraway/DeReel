import argparse
import asyncio
import glob
from collections.abc import Callable
from datetime import UTC, datetime

import yaml  # type: ignore[import-untyped]
from loguru import logger

from dereel.core.alert_history import AlertHistory
from dereel.core.base_crawler import BaseCrawler, PriceCrawler, StockCrawler
from dereel.core.comparator import Comparator
from dereel.core.notifier import Notifier
from dereel.core.settings import get_settings
from dereel.core.storage import get_storage
from dereel.crawlers.apple_refurb import AppleRefurbCrawler
from dereel.crawlers.apple_tv import AppleTvCrawler
from dereel.crawlers.epic import EpicCrawler
from dereel.crawlers.gog import GogCrawler
from dereel.crawlers.steam import SteamCrawler

CRAWLER_REGISTRY: dict[str, Callable[[], BaseCrawler]] = {
    "apple_refurb": AppleRefurbCrawler,
    "apple_tv": AppleTvCrawler,
    "steam": SteamCrawler,
    "gog": GogCrawler,
    "epic": EpicCrawler,
}


async def run(config_path: str) -> None:
    with open(config_path) as f:
        config = yaml.safe_load(f)

    if not config or "targets" not in config:
        logger.debug(f"[{config_path}] targets 없음 — 스킵")
        return

    app_settings = get_settings()
    storage = get_storage(app_settings.storage_type, data_dir=app_settings.data_dir)
    alert_history = AlertHistory(storage)
    notifier = Notifier()
    comparator = Comparator(storage, alert_history, notifier)

    for target in config["targets"]:
        site = target["site"]
        target_type = target.get("type", "stock")
        dry_run = target.get("dry_run", False)
        enabled = target.get("enabled", True)

        if not enabled:
            logger.debug(f"[{site}] 비활성화 — 스킵")
            continue

        crawler_factory = CRAWLER_REGISTRY.get(site)
        if not crawler_factory:
            logger.warning(f"등록되지 않은 크롤러: {site}")
            continue

        # interval_hours 스케줄 체크
        interval_hours: float = target.get("interval_hours", 1)
        url_key: str = target.get("url", "")
        schedule_key = f"{site}:{url_key}" if url_key else site
        last_crawled = storage.get_last_crawled_at(schedule_key)
        if last_crawled is not None:
            elapsed_hours = (datetime.now(UTC) - last_crawled).total_seconds() / 3600
            if elapsed_hours < interval_hours:
                logger.debug(
                    f"[{site}] interval_hours={interval_hours} 미경과 "
                    f"({elapsed_hours:.1f}h/{interval_hours}h) — 스킵"
                )
                continue

        try:
            async with crawler_factory() as crawler:
                if target_type == "stock":
                    if not isinstance(crawler, StockCrawler):
                        logger.warning(f"[{site}] StockCrawler가 아닙니다 — 스킵")
                        continue
                    url = target["url"]
                    stock_results = await crawler.fetch(url)
                    await comparator.compare_stock(
                        site, stock_results, dry_run=dry_run, state_scope=url
                    )

                elif target_type == "price":
                    if not isinstance(crawler, PriceCrawler):
                        logger.warning(f"[{site}] PriceCrawler가 아닙니다 — 스킵")
                        continue
                    products = target.get("products", [])
                    currency = target.get("currency", "USD")
                    price_results = await crawler.fetch_products(products, currency=currency)
                    await comparator.compare_price(
                        site,
                        price_results,
                        products,
                        dry_run=dry_run,
                        formatter=crawler.format_message,
                    )

            storage.save_crawled_at(schedule_key, datetime.now(UTC))
            storage.reset_failures(schedule_key)

        except Exception as e:
            failures_count = storage.increment_failures(schedule_key, str(e))
            target_label = f"{site} ({url_key})" if url_key else site
            logger.error(f"[{target_label}] 크롤링 실패 ({failures_count}회 연속) — {e}")

            if failures_count >= 3:
                url_line = f"🔗 URL: {url_key}\n" if url_key else ""
                await notifier.send(
                    f"🚨 [DeReel 경보] 크롤러 연속 실패\n\n"
                    f"🌐 사이트: {site}\n"
                    f"{url_line}"
                    f"💥 오류: {e}\n"
                    f"🔁 연속 실패 횟수: {failures_count}회",
                    dry_run=dry_run,
                )

    logger.info(f"[{config_path}] 크롤링 완료 ✅")


def main() -> None:
    parser = argparse.ArgumentParser(description="DeReel 크롤러")
    parser.add_argument(
        "--config",
        dest="config",
        default=None,
        help="설정 파일 경로. 생략하면 config/*.yaml 전체 실행.",
    )
    args = parser.parse_args()

    config_files = [args.config] if args.config else sorted(glob.glob("config/*.yaml"))

    async def run_all() -> None:
        for config_path in config_files:
            await run(config_path)
        logger.info("전체 크롤링 완료 ✅")

    asyncio.run(run_all())


if __name__ == "__main__":
    main()

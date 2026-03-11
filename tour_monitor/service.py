from __future__ import annotations

from collections import OrderedDict
from datetime import datetime

from tour_monitor.models import PriceRecord
from tour_monitor.providers import get_provider
from tour_monitor.storage_common import MonitorStore


class TourMonitorService:
    def __init__(self, store: MonitorStore) -> None:
        self.store = store

    def init_storage(self) -> None:
        self.store.ensure_storage()

    def run(self) -> tuple[int, int]:
        self.store.ensure_storage()
        watchlist = self.store.load_watchlist()
        checked_at = datetime.now()
        results: list[PriceRecord] = []

        for item in watchlist:
            if not item.enabled:
                continue

            provider = get_provider(item.source)
            if provider is None:
                results.append(
                    PriceRecord(
                        checked_at=checked_at,
                        query_id=item.query_id,
                        source=item.source,
                        hotel_name=item.hotel_name,
                        operator="",
                        checkin_date=item.checkin_from,
                        nights=item.nights_from or None,
                        adults=item.adults,
                        children=item.children,
                        meal=item.meal,
                        room=item.room,
                        price=None,
                        currency="RUB",
                        tour_url="",
                        status="unsupported_source",
                        notes=f"Source '{item.source}' is not registered.",
                    )
                )
                continue

            provider_results = provider.fetch_prices(item, checked_at)
            results.extend(self._keep_lowest_room_per_operator(provider_results))

        self.store.append_raw_prices(results)
        self.store.rebuild_summary()
        return len([item for item in watchlist if item.enabled]), len(results)

    def _keep_lowest_room_per_operator(self, records: list[PriceRecord]) -> list[PriceRecord]:
        cheapest_by_operator: OrderedDict[tuple[str, ...], PriceRecord] = OrderedDict()
        passthrough: list[PriceRecord] = []

        for record in records:
            if record.status != "ok" or record.price is None:
                passthrough.append(record)
                continue

            key = (
                record.query_id,
                record.source,
                record.hotel_name,
                record.operator,
                record.checkin_date,
                str(record.nights),
                str(record.adults),
                str(record.children),
                record.meal,
            )
            existing = cheapest_by_operator.get(key)
            if existing is None or record.price < existing.price:
                cheapest_by_operator[key] = record

        return [*passthrough, *cheapest_by_operator.values()]

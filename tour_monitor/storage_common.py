from __future__ import annotations

from abc import ABC, abstractmethod
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Sequence

from tour_monitor.models import PriceRecord, SummaryRow, WatchItem

WATCHLIST_HEADERS = [
    "query_id",
    "enabled",
    "source",
    "country",
    "city_from",
    "destination",
    "hotel_name",
    "hotel_code",
    "checkin_from",
    "checkin_to",
    "nights_from",
    "nights_to",
    "adults",
    "children",
    "child_ages",
    "meal",
    "room",
    "notes",
]

RAW_PRICES_HEADERS = [
    "checked_at",
    "query_id",
    "source",
    "hotel_name",
    "operator",
    "checkin_date",
    "nights",
    "adults",
    "children",
    "meal",
    "room",
    "price",
    "currency",
    "tour_url",
    "status",
    "notes",
]

SUMMARY_HEADERS = [
    "query_id",
    "source",
    "hotel_name",
    "operator",
    "checkin_date",
    "nights",
    "adults",
    "children",
    "meal",
    "room",
    "last_checked_at",
    "last_price",
    "prev_price",
    "delta_abs",
    "delta_pct",
    "min_price",
    "max_price",
    "currency",
    "status",
    "notes",
]

DAILY_MIN_HEADERS = [
    "label",
    "value",
    "chart",
]

DAILY_MIN_HISTORY_HEADERS = [
    "query_id",
    "hotel_name",
    "checkin_date",
    "party",
    "nights",
    "checked_date",
    "min_price",
    "currency",
]


class MonitorStore(ABC):
    @abstractmethod
    def ensure_storage(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def load_watchlist(self) -> list[WatchItem]:
        raise NotImplementedError

    @abstractmethod
    def append_raw_prices(self, records: list[PriceRecord]) -> None:
        raise NotImplementedError

    @abstractmethod
    def rebuild_summary(self) -> list[SummaryRow]:
        raise NotImplementedError


class StoreDataMixin:
    def parse_watchlist_rows(self, rows: Sequence[Sequence[object]]) -> list[WatchItem]:
        items: list[WatchItem] = []
        if not rows:
            return items

        actual_headers = [str(value).strip() if value is not None else "" for value in rows[0]]
        for row in rows[1:]:
            if not any(cell not in ("", None) for cell in row):
                continue

            data = dict(zip(actual_headers, row, strict=False))
            items.append(
                WatchItem(
                    query_id=str(data.get("query_id") or "").strip(),
                    enabled=self._to_bool(data.get("enabled")),
                    source=str(data.get("source") or "").strip().lower(),
                    country=str(data.get("country") or "").strip(),
                    city_from=str(data.get("city_from") or "").strip(),
                    destination=str(data.get("destination") or "").strip(),
                    hotel_name=str(data.get("hotel_name") or "").strip(),
                    hotel_code=str(data.get("hotel_code") or "").strip(),
                    checkin_from=str(data.get("checkin_from") or "").strip(),
                    checkin_to=str(data.get("checkin_to") or "").strip(),
                    nights_from=self._to_int(data.get("nights_from"), default=0),
                    nights_to=self._to_int(data.get("nights_to"), default=0),
                    adults=self._to_int(data.get("adults"), default=2),
                    children=self._to_int(data.get("children"), default=0),
                    child_ages=str(data.get("child_ages") or "").strip(),
                    meal=str(data.get("meal") or "").strip(),
                    room=str(data.get("room") or "").strip(),
                    notes=str(data.get("notes") or "").strip(),
                )
            )

        return items

    def parse_raw_price_rows(self, rows: Sequence[Sequence[object]]) -> list[PriceRecord]:
        parsed: list[PriceRecord] = []
        if not rows:
            return parsed

        for row in rows[1:]:
            if not any(cell not in ("", None) for cell in row):
                continue

            data = dict(zip(RAW_PRICES_HEADERS, row, strict=False))
            parsed.append(
                PriceRecord(
                    checked_at=self._parse_datetime(data.get("checked_at")),
                    query_id=str(data.get("query_id") or "").strip(),
                    source=str(data.get("source") or "").strip(),
                    hotel_name=str(data.get("hotel_name") or "").strip(),
                    operator=str(data.get("operator") or "").strip(),
                    checkin_date=str(data.get("checkin_date") or "").strip(),
                    nights=self._to_int_or_none(data.get("nights")),
                    adults=self._to_int(data.get("adults"), default=0),
                    children=self._to_int(data.get("children"), default=0),
                    meal=str(data.get("meal") or "").strip(),
                    room=str(data.get("room") or "").strip(),
                    price=self._to_decimal(data.get("price")),
                    currency=str(data.get("currency") or "").strip(),
                    tour_url=str(data.get("tour_url") or "").strip(),
                    status=str(data.get("status") or "").strip(),
                    notes=str(data.get("notes") or "").strip(),
                )
            )

        return parsed

    def build_summary_rows(self, records: list[PriceRecord]) -> list[SummaryRow]:
        grouped: dict[tuple[str, ...], list[PriceRecord]] = defaultdict(list)
        for record in records:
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
                record.room,
            )
            grouped[key].append(record)

        rows: list[SummaryRow] = []
        for grouped_records in grouped.values():
            grouped_records.sort(key=lambda item: item.checked_at)
            latest = grouped_records[-1]
            ok_history = [item for item in grouped_records if item.status == "ok" and item.price is not None]
            ok_history.sort(key=lambda item: item.checked_at)

            last_price = ok_history[-1].price if ok_history else None
            prev_price = ok_history[-2].price if len(ok_history) > 1 else None
            delta_abs = None
            delta_pct = None
            if last_price is not None and prev_price is not None:
                delta_abs = last_price - prev_price
                if prev_price != 0:
                    delta_pct = (delta_abs / prev_price) * Decimal("100")

            min_price = min((item.price for item in ok_history), default=None)
            max_price = max((item.price for item in ok_history), default=None)

            rows.append(
                SummaryRow(
                    query_id=latest.query_id,
                    source=latest.source,
                    hotel_name=latest.hotel_name,
                    operator=latest.operator,
                    checkin_date=latest.checkin_date,
                    nights=latest.nights,
                    adults=latest.adults,
                    children=latest.children,
                    meal=latest.meal,
                    room=latest.room,
                    last_checked_at=latest.checked_at,
                    last_price=last_price,
                    prev_price=prev_price,
                    delta_abs=delta_abs,
                    delta_pct=delta_pct,
                    min_price=min_price,
                    max_price=max_price,
                    currency=latest.currency,
                    status=latest.status,
                    notes=latest.notes,
                )
            )

        return rows

    def build_daily_min_overview(self, records: list[PriceRecord]) -> list[dict[str, object]]:
        grouped: dict[tuple[str, str, str, int | None, int, int], dict[str, tuple[Decimal, str]]] = defaultdict(dict)
        for record in records:
            if record.status != "ok" or record.price is None:
                continue

            key = (
                record.query_id,
                record.hotel_name,
                record.checkin_date,
                record.nights,
                record.adults,
                record.children,
            )
            checked_date = record.checked_at.date().isoformat()
            existing = grouped[key].get(checked_date)
            if existing is None or record.price < existing[0]:
                grouped[key][checked_date] = (record.price, record.currency)

        overview: list[dict[str, object]] = []
        for (query_id, hotel_name, checkin_date, nights, adults, children), prices_by_date in sorted(grouped.items()):
            history = sorted(prices_by_date.items())
            latest_checked_date, (current_price, currency) = history[-1]
            overview.append(
                {
                    "query_id": query_id,
                    "hotel_name": hotel_name,
                    "checkin_date": checkin_date,
                    "nights": nights,
                    "party": f"{adults}+{children}",
                    "current_price": float(current_price),
                    "currency": currency,
                    "latest_checked_date": latest_checked_date,
                    "history_dates": [checked_date for checked_date, _ in history],
                    "history_prices": [float(min_price) for _, (min_price, _) in history],
                }
            )

        return overview

    def summary_row_to_values(self, row: SummaryRow) -> list[object]:
        return [
            row.query_id,
            row.source,
            row.hotel_name,
            row.operator,
            row.checkin_date,
            row.nights,
            row.adults,
            row.children,
            row.meal,
            row.room,
            row.last_checked_at.isoformat(sep=" ", timespec="seconds"),
            float(row.last_price) if row.last_price is not None else None,
            float(row.prev_price) if row.prev_price is not None else None,
            float(row.delta_abs) if row.delta_abs is not None else None,
            float(row.delta_pct) if row.delta_pct is not None else None,
            float(row.min_price) if row.min_price is not None else None,
            float(row.max_price) if row.max_price is not None else None,
            row.currency,
            row.status,
            row.notes,
        ]

    def price_record_to_values(self, record: PriceRecord) -> list[object]:
        return [
            record.checked_at.isoformat(sep=" ", timespec="seconds"),
            record.query_id,
            record.source,
            record.hotel_name,
            record.operator,
            record.checkin_date,
            record.nights,
            record.adults,
            record.children,
            record.meal,
            record.room,
            float(record.price) if record.price is not None else None,
            record.currency,
            record.tour_url,
            record.status,
            record.notes,
        ]

    def _parse_datetime(self, value) -> datetime:
        if isinstance(value, datetime):
            return value
        text = str(value).strip()
        try:
            return datetime.fromisoformat(text)
        except ValueError:
            pass

        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                return datetime.strptime(text, fmt)
            except ValueError:
                continue

        raise ValueError(f"Invalid datetime value: {value!r}")

    def _to_bool(self, value) -> bool:
        return str(value or "").strip().lower() in {"1", "true", "yes", "y", "on", "да"}

    def _to_int(self, value, default: int) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def _to_int_or_none(self, value) -> int | None:
        try:
            if value in ("", None):
                return None
            return int(value)
        except (TypeError, ValueError):
            return None

    def _to_decimal(self, value) -> Decimal | None:
        if value in ("", None):
            return None
        try:
            return Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            return None

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(slots=True)
class WatchItem:
    query_id: str
    enabled: bool
    source: str
    country: str
    city_from: str
    destination: str
    hotel_name: str
    hotel_code: str
    checkin_from: str
    checkin_to: str
    nights_from: int
    nights_to: int
    adults: int
    children: int
    child_ages: str
    meal: str
    room: str
    notes: str


@dataclass(slots=True)
class PriceRecord:
    checked_at: datetime
    query_id: str
    source: str
    hotel_name: str
    operator: str
    checkin_date: str
    nights: int | None
    adults: int
    children: int
    meal: str
    room: str
    price: Decimal | None
    currency: str
    tour_url: str
    status: str
    notes: str


@dataclass(slots=True)
class SummaryRow:
    query_id: str
    source: str
    hotel_name: str
    operator: str
    checkin_date: str
    nights: int | None
    adults: int
    children: int
    meal: str
    room: str
    last_checked_at: datetime
    last_price: Decimal | None
    prev_price: Decimal | None
    delta_abs: Decimal | None
    delta_pct: Decimal | None
    min_price: Decimal | None
    max_price: Decimal | None
    currency: str
    status: str
    notes: str

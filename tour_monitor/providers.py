from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from decimal import Decimal
import re
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from tour_monitor.models import PriceRecord, WatchItem


class PriceProvider(ABC):
    @abstractmethod
    def fetch_prices(self, item: WatchItem, checked_at: datetime) -> list[PriceRecord]:
        raise NotImplementedError


class DemoProvider(PriceProvider):
    operators = ("FUN&SUN", "Pegas Touristik", "Anex")

    def fetch_prices(self, item: WatchItem, checked_at: datetime) -> list[PriceRecord]:
        day_offset = checked_at.toordinal() % 11
        seed = sum(ord(char) for char in f"{item.query_id}{item.hotel_name}{item.destination}")
        nights = item.nights_from or item.nights_to or 7
        base_price = Decimal(90000 + (seed % 55000) + day_offset * 700)
        records: list[PriceRecord] = []

        operator_count = 2 if seed % 2 == 0 else 1
        for index in range(operator_count):
            operator = self.operators[(seed + index) % len(self.operators)]
            price = base_price + Decimal(index * 4200)
            records.append(
                PriceRecord(
                    checked_at=checked_at,
                    query_id=item.query_id,
                    source=item.source,
                    hotel_name=item.hotel_name,
                    operator=operator,
                    checkin_date=item.checkin_from,
                    nights=nights,
                    adults=item.adults,
                    children=item.children,
                    meal=item.meal,
                    room=item.room,
                    price=price,
                    currency="RUB",
                    tour_url="",
                    status="ok",
                    notes="Demo provider generated sample prices.",
                )
            )

        return records


class PlaceholderProvider(PriceProvider):
    def __init__(self, source_name: str) -> None:
        self.source_name = source_name

    def fetch_prices(self, item: WatchItem, checked_at: datetime) -> list[PriceRecord]:
        return [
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
                status="not_implemented",
                notes=f"{self.source_name} provider is not connected yet. Replace placeholder with Playwright parser.",
            )
        ]


class FSTravelProvider(PriceProvider):
    def fetch_prices(self, item: WatchItem, checked_at: datetime) -> list[PriceRecord]:
        target_url = self._build_url(item)
        try:
            page_text = self._load_page_text(target_url)
        except (PlaywrightTimeoutError, PlaywrightError) as exc:
            return [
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
                    tour_url=target_url,
                    status="error",
                    notes=f"FSTravel page load failed: {exc}",
                )
            ]

        blocked_reason = self._detect_access_issue(page_text)
        if blocked_reason is not None:
            return [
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
                    tour_url=target_url,
                    status=blocked_reason,
                    notes=(
                        "FSTravel did not expose search results to the automated browser. "
                        "If the site requires login or blocks automation, provide a direct result URL or HTML snapshot."
                    ),
                )
            ]

        return [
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
                tour_url=target_url,
                status="not_found",
                notes=(
                    "FSTravel page was opened, but offer extraction is not implemented for this result layout yet. "
                    "Use a direct result URL in hotel_code or share HTML of the result page."
                ),
            )
        ]

    def _build_url(self, item: WatchItem) -> str:
        hotel_code = item.hotel_code.strip()
        if hotel_code.startswith("http://") or hotel_code.startswith("https://"):
            return hotel_code
        return "https://b2b.fstravel.com/search_tour"

    def _load_page_text(self, url: str) -> str:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 2600})
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=120000)
                page.wait_for_timeout(10000)
                return page.locator("body").inner_text()
            finally:
                browser.close()

    def _detect_access_issue(self, page_text: str) -> str | None:
        normalized = page_text.strip().lower()
        if not normalized:
            return "not_found"
        if "forbidden" in normalized or "if you are not a bot" in normalized:
            return "forbidden"
        if "вход" in normalized or "login" in normalized or "авториза" in normalized:
            return "auth_required"
        return None


class LevelTravelProvider(PriceProvider):
    _operator_tokens = (
        "anex",
        "biblio globus",
        "coral travel",
        "fun&sun",
        "level.travel",
        "pegas touristik",
        "sunmar",
        "tez tour",
        "алеан",
        "intourist",
    )
    _meal_aliases = {
        "ai": "всё включено",
        "all inclusive": "всё включено",
        "uo": "ультра всё включено",
        "ultra all inclusive": "ультра всё включено",
        "bb": "завтрак",
        "hb": "завтрак и ужин",
        "fb": "полный пансион",
        "ro": "без питания",
    }

    def fetch_prices(self, item: WatchItem, checked_at: datetime) -> list[PriceRecord]:
        if item.children and not item.child_ages.strip():
            return [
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
                    tour_url=self._build_url(item),
                    status="missing_child_ages",
                    notes="LevelTravel request has children but child_ages is empty. Use values like '7' or '7,11'.",
                )
            ]

        attempt_waits = (8000, 15000)
        last_error: Exception | None = None
        filtered: list[dict[str, str | int]] = []
        for index, wait_ms in enumerate(attempt_waits, start=1):
            try:
                page_text = self._load_page_text(item, wait_ms=wait_ms)
            except (PlaywrightTimeoutError, PlaywrightError) as exc:
                last_error = exc
                continue

            offers = self._parse_offers(page_text)
            filtered = self._filter_offers(item, offers)
            if filtered:
                break

        if not filtered and last_error is not None:
            return [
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
                    tour_url=self._build_url(item),
                    status="error",
                    notes=f"LevelTravel page load failed after retries: {last_error}",
                )
            ]

        if not filtered:
            return [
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
                    tour_url=self._build_url(item),
                    status="not_found",
                    notes="No visible offers matched the requested nights/meal/room on the Level.Travel hotel page after retries.",
                )
            ]

        results: list[PriceRecord] = []
        for offer in filtered:
            results.append(
                PriceRecord(
                    checked_at=checked_at,
                    query_id=item.query_id,
                    source=item.source,
                    hotel_name=item.hotel_name or offer["room"],
                    operator=offer["operator"],
                    checkin_date=item.checkin_from,
                    nights=offer["nights"],
                    adults=item.adults,
                    children=item.children,
                    meal=offer["meal"],
                    room=offer["room"],
                    price=Decimal(offer["price"]),
                    currency="RUB",
                    tour_url=self._build_url(item),
                    status="ok",
                    notes="Parsed from visible Level.Travel hotel offers block.",
                )
            )

        return results

    def _load_page_text(self, item: WatchItem, wait_ms: int) -> str:
        url = self._build_url(item)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 2600})
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=120000)
                page.wait_for_timeout(wait_ms)
                return page.locator("body").inner_text()
            finally:
                browser.close()

    def _build_url(self, item: WatchItem) -> str:
        hotel_code = item.hotel_code.strip()
        if hotel_code.startswith("http://") or hotel_code.startswith("https://"):
            return self._strip_request_id(hotel_code)

        query = {
            "from": item.city_from or "Moscow-RU",
            "start_date": item.checkin_from,
            "nights": str(item.nights_from or item.nights_to or 7),
            "search_type": "package",
            "adults": str(item.adults),
        }
        if item.children:
            query["kids"] = str(item.children)
            query["kidsAges"] = item.child_ages.strip()
        return f"https://level.travel/hotels/{hotel_code}?{urlencode(query)}"

    def _parse_offers(self, page_text: str) -> list[dict[str, str | int]]:
        lines = [line.strip() for line in page_text.splitlines() if line.strip()]
        start_index = next(
            (index for index, line in enumerate(lines) if re.search(r"\d+\s+вариант\w*\s+размещения", line.lower())),
            None,
        )
        end_index = next((index for index, line in enumerate(lines) if line.startswith("Об отеле ")), len(lines))
        if start_index is None or start_index >= end_index:
            return []

        section = lines[start_index:end_index]
        offers: list[dict[str, str | int]] = []
        current_room = ""
        index = 0
        while index < len(section):
            line = section[index]
            if self._is_room_title(line):
                current_room = line
                index += 1
                continue

            nights_match = re.fullmatch(r"(\d+)\s+ноч(?:ь|и|ей)", line)
            if not nights_match:
                index += 1
                continue

            nights = int(nights_match.group(1))
            chunk: list[str] = []
            index += 1
            while index < len(section):
                next_line = section[index]
                if self._is_room_title(next_line) or re.fullmatch(r"(\d+)\s+ноч(?:ь|и|ей)", next_line):
                    break
                chunk.append(next_line)
                index += 1

            meal = self._extract_meal(chunk)
            price = self._extract_price(chunk)
            operator = self._extract_operator(chunk)
            if price is None or operator is None:
                continue

            offers.append(
                {
                    "room": current_room,
                    "nights": nights,
                    "meal": meal,
                    "operator": operator,
                    "price": price,
                }
            )

        return offers

    def _filter_offers(self, item: WatchItem, offers: list[dict[str, str | int]]) -> list[dict[str, str | int]]:
        results: list[dict[str, str | int]] = []
        nights_from = item.nights_from or item.nights_to or 0
        nights_to = item.nights_to or nights_from
        meal_filter = self._normalize_meal(item.meal)
        room_filter = item.room.strip().lower()

        for offer in offers:
            offer_nights = int(offer["nights"])
            if nights_from and offer_nights < nights_from:
                continue
            if nights_to and offer_nights > nights_to:
                continue

            if meal_filter and meal_filter not in self._normalize_meal(str(offer["meal"])):
                continue

            if room_filter and room_filter not in str(offer["room"]).lower():
                continue

            results.append(offer)

        return results

    def _is_room_title(self, line: str) -> bool:
        return "·" in line and "м²" in line

    def _extract_meal(self, chunk: list[str]) -> str:
        known_meals = (
            "всё включено",
            "ультра всё включено",
            "завтрак",
            "завтраки",
            "завтрак и ужин",
            "полный пансион",
            "без питания",
        )
        for line in chunk:
            normalized = line.strip().lower()
            if normalized in known_meals:
                return line.strip()
        return ""

    def _extract_price(self, chunk: list[str]) -> int | None:
        for line in chunk:
            if "₽/ночь" in line or line.startswith("+ "):
                continue
            if "₽" not in line:
                continue
            digits = re.sub(r"[^\d]", "", line)
            if digits:
                return int(digits)
        return None

    def _extract_operator(self, chunk: list[str]) -> str | None:
        for line in chunk:
            normalized = line.strip().lower()
            if any(token in normalized for token in self._operator_tokens):
                return line.strip()
        return None

    def _strip_request_id(self, url: str) -> str:
        """Remove session-specific request_id parameter from full URLs."""
        parsed = urlparse(url)
        params = parse_qs(parsed.query, keep_blank_values=True)
        params.pop("request_id", None)
        clean_query = urlencode(
            {key: values[0] for key, values in params.items()},
            safe="",
        )
        return urlunparse(parsed._replace(query=clean_query))

    def _normalize_meal(self, value: str) -> str:
        normalized = value.strip().lower()
        return self._meal_aliases.get(normalized, normalized)


PROVIDERS: dict[str, PriceProvider] = {
    "demo": DemoProvider(),
    "fstravel": FSTravelProvider(),
    "leveltravel": LevelTravelProvider(),
}


def get_provider(source: str) -> PriceProvider | None:
    return PROVIDERS.get(source.strip().lower())

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import gspread
from google.oauth2.service_account import Credentials
from gspread.exceptions import SpreadsheetNotFound, WorksheetNotFound

from tour_monitor.models import PriceRecord, SummaryRow, WatchItem
from tour_monitor.storage_common import (
    DAILY_MIN_HEADERS,
    DAILY_MIN_HISTORY_HEADERS,
    RAW_PRICES_HEADERS,
    SUMMARY_HEADERS,
    WATCHLIST_HEADERS,
    MonitorStore,
    StoreDataMixin,
)

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
]

DASHBOARD_SHEET = "dashboard"
DASHBOARD_SERVICE_SHEET = "dashboard_service"


class GoogleSheetsStore(StoreDataMixin, MonitorStore):
    def __init__(self, spreadsheet_id: str, credentials_json: str | None = None) -> None:
        self.spreadsheet_id = self._extract_spreadsheet_id(spreadsheet_id)
        self.credentials_json = credentials_json
        self._client: gspread.Client | None = None

    def ensure_storage(self) -> None:
        spreadsheet = self._open_spreadsheet()
        self._ensure_sheet(spreadsheet, "watchlist", WATCHLIST_HEADERS, self._sample_watchlist_row())
        self._ensure_sheet(spreadsheet, "raw_prices", RAW_PRICES_HEADERS)
        self._ensure_sheet(spreadsheet, "summary", SUMMARY_HEADERS)
        self._ensure_sheet(spreadsheet, DASHBOARD_SHEET, DAILY_MIN_HEADERS)
        self._ensure_sheet(spreadsheet, DASHBOARD_SERVICE_SHEET, DAILY_MIN_HISTORY_HEADERS)
        self._ensure_sheet_order(spreadsheet)

    def load_watchlist(self) -> list[WatchItem]:
        sheet = self._worksheet("watchlist")
        return self.parse_watchlist_rows(sheet.get_all_values())

    def append_raw_prices(self, records: list[PriceRecord]) -> None:
        if not records:
            return

        sheet = self._worksheet("raw_prices")
        sheet.append_rows([self._sheet_row(self.price_record_to_values(record)) for record in records], value_input_option="USER_ENTERED")

    def rebuild_summary(self) -> list[SummaryRow]:
        raw_sheet = self._worksheet("raw_prices")
        summary_sheet = self._worksheet("summary")
        daily_min_sheet = self._worksheet(DASHBOARD_SHEET)
        daily_min_history_sheet = self._worksheet(DASHBOARD_SERVICE_SHEET)

        parsed = self.parse_raw_price_rows(raw_sheet.get_all_values())
        rows = self.build_summary_rows(parsed)

        summary_table = [SUMMARY_HEADERS]
        summary_table.extend(self._sheet_row(self.summary_row_to_values(row)) for row in rows)
        self._replace_sheet_values(summary_sheet, summary_table)

        self._rewrite_daily_min_sheets(daily_min_sheet, daily_min_history_sheet, parsed)
        return rows

    def _replace_sheet_values(self, sheet: gspread.Worksheet, rows: list[list[object]], *, user_entered: bool = False) -> None:
        sheet.clear()
        value_input_option = "USER_ENTERED" if user_entered else "RAW"
        sheet.update(range_name="A1", values=rows, value_input_option=value_input_option)

    def _rewrite_daily_min_sheets(
        self,
        sheet: gspread.Worksheet,
        history_sheet: gspread.Worksheet,
        records: list[PriceRecord],
    ) -> None:
        overview = self.build_daily_min_overview(records)
        if not overview:
            self._replace_sheet_values(sheet, [DAILY_MIN_HEADERS])
            self._replace_sheet_values(history_sheet, [DAILY_MIN_HISTORY_HEADERS])
            self._delete_daily_min_charts(sheet)
            return

        history_table, history_specs = self._build_daily_min_history_layout(overview)
        self._replace_sheet_values(history_sheet, [self._sheet_row(row) for row in history_table], user_entered=False)
        self._hide_daily_min_history_sheet(history_sheet)
        for history_spec in history_specs:
            history_spec["history_sheet_id"] = history_sheet.id

        table, chart_specs = self._build_daily_min_layout(overview, history_specs)
        self._replace_sheet_values(sheet, [self._sheet_row(row) for row in table], user_entered=False)
        self._delete_daily_min_charts(sheet)
        self._add_daily_min_charts(sheet, chart_specs)

    def _build_daily_min_layout(
        self,
        overview: list[dict[str, object]],
        history_specs: list[dict[str, int | str]],
    ) -> tuple[list[list[object]], list[dict[str, int | str]]]:
        table: list[list[object]] = []
        chart_specs: list[dict[str, int | str]] = []
        current_row = 1

        for row, history_spec in zip(overview, history_specs, strict=False):
            data_start_row = current_row
            details = [
                ("Hotel", row["hotel_name"]),
                ("Check-in", row["checkin_date"]),
                ("Party", row["party"]),
                ("Nights", row["nights"] or ""),
                ("Current Price", row["current_price"]),
                ("Currency", row["currency"]),
                ("Last Checked", row["latest_checked_date"]),
            ]
            block_height = max(len(details), 14)
            block_rows: list[list[object]] = []
            for index in range(block_height):
                if index < len(details):
                    label, value = details[index]
                else:
                    label, value = "", ""

                block_rows.append([label, value, ""])
            table.extend(block_rows)
            chart_specs.append(
                {
                    "title": f"{row['hotel_name']} | {row['checkin_date']} | {row['party']}",
                    "anchor_row": data_start_row - 1,
                    "anchor_col": 2,
                    "history_sheet_id": history_spec["history_sheet_id"],
                    "history_start_row": history_spec["history_start_row"],
                    "history_end_row": history_spec["history_end_row"],
                    "date_col": history_spec["date_col"],
                    "price_col": history_spec["price_col"],
                    "y_min": history_spec["y_min"],
                    "y_max": history_spec["y_max"],
                }
            )
            current_row += len(block_rows) + 2

        return table, chart_specs

    def _build_daily_min_history_layout(
        self,
        overview: list[dict[str, object]],
    ) -> tuple[list[list[object]], list[dict[str, int | str]]]:
        table: list[list[object]] = [list(DAILY_MIN_HISTORY_HEADERS)]
        specs: list[dict[str, int | str]] = []
        current_row = 2

        for row in overview:
            history_dates = list(row["history_dates"])
            history_prices = list(row["history_prices"])
            data_start_index = current_row - 1
            for checked_date, price in zip(history_dates, history_prices, strict=False):
                table.append(
                    [
                        row["query_id"],
                        row["hotel_name"],
                        row["checkin_date"],
                        row["party"],
                        row["nights"] or "",
                        checked_date,
                        price,
                        row["currency"],
                    ]
                )
            data_end_index = data_start_index + len(history_dates)
            y_min, y_max = self._chart_y_bounds(history_prices)
            specs.append(
                {
                    "history_start_row": data_start_index,
                    "history_end_row": data_end_index,
                    "date_col": 5,
                    "price_col": 6,
                    "y_min": y_min,
                    "y_max": y_max,
                }
            )
            current_row = len(table) + 1

        return table, specs

    def _chart_y_bounds(self, prices: list[float]) -> tuple[float, float]:
        minimum = min(prices)
        maximum = max(prices)
        if minimum == maximum:
            padding = max(minimum * 0.03, 1000)
            return minimum - padding, maximum + padding

        span = maximum - minimum
        padding = max(span * 0.15, 1000)
        return minimum - padding, maximum + padding

    def _delete_daily_min_charts(self, sheet: gspread.Worksheet) -> None:
        metadata = sheet.spreadsheet.fetch_sheet_metadata(
            params={"fields": "sheets(properties(sheetId,title),charts(chartId))"}
        )
        requests: list[dict[str, object]] = []
        for worksheet in metadata.get("sheets", []):
            properties = worksheet.get("properties", {})
            if properties.get("sheetId") != sheet.id:
                continue
            for chart in worksheet.get("charts", []):
                requests.append({"deleteEmbeddedObject": {"objectId": chart["chartId"]}})

        if requests:
            sheet.spreadsheet.batch_update({"requests": requests})

    def _add_daily_min_charts(self, sheet: gspread.Worksheet, chart_specs: list[dict[str, int | str]]) -> None:
        requests: list[dict[str, object]] = []
        for chart in chart_specs:
            history_start_row = int(chart["history_start_row"])
            history_end_row = int(chart["history_end_row"])
            if history_end_row - history_start_row < 2:
                continue

            requests.append(
                {
                    "addChart": {
                        "chart": {
                            "spec": {
                                "title": str(chart["title"]),
                                "basicChart": {
                                    "chartType": "LINE",
                                    "legendPosition": "NO_LEGEND",
                                    "axis": [
                                        {"position": "BOTTOM_AXIS", "title": "Date"},
                                        {
                                            "position": "LEFT_AXIS",
                                            "title": "Price",
                                            "viewWindowOptions": {
                                                "viewWindowMin": float(chart["y_min"]),
                                                "viewWindowMax": float(chart["y_max"]),
                                            },
                                        },
                                    ],
                                    "domains": [
                                        {
                                            "domain": {
                                                "sourceRange": {
                                                    "sources": [
                                                        {
                                                            "sheetId": int(chart["history_sheet_id"]),
                                                            "startRowIndex": history_start_row,
                                                            "endRowIndex": history_end_row,
                                                            "startColumnIndex": int(chart["date_col"]),
                                                            "endColumnIndex": int(chart["date_col"]) + 1,
                                                        }
                                                    ]
                                                }
                                            }
                                        }
                                    ],
                                    "series": [
                                        {
                                            "series": {
                                                "sourceRange": {
                                                    "sources": [
                                                        {
                                                            "sheetId": int(chart["history_sheet_id"]),
                                                            "startRowIndex": history_start_row,
                                                            "endRowIndex": history_end_row,
                                                            "startColumnIndex": int(chart["price_col"]),
                                                            "endColumnIndex": int(chart["price_col"]) + 1,
                                                        }
                                                    ]
                                                }
                                            },
                                            "targetAxis": "LEFT_AXIS",
                                            "dataLabel": {
                                                "type": "DATA",
                                                "placement": "ABOVE",
                                            },
                                            "pointStyle": {
                                                "shape": "CIRCLE",
                                                "size": 7,
                                            },
                                        }
                                    ],
                                },
                            },
                            "position": {
                                "overlayPosition": {
                                    "anchorCell": {
                                        "sheetId": sheet.id,
                                        "rowIndex": int(chart["anchor_row"]),
                                        "columnIndex": int(chart["anchor_col"]),
                                    },
                                    "offsetXPixels": 16,
                                    "offsetYPixels": 8,
                                    "widthPixels": 720,
                                    "heightPixels": 260,
                                }
                            },
                        }
                    }
                }
            )

        if requests:
            sheet.spreadsheet.batch_update({"requests": requests})

    def _hide_daily_min_history_sheet(self, sheet: gspread.Worksheet) -> None:
        sheet.spreadsheet.batch_update(
            {
                "requests": [
                    {
                        "updateSheetProperties": {
                            "properties": {
                                "sheetId": sheet.id,
                                "hidden": True,
                            },
                            "fields": "hidden",
                        }
                    }
                ]
            }
        )

    def _column_letter(self, number: int) -> str:
        result = []
        current = number
        while current:
            current, remainder = divmod(current - 1, 26)
            result.append(chr(65 + remainder))
        return "".join(reversed(result))

    def _worksheet(self, title: str) -> gspread.Worksheet:
        spreadsheet = self._open_spreadsheet()
        try:
            return spreadsheet.worksheet(title)
        except WorksheetNotFound as exc:
            raise RuntimeError(f"Worksheet '{title}' is missing in Google Sheets storage.") from exc

    def _ensure_sheet_order(self, spreadsheet: gspread.Spreadsheet) -> None:
        sheet_titles = {worksheet.title for worksheet in spreadsheet.worksheets()}
        desired_order = [
            DASHBOARD_SHEET,
            "watchlist",
            "raw_prices",
            "summary",
            DASHBOARD_SERVICE_SHEET,
        ]
        requests: list[dict[str, object]] = []
        for index, title in enumerate(desired_order):
            if title not in sheet_titles:
                continue
            worksheet = spreadsheet.worksheet(title)
            requests.append(
                {
                    "updateSheetProperties": {
                        "properties": {
                            "sheetId": worksheet.id,
                            "index": index,
                        },
                        "fields": "index",
                    }
                }
            )

        if requests:
            spreadsheet.batch_update({"requests": requests})

    def _ensure_sheet(
        self,
        spreadsheet: gspread.Spreadsheet,
        title: str,
        headers: list[str],
        initial_row: list[object] | None = None,
    ) -> None:
        try:
            worksheet = spreadsheet.worksheet(title)
        except WorksheetNotFound:
            worksheet = spreadsheet.add_worksheet(title=title, rows=1000, cols=max(len(headers), 20))

        if worksheet.row_values(1):
            return

        rows = [headers]
        if initial_row is not None:
            rows.append(self._sheet_row(initial_row))
        worksheet.update(range_name="A1", values=rows)

    def _open_spreadsheet(self) -> gspread.Spreadsheet:
        client = self._get_client()
        try:
            return client.open_by_key(self.spreadsheet_id)
        except SpreadsheetNotFound as exc:
            raise RuntimeError(
                "Google spreadsheet was not found. Check the spreadsheet id and share the sheet with the service account email."
            ) from exc

    def _get_client(self) -> gspread.Client:
        if self._client is not None:
            return self._client

        credentials = self._load_credentials()
        self._client = gspread.authorize(credentials)
        return self._client

    def _load_credentials(self) -> Credentials:
        credentials_json = self.credentials_json or os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
        credentials_file = os.environ.get("GOOGLE_SERVICE_ACCOUNT_FILE")

        if credentials_json:
            info = json.loads(credentials_json)
            return Credentials.from_service_account_info(info, scopes=SCOPES)

        if credentials_file:
            return Credentials.from_service_account_file(credentials_file, scopes=SCOPES)

        default_path = Path("service_account.json")
        if default_path.exists():
            return Credentials.from_service_account_file(default_path, scopes=SCOPES)

        raise RuntimeError(
            "Google service account credentials are not configured. Set GOOGLE_SERVICE_ACCOUNT_JSON or GOOGLE_SERVICE_ACCOUNT_FILE."
        )

    def _sheet_row(self, row: list[object]) -> list[object]:
        return ["" if value is None else value for value in row]

    def _sample_watchlist_row(self) -> list[object]:
        return [
            "Q001",
            "yes",
            "leveltravel",
            "Egypt",
            "Moscow-RU",
            "Soma Bay",
            "Amwaj Beach Club Aqua Park & Spa",
            "157296-Amwaj_Beach_Club_Aqua_Park_And_Spa",
            "2026-03-19",
            "2026-03-19",
            6,
            6,
            2,
            0,
            "",
            "AI",
            "",
            "Example Level.Travel hotel row. Replace with your own watchlist.",
        ]

    def _extract_spreadsheet_id(self, value: str) -> str:
        normalized = value.strip()
        match = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", normalized)
        if match:
            return match.group(1)
        return normalized

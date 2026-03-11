from __future__ import annotations

import argparse
import sys

from tour_monitor.google_sheets_store import GoogleSheetsStore
from tour_monitor.service import TourMonitorService


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Tour monitor with Google Sheets storage.")
    parser.add_argument(
        "--google-sheet-id",
        required=True,
        help="Google Sheets id or full spreadsheet URL.",
    )
    parser.add_argument(
        "--google-credentials-json",
        help="Inline JSON for Google service account credentials. Usually use env GOOGLE_SERVICE_ACCOUNT_JSON instead.",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("init", help="Create watchlist/raw_prices/summary/dashboard sheets.")
    subparsers.add_parser("run", help="Run the monitor and update Google Sheets history + summary.")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    try:
        store = GoogleSheetsStore(
            args.google_sheet_id,
            credentials_json=args.google_credentials_json,
        )
        service = TourMonitorService(store)
        if args.command == "init":
            service.init_storage()
            print(f"Storage initialized: {args.google_sheet_id}")
            return 0

        enabled_count, record_count = service.run()
        print(f"Checked {enabled_count} watchlist item(s); wrote {record_count} record(s) to {args.google_sheet_id}")
        return 0
    except (RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

"""
print_badges.py
---------------
Reads the ticket CSV and sends each row to the badge print API.

Usage:
    python print_badges.py [--dry-run] [--delay 3] [--start 1]

Options:
    --dry-run       Preview what would be printed without actually printing
    --delay N       Seconds to wait between prints (default: 3)
    --start N       Skip the first N-1 rows (resume from row N, 1-based)
    --filter TEXT   Only print rows where Full name contains TEXT (case-insensitive)
"""

import argparse
import csv
import sys
import time

import requests

API_URL = "http://127.0.0.1:5001/api/print"

# CSV column → API field mapping
# NOTE: the ticketing export stores job title in "Enter event"
#       and company in "Enter date" — the "Job title" / "Company"
#       columns are internal ticketing flags and are not used.
COL_NAME    = "Full name"
COL_EMAIL   = "Email"
COL_ROLE    = "Enter event"
COL_COMPANY = "Enter date"


def load_csv(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def print_badge(row: dict) -> dict:
    payload = {
        "name":    row[COL_NAME].strip(),
        "email":   row[COL_EMAIL].strip(),
        "role":    row[COL_ROLE].strip(),
        "company": row[COL_COMPANY].strip(),
    }
    resp = requests.post(API_URL, json=payload, timeout=30)
    return resp.json(), resp.status_code


def main():
    parser = argparse.ArgumentParser(description="Bulk-print badges from CSV")
    parser.add_argument("--csv", default="Ticket printing - cnd_romania_tickets (4) (1).csv",
                        help="Path to the tickets CSV file")
    parser.add_argument("--dry-run", action="store_true",
                        help="Preview rows without sending to printer")
    parser.add_argument("--delay", type=float, default=3.0,
                        help="Seconds between prints (default: 3)")
    parser.add_argument("--start", type=int, default=1,
                        help="Start from row N (1-based, to resume after interruption)")
    parser.add_argument("--filter", default="",
                        help="Only print rows whose Full name contains this string")
    args = parser.parse_args()

    rows = load_csv(args.csv)

    # Apply filter
    if args.filter:
        rows = [r for r in rows if args.filter.lower() in r[COL_NAME].lower()]

    # Skip rows with no name
    rows = [r for r in rows if r[COL_NAME].strip()]

    total = len(rows)
    if total == 0:
        print("No rows to print.")
        sys.exit(0)

    start_idx = max(0, args.start - 1)
    rows = rows[start_idx:]

    print(f"{'DRY RUN — ' if args.dry_run else ''}Printing {len(rows)} badge(s)"
          f"{f' (starting from row {args.start})' if start_idx else ''}")
    if not args.dry_run:
        print(f"Delay between prints: {args.delay}s\n")

    ok = 0
    failed = []

    for i, row in enumerate(rows, start=start_idx + 1):
        name    = row[COL_NAME].strip()
        email   = row[COL_EMAIL].strip()
        role    = row[COL_ROLE].strip()
        company = row[COL_COMPANY].strip()

        label = f"[{i}/{total}] {name}"
        if role:
            label += f" — {role}"
        if company:
            label += f" @ {company}"

        if args.dry_run:
            print(f"  {label}")
            continue

        try:
            data, status = print_badge(row)
            if status == 200:
                print(f"  ✓ {label}")
                ok += 1
            else:
                err = data.get("error", "unknown error")
                print(f"  ✗ {label}\n    Error: {err}", file=sys.stderr)
                failed.append((i, name, err))
        except requests.exceptions.ConnectionError:
            print(f"  ✗ {label}\n    Error: cannot connect to {API_URL} — is the server running?",
                  file=sys.stderr)
            sys.exit(1)
        except Exception as e:
            print(f"  ✗ {label}\n    Error: {e}", file=sys.stderr)
            failed.append((i, name, str(e)))

        if i < start_idx + len(rows):
            time.sleep(args.delay)

    if not args.dry_run:
        print(f"\nDone: {ok} printed, {len(failed)} failed.")
        if failed:
            print("\nFailed rows:")
            for row_n, name, err in failed:
                print(f"  Row {row_n}: {name} — {err}")


if __name__ == "__main__":
    main()

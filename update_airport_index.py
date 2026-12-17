#!/usr/bin/env python3
"""Download and compact the OurAirports airport coordinate data."""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import tempfile
import urllib.request
from pathlib import Path


DEFAULT_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"
DEFAULT_OUTPUT = "/var/cache/aircraft-display/airports.json"
AIRPORT_TYPES = {"large_airport", "medium_airport", "small_airport"}
MAX_DOWNLOAD_BYTES = 25 * 1024 * 1024


def parse_airports(csv_text: str) -> list[dict]:
    airports = []
    for row in csv.DictReader(io.StringIO(csv_text)):
        if row.get("type") not in AIRPORT_TYPES:
            continue
        if str(row.get("closed", "")).strip().lower() in {"1", "true", "yes"}:
            continue
        try:
            latitude = float(row["latitude_deg"])
            longitude = float(row["longitude_deg"])
        except (KeyError, TypeError, ValueError):
            continue
        if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
            continue
        name = str(row.get("name", "")).strip()
        ident = str(row.get("ident", "")).strip().upper()
        if not name or not ident:
            continue
        airports.append(
            {
                "name": name,
                "ident": ident,
                "iata": str(row.get("iata_code", "")).strip().upper() or None,
                "icao": str(row.get("icao_code", "")).strip().upper() or None,
                "municipality": str(row.get("municipality", "")).strip() or None,
                "type": row["type"],
                "latitude": latitude,
                "longitude": longitude,
            }
        )
    return airports


def download_airports(url: str = DEFAULT_URL, timeout_seconds: float = 30) -> list[dict]:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "AircraftDisplay/1.0 (personal local display)",
            "Accept": "text/csv",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        payload = response.read(MAX_DOWNLOAD_BYTES + 1)
    if len(payload) > MAX_DOWNLOAD_BYTES:
        raise ValueError("airport data download exceeded the size limit")
    airports = parse_airports(payload.decode("utf-8-sig"))
    if len(airports) < 1000:
        raise ValueError(f"airport data contained too few usable airports: {len(airports)}")
    return airports


def write_airports(output_path: Path, airports: list[dict]) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=output_path.parent, prefix=f".{output_path.name}.", text=True
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as temporary_file:
            json.dump(airports, temporary_file, separators=(",", ":"))
            temporary_file.write("\n")
        os.chmod(temporary_name, 0o644)
        os.replace(temporary_name, output_path)
    finally:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--output", type=Path, default=Path(DEFAULT_OUTPUT))
    arguments = parser.parse_args()
    airports = download_airports(arguments.url)
    write_airports(arguments.output, airports)
    print(f"Updated {len(airports)} airports in {arguments.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

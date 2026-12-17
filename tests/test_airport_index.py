import json
import tempfile
import unittest
from pathlib import Path

import update_airport_index


class AirportIndexTests(unittest.TestCase):
    def test_parser_keeps_open_airports_and_valid_coordinates(self):
        csv_data = """ident,type,name,latitude_deg,longitude_deg,icao_code,iata_code,municipality,closed
KABC,medium_airport,Example Airport,35.5,-82.3,KABC,ABC,Example City,0
KHEL,heliport,Example Heliport,35.6,-82.4,,,,0
KCLS,small_airport,Closed Field,35.7,-82.5,KCLS,,Example City,1
KBAD,large_airport,Bad Coordinates,not-a-number,-82.6,KBAD,,Example City,0
"""
        airports = update_airport_index.parse_airports(csv_data)
        self.assertEqual(len(airports), 1)
        self.assertEqual(airports[0]["ident"], "KABC")
        self.assertEqual(airports[0]["latitude"], 35.5)

    def test_write_replaces_index_with_json(self):
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "airports.json"
            update_airport_index.write_airports(output_path, [{"ident": "KABC"}])
            self.assertEqual(json.loads(output_path.read_text(encoding="utf-8")), [{"ident": "KABC"}])
            self.assertEqual(output_path.stat().st_mode & 0o777, 0o644)


if __name__ == "__main__":
    unittest.main()

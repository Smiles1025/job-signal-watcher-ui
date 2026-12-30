"""Build the offline location lists from the Census Bureau's 2025 files."""
import argparse
import csv
import io
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from us_states import STATES

CITY_ALIASES = {
    "Athens-Clarke County unified government (balance)": "Athens",
    "Augusta-Richmond County consolidated government (balance)": "Augusta",
    "Butte-Silver Bow (balance)": "Butte",
    "Carson City": "Carson City",
    "Hartsville/Trousdale County": "Hartsville",
    "Indianapolis city (balance)": "Indianapolis",
    "Lexington-Fayette urban county": "Lexington",
    "Louisville/Jefferson County metro government (balance)": "Louisville",
    "Macon-Bibb County": "Macon",
    "Milford city (balance)": "Milford",
    "Nashville-Davidson metropolitan government (balance)": "Nashville",
    "Princeton": "Princeton",
    "Urban Honolulu CDP": "Honolulu",
}


def build_locations(population_rows, county_rows):
    states = {code: {"cities": [], "counties": []} for code in STATES}
    codes = {name: code for code, name in STATES.items()}
    for row in population_rows:
        if row["SUMLEV"] != "162" or row["STNAME"] not in codes:
            continue
        population = int(row["POPESTIMATE2025"])
        if population <= 10000:
            continue
        source_name = row["NAME"]
        city = CITY_ALIASES.get(source_name)
        if city is None:
            city = re.sub(r" (?:city|town|village|borough|municipality)$", "", source_name)
            if city == source_name:
                raise ValueError(f"Unrecognized city name: {source_name}")
        states[codes[row["STNAME"]]]["cities"].append({
            "name": city, "population": population, "census_name": source_name,
        })
    for row in county_rows:
        if row["USPS"] in states:
            states[row["USPS"]]["counties"].append(row["NAME"])
    for places in states.values():
        places["cities"].sort(key=lambda city: city["name"].casefold())
        places["counties"].sort(key=str.casefold)
    return {"vintage": 2025, "states": states}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("population_csv", type=Path)
    parser.add_argument("county_zip", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "us_locations.json")
    args = parser.parse_args()
    with args.population_csv.open(encoding="latin-1", newline="") as source, \
            zipfile.ZipFile(args.county_zip) as archive:
        with archive.open("2025_Gaz_counties_national.txt") as raw:
            counties = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""), delimiter="|")
            data = build_locations(csv.DictReader(source), counties)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

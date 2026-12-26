import argparse
import csv
from datetime import date
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
from zipfile import ZipFile


def main():
    parser = argparse.ArgumentParser(description="Build the bundled GeoNames India PIN-to-state reference.")
    parser.add_argument("archive", type=Path)
    arguments = parser.parse_args()
    candidates = {}
    with ZipFile(arguments.archive) as archive:
        for row in csv.reader(StringIO(archive.read("IN.txt").decode("utf-8")), delimiter="\t"):
            if len(row) != 12 or row[0] != "IN" or not re.fullmatch(r"[1-9][0-9]{5}", row[1]):
                raise ValueError("Unexpected postal reference row.")
            candidates.setdefault(row[1], set()).add(row[3].strip())
    pincodes = {pin: next(iter(states)) for pin, states in sorted(candidates.items()) if len(states) == 1 and "" not in states}
    expected = {"636109": "Tamil Nadu", "600001": "Tamil Nadu", "560001": "Karnataka", "400001": "Maharashtra", "110001": "Delhi"}
    if len(pincodes) < 15000 or any(pincodes.get(pin) != state for pin, state in expected.items()):
        raise ValueError("Postal reference failed coverage or sample checks.")
    data = {
        "source": "https://download.geonames.org/export/zip/IN.zip",
        "attribution": "GeoNames",
        "license": "https://creativecommons.org/licenses/by/4.0/",
        "retrieved_on": date.today().isoformat(),
        "source_sha256": sha256(arguments.archive.read_bytes()).hexdigest(),
        "ambiguous_pincodes": sorted(set(candidates) - set(pincodes)),
        "pincodes": pincodes,
    }
    destination = Path(__file__).resolve().parents[1] / "backend/app/config/india-postal-states.json"
    destination.write_text(json.dumps(data, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
    print(f"Validated {len(pincodes)} exact mappings; {len(data['ambiguous_pincodes'])} ambiguous PINs omitted.")


if __name__ == "__main__":
    main()
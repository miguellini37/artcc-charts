"""Turn the FAA's XML chart index and CSV airport files into one structure."""

from __future__ import annotations

import csv
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .config import CENTER_FOR_CODE, CENTERS, CHART_TYPES, EXCLUDED_FACILITIES
from .cycle import parse_faa_date

# Lookups made from CHART_TYPES: display order by type, and type by FAA code.
TYPE_ORDER = {code: index for index, (code, *_) in enumerate(CHART_TYPES)}
TYPE_BY_FAA_CODE = {faa: code for code, _, _, faa_codes in CHART_TYPES for faa in faa_codes}
# A plain PDF file name, with no folders or other characters.
PDF_NAME = re.compile(r"[\w.-]+\.pdf", re.IGNORECASE)


@dataclass
class Chart:
    """One FAA chart: its type (a code from CHART_TYPES), name and PDF file name."""

    type: str
    name: str
    pdf: str


@dataclass
class Airport:
    """One airport with its charts and its airspace class, B to E."""

    ident: str
    icao: str
    name: str
    city: str
    state: str
    charts: list[Chart] = field(default_factory=list)
    airspace: str = "E"


@dataclass
class ChartIndex:
    """Everything read from the FAA's XML chart index."""

    cycle: str
    start: datetime
    end: datetime
    airports: dict[str, Airport]
    unknown_types: Counter
    changed: set[str]  # PDFs the FAA marks as added or changed since the cycle before


@dataclass
class SiteData:
    """All the data the site is built from, with airports sorted into centers."""

    cycle: str
    start: datetime
    end: datetime
    centers: dict[str, list[Airport]]
    excluded: list[tuple[str, str]]
    unplaced: list[tuple[str, str]]
    unknown_types: Counter
    changed: set[str]


def read_index(path: Path) -> ChartIndex:
    """Read the FAA's XML chart index into airports, each with its charts in display order."""
    root = ET.parse(path).getroot()
    # The FAA has changed the capitalization of these attributes before.
    header = {key.lower(): value for key, value in root.attrib.items()}
    airports: dict[str, Airport] = {}
    unknown: Counter = Counter()

    for state in root.iter("state_code"):
        for city in state.iter("city_name"):
            for node in city.iter("airport_name"):
                ident = node.get("apt_ident", "").strip()
                if not ident:
                    continue
                airport = airports.setdefault(ident, Airport(
                    ident=ident,
                    icao=node.get("icao_ident", "").strip(),
                    name=node.get("ID", "").strip(),
                    city=city.get("ID", "").strip(),
                    state=state.get("ID", "").strip(),
                ))
                for record in node.iter("record"):
                    chart = _read_chart(record, unknown)
                    if chart:
                        airport.charts.append(chart)

    for airport in airports.values():
        airport.charts.sort(key=lambda chart: TYPE_ORDER[chart.type])
    return ChartIndex(
        cycle=header["cycle"],
        start=parse_faa_date(header["from_edate"]),
        end=parse_faa_date(header["to_edate"]),
        airports={ident: a for ident, a in airports.items() if a.charts},
        unknown_types=unknown,
        # From every record: airports share some PDFs, and only one of them may be marked.
        changed={(record.findtext("pdf_name") or "").strip() for record in root.iter("record")
                 if (record.findtext("useraction") or "").strip()},
    )


def _read_chart(record: ET.Element, unknown: Counter) -> Chart | None:
    """Turn one XML record into a chart, or None if the chart has been withdrawn."""
    def text(tag: str) -> str:
        """Return the text inside a tag, or an empty string if the tag is missing or empty."""
        return (record.findtext(tag) or "").strip()

    pdf = text("pdf_name")
    # Withdrawn charts stay in the index for a cycle, without a real PDF.
    if text("useraction").upper() == "D" or "DELETED" in pdf.upper():
        return None
    if not PDF_NAME.fullmatch(pdf):
        return None
    code = text("chart_code").upper()
    if code not in TYPE_BY_FAA_CODE:
        unknown[code] += 1
    return Chart(TYPE_BY_FAA_CODE.get(code, "dau"), text("chart_name"), pdf)


def read_csv(zip_path: Path, file_name: str, columns: list[str]) -> list[dict[str, str]]:
    """Read one CSV from an FAA zip, failing clearly if a needed column is gone."""
    with zipfile.ZipFile(zip_path) as archive:
        member = next((n for n in archive.namelist()
                       if n.rsplit("/", 1)[-1].upper() == file_name.upper()), None)
        if member is None:
            raise RuntimeError(f"{file_name} is missing from {zip_path.name}")
        text = archive.read(member).decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    missing = set(columns) - set(reader.fieldnames or [])
    if missing:
        raise RuntimeError(f"{file_name} no longer has columns: {', '.join(sorted(missing))}")
    return [{c: (row[c] or "").strip() for c in columns} for row in reader]


def read_airports(zip_path: Path) -> tuple[dict[str, str], set[str]]:
    """Return each airport's responsible center, and the airports with a control tower."""
    rows = read_csv(zip_path, "APT_BASE.csv",
                    ["ARPT_ID", "SITE_TYPE_CODE", "RESP_ARTCC_ID", "TWR_TYPE_CODE"])
    # Airports win over heliports and seaplane bases that share an identifier.
    rows.sort(key=lambda row: row["SITE_TYPE_CODE"] == "A")
    towered = {row["ARPT_ID"] for row in rows if row["TWR_TYPE_CODE"].startswith("ATCT")}
    return {row["ARPT_ID"]: row["RESP_ARTCC_ID"] for row in rows}, towered


def read_airspace_classes(zip_path: Path) -> dict[str, str]:
    """Return the airspace class, B, C or D, of each airport that has one."""
    letters = ["B", "C", "D"]
    columns = [f"CLASS_{letter}_AIRSPACE" for letter in letters]
    classes: dict[str, str] = {}
    for row in read_csv(zip_path, "CLS_ARSP.csv", ["ARPT_ID", *columns]):
        for letter, column in zip(letters, columns):
            if row[column].upper() == "Y":
                classes[row["ARPT_ID"]] = min(letter, classes.get(row["ARPT_ID"], "E"))
                break
    return classes


def read_overrides(path: Path) -> dict[str, str]:
    """Airports to move to another center: lines of 'airport,center'."""
    if not path.exists():
        return {}
    moves = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if line:
            ident, center = (part.strip().upper() for part in line.split(","))
            if center not in CENTERS:
                raise RuntimeError(f"{path.name}: {center} is not a center")
            moves[ident] = center
    return moves


def combine(index: ChartIndex, responsible: dict[str, str], towered: set[str],
            classes: dict[str, str], overrides: dict[str, str]) -> SiteData:
    """Put each airport under its center, and list the airports that are left out."""
    centers: dict[str, list[Airport]] = {center: [] for center in CENTERS}
    excluded, unplaced = [], []
    for airport in index.airports.values():
        # Like the ZDV site, group a towered airport in Class E or G with Class D.
        airport.airspace = classes.get(airport.ident, "D" if airport.ident in towered else "E")
        center = overrides.get(airport.ident) or responsible.get(airport.ident, "")
        center = CENTER_FOR_CODE.get(center, center)
        if center in centers:
            centers[center].append(airport)
        elif center in EXCLUDED_FACILITIES:
            excluded.append((airport.ident, center))
        else:
            unplaced.append((airport.ident, center))
    for airports in centers.values():
        # Identifiers made of letters first, as on the ZDV site.
        airports.sort(key=lambda a: (a.airspace, a.ident[0].isdigit(), a.ident))
    return SiteData(index.cycle, index.start, index.end, centers,
                    sorted(excluded), sorted(unplaced), index.unknown_types, index.changed)

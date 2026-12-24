"""Settings that rarely change: the centers, chart types and FAA addresses."""

# The name shown on every page.
SITE_NAME = "ARTCC Charts"

# Where the full site is, for links to it from the single-center sites.
SITE_URL = "https://mullaneywt.github.io/artcc-charts/"

# Centers that also get a site of their own, in a folder of the full one, such as zdv/.
SINGLE_CENTER_SITES = ["ZDV"]

# The 21 ARTCCs, as the FAA lists them. Order is the order of the center menu.
CENTERS = {
    "ZAB": "Albuquerque",
    "ZAN": "Anchorage",
    "ZAU": "Chicago",
    "ZBW": "Boston",
    "ZDC": "Washington",
    "ZDV": "Denver",
    "ZFW": "Fort Worth",
    "ZHU": "Houston",
    "ZID": "Indianapolis",
    "ZJX": "Jacksonville",
    "ZKC": "Kansas City",
    "ZLA": "Los Angeles",
    "ZLC": "Salt Lake City",
    "ZMA": "Miami",
    "ZME": "Memphis",
    "ZMP": "Minneapolis",
    "ZNY": "New York",
    "ZOA": "Oakland",
    "ZOB": "Cleveland",
    "ZSE": "Seattle",
    "ZTL": "Atlanta",
}

# Used wherever one center is needed and none is chosen.
DEFAULT_CENTER = "ZDV"

# Facilities the FAA lists apart from the ARTCCs. Their airports are left out.
# To include one, move it into CENTERS.
EXCLUDED_FACILITIES = {
    "HCF": "Honolulu",
    "ZHN": "Honolulu",
    "ZUA": "Guam",
    "ZSU": "San Juan",
    "NZZO": "Auckland Oceanic (Pago Pago)",
}

# Other codes the FAA uses for a few airports, and the center to show them under.
CENTER_FOR_CODE = {
    "ZAP": "ZAN",  # Anchorage Oceanic, run by Anchorage: Adak, Shemya, Atka and others
    "ZAK": "ZOA",  # Oakland Oceanic, run by Oakland: Midway, Wake, Kwajalein and others
    # US airports worked by a Canadian center go under the nearest US one.
    "ZVR": "ZSE",  # Vancouver: Bellingham, Orcas Island
    "ZYZ": "ZMP",  # Toronto: Sault Ste. Marie, Drummond Island
}

# Chart types in display order: code, heading, short label for the filter, FAA codes it covers.
CHART_TYPES = [
    ("iap", "Approaches", "APP", {"IAP"}),
    ("star", "Arrivals", "ARR", {"STAR", "STR"}),  # the FAA plans to rename STAR to STR
    ("dp", "Departures", "DEP", {"DP", "ODP"}),
    ("apd", "Diagram", "DIAG", {"APD"}),
    ("lah", "LAHSO", "LAHSO", {"LAH"}),
    ("dau", "Other", "OTH", {"DAU"}),
    ("min", "Minimums", "MIN", {"MIN"}),
    ("hot", "Hot spots", "HOT", {"HOT"}),
]

# Where the FAA keeps the chart PDFs, the chart index, and the airport and airspace files.
CHART_BASE = "https://aeronav.faa.gov/d-tpp/{cycle}/"
METAFILE_URL = CHART_BASE + "xml_data/d-tpp_Metafile.xml"
NASR_URL = "https://nfdc.faa.gov/webContent/28DaySub/extra/{date}_{group}_CSV.zip"

# Checks that must pass before a new build replaces the old one.
MIN_CHARTS_PER_CENTER = 100
MAX_UNPLACED_AIRPORTS = 10
MAX_CENTER_SHRINK = 0.25  # share of its charts a center may lose in one cycle
CHECK_WAITS = (10, 30)  # seconds to wait before asking again about charts that did not open
MAX_MISSING_CHARTS = 10  # for an offline copy
CORRECTION_AFTER = 12 * 60 * 60  # seconds after a cycle was posted from which a changed chart is a correction

# An offline copy downloads these every cycle. They cover many airports in one PDF, and
# the FAA has changed some without marking them (hot spots and LAHSO in cycle 2613).
UNMARKED_TYPES = {"min", "hot", "lah"}

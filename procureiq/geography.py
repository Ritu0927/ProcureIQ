"""Presentation crosswalk for publisher geography keys in the certified releases."""
from dataclasses import dataclass
import json
from pathlib import Path

from procureiq.warehouse.bronze import literal


@dataclass(frozen=True)
class Geography:
    key: str
    label: str
    kind: str


REFERENCE = json.loads(Path(__file__).with_name("geography_reference.json").read_text(encoding="utf-8"))
# Publisher aliases absent from, or abbreviated in, the Country API. Historic
# borrower codes here are corroborated by the labels in the award/notice data.
ECONOMY_ALIASES = {
    "CZE": ("Czechia", "Czech Republic"),
    "VNM": ("Viet Nam", "Vietnam"),
    "COD": ("Democratic Republic of the Congo", "ZR", "Congo, Democratic Republic of"),
    "COG": ("Republic of the Congo", "Congo, Republic of"),
    "EGY": ("Egypt", "Egypt, Arab Republic of"),
    "IRN": ("Iran", "Iran, Islamic Republic of"),
    "KOR": ("Republic of Korea", "Korea, Republic of"),
    "LAO": ("Lao People's Democratic Republic",),
    "FSM": ("Federated States of Micronesia", "Micronesia, Federated States of"),
    "PSE": ("West Bank and Gaza", "GZ"),
    "SOM": ("Somalia", "Somalia, Federal Republic of", "Federal Republic of Somalia"),
    "SRB": ("Serbia", "YF"),
    "SXM": ("Sint Maarten (Dutch part)", "St Maarten"),
    "TLS": ("Timor-Leste", "TP"),
    "TUR": ("Türkiye", "Turkey"),
    "VEN": ("Venezuela", "Venezuela, Republica Bolivariana de"),
    "YEM": ("Yemen", "RY", "Yemen, Republic of"),
}
# The procurement publisher uses these as geographic portfolios, not countries.
REGIONAL_CODES = {
    "3E": "Eastern and Southern Africa", "3T": "Central Africa",
    "3W": "Western and Central Africa", "4P": "Pacific Islands",
    "5M": "Middle East and North Africa", "7C": "Central Asia",
    "8S": "South Asia", "CB": "Caribbean", "99": "World",
}
REGIONAL_LABELS = (
    "Africa", "Aral Sea", "Asia", "Caucasus", "Central America", "East Asia and Pacific",
    "Eastern Africa", "Europe and Central Asia", "Horn of Africa", "Latin America",
    "Latin America and Caribbean", "Mekong", "Red Sea and Gulf of Aden", "South East Asia",
    "Southern Africa", "Southwest Indian Ocean", "Western Africa", "Western Balkans",
    "Middle East, North Africa, Afghanistan, and Pakistan",
)
MULTI_LABELS = (
    "Andean Countries", "DRC - Angola", "East Africa I", "East Africa II",
    "EU Accession Countries", "Mercosur", "Multi-Regional", "OECS Countries",
    "Pacific 1", "Pacific 2", "PNG & PI", "Thailand & Myanmar CMU",
    "Viet Nam, Cambodia, Laos CMU", "West Africa I", "West Africa II",
)
REGION_LABELS = {name.casefold(): name for name in (*REGIONAL_CODES.values(), *REGIONAL_LABELS, "Other")}
ALIASES = {}
INPUTS = {}
MISSING = Geography("missing", "Missing geography", "unknown")


def register(entity, *, codes=(), labels=()):
    for raw in labels:
        ALIASES[f"reported-label:{raw.lower().strip()}"] = entity
        INPUTS[raw.casefold().strip()] = entity.key
    for code in codes:
        ALIASES[f"wbg-code:{code}"] = entity
        INPUTS[code.casefold()] = entity.key
    INPUTS[entity.key.casefold()] = entity.key


economies = REFERENCE["economies"] + REFERENCE["iso_supplement"]["economies"] + REFERENCE["ilo_supplement"]["economies"]
for iso3, iso2, name in economies:
    title, *aliases = ECONOMY_ALIASES.get(iso3, (name,))
    country = Geography(f"country:{iso3}", title, "country")
    register(country, codes=[iso2, *(a for a in aliases if len(a) == 2 and a.isupper())],
             labels=[name, title, *(a for a in aliases if len(a) != 2 or not a.isupper())])
    INPUTS[iso3.casefold()] = country.key

for title in (*REGIONAL_CODES.values(), *REGIONAL_LABELS):
    code = [k for k, v in REGIONAL_CODES.items() if v == title]
    area = Geography(f"region:{title.casefold()}", title, "region")
    register(area, codes=code, labels=[title])

for title in MULTI_LABELS:
    code = ["6O"] if title == "OECS Countries" else []
    labels = [title]
    if title in ("Pacific 1", "Pacific 2"):
        labels.append(f"{title} (EPF{title[-1]})")
    register(Geography(f"multi:{title.casefold()}", title, "multi-country"), codes=code, labels=labels)

_full_region = ALIASES["reported-label:middle east, north africa, afghanistan, and pakistan"]
register(_full_region, labels=["Mid East,NorthAfrica, Afghan, Pakistan"])
register(ALIASES["wbg-code:99"], codes=["1W"])
for title in ("Czechoslovakia", "Yugoslavia, Former", "Netherlands Antilles"):
    code = ["AN"] if title == "Netherlands Antilles" else []
    register(Geography(f"historical:{title.casefold()}", title, "historical"), codes=code, labels=[title])


def geography(source_key, reported_label=None):
    if source_key is None:
        return MISSING
    if source_key in ALIASES:
        return ALIASES[source_key]
    prefix, _, value = source_key.partition(":")
    if prefix == "wbg-code":
        label = f"Unmapped source code ({value})"
    else:
        label = f"Unclassified geography ({reported_label or value or source_key})"
    return Geography(source_key, label, "unknown")


def source_keys(selection):
    """Canonical choices expand to original keys, including label-only rows."""
    if selection is None:
        return ()
    if selection == MISSING.key:
        return (None,)
    # Existing provenance keys remain valid exact-match filters.
    if selection.startswith(("wbg-code:", "reported-label:")):
        return (selection,)
    key = INPUTS.get(selection.strip().casefold(), selection)
    return tuple(sorted(raw for raw, entity in ALIASES.items() if entity.key == key))


def predicate(column, selection):
    if selection is None:
        return "TRUE", []
    keys = source_keys(selection)
    if keys == (None,):
        return f"{column} IS NULL", []
    if not keys:
        return "FALSE", []
    return f"{column} IN ({', '.join('?' for _ in keys)})", list(keys)


def geo_literal(value):
    # Spark and DuckDB differ in quote escaping. Keep the apostrophe explicit.
    parts = value.split("'")
    if len(parts) == 1:
        return literal(value)
    return "concat(" + ", chr(39), ".join(map(literal, parts)) + ")"


def group_label(column):
    """Both SQL engines use the same vetted reference, before grouping and LIMIT."""
    branches = " ".join(f"WHEN {geo_literal(raw)} THEN {geo_literal(entity.label)}"
                        for raw, entity in sorted(ALIASES.items()))
    return (f"CASE {column} {branches} ELSE CASE WHEN {column} IS NULL THEN 'Missing geography' "
            f"WHEN {column} LIKE 'wbg-code:%' THEN concat('Unmapped source code (', substr({column}, 10), ')') "
            f"ELSE concat('Unclassified geography (', substr({column}, 16), ')') END END")


def region_label(region):
    return REGION_LABELS.get(region, region or "Missing region")


def region_group(column):
    branches = " ".join(f"WHEN {literal(key)} THEN {literal(name)}" for key, name in REGION_LABELS.items())
    return f"CASE {column} {branches} ELSE coalesce({column}, 'Missing region') END"

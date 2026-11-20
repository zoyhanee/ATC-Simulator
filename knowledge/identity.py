"""
Track identification (ID) codes used on the MCRC scope.

The identity is a controller judgement attached to a track. It is
displayed as the track symbol (one letter) and recorded as training
data.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Identity:
    code: str
    name_ko: str
    name_en: str
    color: tuple[int, int, int]


IDENTITIES: dict[str, Identity] = {
    i.code: i
    for i in (
        Identity("F", "우군기", "FRIEND", (90, 200, 255)),
        Identity("I", "Divert 가능 전투기", "DIVERT OK", (80, 235, 150)),
        Identity("A", "Divert 불가 전투기", "NO DIVERT", (255, 180, 70)),
        Identity("J", "일본", "JAPAN", (190, 160, 255)),
        Identity("C", "중국", "CHINA", (255, 215, 90)),
        Identity("R", "러시아", "RUSSIA", (255, 130, 210)),
        Identity("N", "북한", "N.KOREA", (255, 95, 60)),
        Identity("H", "적기", "HOSTILE", (255, 55, 55)),
        Identity("S", "의심", "SUSPECT", (255, 150, 60)),
        Identity("K", "가상적기", "FAKER", (255, 105, 160)),
        Identity("P", "미식별", "PENDING", (255, 240, 120)),
        Identity("U", "알수없음", "UNKNOWN", (235, 235, 235)),
        Identity("T", "중립", "NEUTRAL", (175, 190, 180)),
    )
}

DEFAULT_CODE = "U"


def identity(code: str | None) -> Identity:
    return IDENTITIES.get((code or DEFAULT_CODE).upper(), IDENTITIES[DEFAULT_CODE])


# ICAO 24-bit address blocks (ICAO Annex 10 Vol III allocation)
_HEX_BLOCKS = [
    (0x718000, 0x71FFFF, "KR"),
    (0x720000, 0x727FFF, "KP"),
    (0x840000, 0x87FFFF, "JP"),
    (0x780000, 0x7BFFFF, "CN"),
    (0x100000, 0x1FFFFF, "RU"),
]

_COUNTRY_CODE = {"KR": "F", "KP": "N", "JP": "J", "CN": "C", "RU": "R"}

# Airline ICAO designators for scripted traffic without a hex address
_AIRLINE_COUNTRY = {
    "KAL": "KR", "AAR": "KR", "JJA": "KR", "JNA": "KR", "TWB": "KR", "ABL": "KR",
    "ESR": "KR", "ASV": "KR", "APZ": "KR", "EOK": "KR", "KJJ": "KR",
    "JAL": "JP", "ANA": "JP", "APJ": "JP", "JJP": "JP", "SFJ": "JP", "SKY": "JP",
    "CES": "CN", "CCA": "CN", "CSN": "CN", "CHH": "CN", "CSZ": "CN", "CQH": "CN",
    "CSS": "CN", "CAO": "CN", "CXA": "CN", "CSC": "CN", "CDG": "CN",
    "AFL": "RU", "SDM": "RU", "KOR": "KP",
}


def country_of_hex(hex_id: str | None) -> str | None:
    try:
        value = int(hex_id or "", 16)
    except ValueError:
        return None
    for low, high, country in _HEX_BLOCKS:
        if low <= value <= high:
            return country
    return None


def airline_country(callsign: str | None) -> str | None:
    if not callsign:
        return None
    return _AIRLINE_COUNTRY.get(callsign[:3].upper())


def default_civil_identity(hex_id: str | None, callsign: str | None) -> str:
    """
    Initial ID for civil traffic: Korean -> F, Japan -> J, China -> C,
    Russia -> R, North Korea -> N, other foreign -> T (neutral),
    no identification at all -> U. The controller can change it.
    """

    country = country_of_hex(hex_id)
    if country is None:
        country = airline_country(callsign)
    if country is not None:
        return _COUNTRY_CODE[country]
    if not callsign and not hex_id:
        return "U"
    return "T"

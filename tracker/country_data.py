from zoneinfo import available_timezones

from babel import Locale
from babel.core import get_global


_TERRITORIES = Locale("en").territories
_TERRITORY_ZONES = get_global("territory_zones")
_AVAILABLE_TIME_ZONES = available_timezones()

_SPECIAL_TERRITORY_ZONES = {
    "XK": ("Europe/Belgrade",),
}

COUNTRY_CHOICES = tuple(
    sorted(
        (
            (code, _TERRITORIES[code])
            for code in _TERRITORIES
            if len(code) == 2
            and code.isalpha()
            and (
                any(zone in _AVAILABLE_TIME_ZONES for zone in _TERRITORY_ZONES.get(code, ()))
                or code in _SPECIAL_TERRITORY_ZONES
            )
        ),
        key=lambda country: country[1].casefold(),
    )
)

COUNTRY_NAME_TO_CODE = {
    name.casefold(): code
    for code, name in COUNTRY_CHOICES
}

COUNTRY_NAME_TO_CODE.update(
    {
        "uk": "GB",
        "great britain": "GB",
        "usa": "US",
        "united states of america": "US",
        "uae": "AE",
        "kosovo": "XK",
    }
)

DEFAULT_TIME_ZONE_BY_COUNTRY = {
    "AU": "Australia/Sydney",
    "BR": "America/Sao_Paulo",
    "CA": "America/Toronto",
    "CL": "America/Santiago",
    "EC": "America/Guayaquil",
    "ES": "Europe/Madrid",
    "ID": "Asia/Jakarta",
    "KZ": "Asia/Almaty",
    "MX": "America/Mexico_City",
    "PT": "Europe/Lisbon",
    "RU": "Europe/Moscow",
    "US": "America/New_York",
}


def _time_zone_label(zone):
    city = zone.rsplit("/", 1)[-1].replace("_", " ")
    return f"{city} ({zone})"


COUNTRY_TIME_ZONES = {}
for country_code, country_name in COUNTRY_CHOICES:
    zones = tuple(
        zone
        for zone in _TERRITORY_ZONES.get(
            country_code,
            _SPECIAL_TERRITORY_ZONES.get(country_code, ()),
        )
        if zone in _AVAILABLE_TIME_ZONES
    ) or _SPECIAL_TERRITORY_ZONES.get(country_code, ())
    preferred_zone = DEFAULT_TIME_ZONE_BY_COUNTRY.get(country_code)
    if preferred_zone in zones:
        zones = (preferred_zone,) + tuple(zone for zone in zones if zone != preferred_zone)
    COUNTRY_TIME_ZONES[country_name] = zones

ALL_TIME_ZONES = tuple(
    dict.fromkeys(
        zone
        for zones in COUNTRY_TIME_ZONES.values()
        for zone in zones
    )
)

TIME_ZONE_LABELS = {
    zone: _time_zone_label(zone)
    for zone in ALL_TIME_ZONES
}
TIME_ZONE_LABELS.update(
    {
        "Africa/Lagos": "Nigeria (WAT)",
        "Europe/London": "United Kingdom (GMT/BST)",
        "Europe/Berlin": "Central Europe (CET)",
        "America/New_York": "US / Canada Eastern",
        "America/Los_Angeles": "US / Canada Pacific",
        "Asia/Dubai": "Gulf (GST)",
    }
)

COUNTRY_TIME_ZONE_CHOICES = {
    country_name: tuple(
        (zone, TIME_ZONE_LABELS[zone])
        for zone in zones
    )
    for country_name, zones in COUNTRY_TIME_ZONES.items()
}

COUNTRY_TIME_ZONE_DATA = {
    country_name: [
        {"value": zone, "label": TIME_ZONE_LABELS[zone]}
        for zone in zones
    ]
    for country_name, zones in COUNTRY_TIME_ZONES.items()
}

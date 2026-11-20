"""Select only posting location fields; remote flags alone imply no geography."""

from typing import Any


def location_fields(source: str, payload: dict[str, Any]) -> list[tuple[str, str]]:
    fields: list[tuple[str, str]] = []

    def add(path, value):
        if isinstance(value, str) and value.strip():
            fields.append((path, value))

    def ashby_location(path, value):
        if not isinstance(value, dict):
            return
        add(f"{path}.location", value.get("location"))
        address = value.get("address") or {}
        if isinstance(address, dict):
            postal = address.get("postalAddress") or address
            if isinstance(postal, dict):
                add(
                    f"{path}.address.country", postal.get("addressCountry") or postal.get("country")
                )

    if source == "lever":
        add("country", payload.get("country"))
        add("categories.location", (payload.get("categories") or {}).get("location"))
        for value in (payload.get("categories") or {}).get("allLocations") or []:
            add("categories.allLocations", value)
    elif source == "ashby":
        ashby_location("posting", payload)
        for value in payload.get("secondaryLocations") or []:
            ashby_location("secondaryLocations", value)
    elif source == "greenhouse":
        location = payload.get("location") or {}
        if isinstance(location, dict):
            add("location.name", location.get("name"))
    return list(dict.fromkeys(fields))

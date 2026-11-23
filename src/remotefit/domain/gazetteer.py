"""Pure phrase-to-country/region expansion using injected public reference data."""

import re


class Gazetteer:
    def __init__(self, countries: dict[str, str], regions: dict[str, set[str]]):
        self.regions = {k: frozenset(v) for k, v in regions.items()}
        aliases = {name.casefold(): code for code, name in countries.items()}
        aliases.update(
            {
                "united states": "US",
                "united states of america": "US",
                "u.s.": "US",
                "u.s.a.": "US",
                "usa": "US",
                "united kingdom": "GB",
                "great britain": "GB",
                "u.k.": "GB",
                "uk": "GB",
                "england": "GB",
                "south korea": "KR",
                "north korea": "KP",
                "czech republic": "CZ",
                "uae": "AE",
            }
        )
        for ambiguous in ("congo", "georgia"):
            aliases.pop(ambiguous, None)
        self.aliases = aliases
        self.pattern = re.compile(
            r"(?<!\w)(?:"
            + "|".join(re.escape(s) for s in sorted(aliases, key=len, reverse=True))
            + r")(?!\w)",
            re.I,
        )
        self.codes = re.compile(r"(?<!\w)(?:" + "|".join(countries) + r")(?!\w)")
        self.region_patterns = {
            "EU": r"\bEU\b|European Union",
            "EUROPE": r"\bEurope(?:an)?\b",
            "AFRICA": r"\bAfrica(?:n)?\b",
            "EMEA": r"\bEMEA\b|Europe,? Middle East (?:and|&) Africa",
            "LATAM": r"\bLATAM\b|Latin America(?:n)?",
            "SOUTH_AMERICA": r"\bSouth America(?:n)?\b",
            "APAC": r"\bAPAC\b|Asia[ -]Pacific",
            "NORTH_AMERICA": r"\bNorth America(?:n)?\b",
        }
        self.cities = {
            "tel aviv": "IL",
            "stockholm": "SE",
            "chennai": "IN",
            "gurgaon": "IN",
            "gurugram": "IN",
            "noida": "IN",
            "mumbai": "IN",
            "foster city": "US",
            "redwood city": "US",
            "mountain view": "US",
            "san francisco": "US",
            "new york": "US",
            "nyc": "US",
            "seattle": "US",
            "austin": "US",
            "boston": "US",
            "chicago": "US",
            "denver": "US",
            "los angeles": "US",
            "washington": "US",
            "san jose": "US",
            "palo alto": "US",
            "london": "GB",
            "cambridge, uk": "GB",
            "manchester": "GB",
            "berlin": "DE",
            "munich": "DE",
            "paris": "FR",
            "amsterdam": "NL",
            "dublin": "IE",
            "toronto": "CA",
            "vancouver": "CA",
            "montreal": "CA",
            "sydney": "AU",
            "melbourne": "AU",
            "bengaluru": "IN",
            "bangalore": "IN",
            "hyderabad": "IN",
            "pune": "IN",
            "warsaw": "PL",
            "wroclaw": "PL",
            "lisbon": "PT",
            "madrid": "ES",
            "barcelona": "ES",
            "tokyo": "JP",
            "cape town": "ZA",
            "johannesburg": "ZA",
            "nairobi": "KE",
            "lagos": "NG",
            "sao paulo": "BR",
            "são paulo": "BR",
            "mexico city": "MX",
            "buenos aires": "AR",
        }

    def countries_in(self, text: str, *, location: bool = False) -> set[str]:
        found = {self.aliases[m.group().casefold()] for m in self.pattern.finditer(text)}
        codes = {m.group() for m in self.codes.finditer(text)}
        for ambiguous in {"IN", "IT", "AT", "BE", "ME", "AS", "IS", "NO", "TO"} & codes:
            if text.strip() != ambiguous and not (
                location and re.search(r"[,(/|]\s*" + ambiguous + r"\s*(?:[,)/|]|$)", text)
            ):
                codes.remove(ambiguous)
        if location and re.search(
            "San Francisco|New York|Los Angeles|Seattle|Au"
            "stin|California|Texas|Foster City|Redwood Cit"
            "y|Mountain View",
            text,
            re.I,
        ):
            codes -= {"CA", "IN", "ME", "GA", "DE"}
        found |= codes
        if location:
            for city, country in self.cities.items():
                if re.search(r"(?<!\w)" + re.escape(city) + r"(?!\w)", text, re.I):
                    found.add(country)
        return found

    def regions_in(self, text: str) -> set[str]:
        result = {
            key
            for key, expression in self.region_patterns.items()
            if re.search(expression, text, re.I)
        }
        if "EU" in result:
            result.discard("EUROPE")
        if "EMEA" in result:
            result -= {"EUROPE", "AFRICA"}
        if re.search(r"\b(?:AMER|Americas)\b", text, re.I):
            result |= {"NORTH_AMERICA", "LATAM"}
        return result

    def expand(
        self, regions: set[str] | frozenset[str], countries: set[str] | frozenset[str] = frozenset()
    ) -> frozenset[str]:
        return frozenset(countries).union(*(self.regions[r] for r in regions))

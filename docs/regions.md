# P4 region and time-zone research

Checked 2026-11-20 against primary sources. Membership below is a geographic
reference; it does not establish an employer's hiring coverage or work authorization.
Policy recommendations are distinguished from source facts.

## Canonical region membership

The [UN M49 overview](https://unstats.un.org/unsd/methodology/m49/overview/)
provides country **or area** rows, region/subregion codes, and ISO alpha-2/alpha-3
codes together. Use the English `downloadTableEN` table and its alpha-2 column;
avoid joining on display names. On the checked date its 248 rows all resolve in
the installed `pycountry`. Territories remain separate codes.

| Canonical set | Source selection | Countries/areas |
| --- | --- | ---: |
| Africa | M49 region `002` | 60 |
| Europe | M49 region `150` | 51 |
| Latin America and Caribbean | M49 subregion `419` | 52 |
| Northern America | M49 subregion `021` | 5 |
| Asia | M49 region `142` | 50 |
| Oceania | M49 region `009` | 29 |
| Western Asia | M49 subregion `145` | 18 |

M49 Europe includes Russia; Cyprus and Türkiye are Western Asia. Northern America
is `BM CA GL PM US`; Mexico is Central America. Thus neither “EU” nor “North
America” should be silently substituted for an M49 label. Taiwan has no separate
row in this table. [UN M49](https://unstats.un.org/unsd/methodology/m49/overview/).

The EU is a separate, explicit membership set:
`AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE`.
It has 27 members and excludes the UK. Refresh from the
[EU's member-country list](https://european-union.europa.eu/principles-countries-history/eu-countries_en)
when membership changes.

Project recommendation: commit explicit reviewed sets with provenance and a
checked date; perform no runtime web fetch. Retain stable canonical IDs and
aliases separately. A preparation artifact at `/private/tmp/remotefit-regions.json`
contains the source-derived sets and the downloaded HTML's SHA-256; this temporary
file is research handoff material, not an application dependency.

## Ambiguous employer regions

These are proposed project policies, **not universal definitions**:

- **LATAM:** use M49 Latin America and Caribbean as a documented baseline,
  including its territories. Preserve an uncertainty reason when the employer
  does not give its own country list.
- **North America:** require an explicit policy choice. A continental baseline
  combines Northern America, Central America and Caribbean (41 areas); a common
  commercial shorthand `US CA MX` is a different set. “US and Canada” is unambiguous.
- **EMEA:** an auditable candidate is Europe + Africa + Western Asia + Iran.
  The Iran addition is a project choice. Employer-provided countries override it.
- **APAC:** an auditable candidate is Asia + Oceania minus Western Asia and Iran.
  This is a project choice; decide Taiwan coverage explicitly, since M49 alone
  cannot supply it.
- **Europe:** choose strict M49 or an explicitly named product extension (for
  example adding Cyprus). Store that choice; do not imply EU and Europe coincide.

Treat a match to these approximate employer labels as evidence requiring
confirmation unless the source provides a country list. Absence from an
approximation alone must not become a definitive country exclusion.

## Country names and aliases

[`pycountry`'s upstream documentation](https://github.com/pycountry/pycountry)
describes its ISO databases, name/official-name access, lookup and fuzzy search.
It wraps Debian's ISO data; employer aliases belong in project data, not changes
to its database. Validate every configured target with
`pycountry.countries.get(alpha_2=...)` and reject invalid targets at load time.

Recommended explicit aliases include `USA`/`U.S.`/`United States` → `US`,
`UK`/`U.K.`/`United Kingdom` → `GB`, `Czech Republic` → `CZ`, `Turkey` → `TR`,
`South Korea` → `KR`, and `Ivory Coast` → `CI`. These are parser choices requiring
tests, not promises of fuzzy lookup. Prefer longest phrases and token boundaries;
do not interpret ordinary words `in`, `at`, `to`, `no`, or `us` as unrestricted
country-code matches. Bare `Congo`, `Korea` and `Georgia` in prose need context;
do not pick a country by fuzzy ranking. Subnational labels need their own
gazetteer and uncertainty handling.

## Time zones and overlap evidence

Use explicit numeric offsets as offsets: `UTC+2`, `UTC-05:00`, and a stated range
such as `UTC−3 to UTC+3`. Retain minutes (for example `UTC+05:30`), normalize
Unicode minus signs, and reject malformed or reversed ranges. A range alone
describes permitted offsets, not required work hours. “Within 3 hours of UTC”
can mean `[-03:00,+03:00]`; “3 hours overlap” needs both working windows.
These are proposed parsing rules.

For US usage, EST is UTC−5 and PST UTC−8; EDT is UTC−4 and PDT UTC−7. NIST
distinguishes these from year-round ET/PT, which follows local standard/daylight
time. [NIST local-time FAQ](https://www.nist.gov/pml/time-and-frequency-division/local-time-faqs).
Employer prose may use “EST hours” colloquially: preserve the phrase and flag the
ambiguity instead of asserting a permanent employer offset. Abbreviations are
ambiguous internationally, and location-zone rules can change with government
decisions. [IANA time-zone theory](https://data.iana.org/time-zones/tzdb/theory.html).

Project recommendation: evaluate IANA viewer zones on a stated date using
`zoneinfo`; label the date and any assumptions. Do not claim annual overlap from
a single winter sample. A “Europe time zones” heuristic such as UTC+0 through
UTC+3 is a product approximation, not the complete offsets of geographic Europe.
It needs an uncertainty reason and must not be treated as country evidence.

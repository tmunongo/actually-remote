# P4 initial development reference: review B

Reviewed 75 recorded first-party ATS postings from `/private/tmp/remotefit-p4-candidates-2.json` on 2026-11-20. The source file SHA-256 is `65ae4c6ab8a0b81d4737f725a30c6749ad480773bb666d1cbbe1e64c35adcd74`. This identifies the provided local snapshot; individual fetch timestamps were not present. Posting links below identify the original sources, not a claim that live pages were rechecked today.

Output: `/private/tmp/remotefit-p4-gold-b.jsonl`. Each row retains the posting identity, original URL and location/workplace metadata, a bounded verbatim excerpt (at most 1,800 characters), literal evidence quotes, a scope label, and an annotation note. `job_id` uses the supplied `id`, because no separate job identifier was supplied. Evidence can include the verbatim structured ATS location; its inclusion in `description_text` is for review convenience and does not claim it came from prose.

I read all 75 supplied passage sets and manually assigned each row. I did not inspect the application extractor or scoring implementation, infer labels from its output, automatically classify rows with matching rules, or use a second labeling agent. A small serialization script transcribed the individual decisions and checked row coverage, excerpt length and evidence containment. No live network access was needed.

This is an **agent-reviewed initial development reference**, not human-adjudicated gold, held-out calibration, or an independent empirical estimate of precision. The evidence consists of selected recorded excerpts, not complete posting bodies. Missing clauses can change a decision. Source snapshot selection may also underrepresent worldwide and Africa-relevant roles.

## Counts

| Scope kind | Rows |
| --- | ---: |
| countries | 69 |
| regions | 2 |
| worldwide | 2 |
| timezone | 1 |
| unknown | 1 |
| Total | 75 |

Eight rows carry `timezone_approximate: true` for timezone-region language or overlap/schedule conditions. No row provides a defensible numeric residence-offset interval; all UTC bounds remain null. Hiring mode remains unknown and work-authorization requirement remains null for every row, because these recorded excerpts do not explicitly establish those attributes for the position. A fixed-term contract title and an employee/contractor privacy policy do not establish independent-contractor hiring.

## Decisions and limitations

Role-specific or structured posting location controls over company-wide statements about global employees, global customers, distributed teams, remote-first work, and worldwide compensation. Customer-market titles do not define applicant residence. For example, Stripe's [Account Executive - LATAM](https://stripe.com/jobs/search?gh_jid=8122192) explicitly requires a Mexico City hybrid schedule; the label is MX with an annotation preserving the city and attendance constraint. Country scope records geography only: it does not establish remote permission or nationwide eligibility. The model cannot encode state, city, commuting-distance or attendance restrictions. Those remain in `location_raw`, the evidence and the annotation note and require a downstream caveat, not an unconditional country match.

Canonical's [Sustaining Operations Engineer](https://job-boards.greenhouse.io/canonical/jobs/3737190) explicitly says “This is a globally remote role” with a worldwide location. [Junior Linux Kernel Engineer - Ubuntu](https://job-boards.greenhouse.io/canonical/jobs/5370815) has a worldwide home-based location and home-based teams in every timezone. Those are the two worldwide references; neither relies only on global employee counts. In contrast, [Product Manager - Security](https://job-boards.greenhouse.io/canonical/jobs/6643483) expects the candidate to be located in EMEA and remains a regional label. [Technical & Reporting Accountant](https://job-boards.greenhouse.io/canonical/jobs/7906560) combines home-based EMEA with role-specific EMEA timezone language and an optional London office.

Sourcegraph's [Compliance Manager](https://job-boards.greenhouse.io/sourcegraph91/jobs/6209697004) invites applications regardless of location but requires at least 20 hours/week overlap with GMT-3. It receives a timezone label with approximate=true and null numeric bounds. Overlap with a reference zone is not a numeric interval of permitted residence timezones, and the preferred-location list was missing from the recorded text. Treat this as a conditional possibility, not an unrestricted worldwide match.

Grafana's [Senior FullStack Engineer - Grafana Catalog](https://job-boards.greenhouse.io/grafanalabs/jobs/6226998004) explicitly permits US and Canada candidates only within Eastern or Central time zones. Both countries are retained despite the Canada title/location, because the role-specific prose expressly names them; the unrepresentable country-and-timezone conjunction is documented. Spotify and Stripe schedule clauses receive similar notes when anchored to a specific posting geography. Numeric offsets are not invented for EST/Eastern, Central, EMEA or CDMX language.

Twilio's [Security Engineer, Incident Response](https://job-boards.greenhouse.io/twilio/jobs/8055481) expressly permits Ireland or UK despite a UK structured location. Both countries are retained. The [Communications Specialist](https://job-boards.greenhouse.io/twilio/jobs/8383479) specifies East Coast USA; US country scope cannot preserve that subnational restriction. Its salary disclosure expressly does not limit hiring to named states. The [Senior Director, Developer Relations](https://job-boards.greenhouse.io/twilio/jobs/8093320) has awkward outside-listed-states boilerplate followed by references to people hired in those same locations; state eligibility remains ambiguous and no country exclusion is inferred.

Stripe's [Engineering Manager, Revenue Foundations](https://stripe.com/jobs/search?gh_jid=8165515) has N/A location and only global-product prose in this snapshot; its hiring scope remains unknown. Other postings with city locations but no descriptive passages retain only that structured geography, with missing remote evidence noted. Full posting review and human adjudication are needed before treating any of these initial labels as authoritative eligibility advice.

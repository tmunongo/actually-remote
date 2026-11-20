# Company discovery seeds

214 factual company records derived from the human-approved remoteintech and
established-remote lists after the P1.0 audit. `discovered_via` retains the
original per-company permalink or list reference. The remoteintech snapshot is
pinned to commit 155939ad935d22afa8edbaaf0770b99f9d0dbf0d. Its copyright/permission
notice is preserved in ../../docs/remoteintech-LICENSE.txt. No unlicensed prose
from the established list is copied.

96 entries have candidate board URLs: 27 from list-supplied links, the rest
manually entered and explicitly unverified. They are leads, not claims of
company ownership, open jobs, or worldwide eligibility. Feed failures and empty
boards are expected. A populated public feed verifies current data; unresolved
ownership/terms and employer takedowns still need review before launch. The
MetaMask-supplied Consensys board is labelled with its parent company to avoid
presenting all Consensys openings as MetaMask roles.

The importer never guesses URLs or fetches employer HTML. ATS detection and
broader discovery remain P6. Denied/missing boards receive a 24-hour cooldown;
no failed fetch closes jobs. First live pass: 56 complete board responses,
51 companies with jobs, 40 failed candidates (see docs/ingestion-report.md).

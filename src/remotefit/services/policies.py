"""Plain-language operational policies, displayed without unsafe Markdown/HTML."""

PAGES = {
    "privacy": (
        "Privacy",
        [
            (
                "What we store",
                "Accounts store your email address, country, timezone, work "
                "authorizations, preferences, private notes, saved searches and "
                "application progress. Public employer listings and their evidence are "
                "shared catalog data.",
            ),
            (
                "Why and where",
                "We use account data to sign you in, personalize estimates and keep "
                "your progress. Email delivery goes through our configured SMTP "
                "provider (Mailtrap). The operator and hosting provider maintain the "
                "service. We do not sell profile data or use third-party advertising, "
                "analytics, fonts or trackers.",
            ),
            (
                "Cookies and logs",
                "The session cookie and optional anonymous country cookie are "
                "functional. Sessions expire after 30 days of inactivity; email sign-in"
                " links expire after 15 minutes. Rate-limit keys are hashed. "
                "Application logs omit emails, tokens and raw IP addresses. Audit "
                "records document account and administrative actions.",
            ),
            (
                "Your controls",
                "Your profile provides a JSON export, sign-out-everywhere and account "
                "deletion. Deletion removes your live account, sessions and dependent "
                "personal rows. Outcome sharing is off by default; aggregate outcome "
                "calibration is not enabled yet.",
            ),
            (
                "Retention and backups",
                "Encrypted backups are retained for up to 30 days by the supplied "
                "operations tooling. Deleted information may remain in those encrypted "
                "copies until they expire. Expired sign-in credentials "
                "are purged on the daily maintenance schedule. Backups are restored "
                "only through an operator-controlled recovery procedure.",
            ),
            (
                "Contact",
                "For privacy questions, corrections or deletion assistance, use the "
                "contact address below. The Contact page also explains employer "
                "takedowns.",
            ),
        ],
    ),
    "terms": (
        "Terms",
        [
            (
                "Using Actually Remote",
                "You may browse publicly and create an account with an email address "
                "you control. Keep sign-in links private. Use the service lawfully and "
                "do not probe other accounts, bypass rate limits, flood imports or "
                "submit misleading information.",
            ),
            (
                "Employer postings",
                "Employers control availability, compensation, eligibility and "
                "applications. Read the original posting and apply through the "
                "employer. We link to and attribute sources, display descriptions "
                "according to source policies, and can remove postings or companies "
                "following a takedown request.",
            ),
            (
                "Estimates and availability",
                "Eligibility labels are evidence-based estimates, not guarantees of "
                "hiring, visa eligibility or employment. They are not immigration or "
                "legal advice. Listings can change between verification runs. The "
                "service may have errors or outages; confirm requirements directly "
                "before acting.",
            ),
            (
                "Accounts and changes",
                "You can export or delete your account from your profile. We may "
                "disable accounts used for abuse and update these terms as the service "
                "changes. Contact the operator with a concern before relying on a "
                "disputed estimate.",
            ),
        ],
    ),
    "contact": (
        "Contact and takedowns",
        [
            (
                "Contact the operator",
                "Use the email address below for support, privacy questions or employer"
                " takedowns. Include the original posting URL or company name and "
                "enough detail to identify the concern. Do not send passports, "
                "immigration documents or other sensitive candidate records.",
            ),
            (
                "Employer corrections and removals",
                "Tell us which posting or company you represent and whether you request"
                " a correction or removal. The operator reviews requests and suppresses"
                " confirmed removals. Suppressed jobs disappear from search and remain "
                "suppressed during later ingestion.",
            ),
            (
                "Candidate concerns",
                "If a location restriction or estimate is wrong, share the posting URL "
                "and the employer's public wording. Eligibility estimates do not "
                "replace confirmation from the employer.",
            ),
        ],
    ),
    "estimates": (
        "About these estimates",
        [
            (
                "What a label means",
                "Confirmed means the posting's explicit scope permits your resident or "
                "authorized country, subject to stated exclusions and hiring mode. "
                "Likely uses positive international hiring evidence. Unclear means "
                "evidence is missing or ambiguous. Unlikely and Restricted indicate "
                "negative evidence or an explicit restriction. These are not "
                "predictions of interview or offer success.",
            ),
            (
                "Where the evidence comes from",
                "We ingest public employer ATS APIs, preserve quoted evidence and show "
                "the original source, extractor version and signal weight. Rules "
                "combine capped log-odds evidence; no evidence produces Unclear without"
                " an invented probability. Your private account identity is not part of"
                " the rules.",
            ),
            (
                "Limits and calibration",
                "The initial weights and 3%/50%/97% explicit-scope probabilities are "
                "rule settings, not validated country-specific odds. The initial "
                "150-job reference set is agent-reviewed development data, not human-"
                "adjudicated or held-out calibration. Unknown and approximate timezone "
                "wording needs confirmation. Country-specific company evidence and "
                "outcome fitting are future work.",
            ),
            (
                "Read the original",
                "Work authorization, residence, timezone overlap and employment "
                "arrangements can be interpreted differently by employers. Extra "
                "authorizations may match a country restriction but do not establish "
                "relocation or payroll feasibility. Listings can close between checks. "
                "Always read the posting and ask the employer when it matters.",
            ),
        ],
    ),
}

> Historical public-product specification. The local-first workflow in the README
> and docs/local-epochs.md supersedes account, SMTP and hosted-launch requirements.

# Actually Remote design specification — P2

A working ledger for finding genuinely reachable jobs. Dense rows, strong type
hierarchy and warm surfaces make repeated comparison comfortable. The search
field and audience settings are the primary controls; there is no marketing
hero, illustration or card grid.

## Design tokens

Use plain CSS custom properties in `@layer tokens, base, layout, components,
utilities`. Colors below are solid values. Text, borders, controls and status
marks are tested in both themes before screens pass acceptance. Decorative rules
may be subtle; control boundaries and focus indicators must remain distinct.

| Token | Light | Dark | Use |
| --- | --- | --- | --- |
| `--paper` | `#F4F0E6` | `#1B1A17` | Main page surface |
| `--surface` | `#EAE5D9` | `#25231E` | Rail, selected row, grouped form areas |
| `--ink` | `#1B1A17` | `#F4F0E6` | Primary text |
| `--muted` | `#656052` | `#C2BAAA` | Secondary text; never placeholder-only labels |
| `--rule` | `#CFC8B8` | `#665F51` | Decorative separators |
| `--control-border` | `#857E6F` | `#9B917D` | Interactive input boundaries |
| `--accent` | `#17595A` | `#80B9AD` | Links, focus rings and primary actions |
| `--on-accent` | `#FFFFFF` | `#1B1A17` | Primary action text |
| `--vermilion` | `#A23725` | `#F0A08B` | Danger actions and restrained emphasis |
| `--confirmed` | `#2F6A46` | `#9EC49F` | Explicitly permitted audience |
| `--likely` | `#566B36` | `#C4CE93` | Probable eligibility |
| `--unclear` | `#656052` | `#C2BAAA` | Unknown evidence |
| `--restricted` | `#9E3D2D` | `#F0A08B` | Excluded audience |

Typography: self-host IBM Plex Sans for UI and body, Plex Sans Condensed for
column headings, and Plex Serif for job titles and headings. Include font
license notices with assets. Until those assets are vendored, use system sans
and Georgia fallbacks with no external requests. Body size 16px, line height
1.45; metadata may be 14px. Numeric cells use tabular numerals. Keep sentences
and job descriptions in normal proportional type.

Spacing scale: 4, 8, 12, 16, 24, 32 and 48px. Controls have a minimum 44px hit
area. Rows start at 52px and may expand for wrapping; no truncated essential
eligibility information. Rules are 1px; radius is 0 except 2px for form controls.
No shadows. Focus uses a 2px solid accent outline with 3px offset. Links underline
on hover/focus. Motion is limited to color changes <=100ms and disabled for
`prefers-reduced-motion`. Dark tokens use `prefers-color-scheme`; no third
functional preference cookie is introduced.

## Layout and navigation

The top bar contains the wordmark, wide labelled search field, audience chip and
account controls. At >=80rem, use a sticky 240px filter rail, a flexible results
ledger, and a 360–440px detail pane. Between 48rem and 80rem, retain the rail and
list and open detail as a full route. Below 48rem, use one column, filters in a
native `details` element and dedicated detail pages. There are no animated or
floating sheets. Job-list controls retain 44px hit areas on touch devices.

The URL contains query, filter, sort, page cursor and selected job. Each
fragment has an equivalent full-page GET. Back/forward navigation, focus and
scroll behavior must be tested with HTMX and JavaScript disabled. Search uses a
250ms debounce only when enhanced. Focus moves intentionally after detail
selection; results count/status updates use a polite live region.

Anonymous viewers see an inline country chooser, with no mandatory modal.
Before a country is selected, show scope text rather than a personalized
probability. Signed-in viewers get the saved profile as their Audience. A chip
never claims eligibility until P4's evaluator and SQL parity tests exist.

Sign-in is one labelled email field and one button, followed by the same generic
confirmation text for every email. A magic-link GET shows a confirmation page;
only its POST can consume the token. Profile is a single column with ruled
sections: Where you are, Where you can work, How you want to work, Filters,
Notifications, Privacy, Danger zone. Put the live summary first; export,
sign-out-everywhere and account deletion have explicit controls. Never show
SMTP, database or token implementation details in the product UI.

## Component inventory and contracts

Components receive view-model values and never perform queries. JinjaX prop and
asset syntax must be checked against the installed version's primary docs
before implementation. Styles live beside their component and are collected as
external assets. All markup uses autoescape. The one deliberate HTML escape
bypass will live only in JobDescription and accept description_html_safe.

| Component | View-model input | Responsibility / phase |
| --- | --- | --- |
| BaseLayout | page title, viewer, CSRF, content | Semantic landmarks, assets, HTMX meta configuration, no inline scripts/styles; P2 |
| TopBar | audience summary, viewer, search query | Wordmark, search, audience and account controls; P2 shell, P3 search |
| AudienceChip | formatted country/offset, profile URL | Explain current viewer context; P2 |
| CountryPicker | ISO countries, selection, return URL | Anonymous functional cookie, accessible GET fallback; P2 |
| FormField / FormErrors | label, name, value, help, escaped errors | Reusable explicit labels, descriptions and validation; P2 |
| SignInForm / LoginConfirmation | generic status, CSRF, confirmation state | Enumeration-safe request and POST-only completion; P2 |
| ProfileSummary / ProfileForm | formatted profile values and summary | Grouped fields, live summary, full-page fallback; P2 |
| PrivacyActions | CSRF and action URLs | Export, session revocation, deletion; P2 |
| FilterRail / FilterChip | counts and URL-driven filter choices | Native controls, removable filters and mobile details; P3 |
| JobList / JobRow | preformatted job rows and selected ID | Dense ruled ledger, semantic headings and selection; P3 |
| JobDetail | job, employer, source policy, last verified | Apply action, description and metadata; P3 |
| JobDescription | sanitized HTML or policy excerpt/link | The sole safe HTML rendering component; P3/P5 |
| JobStateControl | viewer state, POST URLs and CSRF | Save/applied/hide without exposing another user's state; P3 |
| EmptyState / ErrorState / Pagination | message and action URLs | Plain helpful text and recoverable navigation; P3 |
| EligibilityMark | glyph, label, optional formatted p, evidence URL | Color plus text/glyph, never color alone; P4 |
| EvidenceLedger | escaped quotes, source URLs and weights | Verbatim evidence and honest no-evidence state; P4 |

## Eligibility mark and keyboard behavior

Confirmed uses a filled square, Likely a half-filled square, Unclear an outlined
square, and Restricted a struck mark. Every mark includes its label; show a
probability only when evidence supports one. The text remains understandable
without glyphs, color or CSS. Clicking the mark links to the evidence section.
Unlikely receives an explicit text label and shares the restrained warning
palette; it must not be mistaken for an explicit restriction.

P3's external keys.js stays below 100 lines: `/` search, `j`/`k` selection,
Enter detail, `o` original apply, `s` saved, `a` applied, `h` hidden and `?` help.
Shortcuts do not fire in editable fields or with modifier keys. State changes
remain CSRF-protected POSTs; keyboard support never bypasses authorization.

## Acceptance checklist for screen implementation

- No bento grids, rounded card tiles, prohibited purple hues, gradients,
  glass/blur, shadows, hover transforms, emoji icons or stock illustrations.
- No all-monospace or stark black/white treatment; use the warm type/palette.
- No inline script/style, runtime third-party assets, invisible focus, or
  color-only information. CSP/HTMX options are checked against pinned versions.
- Contrast: WCAG AA for text; visible focus/control boundaries; labels and errors
  programmatically associated; keyboard order and mobile target sizes verified.
- Profile and sign-in work with JavaScript off. P3 additionally verifies list
  and detail, with Lighthouse accessibility >=95 on all four route classes.

This is the implementation contract, not a claim that unbuilt screens have
passed accessibility or visual review. The human chose magic links and Mailtrap via `.env`. P2 screens, live summary,
local assets and no-JS form fallbacks are now implemented; see identity.md for
actual verification and the remaining P3 Lighthouse gate.


P3 now implements the ledger, facets, detail pages/pane, state/note controls, saved
searches and shortcuts through typed BrowseView/JobView models and JinjaX
components. Workspace.css is colocated with the workspace; keyboard behavior is
a single external 68-line file. Scope remains descriptive until P4. The phase
report contains the completed design checklist and actual browser/accessibility
measurements; the list and country setup follow the same tokens in both themes.

## P4 eligibility components

EligibilityMark renders a glyph, label and optional rule probability as an evidence
link: ■ Confirmed, ◧ Likely, □ Unclear, △ Unlikely, ⊠ Restricted. Without an Audience
it shows scope only. Evidence provides escaped verbatim quotes, source links,
weights and extractor versions, plus an explicit no-evidence explanation where
needed. The first filter group contains all five label counts and supports repeated
label query parameters. Eligibility sort ranks restricted jobs last, preserving
native forms and full-page evidence links without JavaScript. Colors use separate
AA-readable green, petrol, warm grey and brick tokens for light/dark themes; the
glyph and label carry meaning independently of color. No inline CSS or scripts.

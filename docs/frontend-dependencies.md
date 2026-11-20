# P2 frontend and mail dependency notes

Verified 2026-11-20 against first-party documentation and the locally installed JinjaX 0.68 package. These are integration findings; environment variable names below are application choices.

## JinjaX props and Jinja2 integration

Declare arguments in a leading comment, with Python-style defaults. A missing default makes an argument required:

```jinja
{#def action, label="Continue", disabled=False #}
<form action="{{ action }}" method="post">
  {{ content }}
  <button{% if disabled %} disabled{% endif %}>{{ label }}</button>
</form>
```

On a component invocation, quoted attributes are strings. Use `:disabled="is_disabled"` or `disabled={{ is_disabled }}` for expressions; nested markup becomes `content`. Undeclared arguments become `attrs`, rendered on an HTML element with `{{ attrs.render() }}`. Forward these to another component as `:_attrs="attrs"`. [JinjaX arguments](https://jinjax.scaletti.dev/guides/arguments/)

For an existing Jinja2 environment:

```python
env.add_extension(jinjax.JinjaX)
catalog = jinjax.Catalog(jinja_env=env)
catalog.add_folder(components_path)
```

Components default to `.jinja` files and PascalCase invocation names. Render a complete page through `catalog.render("Page", ...)`. Ordinary Jinja templates can invoke `{{ catalog.irender("Button", label="Continue") }}` after exposing the catalog as a global. [JinjaX introduction](https://jinjax.scaletti.dev/guides/)

Set `Environment(autoescape=True)` explicitly for HTML rendering. JinjaX creates its own environment and copies the supplied environment's autoescape setting; a bare catalog does not enable escaping. A suffix selector must explicitly cover `.jinja` (or use a safe default), because Jinja's standard HTML/XML selector does not include that suffix. Do not mark user strings as safe. [JinjaX catalog source](https://raw.githubusercontent.com/jpsca/jinjax/main/src/jinjax/catalog.py), [Jinja autoescape API](https://jinja.palletsprojects.com/en/stable/api/#jinja2.select_autoescape)

## External CSS collection under CSP

Use a leading `{#css /static/app.css #}` declaration or place `Card.css` beside `Card.jinja`. JinjaX detects the colocated file and collects URLs; CSS declarations accept comma-separated filenames. Absolute application paths avoid catalog root-prefix ambiguity. [JinjaX component source](https://raw.githubusercontent.com/jpsca/jinjax/main/src/jinjax/component.py)

Place `{{ catalog.render_assets() }}` in the page head and render the page with top-level `catalog.render(...)`. In 0.68 this emits a placeholder and replaces it after the component tree finishes, so nested assets are included even though the head appears first. The resulting assets are external `<link rel="stylesheet" href="...">` and `<script type="module" src="...">` tags. `render()` resets collection; `irender()` preserves it. Plain Jinja rendering does not itself finalize the placeholder. Serve assets through the application's static mount; JinjaX's optional middleware is WSGI-specific. [JinjaX API](https://jinjax.scaletti.dev/api/), [catalog source](https://raw.githubusercontent.com/jpsca/jinjax/main/src/jinjax/catalog.py)

Local verification with installed 0.68 rendered a temporary page containing both a CSS declaration and `catalog.render_assets()`. It produced the external stylesheet tag and escaped a `<script>` label as text, with no inline script/style elements.

## HTMX pin, files, and CSP configuration

Use **HTMX 2.0.11** for this integration. The official homepage currently advertises that 2.x build while announcing 4.0 separately; avoid an unversioned URL or silently switching major APIs. Download and serve the pinned distribution locally:

- [Minified 2.0.11 distribution](https://cdn.jsdelivr.net/npm/htmx.org@2.0.11/dist/htmx.min.js)
- [Tagged upstream source distribution](https://github.com/bigskysoftware/htmx/blob/v2.0.11/dist/htmx.min.js)
- [Tagged Zero-Clause BSD license](https://github.com/bigskysoftware/htmx/blob/v2.0.11/LICENSE)

The official CDN example supplies SHA-384 `2OatzQy1H+Zd/IIrjr1TcuDGqLXeHhbooAyJY1KdQMKnr4LZ22k31GBLdYKHmVjg`. Preserve upstream license provenance with vendored assets. [HTMX homepage](https://htmx.org/)

Put this metadata before the external HTMX script:

```html
<meta name="htmx-config" content='{"allowEval":false,"allowScriptTags":false,"selfRequestsOnly":true,"includeIndicatorStyles":false,"historyCacheSize":0}'>
<script src="/static/vendor/htmx-2.0.11.min.js" defer></script>
```

The first three settings disable evaluation-dependent features, script processing in swapped content, and cross-origin requests. Also disable indicator-style injection to avoid HTMX's default inline CSS. Keep indicator rules in external CSS. Setting history cache size to zero is a project choice for authenticated content. Avoid `hx-on`, JS-prefixed values/headers, and event filters when evaluation is disabled. Use ordinary HTML form fallback and a hidden CSRF input; HTMX includes submitted form inputs. [HTMX configuration and security](https://htmx.org/docs/)

## Mailtrap SMTP environment mapping

| Application setting | Mailtrap integration field |
| --- | --- |
| `SMTP_HOST` | Host |
| `SMTP_PORT` | Port, parsed as integer |
| `SMTP_USERNAME` | Username |
| `SMTP_PASSWORD` | Password |
| `SMTP_SECURITY` | Application transport policy; use `starttls` for explicit TLS upgrade |
| `MAIL_FROM` | Application sender address; use a permitted verified sender for live delivery |

For development, Mailtrap Sandbox uses `sandbox.smtp.mailtrap.io`, usually port `2525` (also `25`, `465`, `587`), and per-sandbox credentials from the Integration tab. It captures messages instead of delivering them to recipients. [Sandbox configuration](https://docs.mailtrap.io/email-sandbox/setup), [Sandbox overview](https://github.com/mailtrap/mailtrap-docs/blob/main/documentation/email-sandbox/overview.md)

For real magic-link delivery, use the live sending domain's SMTP credentials. Mailtrap's transactional example uses `live.smtp.mailtrap.io:587`, username `api`, and the domain's token as the password. The sending domain must be verified. Keep actual secrets in the ignored local `.env` or deployment secret store; examples should contain placeholders only. [Mailtrap live SMTP integration](https://docs.mailtrap.io/email-api-smtp/setup/smtp-integration)

Use `smtplib.SMTP(...)`, `starttls(context=ssl.create_default_context())`, another `ehlo()`, then authenticate and send. Fail on a rejected TLS upgrade instead of falling back to plaintext. Python documents that `starttls()` encrypts subsequent commands and recommends another EHLO afterward. Mailtrap advertises STARTTLS on its Sandbox ports. Use the selected product's displayed transport settings; do not assume that choosing port 465 changes an explicit-STARTTLS implementation into implicit TLS. [Python SMTP.starttls](https://docs.python.org/3.15/library/smtplib.html#smtplib.SMTP.starttls), [Mailtrap Sandbox TLS example](https://mailtrap.io/)

## IBM Plex self-hosting

IBM publishes WOFF2 assets in its official repository and per-family packages; Carbon documents serving these files locally. Example upstream raw download paths:

- [IBM Plex Sans Regular WOFF2](https://raw.githubusercontent.com/IBM/plex/master/packages/plex-sans/fonts/complete/woff2/IBMPlexSans-Regular.woff2)
- [IBM Plex Mono Regular WOFF2](https://raw.githubusercontent.com/IBM/plex/master/packages/plex-mono/fonts/complete/woff2/IBMPlexMono-Regular.woff2)
- [IBM Plex license](https://raw.githubusercontent.com/IBM/plex/master/LICENSE.txt)

These `master` paths are mutable: record a release/commit and hash when vendoring. Reference local copies through external CSS `@font-face` rules. IBM Plex uses SIL Open Font License 1.1; retain the license with redistributed font files. [IBM Plex Sans package](https://github.com/IBM/plex/blob/master/packages/plex-sans/README.md), [Carbon self-hosting guidance](https://github.com/carbon-design-system/carbon/blob/main/docs/guides/ibm-plex.md), [IBM license](https://github.com/IBM/plex/blob/master/LICENSE.txt)

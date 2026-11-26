"""View models and a serialized JinjaX catalog, keeping asset state per render."""

from pathlib import Path
from threading import Lock

import jinjax
from fastapi import Request
from jinja2 import Environment, StrictUndefined
from starlette.responses import HTMLResponse

from remotefit.auth.security import csrf_value
from remotefit.services.profiles import COUNTRIES
from remotefit.store.catalog import latest_refresh
from remotefit.web.deps import get_audience
from remotefit.web.viewmodels import ViewerView

COMPONENTS = Path(__file__).parent / "components"


class Renderer:
    def __init__(self):
        environment = Environment(autoescape=True, undefined=StrictUndefined)
        environment.add_extension(jinjax.JinjaX)
        self.catalog = jinjax.Catalog(jinja_env=environment, root_url="/components/")
        self.catalog.add_folder(COMPONENTS)
        self.lock = Lock()

    def response(self, request: Request, component: str, *, status_code: int = 200, **values):
        if "browse" in values or component == "RefreshStatus":
            status = latest_refresh(request.app.state.engine)
            status |= {
                "automatic": request.app.state.settings.auto_ingest,
                "interval": request.app.state.settings.ingest_interval_hours,
            }
            if "browse" in values:
                values["browse"].refresh = status
            else:
                values["refresh"] = status
        search = values["browse"].query if "browse" in values else values.get("query")
        audience = get_audience(request)
        section = request.url.path.split("/")[1]
        viewer = ViewerView(
            signed_in=True,
            enhanced_search="browse" in values,
            active_section="jobs"
            if section in {"", "jobs"}
            else "settings"
            if section == "profile"
            else section,
            country=audience.resident_country if audience else None,
            search_query=search.q if search else "",
            search_fields=search.pairs(exclude=frozenset({"q", "cursor", "selected"}))
            if search
            else [],
            email="",
            is_admin=False,
            csrf_token=csrf_value(request),
            audience_text=f"{COUNTRIES[audience.resident_country]} · UTC{audience.utc_offset:+g}"
            if audience
            else "Choose your country",
        )
        with self.lock:
            html = self.catalog.render(
                component,
                viewer=viewer,
                countries=sorted(COUNTRIES.items(), key=lambda item: item[1]),
                **values,
            )
        return HTMLResponse(html, status_code=status_code)

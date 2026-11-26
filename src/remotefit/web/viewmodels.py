from pydantic import BaseModel


class ViewerView(BaseModel):
    signed_in: bool = False
    email: str = ""
    is_admin: bool = False
    enhanced_search: bool = False
    active_section: str = ""
    search_query: str = ""
    search_fields: list[tuple[str, str]] = []
    country: str | None = None
    audience_text: str = "Choose your country"
    csrf_token: str

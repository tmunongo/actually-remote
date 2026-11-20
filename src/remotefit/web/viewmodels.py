from pydantic import BaseModel


class ViewerView(BaseModel):
    signed_in: bool = False
    email: str = ""
    is_admin: bool = False
    country: str | None = None
    audience_text: str = "Choose your country"
    csrf_token: str

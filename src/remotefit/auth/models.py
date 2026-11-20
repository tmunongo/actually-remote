from dataclasses import dataclass

from pydantic import BaseModel


class User(BaseModel):
    id: int
    email: str
    is_admin: bool = False


@dataclass(frozen=True)
class Anonymous:
    pass


@dataclass(frozen=True)
class AuthSession:
    user: User
    session_hash: str
    csrf_token: str

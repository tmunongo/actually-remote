"""Only component styles are public; component template sources stay private."""

from pathlib import PurePosixPath

from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles


class ComponentAssets(StaticFiles):
    async def get_response(self, path, scope):
        if PurePosixPath(path).suffix != ".css":
            raise HTTPException(404)
        return await super().get_response(path, scope)

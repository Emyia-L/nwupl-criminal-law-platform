"""Serve the compiled React client and API from one loopback HTTP listener on small hosts."""
from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles
from apps.api.app.main import app
from apps.api.app.settings import ROOT


class WorkspaceFiles(StaticFiles):
    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            if (exc.status_code == 404 and scope["method"] in {"GET", "HEAD"}
                    and path.split("/")[0] not in {"assets", "api"} and "." not in path.rsplit("/", 1)[-1]):
                return await super().get_response("index.html", scope)
            raise


app.mount("/", WorkspaceFiles(directory=ROOT/"ui", html=True), name="workspace")


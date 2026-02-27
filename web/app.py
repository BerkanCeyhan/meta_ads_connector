from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pathlib import Path

from web.routes import campaigns, actions, upload_route


def create_app() -> FastAPI:
    app = FastAPI(
        title="Meta Ads Connector",
        description="Lokales Dashboard für Meta Ads Kampagnen-Management",
        version="1.0.0",
    )

    # Static Files
    static_dir = Path(__file__).parent / "static"
    static_dir.mkdir(exist_ok=True)
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    # Routes
    app.include_router(campaigns.router)
    app.include_router(actions.router)
    app.include_router(upload_route.router)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app

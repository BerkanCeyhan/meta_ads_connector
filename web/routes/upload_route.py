import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from meta_ads.validator import dry_run, load_yaml, validate_yaml
from meta_ads.uploader import upload_campaign
from meta_ads.auth import initialize_api
from meta_ads.exceptions import ValidationError, MetaAdsError
from db.database import init_db, get_session
from db.repository import CampaignRepository

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).parent.parent / "templates"))


@router.get("/upload", response_class=HTMLResponse)
async def upload_form(request: Request):
    """Upload-Formular für YAML-Kampagnendateien."""
    return templates.TemplateResponse("upload_form.html", {"request": request})


@router.post("/upload", response_class=HTMLResponse)
async def upload_yaml(
    request: Request,
    yaml_file: UploadFile = File(...),
    is_dry_run: bool = Form(False),
):
    """Verarbeitet einen YAML-Upload und gibt das Ergebnis zurück."""
    content = await yaml_file.read()
    filename = yaml_file.filename or "campaign.yaml"

    # In temporäre Datei schreiben
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir) / filename
        tmp_path.write_bytes(content)

        result = dry_run(tmp_path, base_dir=tmp_path.parent)

        if not result["valid"] or is_dry_run:
            return templates.TemplateResponse(
                "upload_result.html",
                {
                    "request": request,
                    "result": result,
                    "dry_run": is_dry_run,
                    "campaign_id": None,
                },
            )

        # Echter Upload
        try:
            init_db()
            account = initialize_api()
            with get_session() as session:
                repo = CampaignRepository(session)
                data = load_yaml(tmp_path)
                definition = validate_yaml(data)
                upload_result = upload_campaign(
                    definition=definition,
                    account=account,
                    repo=repo,
                    yaml_path=str(tmp_path),
                    base_dir=tmp_path.parent,
                )

            return templates.TemplateResponse(
                "upload_result.html",
                {
                    "request": request,
                    "result": result,
                    "dry_run": False,
                    "upload_result": upload_result,
                    "campaign_id": upload_result["campaign_id"],
                },
            )
        except (ValidationError, MetaAdsError) as e:
            result["valid"] = False
            result["errors"].append(str(e))
            return templates.TemplateResponse(
                "upload_result.html",
                {
                    "request": request,
                    "result": result,
                    "dry_run": False,
                    "campaign_id": None,
                },
            )

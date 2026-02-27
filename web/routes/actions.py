from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pathlib import Path
from typing import Optional

from meta_ads.auth import initialize_api
from meta_ads.campaign_manager import pause_campaign, activate_campaign
from meta_ads.duplicator import duplicate_campaign
from db.database import init_db, get_session
from db.repository import CampaignRepository

router = APIRouter(prefix="/campaigns")
templates = Jinja2Templates(directory=str(Path(__file__).parent.parent / "templates"))


@router.post("/{campaign_id}/pause", response_class=HTMLResponse)
async def pause(request: Request, campaign_id: str):
    """Pausiert eine Kampagne (HTMX-Endpunkt)."""
    try:
        initialize_api()
        pause_campaign(campaign_id)
        new_status = "PAUSED"
    except Exception as e:
        new_status = "ERROR"

    # HTMX: Gibt nur das aktualisierte Status-Badge zurück
    color = "yellow" if new_status == "PAUSED" else "red"
    return HTMLResponse(
        f'<span class="badge badge-{color}">{new_status}</span>',
        headers={"HX-Trigger": "statusChanged"},
    )


@router.post("/{campaign_id}/activate", response_class=HTMLResponse)
async def activate(request: Request, campaign_id: str):
    """Aktiviert eine Kampagne (HTMX-Endpunkt)."""
    try:
        initialize_api()
        activate_campaign(campaign_id)
        new_status = "ACTIVE"
    except Exception as e:
        new_status = "ERROR"

    color = "green" if new_status == "ACTIVE" else "red"
    return HTMLResponse(
        f'<span class="badge badge-{color}">{new_status}</span>',
        headers={"HX-Trigger": "statusChanged"},
    )


@router.get("/{campaign_id}/duplicate", response_class=HTMLResponse)
async def duplicate_form(request: Request, campaign_id: str):
    """Zeigt das Duplizierungs-Formular."""
    return templates.TemplateResponse(
        "duplicate_form.html",
        {"request": request, "campaign_id": campaign_id},
    )


@router.post("/{campaign_id}/duplicate")
async def duplicate(
    request: Request,
    campaign_id: str,
    new_name: Optional[str] = Form(None),
    new_budget: Optional[int] = Form(None),
    new_status: Optional[str] = Form("PAUSED"),
):
    """Dupliziert eine Kampagne und leitet zur neuen Kampagne weiter."""
    init_db()
    account = initialize_api()
    with get_session() as session:
        repo = CampaignRepository(session)
        new_id = duplicate_campaign(
            source_campaign_id=campaign_id,
            account=account,
            repo=repo,
            new_name=new_name or None,
            new_daily_budget=new_budget or None,
            new_status=new_status or "PAUSED",
        )

    return RedirectResponse(url=f"/campaigns/{new_id}", status_code=303)

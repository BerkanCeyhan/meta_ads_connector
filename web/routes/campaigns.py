from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pathlib import Path

from db.database import init_db, get_session
from db.repository import CampaignRepository
from meta_ads.auth import initialize_api
from meta_ads.status_checker import get_all_tracked_statuses, get_campaign_status, get_adsets_for_campaign

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).parent.parent / "templates"))


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    """Haupt-Dashboard: Übersicht aller Kampagnen."""
    init_db()
    with get_session() as session:
        repo = CampaignRepository(session)
        campaigns = repo.get_all_campaigns()
        campaign_ids = [c.meta_campaign_id for c in campaigns]

    # Live-Status von Meta API
    live_statuses = {}
    if campaign_ids:
        try:
            initialize_api()
            statuses = get_all_tracked_statuses(campaign_ids)
            live_statuses = {s["id"]: s for s in statuses}
        except Exception:
            pass  # Ohne API-Verbindung zeigen wir DB-Daten

    # Kampagnen mit Live-Daten anreichern
    campaign_data = []
    active_count = 0
    paused_count = 0

    for c in campaigns:
        live = live_statuses.get(c.meta_campaign_id, {})
        eff_status = live.get("effective_status", c.status or "UNKNOWN")
        if eff_status == "ACTIVE":
            active_count += 1
        elif eff_status == "PAUSED":
            paused_count += 1

        budget = ""
        if live.get("daily_budget"):
            budget = f"{int(live['daily_budget']) / 100:.2f} €/Tag"
        elif c.daily_budget:
            budget = f"{c.daily_budget / 100:.2f} €/Tag"

        campaign_data.append({
            "id": c.meta_campaign_id,
            "name": c.name,
            "status": eff_status,
            "objective": live.get("objective", c.objective or ""),
            "budget": budget,
            "created_at": c.created_at.strftime("%d.%m.%Y %H:%M") if c.created_at else "",
        })

    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "campaigns": campaign_data,
            "active_count": active_count,
            "paused_count": paused_count,
            "total_count": len(campaigns),
        },
    )


@router.get("/campaigns", response_class=HTMLResponse)
async def campaigns_list(request: Request):
    """Vollständige Kampagnenliste."""
    return await dashboard(request)


@router.get("/campaigns/{campaign_id}", response_class=HTMLResponse)
async def campaign_detail(request: Request, campaign_id: str):
    """Detail-Ansicht einer Kampagne mit Ad Sets und Ads."""
    init_db()

    # DB-Daten
    with get_session() as session:
        repo = CampaignRepository(session)
        campaign = repo.get_campaign_by_meta_id(campaign_id)
        adsets_db = repo.get_adsets_for_campaign(campaign_id) if campaign else []

    # Live-Status
    campaign_live = {}
    adsets_live = []
    try:
        initialize_api()
        campaign_live = get_campaign_status(campaign_id)
        adsets_live = get_adsets_for_campaign(campaign_id)
    except Exception:
        pass

    # Daten zusammenführen
    campaign_data = {
        "id": campaign_id,
        "name": campaign_live.get("name") or (campaign.name if campaign else campaign_id),
        "status": campaign_live.get("effective_status", campaign.status if campaign else "UNKNOWN"),
        "objective": campaign_live.get("objective", campaign.objective if campaign else ""),
        "daily_budget": (
            f"{int(campaign_live['daily_budget']) / 100:.2f} €"
            if campaign_live.get("daily_budget")
            else (f"{campaign.daily_budget / 100:.2f} €" if campaign and campaign.daily_budget else "—")
        ),
    }

    adsets_data = []
    for adset in adsets_live:
        db_adset = next((a for a in adsets_db if a.meta_adset_id == adset["id"]), None)
        adsets_data.append({
            "id": adset["id"],
            "name": adset.get("name", ""),
            "status": adset.get("effective_status", adset.get("status", "")),
            "optimization_goal": adset.get("optimization_goal", ""),
            "daily_budget": (
                f"{int(adset['daily_budget']) / 100:.2f} €"
                if adset.get("daily_budget")
                else "—"
            ),
            "ads": [],
        })

    return templates.TemplateResponse(
        "campaign_detail.html",
        {
            "request": request,
            "campaign": campaign_data,
            "adsets": adsets_data,
        },
    )

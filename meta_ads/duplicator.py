from facebook_business.adobjects.campaign import Campaign as FBCampaign
from facebook_business.adobjects.adset import AdSet as FBAdSet
from facebook_business.adobjects.adaccount import AdAccount
from facebook_business.exceptions import FacebookRequestError

from meta_ads.exceptions import DuplicationError
from meta_ads.campaign_manager import create_campaign, get_campaign_info
from meta_ads.adset_manager import create_adset
from meta_ads.status_checker import get_adsets_for_campaign, get_ads_for_adset
from utils.rollback import RollbackManager
from utils.retry import retry_with_backoff
from utils.logger import get_logger
from db.repository import CampaignRepository

logger = get_logger(__name__)


@retry_with_backoff(max_retries=3)
def duplicate_campaign(
    source_campaign_id: str,
    account: AdAccount,
    repo: CampaignRepository,
    new_name: str | None = None,
    new_daily_budget: int | None = None,
    new_status: str | None = None,
) -> str:
    """
    Dupliziert eine bestehende Kampagne inklusive aller Ad Sets und Ads.

    Verwendet die Meta API /copies-Methode wo möglich.
    Gibt neue campaign_id zurück.
    """
    overrides = {}
    if new_name:
        overrides["name"] = new_name
    if new_daily_budget:
        overrides["daily_budget"] = new_daily_budget
    if new_status:
        overrides["status"] = new_status

    try:
        source_campaign = FBCampaign(source_campaign_id)
        # Meta's eingebauter /copies Endpunkt
        result = source_campaign.create_copy(
            params={
                "campaign_id": source_campaign_id,
                "deep_copy": True,  # Ad Sets und Ads ebenfalls kopieren
                "status_option": new_status or "PAUSED",
            }
        )
        new_campaign_id = result["copied_campaign_id"]

        # Name und Budget nachträglich anpassen wenn nötig
        if new_name or new_daily_budget:
            update_params = {}
            if new_name:
                update_params["name"] = new_name
            if new_daily_budget:
                update_params["daily_budget"] = new_daily_budget

            campaign = FBCampaign(new_campaign_id)
            campaign.api_update(params=update_params)

        # In Datenbank speichern
        source_info = get_campaign_info(source_campaign_id)
        repo.save_campaign(
            meta_campaign_id=new_campaign_id,
            name=new_name or f"Kopie von {source_info.get('name', source_campaign_id)}",
            objective=source_info.get("objective"),
            status=new_status or "PAUSED",
            daily_budget=new_daily_budget or source_info.get("daily_budget"),
        )
        repo.save_duplicate(
            source_campaign_id=source_campaign_id,
            new_campaign_id=new_campaign_id,
            overrides=overrides,
        )

        logger.info(
            "Kampagne dupliziert",
            source_id=source_campaign_id,
            new_id=new_campaign_id,
            overrides=overrides,
        )
        return new_campaign_id

    except FacebookRequestError as e:
        # Falls /copies nicht verfügbar ist (ältere API-Versionen), manuell kopieren
        if e.http_status() == 400 and "copies" in str(e).lower():
            logger.warning(
                "Meta /copies Endpunkt nicht verfügbar, verwende manuelle Kopie",
                source_id=source_campaign_id,
            )
            return _manual_duplicate_campaign(
                source_campaign_id, account, repo, new_name, new_daily_budget, new_status
            )
        raise DuplicationError(
            f"Kampagne {source_campaign_id} konnte nicht dupliziert werden: {e.api_error_message()}"
        ) from e


def _manual_duplicate_campaign(
    source_campaign_id: str,
    account: AdAccount,
    repo: CampaignRepository,
    new_name: str | None,
    new_daily_budget: int | None,
    new_status: str | None,
) -> str:
    """
    Manuelle Kampagnen-Duplizierung als Fallback:
    Liest Quell-Kampagne, erstellt neue Objekte mit übergebenen Overrides.
    """
    from facebook_business.adobjects.campaign import Campaign as FBCampaign

    try:
        # Quell-Kampagne lesen
        source = FBCampaign(source_campaign_id)
        source_data = source.api_get(
            fields=[
                "name", "objective", "status", "special_ad_categories",
                "daily_budget", "lifetime_budget", "campaign_budget_optimization",
            ]
        )
    except FacebookRequestError as e:
        raise DuplicationError(
            f"Quell-Kampagne {source_campaign_id} konnte nicht gelesen werden: {e.api_error_message()}"
        ) from e

    with RollbackManager() as rb:
        # Neue Kampagne erstellen
        params = {
            "name": new_name or f"Kopie von {source_data.get('name')}",
            "objective": source_data.get("objective"),
            "status": new_status or "PAUSED",
            "special_ad_categories": source_data.get("special_ad_categories", []),
        }
        if new_daily_budget:
            params["daily_budget"] = new_daily_budget
        elif source_data.get("daily_budget"):
            params["daily_budget"] = source_data.get("daily_budget")

        new_campaign = account.create_campaign(params=params)
        new_campaign_id = new_campaign["id"]
        rb.track("campaign", new_campaign_id)

        # Ad Sets kopieren
        adsets = get_adsets_for_campaign(source_campaign_id)
        for adset_data in adsets:
            adset_id = adset_data["id"]
            source_adset = FBAdSet(adset_id)
            adset_full = source_adset.api_get(
                fields=[
                    "name", "optimization_goal", "billing_event",
                    "targeting", "daily_budget", "lifetime_budget",
                    "start_time", "end_time",
                ]
            )

            new_adset_params = {
                "name": dict(adset_full).get("name"),
                "campaign_id": new_campaign_id,
                "optimization_goal": dict(adset_full).get("optimization_goal"),
                "billing_event": dict(adset_full).get("billing_event"),
                "targeting": dict(adset_full).get("targeting", {}),
                "status": new_status or "PAUSED",
            }
            if dict(adset_full).get("daily_budget"):
                new_adset_params["daily_budget"] = dict(adset_full).get("daily_budget")

            new_adset = account.create_ad_set(params=new_adset_params)
            new_adset_id = new_adset["id"]
            rb.track("adset", new_adset_id)

        rb.commit()

        repo.save_campaign(
            meta_campaign_id=new_campaign_id,
            name=params["name"],
            status=new_status or "PAUSED",
        )
        repo.save_duplicate(
            source_campaign_id=source_campaign_id,
            new_campaign_id=new_campaign_id,
            overrides={"name": params["name"], "status": new_status},
        )

        logger.info("Kampagne manuell dupliziert", source_id=source_campaign_id, new_id=new_campaign_id)
        return new_campaign_id

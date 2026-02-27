from facebook_business.adobjects.campaign import Campaign as FBCampaign
from facebook_business.adobjects.adaccount import AdAccount
from facebook_business.exceptions import FacebookRequestError

from schemas.campaign_schema import Campaign
from meta_ads.exceptions import CampaignCreationError
from utils.retry import retry_with_backoff
from utils.logger import get_logger

logger = get_logger(__name__)


@retry_with_backoff(max_retries=3)
def create_campaign(account: AdAccount, campaign: Campaign) -> str:
    """
    Erstellt eine Kampagne via Meta API.
    Gibt campaign_id zurück.
    """
    params = {
        FBCampaign.Field.name: campaign.name,
        FBCampaign.Field.objective: campaign.objective.value,
        FBCampaign.Field.status: campaign.status,
        FBCampaign.Field.special_ad_categories: campaign.special_ad_categories,
    }

    if campaign.budget_optimization == "CAMPAIGN":
        # CBO: Budget auf Campaign-Ebene setzen.
        # "campaign_budget_optimization" ist seit API v19 deprecated —
        # Budget auf Campaign-Ebene aktiviert CBO automatisch.
        if campaign.daily_budget:
            params["daily_budget"] = campaign.daily_budget
        elif campaign.lifetime_budget:
            params["lifetime_budget"] = campaign.lifetime_budget
        # Bid Strategy für CBO auf Campaign-Ebene setzen
        params["bid_strategy"] = campaign.bid_strategy.value

    try:
        result = account.create_campaign(params=params)
        campaign_id = result["id"]
        logger.info("Kampagne erstellt", campaign_id=campaign_id, name=campaign.name)
        return campaign_id
    except FacebookRequestError as e:
        raise CampaignCreationError(
            f"Kampagne '{campaign.name}' konnte nicht erstellt werden: {e.api_error_message()}",
            api_error_code=e.api_error_code(),
        ) from e


@retry_with_backoff(max_retries=3)
def pause_campaign(campaign_id: str) -> bool:
    """Setzt den Kampagnen-Status auf PAUSED."""
    try:
        campaign = FBCampaign(campaign_id)
        campaign.api_update(params={FBCampaign.Field.status: "PAUSED"})
        logger.info("Kampagne pausiert", campaign_id=campaign_id)
        return True
    except FacebookRequestError as e:
        raise CampaignCreationError(
            f"Kampagne {campaign_id} konnte nicht pausiert werden: {e.api_error_message()}",
            api_error_code=e.api_error_code(),
        ) from e


@retry_with_backoff(max_retries=3)
def activate_campaign(campaign_id: str) -> bool:
    """Setzt den Kampagnen-Status auf ACTIVE."""
    try:
        campaign = FBCampaign(campaign_id)
        campaign.api_update(params={FBCampaign.Field.status: "ACTIVE"})
        logger.info("Kampagne aktiviert", campaign_id=campaign_id)
        return True
    except FacebookRequestError as e:
        raise CampaignCreationError(
            f"Kampagne {campaign_id} konnte nicht aktiviert werden: {e.api_error_message()}",
            api_error_code=e.api_error_code(),
        ) from e


@retry_with_backoff(max_retries=3)
def update_campaign_budget(campaign_id: str, daily_budget: int | None = None, lifetime_budget: int | None = None) -> bool:
    """Aktualisiert das Budget einer bestehenden Kampagne. Budget in Cent."""
    if not daily_budget and not lifetime_budget:
        raise ValueError("daily_budget oder lifetime_budget muss angegeben werden.")

    params = {}
    if daily_budget:
        params[FBCampaign.Field.daily_budget] = daily_budget
    if lifetime_budget:
        params[FBCampaign.Field.lifetime_budget] = lifetime_budget

    try:
        campaign = FBCampaign(campaign_id)
        campaign.api_update(params=params)
        logger.info(
            "Kampagnen-Budget aktualisiert",
            campaign_id=campaign_id,
            daily_budget=daily_budget,
            lifetime_budget=lifetime_budget,
        )
        return True
    except FacebookRequestError as e:
        raise CampaignCreationError(
            f"Budget von Kampagne {campaign_id} konnte nicht geändert werden: {e.api_error_message()}",
            api_error_code=e.api_error_code(),
        ) from e


@retry_with_backoff(max_retries=3)
def get_campaign_info(campaign_id: str) -> dict:
    """Ruft aktuelle Kampagnen-Infos von der Meta API ab."""
    try:
        campaign = FBCampaign(campaign_id)
        result = campaign.api_get(
            fields=[
                "id",
                "name",
                "status",
                "effective_status",
                "objective",
                "daily_budget",
                "lifetime_budget",
                "spend_cap",
            ]
        )
        return dict(result)
    except FacebookRequestError as e:
        raise CampaignCreationError(
            f"Kampagnen-Info für {campaign_id} konnte nicht abgerufen werden: {e.api_error_message()}",
            api_error_code=e.api_error_code(),
        ) from e

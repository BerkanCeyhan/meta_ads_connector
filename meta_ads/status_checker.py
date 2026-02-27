from facebook_business.adobjects.campaign import Campaign as FBCampaign
from facebook_business.adobjects.adaccount import AdAccount
from facebook_business.exceptions import FacebookRequestError

from meta_ads.exceptions import MetaAdsError
from utils.retry import retry_with_backoff
from utils.logger import get_logger

logger = get_logger(__name__)

CAMPAIGN_FIELDS = [
    "id",
    "name",
    "status",
    "effective_status",
    "objective",
    "daily_budget",
    "lifetime_budget",
    "spend_cap",
]

ADSET_FIELDS = [
    "id",
    "name",
    "status",
    "effective_status",
    "daily_budget",
    "optimization_goal",
]

AD_FIELDS = [
    "id",
    "name",
    "status",
    "effective_status",
    "creative",
]


@retry_with_backoff(max_retries=3)
def get_campaign_status(campaign_id: str) -> dict:
    """Ruft den Live-Status einer einzelnen Kampagne von der Meta API ab."""
    try:
        campaign = FBCampaign(campaign_id)
        result = campaign.api_get(fields=CAMPAIGN_FIELDS)
        data = dict(result)
        # Budget in Euro umrechnen für Anzeige
        if data.get("daily_budget"):
            data["daily_budget_eur"] = int(data["daily_budget"]) / 100
        if data.get("lifetime_budget"):
            data["lifetime_budget_eur"] = int(data["lifetime_budget"]) / 100
        return data
    except FacebookRequestError as e:
        if e.http_status() == 404:
            return {"id": campaign_id, "status": "NOT_FOUND", "effective_status": "NOT_FOUND"}
        raise MetaAdsError(
            f"Status für Kampagne {campaign_id} konnte nicht abgerufen werden: {e.api_error_message()}"
        ) from e


def get_all_tracked_statuses(campaign_ids: list[str]) -> list[dict]:
    """
    Ruft den Status mehrerer Kampagnen ab.
    Verarbeitet bis zu 50 IDs auf einmal (Meta API-Limit für Batch-Requests).
    """
    if not campaign_ids:
        return []

    results = []
    # In Batches von 50 aufteilen
    batch_size = 50
    for i in range(0, len(campaign_ids), batch_size):
        batch = campaign_ids[i : i + batch_size]
        for campaign_id in batch:
            try:
                status = get_campaign_status(campaign_id)
                results.append(status)
            except Exception as e:
                logger.warning(
                    "Konnte Status nicht abrufen",
                    campaign_id=campaign_id,
                    error=str(e),
                )
                results.append({"id": campaign_id, "status": "ERROR", "error": str(e)})

    return results


@retry_with_backoff(max_retries=3)
def get_campaign_insights(campaign_id: str, date_preset: str = "today") -> dict:
    """
    Ruft Insights (Spend, Impressionen, Klicks) für eine Kampagne ab.
    date_preset: today | yesterday | last_7d | last_30d | last_month | this_month
    """
    try:
        campaign = FBCampaign(campaign_id)
        insights = campaign.get_insights(
            fields=["spend", "impressions", "clicks", "reach", "ctr", "cpm", "cpp"],
            params={"date_preset": date_preset},
        )
        if insights:
            return dict(insights[0])
        return {"spend": "0", "impressions": "0", "clicks": "0"}
    except FacebookRequestError as e:
        logger.warning(
            "Insights nicht verfügbar",
            campaign_id=campaign_id,
            error=str(e),
        )
        return {"spend": "N/A", "impressions": "N/A", "clicks": "N/A"}


@retry_with_backoff(max_retries=3)
def get_adsets_for_campaign(campaign_id: str) -> list[dict]:
    """Ruft alle Ad Sets einer Kampagne von der Meta API ab."""
    try:
        campaign = FBCampaign(campaign_id)
        adsets = campaign.get_ad_sets(fields=ADSET_FIELDS)
        return [dict(a) for a in adsets]
    except FacebookRequestError as e:
        raise MetaAdsError(
            f"Ad Sets für Kampagne {campaign_id} konnten nicht abgerufen werden: {e.api_error_message()}"
        ) from e


@retry_with_backoff(max_retries=3)
def get_ads_for_adset(adset_id: str) -> list[dict]:
    """Ruft alle Ads eines Ad Sets von der Meta API ab."""
    from facebook_business.adobjects.adset import AdSet as FBAdSet
    try:
        adset = FBAdSet(adset_id)
        ads = adset.get_ads(fields=AD_FIELDS)
        return [dict(a) for a in ads]
    except FacebookRequestError as e:
        raise MetaAdsError(
            f"Ads für Ad Set {adset_id} konnten nicht abgerufen werden: {e.api_error_message()}"
        ) from e

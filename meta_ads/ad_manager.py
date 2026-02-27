from facebook_business.adobjects.ad import Ad as FBAd
from facebook_business.adobjects.adaccount import AdAccount
from facebook_business.exceptions import FacebookRequestError

from schemas.campaign_schema import Ad
from meta_ads.exceptions import AdCreationError
from utils.retry import retry_with_backoff
from utils.logger import get_logger

logger = get_logger(__name__)


@retry_with_backoff(max_retries=3)
def create_ad(account: AdAccount, adset_id: str, creative_id: str, ad: Ad) -> str:
    """
    Erstellt das finale Ad-Objekt, das Ad Set und Creative verknüpft.
    Gibt ad_id zurück.
    """
    params = {
        FBAd.Field.name: ad.name,
        FBAd.Field.adset_id: adset_id,
        FBAd.Field.creative: {"creative_id": creative_id},
        FBAd.Field.status: ad.status,
    }

    try:
        result = account.create_ad(params=params)
        ad_id = result["id"]
        logger.info("Ad erstellt", ad_id=ad_id, name=ad.name, adset_id=adset_id)
        return ad_id
    except FacebookRequestError as e:
        raise AdCreationError(
            f"Ad '{ad.name}' konnte nicht erstellt werden: {e.api_error_message()}",
            api_error_code=e.api_error_code(),
        ) from e


@retry_with_backoff(max_retries=3)
def pause_ad(ad_id: str) -> bool:
    """Setzt den Ad-Status auf PAUSED."""
    try:
        ad = FBAd(ad_id)
        ad.api_update(params={FBAd.Field.status: "PAUSED"})
        logger.info("Ad pausiert", ad_id=ad_id)
        return True
    except FacebookRequestError as e:
        raise AdCreationError(
            f"Ad {ad_id} konnte nicht pausiert werden: {e.api_error_message()}",
            api_error_code=e.api_error_code(),
        ) from e


@retry_with_backoff(max_retries=3)
def activate_ad(ad_id: str) -> bool:
    """Setzt den Ad-Status auf ACTIVE."""
    try:
        ad = FBAd(ad_id)
        ad.api_update(params={FBAd.Field.status: "ACTIVE"})
        logger.info("Ad aktiviert", ad_id=ad_id)
        return True
    except FacebookRequestError as e:
        raise AdCreationError(
            f"Ad {ad_id} konnte nicht aktiviert werden: {e.api_error_message()}",
            api_error_code=e.api_error_code(),
        ) from e

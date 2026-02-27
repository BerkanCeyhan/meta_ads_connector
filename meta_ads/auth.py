from facebook_business.api import FacebookAdsApi
from facebook_business.adobjects.adaccount import AdAccount
from facebook_business.exceptions import FacebookRequestError

from config.settings import settings
from meta_ads.exceptions import AuthError
from utils.logger import get_logger

logger = get_logger(__name__)


def initialize_api() -> AdAccount:
    """Initialisiert das Meta SDK und gibt ein AdAccount-Objekt zurück."""
    FacebookAdsApi.init(
        app_id=settings.META_APP_ID,
        app_secret=settings.META_APP_SECRET,
        access_token=settings.META_ACCESS_TOKEN,
        api_version=settings.META_API_VERSION,
    )
    account = AdAccount(settings.META_AD_ACCOUNT_ID)
    logger.info("Meta API initialisiert", account_id=settings.META_AD_ACCOUNT_ID)
    return account


def validate_token(account: AdAccount) -> dict:
    """
    Prüft ob der Access Token gültig ist und das Ad Account erreichbar ist.
    Gibt Account-Infos zurück oder wirft AuthError.
    """
    try:
        account_info = account.api_get(
            fields=["id", "name", "account_status", "currency", "timezone_name"]
        )
        status_code = account_info.get("account_status")
        status_map = {
            1: "ACTIVE",
            2: "DISABLED",
            3: "UNSETTLED",
            7: "PENDING_RISK_REVIEW",
            8: "PENDING_SETTLEMENT",
            9: "IN_GRACE_PERIOD",
            100: "PENDING_CLOSURE",
            101: "CLOSED",
            201: "ANY_ACTIVE",
            202: "ANY_CLOSED",
        }
        logger.info(
            "Token validiert",
            account_name=account_info.get("name"),
            account_status=status_map.get(status_code, f"UNKNOWN({status_code})"),
        )
        return {
            "valid": True,
            "account_id": account_info.get("id"),
            "account_name": account_info.get("name"),
            "account_status": status_map.get(status_code, "UNKNOWN"),
            "currency": account_info.get("currency"),
            "timezone": account_info.get("timezone_name"),
        }
    except FacebookRequestError as e:
        if e.http_status() == 401 or e.api_error_code() in (190, 102, 104):
            raise AuthError(
                f"Access Token ungültig oder abgelaufen. "
                f"Bitte generiere einen neuen Token. (Code: {e.api_error_code()})"
            ) from e
        if e.http_status() == 403:
            raise AuthError(
                f"Keine Berechtigung für Ad Account {settings.META_AD_ACCOUNT_ID}. "
                f"Prüfe ob der Token 'ads_management' Berechtigung hat."
            ) from e
        raise AuthError(f"API-Fehler bei Token-Validierung: {e}") from e

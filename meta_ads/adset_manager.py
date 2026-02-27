from facebook_business.adobjects.adset import AdSet as FBAdSet
from facebook_business.adobjects.adaccount import AdAccount
from facebook_business.exceptions import FacebookRequestError

from schemas.campaign_schema import AdSet, Targeting
from meta_ads.exceptions import AdSetCreationError
from utils.retry import retry_with_backoff
from utils.logger import get_logger

logger = get_logger(__name__)


def build_targeting_spec(targeting: Targeting) -> dict:
    """
    Konvertiert das Targeting-Pydantic-Modell in ein Meta API targeting_spec-Dict.
    Unterstützt manuelles Targeting und Advantage+ Audience.
    """
    spec: dict = {}

    if targeting.advantage_plus:
        # Advantage+ Audience: targeting_automation wird als top-level Ad Set Parameter gesetzt,
        # NICHT hier im targeting dict — das passiert in create_adset().

        # Geo optional — wenn angegeben, dient sie Meta als Vorschlag
        if targeting.geo_locations and (
            targeting.geo_locations.countries
            or targeting.geo_locations.cities
            or targeting.geo_locations.regions
        ):
            spec["geo_locations"] = _build_geo(targeting.geo_locations)

        # Alter, Geschlecht, Interessen als optionale Vorschläge (Meta kann drüber hinaus)
        if targeting.age_min != 18 or targeting.age_max != 65:
            spec["age_min"] = targeting.age_min
            spec["age_max"] = targeting.age_max
        if set(targeting.genders) != {1, 2}:
            spec["genders"] = targeting.genders
        if targeting.interests:
            spec["interests"] = [{"id": i.id, "name": i.name} for i in targeting.interests]
        if targeting.custom_audiences:
            spec["custom_audiences"] = targeting.custom_audiences
        if targeting.excluded_custom_audiences:
            spec["excluded_custom_audiences"] = targeting.excluded_custom_audiences
        # Kein Placements-Eintrag → Meta wählt automatisch (Advantage+ Placements)

    else:
        # Manuelles Targeting
        spec["geo_locations"] = _build_geo(targeting.geo_locations)
        spec["age_min"] = targeting.age_min
        spec["age_max"] = targeting.age_max

        if set(targeting.genders) != {1, 2}:
            spec["genders"] = targeting.genders
        if targeting.interests:
            spec["interests"] = [{"id": i.id, "name": i.name} for i in targeting.interests]
        if targeting.custom_audiences:
            spec["custom_audiences"] = targeting.custom_audiences
        if targeting.excluded_custom_audiences:
            spec["excluded_custom_audiences"] = targeting.excluded_custom_audiences

        if targeting.placements:
            placements = targeting.placements
            if placements.publisher_platforms:
                spec["publisher_platforms"] = placements.publisher_platforms
            if placements.facebook_positions:
                spec["facebook_positions"] = placements.facebook_positions
            if placements.instagram_positions:
                spec["instagram_positions"] = placements.instagram_positions
            if placements.audience_network_positions:
                spec["audience_network_positions"] = placements.audience_network_positions
            if placements.messenger_positions:
                spec["messenger_positions"] = placements.messenger_positions

    return spec


def _build_geo(geo_locations) -> dict:
    """GeoLocations-Objekt → API-Dict."""
    geo = {}
    if geo_locations.countries:
        geo["countries"] = geo_locations.countries
    if geo_locations.cities:
        geo["cities"] = [
            {"key": c.key, "radius": c.radius, "distance_unit": c.distance_unit}
            for c in geo_locations.cities
        ]
    if geo_locations.regions:
        geo["regions"] = geo_locations.regions
    return geo


@retry_with_backoff(max_retries=3)
def create_adset(account: AdAccount, campaign_id: str, adset: AdSet) -> str:
    """
    Erstellt ein Ad Set via Meta API.
    Gibt adset_id zurück.
    """
    targeting_spec = build_targeting_spec(adset.targeting)

    params = {
        FBAdSet.Field.name: adset.name,
        FBAdSet.Field.campaign_id: campaign_id,
        FBAdSet.Field.optimization_goal: adset.optimization_goal.value,
        FBAdSet.Field.billing_event: adset.billing_event.value,
        FBAdSet.Field.targeting: targeting_spec,
        FBAdSet.Field.status: adset.status,
        "bid_strategy": adset.bid_strategy.value,
    }

    if adset.bid_amount:
        params["bid_amount"] = adset.bid_amount

    # Advantage+ Audience: targeting_automation ist ein top-level Ad Set Feld,
    # nicht Teil des targeting-Dicts.
    if adset.targeting.advantage_plus:
        params["targeting_automation"] = {"advantage_audience": 1}

    # promoted_object: Pflicht bei OFFSITE_CONVERSIONS (Pixel + Conversion-Event)
    if adset.promoted_object:
        po = {}
        if adset.promoted_object.pixel_id:
            po["pixel_id"] = adset.promoted_object.pixel_id
        if adset.promoted_object.custom_event_type:
            po["custom_event_type"] = adset.promoted_object.custom_event_type
        if adset.promoted_object.application_id:
            po["application_id"] = adset.promoted_object.application_id
        if adset.promoted_object.object_store_url:
            po["object_store_url"] = adset.promoted_object.object_store_url
        if po:
            params["promoted_object"] = po

    if adset.daily_budget:
        params[FBAdSet.Field.daily_budget] = adset.daily_budget
    if adset.lifetime_budget:
        params[FBAdSet.Field.lifetime_budget] = adset.lifetime_budget
    if adset.start_time:
        params[FBAdSet.Field.start_time] = adset.start_time
    if adset.end_time:
        params[FBAdSet.Field.end_time] = adset.end_time

    logger.debug("Ad Set params", params=params)

    try:
        result = account.create_ad_set(params=params)
        adset_id = result["id"]
        logger.info("Ad Set erstellt", adset_id=adset_id, name=adset.name, campaign_id=campaign_id)
        return adset_id
    except FacebookRequestError as e:
        logger.error(
            "Meta API Fehler (Ad Set)",
            code=e.api_error_code(),
            subcode=e.api_error_subcode(),
            type=e.api_error_type(),
            message=e.api_error_message(),
            body=e.body(),
        )
        raise AdSetCreationError(
            f"Ad Set '{adset.name}' konnte nicht erstellt werden: {e.api_error_message()}",
            api_error_code=e.api_error_code(),
        ) from e


@retry_with_backoff(max_retries=3)
def pause_adset(adset_id: str) -> bool:
    """Setzt den Ad Set-Status auf PAUSED."""
    try:
        adset = FBAdSet(adset_id)
        adset.api_update(params={FBAdSet.Field.status: "PAUSED"})
        logger.info("Ad Set pausiert", adset_id=adset_id)
        return True
    except FacebookRequestError as e:
        raise AdSetCreationError(
            f"Ad Set {adset_id} konnte nicht pausiert werden: {e.api_error_message()}",
            api_error_code=e.api_error_code(),
        ) from e


@retry_with_backoff(max_retries=3)
def activate_adset(adset_id: str) -> bool:
    """Setzt den Ad Set-Status auf ACTIVE."""
    try:
        adset = FBAdSet(adset_id)
        adset.api_update(params={FBAdSet.Field.status: "ACTIVE"})
        logger.info("Ad Set aktiviert", adset_id=adset_id)
        return True
    except FacebookRequestError as e:
        raise AdSetCreationError(
            f"Ad Set {adset_id} konnte nicht aktiviert werden: {e.api_error_message()}",
            api_error_code=e.api_error_code(),
        ) from e

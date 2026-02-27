from pathlib import Path

from facebook_business.adobjects.adaccount import AdAccount

from schemas.campaign_schema import CampaignDefinition
from meta_ads.campaign_manager import create_campaign
from meta_ads.adset_manager import create_adset, build_targeting_spec
from meta_ads.creative_manager import upload_image, upload_video, create_ad_creative
from meta_ads.ad_manager import create_ad
from utils.rollback import RollbackManager
from utils.logger import get_logger
from db.repository import CampaignRepository

logger = get_logger(__name__)


def upload_campaign(
    definition: CampaignDefinition,
    account: AdAccount,
    repo: CampaignRepository,
    yaml_path: str | None = None,
    base_dir: Path | None = None,
) -> dict:
    """
    Orchestriert den vollständigen Upload einer CampaignDefinition:
    Campaign → Ad Sets → Creatives → Ads

    Verwendet RollbackManager: Bei einem Fehler werden alle erstellten
    Ressourcen automatisch gelöscht.

    Gibt zurück:
    {
        "campaign_id": str,
        "ad_set_ids": [str, ...],
        "ad_ids": [str, ...],
        "creative_ids": [str, ...]
    }
    """
    if base_dir is None and yaml_path:
        base_dir = Path(yaml_path).parent
    elif base_dir is None:
        base_dir = Path(".")

    run = repo.start_run(yaml_path or "")
    result = {
        "campaign_id": None,
        "ad_set_ids": [],
        "ad_ids": [],
        "creative_ids": [],
    }

    with RollbackManager() as rb:
        try:
            # 1. Kampagne erstellen
            logger.info("Erstelle Kampagne", name=definition.campaign.name)
            campaign_id = create_campaign(account, definition.campaign)
            rb.track("campaign", campaign_id)
            result["campaign_id"] = campaign_id

            repo.save_campaign(
                meta_campaign_id=campaign_id,
                name=definition.campaign.name,
                run_id=run.id,
                objective=definition.campaign.objective.value,
                status=definition.campaign.status,
                daily_budget=definition.campaign.daily_budget,
                lifetime_budget=definition.campaign.lifetime_budget,
                yaml_path=yaml_path,
            )

            # 2. Ad Sets und Ads
            for adset_def in definition.ad_sets:
                logger.info("Erstelle Ad Set", name=adset_def.name)
                adset_id = create_adset(account, campaign_id, adset_def)
                rb.track("adset", adset_id)
                result["ad_set_ids"].append(adset_id)

                targeting_json = build_targeting_spec(adset_def.targeting)
                repo.save_adset(
                    meta_adset_id=adset_id,
                    meta_campaign_id=campaign_id,
                    name=adset_def.name,
                    status=adset_def.status,
                    daily_budget=adset_def.daily_budget,
                    targeting_json=targeting_json,
                )

                for ad_def in adset_def.ads:
                    creative = ad_def.creative

                    # Asset hochladen
                    if creative.type == "image":
                        asset_path = base_dir / creative.image_path
                        logger.info("Lade Bild hoch", path=str(asset_path))
                        asset_id = upload_image(account, asset_path)
                    else:
                        asset_path = base_dir / creative.video_path
                        thumb = (base_dir / creative.thumbnail_path) if creative.thumbnail_path else None
                        logger.info("Lade Video hoch", path=str(asset_path))
                        asset_id = upload_video(account, asset_path, thumbnail_path=thumb)

                    # Creative erstellen
                    logger.info("Erstelle Creative", ad_name=ad_def.name)
                    creative_id = create_ad_creative(account, creative, asset_id)
                    rb.track("creative", creative_id)
                    result["creative_ids"].append(creative_id)

                    # Ad erstellen
                    logger.info("Erstelle Ad", name=ad_def.name)
                    ad_id = create_ad(account, adset_id, creative_id, ad_def)
                    rb.track("ad", ad_id)
                    result["ad_ids"].append(ad_id)

                    repo.save_ad(
                        meta_ad_id=ad_id,
                        meta_adset_id=adset_id,
                        name=ad_def.name,
                        status=ad_def.status,
                        meta_creative_id=creative_id,
                        creative_type=creative.type,
                        asset_path=str(asset_path),
                    )

            # Erfolgreich — RollbackManager nicht auslösen
            rb.commit()
            repo.complete_run(run.id, status="SUCCESS")

            logger.info(
                "Upload erfolgreich",
                campaign_id=campaign_id,
                ad_sets=len(result["ad_set_ids"]),
                ads=len(result["ad_ids"]),
            )
            return result

        except Exception as e:
            # RollbackManager wird durch __exit__ automatisch ausgelöst
            repo.complete_run(run.id, status="ROLLED_BACK", error_msg=str(e))
            raise

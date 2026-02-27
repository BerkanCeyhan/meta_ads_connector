from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from db.models import (
    DuplicateRecord,
    TrackedAd,
    TrackedAdSet,
    TrackedCampaign,
    UploadRun,
)
from utils.logger import get_logger

logger = get_logger(__name__)


class CampaignRepository:
    """Data Access Layer für alle Meta Ads Tracking-Operationen."""

    def __init__(self, session: Session):
        self.session = session

    # --- Upload Runs ---

    def start_run(self, yaml_path: str) -> UploadRun:
        run = UploadRun(yaml_path=yaml_path, status="IN_PROGRESS")
        self.session.add(run)
        self.session.flush()  # ID generieren
        logger.debug("Upload-Run gestartet", run_id=run.id, yaml_path=yaml_path)
        return run

    def complete_run(self, run_id: int, status: str, error_msg: str | None = None) -> None:
        run = self.session.get(UploadRun, run_id)
        if run:
            run.status = status
            run.completed_at = datetime.utcnow()
            run.error_msg = error_msg
            self.session.flush()

    # --- Campaigns ---

    def save_campaign(
        self,
        meta_campaign_id: str,
        name: str,
        run_id: int | None = None,
        objective: str | None = None,
        status: str | None = None,
        daily_budget: int | None = None,
        lifetime_budget: int | None = None,
        yaml_path: str | None = None,
    ) -> TrackedCampaign:
        campaign = TrackedCampaign(
            run_id=run_id,
            meta_campaign_id=meta_campaign_id,
            name=name,
            objective=objective,
            status=status,
            daily_budget=daily_budget,
            lifetime_budget=lifetime_budget,
            yaml_path=yaml_path,
        )
        self.session.add(campaign)
        self.session.flush()
        logger.debug("Kampagne gespeichert", meta_id=meta_campaign_id, name=name)
        return campaign

    def get_campaign_by_meta_id(self, meta_campaign_id: str) -> TrackedCampaign | None:
        return (
            self.session.query(TrackedCampaign)
            .filter(TrackedCampaign.meta_campaign_id == meta_campaign_id)
            .first()
        )

    def get_all_campaigns(self) -> list[TrackedCampaign]:
        return (
            self.session.query(TrackedCampaign)
            .order_by(TrackedCampaign.created_at.desc())
            .all()
        )

    def get_all_campaign_meta_ids(self) -> list[str]:
        rows = self.session.query(TrackedCampaign.meta_campaign_id).all()
        return [r[0] for r in rows]

    def update_campaign_status(self, meta_campaign_id: str, status: str) -> None:
        campaign = self.get_campaign_by_meta_id(meta_campaign_id)
        if campaign:
            campaign.status = status
            campaign.last_synced_at = datetime.utcnow()
            self.session.flush()

    def bulk_update_statuses(self, status_map: dict[str, str]) -> None:
        """Aktualisiert Status mehrerer Kampagnen auf einmal."""
        for meta_id, status in status_map.items():
            self.update_campaign_status(meta_id, status)

    # --- Ad Sets ---

    def save_adset(
        self,
        meta_adset_id: str,
        meta_campaign_id: str,
        name: str,
        status: str | None = None,
        daily_budget: int | None = None,
        targeting_json: dict | None = None,
    ) -> TrackedAdSet:
        adset = TrackedAdSet(
            meta_adset_id=meta_adset_id,
            meta_campaign_id=meta_campaign_id,
            name=name,
            status=status,
            daily_budget=daily_budget,
            targeting_json=targeting_json,
        )
        self.session.add(adset)
        self.session.flush()
        logger.debug("Ad Set gespeichert", meta_id=meta_adset_id, name=name)
        return adset

    def get_adsets_for_campaign(self, meta_campaign_id: str) -> list[TrackedAdSet]:
        return (
            self.session.query(TrackedAdSet)
            .filter(TrackedAdSet.meta_campaign_id == meta_campaign_id)
            .all()
        )

    # --- Ads ---

    def save_ad(
        self,
        meta_ad_id: str,
        meta_adset_id: str,
        name: str,
        status: str | None = None,
        meta_creative_id: str | None = None,
        creative_type: str | None = None,
        asset_path: str | None = None,
    ) -> TrackedAd:
        ad = TrackedAd(
            meta_ad_id=meta_ad_id,
            meta_adset_id=meta_adset_id,
            name=name,
            status=status,
            meta_creative_id=meta_creative_id,
            creative_type=creative_type,
            asset_path=asset_path,
        )
        self.session.add(ad)
        self.session.flush()
        logger.debug("Ad gespeichert", meta_id=meta_ad_id, name=name)
        return ad

    def get_ads_for_adset(self, meta_adset_id: str) -> list[TrackedAd]:
        return (
            self.session.query(TrackedAd)
            .filter(TrackedAd.meta_adset_id == meta_adset_id)
            .all()
        )

    # --- Duplicates ---

    def save_duplicate(
        self,
        source_campaign_id: str,
        new_campaign_id: str,
        overrides: dict | None = None,
    ) -> DuplicateRecord:
        record = DuplicateRecord(
            source_campaign_id=source_campaign_id,
            new_campaign_id=new_campaign_id,
            overrides_json=overrides or {},
        )
        self.session.add(record)
        self.session.flush()
        return record

    # --- Upload Runs ---

    def get_all_runs(self) -> list[UploadRun]:
        return (
            self.session.query(UploadRun)
            .order_by(UploadRun.started_at.desc())
            .all()
        )

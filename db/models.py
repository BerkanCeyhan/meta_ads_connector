from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class UploadRun(Base):
    """Repräsentiert einen einzelnen `python main.py upload`-Aufruf."""

    __tablename__ = "upload_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    yaml_path = Column(String, nullable=False)
    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)
    status = Column(String, default="IN_PROGRESS", nullable=False)
    # IN_PROGRESS | SUCCESS | FAILED | ROLLED_BACK
    error_msg = Column(String, nullable=True)

    campaigns = relationship("TrackedCampaign", back_populates="run")


class TrackedCampaign(Base):
    """Eine Kampagne die von diesem Tool erstellt wurde."""

    __tablename__ = "tracked_campaigns"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(Integer, ForeignKey("upload_runs.id"), nullable=True)
    meta_campaign_id = Column(String, nullable=False, unique=True, index=True)
    name = Column(String, nullable=False)
    objective = Column(String, nullable=True)
    status = Column(String, nullable=True)
    daily_budget = Column(Integer, nullable=True)     # In Cent
    lifetime_budget = Column(Integer, nullable=True)  # In Cent
    yaml_path = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    last_synced_at = Column(DateTime, nullable=True)

    run = relationship("UploadRun", back_populates="campaigns")
    ad_sets = relationship("TrackedAdSet", back_populates="campaign", cascade="all, delete-orphan")


class TrackedAdSet(Base):
    """Ein Ad Set das von diesem Tool erstellt wurde."""

    __tablename__ = "tracked_adsets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    meta_adset_id = Column(String, nullable=False, unique=True, index=True)
    meta_campaign_id = Column(String, ForeignKey("tracked_campaigns.meta_campaign_id"), nullable=False)
    name = Column(String, nullable=False)
    status = Column(String, nullable=True)
    daily_budget = Column(Integer, nullable=True)
    targeting_json = Column(JSON, nullable=True)  # Vollständige Targeting-Spec für Referenz
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    campaign = relationship("TrackedCampaign", back_populates="ad_sets")
    ads = relationship("TrackedAd", back_populates="ad_set", cascade="all, delete-orphan")


class TrackedAd(Base):
    """Ein Ad das von diesem Tool erstellt wurde."""

    __tablename__ = "tracked_ads"

    id = Column(Integer, primary_key=True, autoincrement=True)
    meta_ad_id = Column(String, nullable=False, unique=True, index=True)
    meta_adset_id = Column(String, ForeignKey("tracked_adsets.meta_adset_id"), nullable=False)
    meta_creative_id = Column(String, nullable=True)
    name = Column(String, nullable=False)
    status = Column(String, nullable=True)
    creative_type = Column(String, nullable=True)   # "image" | "video"
    asset_path = Column(String, nullable=True)      # Lokaler Dateipfad
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    ad_set = relationship("TrackedAdSet", back_populates="ads")


class DuplicateRecord(Base):
    """Audit-Trail für alle Kampagnen-Duplikate."""

    __tablename__ = "duplicate_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source_campaign_id = Column(String, nullable=False, index=True)
    new_campaign_id = Column(String, nullable=False, index=True)
    overrides_json = Column(JSON, nullable=True)  # Was wurde geändert: name, budget, status
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

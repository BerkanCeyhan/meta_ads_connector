from __future__ import annotations

from typing import Literal, Optional
from enum import Enum

from pydantic import BaseModel, Field, field_validator, model_validator


class CampaignObjective(str, Enum):
    OUTCOME_SALES = "OUTCOME_SALES"
    OUTCOME_LEADS = "OUTCOME_LEADS"
    OUTCOME_TRAFFIC = "OUTCOME_TRAFFIC"
    OUTCOME_AWARENESS = "OUTCOME_AWARENESS"
    OUTCOME_ENGAGEMENT = "OUTCOME_ENGAGEMENT"
    OUTCOME_APP_PROMOTION = "OUTCOME_APP_PROMOTION"


class CTAType(str, Enum):
    SHOP_NOW = "SHOP_NOW"
    LEARN_MORE = "LEARN_MORE"
    SIGN_UP = "SIGN_UP"
    DOWNLOAD = "DOWNLOAD"
    CONTACT_US = "CONTACT_US"
    BOOK_TRAVEL = "BOOK_TRAVEL"
    APPLY_NOW = "APPLY_NOW"
    GET_QUOTE = "GET_QUOTE"
    SUBSCRIBE = "SUBSCRIBE"
    WATCH_MORE = "WATCH_MORE"
    CALL_NOW = "CALL_NOW"


class OptimizationGoal(str, Enum):
    LINK_CLICKS = "LINK_CLICKS"
    LANDING_PAGE_VIEWS = "LANDING_PAGE_VIEWS"
    IMPRESSIONS = "IMPRESSIONS"
    REACH = "REACH"
    OFFSITE_CONVERSIONS = "OFFSITE_CONVERSIONS"
    APP_INSTALLS = "APP_INSTALLS"
    LEAD_GENERATION = "LEAD_GENERATION"
    QUALITY_LEAD = "QUALITY_LEAD"
    THRUPLAY = "THRUPLAY"
    VALUE = "VALUE"
    ENGAGED_USERS = "ENGAGED_USERS"
    POST_ENGAGEMENT = "POST_ENGAGEMENT"


class BillingEvent(str, Enum):
    IMPRESSIONS = "IMPRESSIONS"
    LINK_CLICKS = "LINK_CLICKS"
    THRUPLAY = "THRUPLAY"


class BidStrategy(str, Enum):
    LOWEST_COST_WITHOUT_CAP = "LOWEST_COST_WITHOUT_CAP"
    LOWEST_COST_WITH_BID_CAP = "LOWEST_COST_WITH_BID_CAP"
    COST_CAP = "COST_CAP"


# --- Geo Locations ---


class City(BaseModel):
    key: str
    radius: int = 25
    distance_unit: Literal["mile", "kilometer"] = "kilometer"


class GeoLocations(BaseModel):
    countries: list[str] = Field(default_factory=list)
    cities: list[City] = Field(default_factory=list)
    regions: list[dict] = Field(default_factory=list)


# --- Interests ---


class Interest(BaseModel):
    id: str
    name: str = ""  # Human-readable Label, wird von API ignoriert


# --- Placements ---


class Placements(BaseModel):
    publisher_platforms: list[str] = Field(default_factory=lambda: ["facebook", "instagram"])
    facebook_positions: list[str] = Field(default_factory=list)
    instagram_positions: list[str] = Field(default_factory=list)
    audience_network_positions: list[str] = Field(default_factory=list)
    messenger_positions: list[str] = Field(default_factory=list)


# --- Targeting ---


class Targeting(BaseModel):
    # Advantage+ Audience: Meta übernimmt das Targeting vollständig.
    # Alle anderen Felder werden dann nur als optionaler "Vorschlag" an Meta übergeben.
    advantage_plus: bool = False

    # Bei advantage_plus=True ist geo_locations optional (Meta wählt selbst).
    # Bei manuellem Targeting muss mindestens ein Land angegeben sein.
    geo_locations: Optional[GeoLocations] = None

    age_min: int = Field(default=18, ge=13, le=65)
    age_max: int = Field(default=65, ge=13, le=65)
    genders: list[Literal[1, 2]] = Field(default_factory=lambda: [1, 2])
    interests: list[Interest] = Field(default_factory=list)
    # Bei advantage_plus=True: automatische Placements (Meta entscheidet).
    # Bei manuellem Targeting: placements leer lassen = Meta wählt automatisch (Advantage+ Placements).
    placements: Optional[Placements] = None
    custom_audiences: list[dict] = Field(default_factory=list)
    excluded_custom_audiences: list[dict] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_targeting(self) -> "Targeting":
        if self.age_min > self.age_max:
            raise ValueError(f"age_min ({self.age_min}) darf nicht größer als age_max ({self.age_max}) sein.")
        if not self.advantage_plus and not self.geo_locations:
            raise ValueError(
                "geo_locations muss angegeben werden wenn advantage_plus=false. "
                "Für vollautomatisches Targeting: advantage_plus: true setzen."
            )
        return self


# --- Creative ---


class Creative(BaseModel):
    type: Literal["image", "video"]
    image_path: Optional[str] = None
    video_path: Optional[str] = None
    thumbnail_path: Optional[str] = None  # Optional für Videos
    page_id: str  # Facebook Page ID
    primary_text: str = Field(max_length=2000)
    headline: str = Field(max_length=255)
    description: str = Field(default="", max_length=255)
    call_to_action: CTAType = CTAType.LEARN_MORE
    link_url: str

    @model_validator(mode="after")
    def asset_path_required(self) -> "Creative":
        if self.type == "image" and not self.image_path:
            raise ValueError("image_path ist erforderlich wenn type='image'")
        if self.type == "video" and not self.video_path:
            raise ValueError("video_path ist erforderlich wenn type='video'")
        return self


# --- Ad ---


class Ad(BaseModel):
    name: str
    status: Literal["ACTIVE", "PAUSED"] = "PAUSED"
    creative: Creative


# --- Promoted Object (für Conversion-Tracking) ---


class PromotedObject(BaseModel):
    pixel_id: Optional[str] = None
    custom_event_type: Optional[str] = None  # PURCHASE | ADD_TO_CART | LEAD | COMPLETE_REGISTRATION | ...
    application_id: Optional[str] = None
    object_store_url: Optional[str] = None


# --- Ad Set ---


class AdSet(BaseModel):
    name: str
    status: Literal["ACTIVE", "PAUSED"] = "PAUSED"
    optimization_goal: OptimizationGoal = OptimizationGoal.LINK_CLICKS
    billing_event: BillingEvent = BillingEvent.IMPRESSIONS
    bid_strategy: BidStrategy = BidStrategy.LOWEST_COST_WITHOUT_CAP
    bid_amount: Optional[int] = None   # In Cent; nur bei LOWEST_COST_WITH_BID_CAP oder COST_CAP
    daily_budget: Optional[int] = None   # In Cent; nur bei ABO
    lifetime_budget: Optional[int] = None  # In Cent; nur bei ABO
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    promoted_object: Optional[PromotedObject] = None  # Pflicht bei OFFSITE_CONVERSIONS
    targeting: Targeting
    ads: list[Ad] = Field(min_length=1)

    @model_validator(mode="after")
    def budget_xor(self) -> "AdSet":
        if self.daily_budget and self.lifetime_budget:
            raise ValueError("Nur daily_budget ODER lifetime_budget kann pro Ad Set angegeben werden, nicht beides.")
        return self


# --- Campaign ---


class Campaign(BaseModel):
    name: str
    objective: CampaignObjective
    status: Literal["ACTIVE", "PAUSED"] = "PAUSED"
    special_ad_categories: list[str] = Field(default_factory=list)
    budget_optimization: Literal["CAMPAIGN", "ADSET"] = "ADSET"
    bid_strategy: BidStrategy = BidStrategy.LOWEST_COST_WITHOUT_CAP
    daily_budget: Optional[int] = None    # In Cent; nur bei CBO
    lifetime_budget: Optional[int] = None  # In Cent; nur bei CBO

    @model_validator(mode="after")
    def cbo_requires_budget(self) -> "Campaign":
        if self.budget_optimization == "CAMPAIGN":
            if not self.daily_budget and not self.lifetime_budget:
                raise ValueError(
                    "Bei budget_optimization='CAMPAIGN' (CBO) muss daily_budget oder lifetime_budget gesetzt sein."
                )
        return self

    @model_validator(mode="after")
    def budget_xor(self) -> "Campaign":
        if self.daily_budget and self.lifetime_budget:
            raise ValueError(
                "Nur daily_budget ODER lifetime_budget kann auf Campaign-Ebene angegeben werden, nicht beides."
            )
        return self


# --- Top-Level Definition ---


class MetaInfo(BaseModel):
    schema_version: str = "1.0"
    description: str = ""


class CampaignDefinition(BaseModel):
    meta: MetaInfo = Field(default_factory=MetaInfo)
    campaign: Campaign
    ad_sets: list[AdSet] = Field(min_length=1, alias="ad_sets")

    model_config = {"populate_by_name": True}

from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError as PydanticValidationError

from schemas.campaign_schema import CampaignDefinition
from meta_ads.exceptions import ValidationError
from utils.logger import get_logger

logger = get_logger(__name__)


def load_yaml(path: str | Path) -> dict[str, Any]:
    """Lädt und parst eine YAML-Datei."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"YAML-Datei nicht gefunden: {path}")
    if not path.suffix.lower() in (".yaml", ".yml"):
        raise ValidationError([f"Datei muss eine .yaml oder .yml Datei sein: {path}"])
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def validate_yaml(data: dict[str, Any]) -> CampaignDefinition:
    """
    Parst rohe Dict-Daten in ein CampaignDefinition-Objekt.
    Wirft ValidationError bei Schema-Verstößen.
    """
    try:
        return CampaignDefinition.model_validate(data)
    except PydanticValidationError as e:
        errors = []
        for err in e.errors():
            loc = " → ".join(str(l) for l in err["loc"])
            errors.append(f"[{loc}] {err['msg']}")
        raise ValidationError(errors) from e


def validate_assets(definition: CampaignDefinition, base_dir: Path) -> list[str]:
    """
    Prüft ob alle referenzierten Bild/Video-Dateien auf der Festplatte existieren.
    Gibt Liste fehlender Dateipfade zurück (leer = alles OK).
    """
    missing = []
    for ad_set in definition.ad_sets:
        for ad in ad_set.ads:
            creative = ad.creative
            if creative.type == "image" and creative.image_path:
                asset_path = base_dir / creative.image_path
                if not asset_path.exists():
                    missing.append(str(creative.image_path))
            elif creative.type == "video" and creative.video_path:
                asset_path = base_dir / creative.video_path
                if not asset_path.exists():
                    missing.append(str(creative.video_path))
                if creative.thumbnail_path:
                    thumb_path = base_dir / creative.thumbnail_path
                    if not thumb_path.exists():
                        missing.append(str(creative.thumbnail_path))
    return missing


def _build_summary(definition: CampaignDefinition) -> dict:
    """Erstellt eine Zusammenfassung der Kampagnendefinition."""
    total_ads = sum(len(ad_set.ads) for ad_set in definition.ad_sets)
    image_ads = sum(
        1
        for ad_set in definition.ad_sets
        for ad in ad_set.ads
        if ad.creative.type == "image"
    )
    video_ads = total_ads - image_ads

    budget_info = {}
    if definition.campaign.budget_optimization == "CAMPAIGN":
        if definition.campaign.daily_budget:
            budget_info = {
                "type": "CBO - Daily",
                "amount": f"{definition.campaign.daily_budget / 100:.2f}",
            }
        elif definition.campaign.lifetime_budget:
            budget_info = {
                "type": "CBO - Lifetime",
                "amount": f"{definition.campaign.lifetime_budget / 100:.2f}",
            }
    else:
        budget_info = {"type": "ABO - per Ad Set", "amount": "variiert"}

    return {
        "campaign_name": definition.campaign.name,
        "objective": definition.campaign.objective.value,
        "status": definition.campaign.status,
        "budget": budget_info,
        "ad_sets": len(definition.ad_sets),
        "total_ads": total_ads,
        "image_ads": image_ads,
        "video_ads": video_ads,
    }


def dry_run(yaml_path: str | Path, base_dir: Path | None = None) -> dict:
    """
    Vollständiger Dry-run-Durchlauf ohne API-Aufrufe:
    1. YAML laden
    2. Schema validieren
    3. Asset-Dateien prüfen

    Gibt zurück:
    {
        "valid": bool,
        "errors": [str, ...],
        "warnings": [str, ...],
        "summary": {...}
    }
    """
    yaml_path = Path(yaml_path)
    if base_dir is None:
        # Asset-Pfade in der YAML sind relativ zum Arbeitsverzeichnis (Projekt-Root),
        # nicht zum Ordner der YAML-Datei selbst.
        base_dir = Path.cwd()

    errors = []
    warnings = []
    summary = {}
    definition = None

    # 1. YAML laden
    logger.info("Lade YAML", path=str(yaml_path))
    try:
        data = load_yaml(yaml_path)
    except FileNotFoundError as e:
        return {"valid": False, "errors": [str(e)], "warnings": [], "summary": {}}
    except Exception as e:
        return {"valid": False, "errors": [f"YAML-Parse-Fehler: {e}"], "warnings": [], "summary": {}}

    # 2. Schema validieren
    logger.info("Validiere Schema")
    try:
        definition = validate_yaml(data)
    except ValidationError as e:
        return {"valid": False, "errors": e.errors, "warnings": [], "summary": {}}

    # 3. Assets prüfen
    logger.info("Prüfe Asset-Dateien", base_dir=str(base_dir))
    missing_assets = validate_assets(definition, base_dir)
    for asset in missing_assets:
        errors.append(f"Asset-Datei nicht gefunden: {asset}")

    # Warnungen
    if definition.campaign.status == "ACTIVE":
        warnings.append(
            "Kampagne hat status='ACTIVE'. Empfehlung: Mit 'PAUSED' starten und manuell aktivieren."
        )

    for ad_set in definition.ad_sets:
        if ad_set.status == "ACTIVE":
            warnings.append(
                f"Ad Set '{ad_set.name}' hat status='ACTIVE'. "
                "Empfehlung: Mit 'PAUSED' starten."
            )
        if ad_set.targeting.advantage_plus:
            warnings.append(
                f"Ad Set '{ad_set.name}': Advantage+ Audience aktiv — "
                "Meta übernimmt das Targeting vollständig."
            )
        elif not ad_set.targeting.interests and ad_set.targeting.age_min <= 18:
            warnings.append(
                f"Ad Set '{ad_set.name}': Breites Targeting ohne Interessen-Filter. "
                "Beabsichtigt? (Tipp: advantage_plus: true für vollautomatisches A+ Targeting)"
            )

    summary = _build_summary(definition)
    is_valid = len(errors) == 0

    logger.info(
        "Dry-run abgeschlossen",
        valid=is_valid,
        errors=len(errors),
        warnings=len(warnings),
    )

    return {
        "valid": is_valid,
        "errors": errors,
        "warnings": warnings,
        "summary": summary,
    }

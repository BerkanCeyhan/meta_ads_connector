import time
from pathlib import Path

from facebook_business.adobjects.adaccount import AdAccount
from facebook_business.adobjects.adcreative import AdCreative as FBAdCreative
from facebook_business.adobjects.advideo import AdVideo
from facebook_business.exceptions import FacebookRequestError

from schemas.campaign_schema import Creative
from meta_ads.exceptions import CreativeUploadError, VideoProcessingError
from utils.retry import retry_with_backoff
from utils.logger import get_logger

logger = get_logger(__name__)


@retry_with_backoff(max_retries=3)
def upload_image(account: AdAccount, image_path: str | Path) -> str:
    """
    Lädt ein Bild via /act_xxx/adimages hoch.
    Gibt image_hash zurück.
    """
    import base64

    image_path = Path(image_path)
    if not image_path.exists():
        raise CreativeUploadError(
            f"Bild-Datei nicht gefunden: {image_path}",
            asset_path=str(image_path),
        )

    logger.info("Lade Bild hoch", path=str(image_path))

    # Methode 1: filename-Param (SDK leitet als multipart weiter)
    try:
        result = account.create_ad_image(
            params={"filename": str(image_path)},
        )
        image_hash = _extract_image_hash(result)
        if image_hash:
            logger.info("Bild hochgeladen", image_hash=image_hash, path=str(image_path))
            return image_hash
    except (FacebookRequestError, Exception) as e:
        logger.debug("filename-Methode fehlgeschlagen, versuche bytes-Methode", error=str(e))

    # Methode 2: base64 bytes
    try:
        with open(image_path, "rb") as f:
            image_b64 = base64.b64encode(f.read()).decode("utf-8")
        result = account.create_ad_image(
            params={"bytes": image_b64},
        )
        image_hash = _extract_image_hash(result)
        if image_hash:
            logger.info("Bild hochgeladen (bytes)", image_hash=image_hash, path=str(image_path))
            return image_hash
    except FacebookRequestError as e:
        raise CreativeUploadError(
            f"Bild-Upload fehlgeschlagen für '{image_path}': {e.api_error_message()}",
            asset_path=str(image_path),
        ) from e

    raise CreativeUploadError(
        f"Bild hochgeladen aber kein Hash in Antwort für: {image_path}",
        asset_path=str(image_path),
    )


def _extract_image_hash(result) -> str | None:
    """Extrahiert den image_hash aus verschiedenen Response-Formaten."""
    if result is None:
        return None
    # Format 1: AdImage-Objekt mit hash-Feld
    if hasattr(result, "__getitem__"):
        try:
            h = result["hash"]
            if h:
                return h
        except (KeyError, TypeError):
            pass
    # Format 2: {"images": {"key": {"hash": "..."}}}
    if hasattr(result, "get"):
        images = result.get("images", {})
        if images:
            for _key, data in images.items():
                if isinstance(data, dict) and data.get("hash"):
                    return data["hash"]
    # Format 3: Direkt als dict
    if isinstance(result, dict):
        if result.get("hash"):
            return result["hash"]
        for _key, data in result.items():
            if isinstance(data, dict) and data.get("hash"):
                return data["hash"]
    return None


@retry_with_backoff(max_retries=2)
def upload_video(
    account: AdAccount,
    video_path: str | Path,
    thumbnail_path: str | Path | None = None,
) -> str:
    """
    Lädt ein Video via /act_xxx/advideos hoch (async).
    Wartet auf Video-Verarbeitung (max 10 Minuten).
    Gibt video_id zurück.
    """
    video_path = Path(video_path)
    if not video_path.exists():
        raise CreativeUploadError(
            f"Video-Datei nicht gefunden: {video_path}",
            asset_path=str(video_path),
        )

    try:
        params = {"name": video_path.stem}
        if thumbnail_path:
            thumb_path = Path(thumbnail_path)
            if thumb_path.exists():
                params["thumb"] = open(thumb_path, "rb")

        with open(video_path, "rb") as f:
            video = account.create_ad_video(
                params=params,
                files={"source": (video_path.name, f, "video/mp4")},
            )

        video_id = video["id"]
        logger.info("Video hochgeladen, warte auf Verarbeitung", video_id=video_id)

        # Auf Verarbeitung warten
        poll_video_status(video_id, max_wait_seconds=600)

        logger.info("Video verarbeitet", video_id=video_id)
        return video_id

    except FacebookRequestError as e:
        raise CreativeUploadError(
            f"Video-Upload fehlgeschlagen für '{video_path}': {e.api_error_message()}",
            asset_path=str(video_path),
        ) from e


def poll_video_status(video_id: str, max_wait_seconds: int = 600) -> None:
    """
    Wartet bis das Video vollständig verarbeitet ist.
    Wirft VideoProcessingError bei Fehlschlag oder Timeout.
    """
    elapsed = 0
    wait_interval = 5  # Startet mit 5 Sekunden

    while elapsed < max_wait_seconds:
        try:
            video = AdVideo(video_id)
            result = video.api_get(fields=["status"])
            status = result.get("status", {})
            processing_progress = status.get("processing_progress", 0)
            video_status = status.get("video_status", "")

            logger.debug(
                "Video-Status",
                video_id=video_id,
                progress=processing_progress,
                status=video_status,
            )

            if video_status == "ready":
                return
            if video_status in ("error", "invalid"):
                raise VideoProcessingError(
                    f"Video-Verarbeitung fehlgeschlagen (Status: {video_status})",
                    video_id=video_id,
                )

            time.sleep(wait_interval)
            elapsed += wait_interval
            # Exponentielles Wachstum bis max 30 Sekunden
            wait_interval = min(wait_interval * 1.5, 30)

        except FacebookRequestError as e:
            raise VideoProcessingError(
                f"Fehler beim Abrufen des Video-Status: {e.api_error_message()}",
                video_id=video_id,
            ) from e

    raise VideoProcessingError(
        f"Video-Verarbeitung Timeout nach {max_wait_seconds} Sekunden",
        video_id=video_id,
    )


@retry_with_backoff(max_retries=3)
def create_ad_creative(
    account: AdAccount,
    creative: Creative,
    asset_id: str,
) -> str:
    """
    Erstellt ein AdCreative-Objekt mit image_hash oder video_id.
    Gibt creative_id zurück.
    """
    page_id = creative.page_id

    # Link Data für das Creative
    link_data = {
        "message": creative.primary_text,
        "name": creative.headline,
        "link": creative.link_url,
        "call_to_action": {
            "type": creative.call_to_action.value,
            "value": {"link": creative.link_url},
        },
    }

    if creative.description:
        link_data["description"] = creative.description

    # Asset-Typ bestimmen
    if creative.type == "image":
        link_data["image_hash"] = asset_id
        object_story_spec = {
            "page_id": page_id,
            "link_data": link_data,
        }
    else:  # video
        link_data["video_id"] = asset_id
        object_story_spec = {
            "page_id": page_id,
            "video_data": {
                "video_id": asset_id,
                "message": creative.primary_text,
                "title": creative.headline,
                "call_to_action": {
                    "type": creative.call_to_action.value,
                    "value": {"link": creative.link_url},
                },
            },
        }

    params = {
        FBAdCreative.Field.name: f"Creative - {creative.headline[:50]}",
        FBAdCreative.Field.object_story_spec: object_story_spec,
    }

    logger.debug("Creative params", params=params)

    try:
        result = account.create_ad_creative(params=params)
        creative_id = result["id"]
        logger.info("Creative erstellt", creative_id=creative_id, type=creative.type)
        return creative_id
    except FacebookRequestError as e:
        logger.error(
            "Meta API Fehler (Creative)",
            code=e.api_error_code(),
            subcode=e.api_error_subcode(),
            message=e.api_error_message(),
            body=e.body(),
        )
        raise CreativeUploadError(
            f"Creative konnte nicht erstellt werden: {e.api_error_message()}",
        ) from e


def _mime_type(path: Path) -> str:
    """Bestimmt den MIME-Typ anhand der Dateiendung."""
    ext = path.suffix.lower()
    return {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".gif": "image/gif",
        ".webp": "image/webp",
    }.get(ext, "image/jpeg")

class MetaAdsError(Exception):
    """Basis-Exception für alle Tool-Fehler."""


class AuthError(MetaAdsError):
    """Token abgelaufen, ungültig oder fehlende Berechtigungen."""


class ValidationError(MetaAdsError):
    """YAML-Schema- oder Asset-Validierungsfehler."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("\n".join(errors))


class CampaignCreationError(MetaAdsError):
    """Meta API hat einen Campaign-Erstellungsaufruf abgelehnt."""

    def __init__(self, message: str, api_error_code: int | None = None):
        self.api_error_code = api_error_code
        super().__init__(message)


class AdSetCreationError(MetaAdsError):
    """Meta API hat einen AdSet-Erstellungsaufruf abgelehnt."""

    def __init__(self, message: str, api_error_code: int | None = None):
        self.api_error_code = api_error_code
        super().__init__(message)


class CreativeUploadError(MetaAdsError):
    """Fehler beim Hochladen eines Creatives (Bild oder Video)."""

    def __init__(self, message: str, asset_path: str | None = None):
        self.asset_path = asset_path
        super().__init__(message)


class VideoProcessingError(MetaAdsError):
    """Video-Verarbeitung bei Meta fehlgeschlagen oder Timeout."""

    def __init__(self, message: str, video_id: str | None = None):
        self.video_id = video_id
        super().__init__(message)


class AdCreationError(MetaAdsError):
    """Meta API hat einen Ad-Erstellungsaufruf abgelehnt."""

    def __init__(self, message: str, api_error_code: int | None = None):
        self.api_error_code = api_error_code
        super().__init__(message)


class DuplicationError(MetaAdsError):
    """Fehler beim Duplizieren einer Kampagne."""


class RateLimitError(MetaAdsError):
    """API Rate Limit erreicht (429)."""

    def __init__(self, retry_after: int = 60):
        self.retry_after = retry_after
        super().__init__(f"Rate Limit erreicht. Warte {retry_after} Sekunden.")

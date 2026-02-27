from dataclasses import dataclass, field
from facebook_business.adobjects.campaign import Campaign as FBCampaign
from facebook_business.adobjects.adset import AdSet as FBAdSet
from facebook_business.adobjects.adcreative import AdCreative as FBAdCreative
from facebook_business.adobjects.ad import Ad as FBAd
from facebook_business.exceptions import FacebookRequestError

from utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class RollbackManager:
    """
    Trackt erstellte Meta API-Ressourcen während eines Upload-Vorgangs.
    Bei einem Fehler löscht __exit__ alle Ressourcen in umgekehrter Reihenfolge.

    Verwendung:
        with RollbackManager() as rb:
            campaign_id = create_campaign(...)
            rb.track("campaign", campaign_id)
            adset_id = create_adset(...)
            rb.track("adset", adset_id)
            # Bei Exception → automatischer Rollback
    """

    _created: list[tuple[str, str]] = field(default_factory=list)
    _rolled_back: bool = False

    def track(self, resource_type: str, resource_id: str) -> None:
        """Registriert eine erstellte Ressource für potentiellen Rollback."""
        self._created.append((resource_type, resource_id))
        logger.debug("Ressource getrackt", type=resource_type, id=resource_id)

    def rollback(self) -> None:
        """Löscht alle getrackte Ressourcen in umgekehrter Erstellungsreihenfolge."""
        if self._rolled_back:
            return
        self._rolled_back = True

        if not self._created:
            return

        logger.warning(
            "Rollback gestartet",
            resource_count=len(self._created),
        )

        for resource_type, resource_id in reversed(self._created):
            try:
                _delete_resource(resource_type, resource_id)
                logger.info("Ressource gelöscht", type=resource_type, id=resource_id)
            except Exception as e:
                # Rollback-Fehler loggen aber nicht werfen — Cleanup so weit wie möglich
                logger.error(
                    "Rollback fehlgeschlagen für Ressource",
                    type=resource_type,
                    id=resource_id,
                    error=str(e),
                )

    def commit(self) -> None:
        """Markiert den Vorgang als erfolgreich — verhindert Rollback bei __exit__."""
        self._rolled_back = True  # Verhindert Rollback

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is not None:
            logger.error(
                "Fehler im Upload-Vorgang, starte Rollback",
                error_type=exc_type.__name__,
                error=str(exc_val),
            )
            self.rollback()
        return False  # Exception nicht unterdrücken


def _delete_resource(resource_type: str, resource_id: str) -> None:
    """Löscht eine einzelne Meta API-Ressource anhand des Typs."""
    type_map = {
        "campaign": FBCampaign,
        "adset": FBAdSet,
        "creative": FBAdCreative,
        "ad": FBAd,
    }
    resource_class = type_map.get(resource_type)
    if not resource_class:
        logger.warning("Unbekannter Ressource-Typ beim Rollback", type=resource_type)
        return

    try:
        obj = resource_class(resource_id)
        obj.api_delete()
    except FacebookRequestError as e:
        # 404: Ressource existiert nicht mehr → OK
        if e.http_status() != 404:
            raise

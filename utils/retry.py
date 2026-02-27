import time
import functools
from facebook_business.exceptions import FacebookRequestError

from utils.logger import get_logger

logger = get_logger(__name__)


def retry_with_backoff(max_retries: int = 3, base_delay: float = 2.0, max_delay: float = 60.0):
    """
    Decorator für Meta API-Aufrufe.
    Wiederholt bei: 429 (Rate Limit), 500, 503 (transiente Server-Fehler).
    Wirft sofort weiter bei: 400 (Bad Request), 403 (Auth/Permission).
    """

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except FacebookRequestError as e:
                    http_status = e.http_status()
                    error_code = e.api_error_code()

                    # Nicht wiederholen bei permanenten Fehlern
                    if http_status in (400, 403) or error_code in (190, 102, 104):
                        raise

                    # Wiederholen bei transienten Fehlern
                    if http_status in (429, 500, 503) and attempt < max_retries - 1:
                        # Respektiere Retry-After Header wenn vorhanden
                        retry_after = e.http_headers().get("Retry-After")
                        if retry_after:
                            delay = float(retry_after)
                        else:
                            delay = min(base_delay * (2**attempt), max_delay)

                        logger.warning(
                            "API-Fehler, warte vor Retry",
                            attempt=attempt + 1,
                            max_retries=max_retries,
                            http_status=http_status,
                            delay_seconds=delay,
                        )
                        time.sleep(delay)
                        last_exception = e
                    else:
                        raise

            raise last_exception

        return wrapper

    return decorator

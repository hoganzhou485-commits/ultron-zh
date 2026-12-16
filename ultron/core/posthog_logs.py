"""
PostHog log export (OpenTelemetry OTLP).

Only records emitted through ``posthog_log`` are exported. A dedicated logger
(``ultron_posthog``) carries the OTel handler; it does not propagate, and the
app's existing ``ultron`` loggers are not attached to the exporter.

To also export the app's existing logs, add one line after setup:
    logging.getLogger("ultron").addHandler(handler)   # handler from setup_posthog_logs
"""
import logging
from typing import Optional

_LOGGER_NAME = "ultron_posthog"
_logger: Optional[logging.Logger] = None
_provider = None
_handler: Optional[logging.Handler] = None


def setup_posthog_logs(token: str, host: str) -> Optional[logging.Logger]:
    """Attach an OTLP exporter to the dedicated PostHog logger. Idempotent.

    Returns None (and leaves logging untouched) if the token is missing or the
    OpenTelemetry packages are not installed.
    """
    global _logger, _provider, _handler
    if _logger is not None:
        return _logger
    if not token:
        return None
    try:
        from opentelemetry.exporter.otlp.proto.http._log_exporter import (
            OTLPLogExporter,
        )
        from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
        from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
        from opentelemetry.sdk.resources import Resource
    except ImportError:
        logging.getLogger(__name__).warning(
            "OpenTelemetry packages missing; PostHog log export disabled"
        )
        return None

    try:
        # Provider is kept local to this module (not registered globally) so it
        # cannot interfere with any other OpenTelemetry setup.
        provider = LoggerProvider(
            resource=Resource.create({"service.name": "ultron"})
        )
        exporter = OTLPLogExporter(
            endpoint=f"{host.rstrip('/')}/i/v1/logs",
            headers={"Authorization": f"Bearer {token}"},
        )
        provider.add_log_record_processor(BatchLogRecordProcessor(exporter))
        handler = LoggingHandler(level=logging.INFO, logger_provider=provider)
    except Exception:
        logging.getLogger(__name__).warning(
            "Could not configure PostHog log export", exc_info=True
        )
        return None

    lg = logging.getLogger(_LOGGER_NAME)
    lg.setLevel(logging.INFO)
    lg.propagate = False  # keep these lines out of the app's own handlers
    lg.addHandler(handler)
    _logger, _provider, _handler = lg, provider, handler
    return lg


def posthog_log(msg: str, level: str = "info", **attrs) -> None:
    """Emit one line to PostHog Logs. No-op when export is not configured.

    Never pass secrets, request bodies or user-entered data in ``attrs``.
    """
    if _logger is None:
        return
    try:
        _logger.log(
            getattr(logging, level.upper(), logging.INFO), msg, extra=attrs
        )
    except Exception:
        pass


def shutdown_posthog_logs() -> None:
    """Flush and stop the exporter (call at shutdown only)."""
    if _provider is None:
        return
    try:
        _provider.shutdown()
    except Exception:
        pass

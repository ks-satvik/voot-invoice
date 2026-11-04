import json
import logging
import re
import sys
from datetime import UTC, datetime


class JsonFormatter(logging.Formatter):
    _safe_context = (
        "request_id",
        "organization_id",
        "user_id",
        "document_id",
        "job_id",
        "stage",
        "error_category",
        "duration_ms",
        "provider",
        "status_code",
        "method",
        "route",
        "attempt",
    )

    @staticmethod
    def _redact(value: str) -> str:
        value = re.sub(r"(?i)(authorization|api[-_ ]?key|password|secret)=?[^\s,;]+", r"\1=[REDACTED]", value)
        return re.sub(r"(?i)bearer\s+[a-z0-9._~-]+", "Bearer [REDACTED]", value)

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": self._redact(record.getMessage()),
        }
        for field in self._safe_context:
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        if record.exc_info:
            payload["exception_type"] = record.exc_info[0].__name__
        return json.dumps(payload)


def configure_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    logging.getLogger("azure.core.pipeline.policies.http_logging_policy").setLevel(logging.WARNING)

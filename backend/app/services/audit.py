from uuid import UUID

from app.models import AuditEvent
from sqlalchemy.orm import Session


def record_audit(
    db: Session,
    *,
    organization_id: UUID,
    event_type: str,
    actor_user_id: UUID | None = None,
    document_id: UUID | None = None,
    details: dict | None = None,
) -> AuditEvent:
    event = AuditEvent(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        document_id=document_id,
        event_type=event_type,
        details=details or {},
    )
    db.add(event)
    return event

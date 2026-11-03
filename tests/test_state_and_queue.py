import pytest
from app.models import DocumentStatus
from app.services.queue import InMemoryQueue
from app.services.state_machine import transition


def test_state_machine_enforces_valid_transitions():
    assert (
        transition(DocumentStatus.NEEDS_REVIEW, DocumentStatus.APPROVED) == DocumentStatus.APPROVED
    )
    with pytest.raises(ValueError):
        transition(DocumentStatus.UPLOADED, DocumentStatus.APPROVED)


def test_in_memory_queue_acknowledgement():
    queue = InMemoryQueue()
    queue.enqueue({"document_id": "123"})
    message = queue.receive()
    assert message and message.body["document_id"] == "123"
    queue.delete(message)
    assert queue.receive() is None

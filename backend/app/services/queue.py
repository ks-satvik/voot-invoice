import json
from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.core.config import Settings, get_settings
from azure.core.exceptions import ResourceExistsError
from azure.storage.queue import QueueClient


@dataclass
class QueueMessage:
    id: str
    pop_receipt: str
    body: dict


class ProcessingQueue(ABC):
    @abstractmethod
    def enqueue(self, body: dict) -> None: ...

    @abstractmethod
    def receive(self) -> QueueMessage | None: ...

    @abstractmethod
    def delete(self, message: QueueMessage) -> None: ...


class AzureProcessingQueue(ProcessingQueue):
    def __init__(self, settings: Settings):
        self.client = QueueClient.from_connection_string(
            settings.azure_storage_connection_string, settings.queue_name
        )
        try:
            self.client.create_queue()
        except ResourceExistsError:
            pass

    def enqueue(self, body: dict) -> None:
        self.client.send_message(json.dumps(body))

    def receive(self) -> QueueMessage | None:
        messages = self.client.receive_messages(messages_per_page=1, visibility_timeout=60)
        message = next(iter(messages), None)
        if not message:
            return None
        return QueueMessage(message.id, message.pop_receipt, json.loads(message.content))

    def delete(self, message: QueueMessage) -> None:
        self.client.delete_message(message.id, message.pop_receipt)


class InMemoryQueue(ProcessingQueue):
    def __init__(self):
        self.messages: list[QueueMessage] = []

    def enqueue(self, body: dict) -> None:
        self.messages.append(QueueMessage(str(len(self.messages)), "local", body))

    def receive(self) -> QueueMessage | None:
        return self.messages[0] if self.messages else None

    def delete(self, message: QueueMessage) -> None:
        if message in self.messages:
            self.messages.remove(message)


_local_queue = InMemoryQueue()


def get_queue() -> ProcessingQueue:
    settings = get_settings()
    if settings.azure_storage_connection_string:
        return AzureProcessingQueue(settings)
    return _local_queue

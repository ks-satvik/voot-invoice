from abc import ABC, abstractmethod
from pathlib import Path

from app.core.config import Settings, get_settings
from azure.core.exceptions import ResourceExistsError
from azure.storage.blob import BlobServiceClient, ContentSettings


class Storage(ABC):
    @abstractmethod
    def save(self, key: str, data: bytes, content_type: str) -> None: ...

    @abstractmethod
    def read(self, key: str) -> bytes: ...

    @abstractmethod
    def delete(self, key: str) -> None: ...


class LocalStorage(Storage):
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root not in path.parents:
            raise ValueError("Unsafe storage key")
        return path

    def save(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def read(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class AzureBlobStorage(Storage):
    def __init__(self, settings: Settings):
        self.container = BlobServiceClient.from_connection_string(
            settings.azure_storage_connection_string
        ).get_container_client(settings.blob_container)
        try:
            self.container.create_container(public_access=None)
        except ResourceExistsError:
            pass

    def save(self, key: str, data: bytes, content_type: str) -> None:
        self.container.upload_blob(
            key, data, overwrite=False, content_settings=ContentSettings(content_type=content_type)
        )

    def read(self, key: str) -> bytes:
        return self.container.download_blob(key).readall()

    def delete(self, key: str) -> None:
        self.container.delete_blob(key, delete_snapshots="include")


def get_storage() -> Storage:
    settings = get_settings()
    if settings.storage_provider == "azure":
        return AzureBlobStorage(settings)
    return LocalStorage(settings.local_storage_path)

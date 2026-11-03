import filetype

ALLOWED_TYPES = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png"}


def detect_file_type(data: bytes) -> tuple[str, str]:
    kind = filetype.guess(data)
    if not kind or kind.mime not in ALLOWED_TYPES:
        raise ValueError("Only genuine PDF, JPEG, and PNG files are supported")
    return kind.mime, ALLOWED_TYPES[kind.mime]

import uuid

from pydantic import BaseModel, Field


class GLModelSelection(BaseModel):
    account_id: uuid.UUID
    reason: str = Field(min_length=1, max_length=1000)
    supporting_document_fields: list[str] = Field(default_factory=list, max_length=10)


class GLModelResponse(BaseModel):
    selections: list[GLModelSelection] = Field(default_factory=list, max_length=3)


class EmailDraftOutput(BaseModel):
    subject: str = Field(min_length=1, max_length=500)
    body: str = Field(min_length=1, max_length=5000)
    referenced_issue_ids: list[uuid.UUID] = Field(min_length=1)

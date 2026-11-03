from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    organization_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=2, max_length=200)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class JoinRequestCreate(BaseModel):
    workspace_id: UUID
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=2, max_length=200)


class UserResponse(BaseModel):
    id: str
    organization_id: str
    email: str
    full_name: str
    role: str


class SessionResponse(BaseModel):
    user: UserResponse
    csrf_token: str

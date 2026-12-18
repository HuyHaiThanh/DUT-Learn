from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.auth.schemas import LoginInput, NewPassword, UserView


class UserCreate(LoginInput):
    password: NewPassword
    full_name: str = Field(min_length=1, max_length=200)
    system_role: Literal["admin", "user"] = "user"

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        if not value or "@" not in value or any(c.isspace() for c in value):
            raise ValueError("Invalid email")
        return value


class AdminUserView(UserView):
    is_active: bool


class CourseCreate(BaseModel):
    code: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)


class CourseView(CourseCreate):
    id: UUID


class ClassCreate(BaseModel):
    course_id: UUID
    code: str = Field(min_length=1, max_length=100)
    term: str = Field(min_length=1, max_length=100)
    status: Literal["open", "closed"] = "open"


class ClassView(ClassCreate):
    id: UUID
    content_version: int


class MemberCreate(BaseModel):
    user_id: UUID
    role: Literal["lecturer", "student"]


class MemberView(MemberCreate):
    id: UUID
    class_id: UUID


class PatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def nonempty(cls, value: Any) -> Any:
        if value is None or (isinstance(value, str) and not value.strip()):
            raise ValueError("Giá trị không được để trống.")
        return value.strip() if isinstance(value, str) else value


class UserUpdate(PatchInput):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    system_role: Literal["admin", "user"] | None = None
    # The role the editing form showed; a mismatch means someone changed it since (RV40).
    expected_system_role: Literal["admin", "user"] | None = None
    is_active: bool | None = None


class CourseUpdate(PatchInput):
    code: str | None = Field(default=None, min_length=1, max_length=100)
    name: str | None = Field(default=None, min_length=1, max_length=200)


class ClassUpdate(PatchInput):
    code: str | None = Field(default=None, min_length=1, max_length=100)
    term: str | None = Field(default=None, min_length=1, max_length=100)
    status: Literal["open", "closed"] | None = None


class MemberUpdate(PatchInput):
    role: Literal["lecturer", "student"]

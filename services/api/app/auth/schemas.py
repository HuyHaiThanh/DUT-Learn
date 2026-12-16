from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator


def validate_new_password(value: str) -> str:
    if not value.strip():
        raise ValueError("Mật khẩu không được toàn khoảng trắng.")
    return value


NewPassword = Annotated[
    str, Field(min_length=10, max_length=1024), AfterValidator(validate_new_password)
]


class LoginInput(BaseModel):
    email: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=1024)

    @field_validator("email", "password")
    @classmethod
    def reject_nul(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("Dữ liệu không hợp lệ.")
        return value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class MembershipView(BaseModel):
    class_id: UUID
    class_code: str
    course_code: str
    course_name: str
    role: Literal["lecturer", "student"]


class PasswordInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: NewPassword


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: NewPassword


class UserView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    email: str
    full_name: str
    system_role: Literal["admin", "user"]


class MeView(UserView):
    classes: list[MembershipView]

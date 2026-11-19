import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


RoleName = Literal["member", "staff", "admin"]


class UserCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=150)
    password: str = Field(min_length=10, max_length=128)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 2:
            raise ValueError("Enter a name with at least 2 characters.")
        return value

    @field_validator("email")
    @classmethod
    def clean_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter a valid email address.")
        return value

    @field_validator("password")
    @classmethod
    def strong_password(cls, value: str) -> str:
        if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
            raise ValueError("Use at least one letter and one number in your password.")
        return value


class LoginInput(BaseModel):
    # The existing API field stays named ``email`` for compatibility, but the
    # PostgreSQL schema also authenticates Staff/Admin by username.
    email: str = Field(min_length=1, max_length=150)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def clean_email(cls, value: str) -> str:
        return value.strip().lower()


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    role: RoleName
    created_at: datetime | None = None
    username: str | None = None


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=150)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 2:
            raise ValueError("Enter a name with at least 2 characters.")
        return value

    @field_validator("email")
    @classmethod
    def clean_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter a valid email address.")
        return value


class PasswordChangeInput(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=10, max_length=128)

    @field_validator("new_password")
    @classmethod
    def strong_password(cls, value: str) -> str:
        if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
            raise ValueError("Use at least one letter and one number in your password.")
        return value


class AccountDeactivateInput(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)


FeedbackCategory = Literal["class", "payment", "account", "technical", "other"]


class FeedbackCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: FeedbackCategory
    subject: str = Field(min_length=3, max_length=120)
    message: str = Field(min_length=10, max_length=5000)

    @field_validator("subject", "message")
    @classmethod
    def trim_feedback_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be empty.")
        return value


class FeedbackOut(BaseModel):
    id: int
    category: FeedbackCategory
    subject: str
    message: str
    status: str
    created_at: datetime


class TrainerCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    specialization: str = Field(min_length=2, max_length=100)
    experience: int = Field(ge=0, le=50)
    description: str | None = None
    # The legacy SQLite trainer table has no email column. The PostgreSQL API
    # adapter requires it before inserting into trainers.email (NOT NULL).
    email: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=20)

    @field_validator("full_name", "specialization")
    @classmethod
    def clean_required_text(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 2:
            raise ValueError("Enter at least 2 characters.")
        return value

    @field_validator("email")
    @classmethod
    def clean_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter a valid email address.")
        return value

    @field_validator("phone")
    @classmethod
    def clean_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class TrainerUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=100)
    specialization: str | None = Field(default=None, min_length=2, max_length=100)
    experience: int | None = Field(default=None, ge=0, le=50)
    description: str | None = None
    email: str | None = Field(default=None, min_length=5, max_length=100)
    phone: str | None = Field(default=None, max_length=20)

    @field_validator("full_name", "specialization")
    @classmethod
    def clean_required_text(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = " ".join(value.split())
        if len(value) < 2:
            raise ValueError("Enter at least 2 characters.")
        return value

    @field_validator("email")
    @classmethod
    def clean_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter a valid email address.")
        return value

    @field_validator("phone")
    @classmethod
    def clean_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @model_validator(mode="after")
    def reject_null_required_database_fields(self) -> "TrainerUpdate":
        for field in ("full_name", "specialization", "email"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field.replace('_', ' ').capitalize()} cannot be empty.")
        return self


class TrainerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    specialization: str
    experience: int
    description: str | None
    email: str | None = None
    phone: str | None = None
    created_at: datetime | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class ClassCreate(BaseModel):
    title: str = Field(min_length=2, max_length=100)
    description: str = Field(default="", max_length=1000)
    trainer: str | None = Field(default=None, min_length=2, max_length=100)
    trainer_id: int | None = Field(default=None, ge=1)
    starts_at: datetime
    duration_minutes: int = Field(ge=15, le=300)
    capacity: int = Field(ge=1, le=30)
    location: str = Field(default="", max_length=120)
    price: Decimal = Field(default=Decimal("3000.00"), ge=0, max_digits=10, decimal_places=2)

    @field_validator("title")
    @classmethod
    def clean_required_text(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 2:
            raise ValueError("Enter at least 2 characters.")
        return value

    @field_validator("trainer")
    @classmethod
    def clean_trainer_name(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = " ".join(value.split())
        if len(value) < 2:
            raise ValueError("Enter at least 2 characters.")
        return value

    @model_validator(mode="after")
    def require_trainer_reference_or_name(self) -> "ClassCreate":
        if self.trainer_id is None and self.trainer is None:
            raise ValueError("Provide a trainer name or trainer_id.")
        return self

    @field_validator("starts_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Include a timezone in the class start time.")
        return value


class ClassUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    trainer: str | None = Field(default=None, min_length=2, max_length=100)
    trainer_id: int | None = Field(default=None, ge=1)
    starts_at: datetime | None = None
    duration_minutes: int | None = Field(default=None, ge=15, le=300)
    capacity: int | None = Field(default=None, ge=1, le=30)
    location: str | None = Field(default=None, max_length=120)
    price: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)

    @field_validator("title", "trainer")
    @classmethod
    def clean_required_text(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = " ".join(value.split())
        if len(value) < 2:
            raise ValueError("Enter at least 2 characters.")
        return value

    @field_validator("starts_at")
    @classmethod
    def require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("Include a timezone in the class start time.")
        return value

    @model_validator(mode="after")
    def reject_null_required_database_fields(self) -> "ClassUpdate":
        for field in ("title", "starts_at", "duration_minutes", "capacity", "price"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field.replace('_', ' ').capitalize()} cannot be empty.")
        return self


class GymClassOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str
    trainer: str
    trainer_id: int | None
    class_type: str | None = None
    starts_at: datetime
    ends_at: datetime | None = None
    duration_minutes: int
    capacity: int
    booked_count: int
    remaining_capacity: int
    location: str
    price: Decimal = Decimal("3000.00")

    @field_validator("starts_at", mode="before")
    @classmethod
    def sqlite_datetime_is_utc(cls, value: datetime) -> datetime:
        # SQLite stores timezone aware datetimes without the timezone marker.
        # Class creation sends UTC, so add that marker back in API responses.
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value


class BookingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: str
    created_at: datetime | None = None
    gym_class: GymClassOut


class AdminUserCreate(UserCreate):
    role: RoleName


class UserRoleUpdate(BaseModel):
    role: RoleName


import re
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from app.time_utils import application_today


RoleName = Literal["member", "trainer", "staff", "admin"]


class UserCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=150)
    password: str = Field(min_length=10, max_length=128)
    date_of_birth: date
    phone_number: str | None = Field(default=None, max_length=30)
    gender: str | None = Field(default=None, max_length=40)
    terms_accepted: bool
    privacy_accepted: bool
    marketing_opt_in: bool = False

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

    @field_validator("date_of_birth")
    @classmethod
    def valid_birth_date(cls, value: date) -> date:
        if value > application_today():
            raise ValueError("Date of birth cannot be in the future.")
        return value

    @field_validator("phone_number", "gender")
    @classmethod
    def normalize_registration_text(cls, value: str | None) -> str | None:
        value = value.strip() if value else None
        return value or None

    @field_validator("terms_accepted", "privacy_accepted")
    @classmethod
    def required_consents(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Terms and privacy consent are required to register.")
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
    trainer_id: int | None = None
    is_active: bool = True
    created_at: datetime | None = None
    username: str | None = None
    date_of_birth: date | None = None
    age: int | None = None
    phone_number: str | None = None
    gender: str | None = None


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=100)
    email: str | None = Field(default=None, min_length=5, max_length=150)
    date_of_birth: date | None = None
    phone_number: str | None = Field(default=None, max_length=30)
    gender: str | None = Field(default=None, max_length=40)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = " ".join(value.split())
        if len(value) < 2:
            raise ValueError("Enter a name with at least 2 characters.")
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

    @field_validator("date_of_birth")
    @classmethod
    def valid_profile_birth_date(cls, value: date | None) -> date | None:
        if value is not None and value > application_today():
            raise ValueError("Date of birth cannot be in the future.")
        return value

    @field_validator("phone_number", "gender")
    @classmethod
    def normalize_profile_text(cls, value: str | None) -> str | None:
        value = value.strip() if value else None
        return value or None

    @model_validator(mode="after")
    def require_profile_change(self) -> "ProfileUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one profile field to update.")
        return self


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


class AdminFeedbackOut(FeedbackOut):
    user_id: int
    user_name: str
    user_email: str


class FeedbackStatusUpdate(BaseModel):
    status: Literal["new", "reviewed", "resolved"]


class AdminAccountStatusUpdate(BaseModel):
    is_active: bool


class GuestPassOut(BaseModel):
    id: int
    status: Literal["active", "redeemed", "expired"]
    created_at: datetime
    expires_at: datetime
    redeemed_at: datetime | None = None
    code: str | None = None


class GuestPassRedeemInput(BaseModel):
    code: str = Field(min_length=8, max_length=64)

    @field_validator("code")
    @classmethod
    def clean_guest_code(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Enter a guest pass code.")
        return value


class GuestPassRedeemOut(BaseModel):
    status: Literal["redeemed"]
    redeemed_at: datetime


class GuestPassValidateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: SecretStr = Field(min_length=16, max_length=64)

    @field_validator("code")
    @classmethod
    def clean_guest_code(cls, value: SecretStr) -> SecretStr:
        cleaned = value.get_secret_value().strip()
        if not cleaned:
            raise ValueError("Enter a guest pass code.")
        return SecretStr(cleaned)


class GuestPassValidateOut(BaseModel):
    valid: Literal[True] = True
    class_id: int
    original_price: Decimal
    final_price: Decimal = Decimal("0.00")
    currency: Literal["KZT"] = "KZT"
    expires_at: datetime


class AdminGuestPassOut(BaseModel):
    id: int
    status: Literal["active", "redeemed", "expired"]
    issuer_member_id: int
    issuer_name: str
    recipient_member_id: int | None = None
    recipient_name: str | None = None
    booking_id: int | None = None
    class_id: int | None = None
    class_name: str | None = None
    class_starts_at: datetime | None = None
    created_at: datetime
    expires_at: datetime
    redeemed_at: datetime | None = None


class ClassReviewCreate(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=2000)

    @field_validator("comment")
    @classmethod
    def clean_review_comment(cls, value: str) -> str:
        return value.strip()


class ClassReviewOut(BaseModel):
    id: int
    class_id: int
    member_name: str | None = None
    rating: int
    comment: str
    created_at: datetime
    updated_at: datetime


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
    average_rating: float | None = None
    review_count: int = 0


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
    branch_id: int | None = Field(default=None, ge=1)
    class_type: str | None = Field(default=None, max_length=100)
    difficulty_level: str | None = Field(default=None, max_length=40)
    exact_location: str | None = Field(default=None, max_length=150)
    what_to_bring: str | None = Field(default=None, max_length=2000)
    class_rules: str | None = Field(default=None, max_length=3000)
    cancellation_policy: str | None = Field(default=None, max_length=3000)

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
    branch_id: int | None = Field(default=None, ge=1)
    class_type: str | None = Field(default=None, max_length=100)
    difficulty_level: str | None = Field(default=None, max_length=40)
    exact_location: str | None = Field(default=None, max_length=150)
    what_to_bring: str | None = Field(default=None, max_length=2000)
    class_rules: str | None = Field(default=None, max_length=3000)
    cancellation_policy: str | None = Field(default=None, max_length=3000)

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
    average_rating: float | None = None
    review_count: int = 0
    branch_id: int | None = None
    branch_name: str | None = None
    branch_address: str | None = None
    difficulty_level: str | None = None
    trainer_specialization: str | None = None
    exact_location: str | None = None
    what_to_bring: str | None = None
    class_rules: str | None = None
    cancellation_policy: str | None = None

    @field_validator("starts_at", mode="before")
    @classmethod
    def sqlite_datetime_is_utc(cls, value: datetime) -> datetime:
        # SQLite stores timezone aware datetimes without the timezone marker.
        # Class creation sends UTC, so add that marker back in API responses.
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value


class ReviewableClassOut(BaseModel):
    booking_id: int
    gym_class: GymClassOut
    review: ClassReviewOut | None = None


class BookingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: str
    created_at: datetime | None = None
    gym_class: GymClassOut
    booking_type: Literal["single_session", "membership", "free", "guest_pass"] = "single_session"
    membership_name: str | None = None


class BookingHistoryEventOut(BaseModel):
    id: int
    booking_id: int
    status: str
    created_at: datetime | None = None
    gym_class: GymClassOut
    booking_type: Literal["single_session", "membership", "free", "guest_pass"] = "single_session"
    membership_name: str | None = None


class AdminUserCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=150)
    password: str = Field(min_length=10, max_length=128)
    role: RoleName
    trainer_id: int | None = Field(default=None, ge=1)

    @field_validator("name")
    @classmethod
    def clean_admin_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 2:
            raise ValueError("Enter a name with at least 2 characters.")
        return value

    @field_validator("email")
    @classmethod
    def clean_admin_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter a valid email address.")
        return value

    @field_validator("password")
    @classmethod
    def strong_admin_password(cls, value: str) -> str:
        if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
            raise ValueError("Use at least one letter and one number in your password.")
        return value

    @model_validator(mode="after")
    def require_explicit_trainer_link(self) -> "AdminUserCreate":
        if self.role == "trainer" and self.trainer_id is None:
            raise ValueError("Select the existing trainer record for this account.")
        if self.role != "trainer" and self.trainer_id is not None:
            raise ValueError("Only Trainer accounts can link to a trainer record.")
        return self


class UserRoleUpdate(BaseModel):
    role: RoleName
    trainer_id: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def require_explicit_trainer_link(self) -> "UserRoleUpdate":
        if self.role == "trainer" and self.trainer_id is None:
            raise ValueError("Select the existing trainer record for this account.")
        if self.role != "trainer" and self.trainer_id is not None:
            raise ValueError("Only Trainer accounts can link to a trainer record.")
        return self


AttendanceStatus = Literal["not_checked_in", "attended", "no_show"]


class AttendanceCheckInInput(BaseModel):
    code: str = Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")


class AttendanceCheckInOut(BaseModel):
    booking_id: int
    status: Literal["attended"]
    checked_in_at: datetime


class AttendanceMarkInput(BaseModel):
    status: Literal["attended", "not_checked_in"]


class AttendanceParticipantOut(BaseModel):
    booking_id: int
    member_name: str
    status: AttendanceStatus
    checked_in_at: datetime | None = None


class TrainerClassSessionOut(BaseModel):
    class_id: int
    class_name: str
    starts_at: datetime
    ends_at: datetime | None = None
    branch_id: int | None = None
    branch_name: str | None = None
    capacity: int
    booked_count: int
    available_seats: int
    attended_count: int
    can_view_check_in_code: bool
    can_mark_attendance: bool
    participants: list[AttendanceParticipantOut]


class TrainerDashboardOut(BaseModel):
    upcoming_classes: list[TrainerClassSessionOut]
    past_classes: list[TrainerClassSessionOut]


class TrainerCheckInCodeOut(BaseModel):
    class_id: int
    code: str
    starts_at: datetime
    expires_at: datetime


class MemberAttendanceOut(BaseModel):
    booking_id: int
    class_id: int
    class_name: str
    starts_at: datetime
    ends_at: datetime | None = None
    branch_name: str | None = None
    status: AttendanceStatus
    checked_in_at: datetime | None = None
    can_check_in: bool


class BranchCreate(BaseModel):
    branch_name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=3000)
    address: str | None = Field(default=None, max_length=250)
    city: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    opening_hours: str | None = Field(default=None, max_length=2000)
    facilities: list[str] = Field(default_factory=list, max_length=40)
    is_active: bool = True

    @field_validator("branch_name")
    @classmethod
    def clean_branch_name(cls, value: str) -> str:
        return " ".join(value.split())

    @field_validator("facilities")
    @classmethod
    def clean_facilities(cls, value: list[str]) -> list[str]:
        cleaned = [" ".join(item.split()) for item in value if item.strip()]
        if any(len(item) > 100 for item in cleaned):
            raise ValueError("Facility labels must be at most 100 characters.")
        return list(dict.fromkeys(cleaned))


class BranchUpdate(BaseModel):
    branch_name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=3000)
    address: str | None = Field(default=None, max_length=250)
    city: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    opening_hours: str | None = Field(default=None, max_length=2000)
    facilities: list[str] | None = Field(default=None, max_length=40)
    is_active: bool | None = None

    @field_validator("branch_name")
    @classmethod
    def clean_branch_update_name(cls, value: str | None) -> str | None:
        return " ".join(value.split()) if value else value

    @model_validator(mode="after")
    def require_branch_changes(self) -> "BranchUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one branch field to update.")
        return self


class BranchOut(BaseModel):
    id: int
    branch_name: str
    description: str | None = None
    address: str | None = None
    city: str | None = None
    phone: str | None = None
    opening_hours: str | None = None
    facilities: list[str]
    is_active: bool
    created_at: datetime | None = None


AccessScope = Literal["single_branch", "all_branches"]


class MembershipPlanCreate(BaseModel):
    plan_name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=3000)
    price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    duration_months: int = Field(ge=1, le=36)
    access_scope: AccessScope
    is_active: bool = True


class MembershipPlanUpdate(BaseModel):
    plan_name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=3000)
    price: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    duration_months: int | None = Field(default=None, ge=1, le=36)
    access_scope: AccessScope | None = None
    is_active: bool | None = None


class MembershipPlanOut(BaseModel):
    id: int
    plan_name: str
    description: str | None
    price: Decimal
    duration_months: int
    access_scope: AccessScope
    is_active: bool
    created_at: datetime | None


class MembershipOut(BaseModel):
    id: int
    plan_id: int
    plan_name: str
    price: Decimal
    duration_months: int
    access_scope: AccessScope
    branch_id: int | None
    branch_name: str | None
    start_date: date | None
    end_date: date | None
    status: Literal["pending", "active", "expired", "cancelled"]
    payment_id: int | None
    description: str | None = None
    cancel_at_period_end: bool = False
    days_remaining: int = 0
    lifecycle_available: bool = False
    scheduled_plan_id: int | None = None
    scheduled_plan_name: str | None = None
    scheduled_plan_description: str | None = None
    scheduled_duration_months: int | None = None
    scheduled_access_scope: AccessScope | None = None
    scheduled_branch_id: int | None = None
    scheduled_branch_name: str | None = None
    scheduled_effective_on: date | None = None
    scheduled_payment_id: int | None = None


class MembershipChangePreviewOut(BaseModel):
    membership_id: int
    current_plan_name: str
    target_plan_id: int
    target_plan_name: str
    target_price: Decimal
    target_duration_months: int
    target_description: str | None
    target_access_scope: AccessScope
    target_branch_id: int | None
    target_branch_name: str | None
    change_type: Literal["upgrade", "downgrade"]
    amount: Decimal
    currency: str = "KZT"
    effective_on: date
    remaining_days: int


class MembershipActionOut(BaseModel):
    membership_id: int
    action: Literal["purchased", "upgraded", "downgrade_scheduled", "renewed"]
    payment_id: int | None = None
    amount: Decimal
    effective_on: date
    activated: bool = True


class MembershipHistoryOut(BaseModel):
    id: int
    event_type: Literal[
        "purchased", "upgraded", "downgrade_scheduled", "plan_change_cancelled",
        "renewed", "cancelled", "reactivated", "expiration_reminder", "expired",
        "plan_change_applied",
    ]
    plan_name: str
    amount: Decimal
    payment_method: str | None = None
    payment_status: str | None = None
    effective_on: date | None = None
    created_at: datetime | None = None
    currency: str = "KZT"


class DemoPaymentSelection(BaseModel):
    payment_method_id: int | None = Field(default=None, ge=1)
    payment_method: Literal["apple_pay"] | None = None

    @model_validator(mode="after")
    def one_method_at_most(self):
        if self.payment_method_id is not None and self.payment_method is not None:
            raise ValueError("Choose one payment method.")
        return self


class MembershipOperationInput(DemoPaymentSelection):
    operation_key: str = Field(min_length=16, max_length=100)


class MembershipPlanChangeInput(MembershipOperationInput):
    target_plan_id: int = Field(ge=1)
    branch_id: int | None = Field(default=None, ge=1)


class MembershipCheckoutInput(DemoPaymentSelection):
    branch_id: int | None = Field(default=None, ge=1)
    operation_key: str | None = Field(default=None, min_length=16, max_length=100)


class MembershipCheckoutOut(BaseModel):
    checkout_url: str | None = None
    membership_id: int
    payment_id: int | None = None
    activated: bool = False


class BookingRequest(BaseModel):
    membership_id: int | None = Field(default=None, ge=1)
    guest_pass_code: SecretStr | None = Field(default=None, min_length=16, max_length=64)

    @field_validator("guest_pass_code")
    @classmethod
    def clean_booking_guest_code(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        cleaned = value.get_secret_value().strip()
        if not cleaned:
            raise ValueError("Enter a guest pass code.")
        return SecretStr(cleaned)

    @model_validator(mode="after")
    def only_one_booking_coverage(self) -> "BookingRequest":
        if self.membership_id is not None and self.guest_pass_code is not None:
            raise ValueError("Choose either a membership or a guest pass for this booking.")
        return self


class TrainerBranchUpdate(BaseModel):
    branch_ids: list[int] = Field(default_factory=list, max_length=50)

    @field_validator("branch_ids")
    @classmethod
    def unique_branch_ids(cls, value: list[int]) -> list[int]:
        if any(branch_id < 1 for branch_id in value):
            raise ValueError("Branch IDs must be positive.")
        return list(dict.fromkeys(value))


class DemoVisaCardCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    card_number: SecretStr
    expiry: str = Field(min_length=5, max_length=5)

    @field_validator("card_number")
    @classmethod
    def supported_test_visa(cls, value: SecretStr) -> SecretStr:
        number = re.sub(r"[\s-]", "", value.get_secret_value())
        if number != "4242424242424242":
            raise ValueError("Use a supported Visa test card.")
        return SecretStr(number)

    @field_validator("expiry")
    @classmethod
    def future_expiry(cls, value: str) -> str:
        match = re.fullmatch(r"(0[1-9]|1[0-2])/(\d{2})", value.strip())
        if not match:
            raise ValueError("Use expiry in MM/YY format.")
        month, short_year = (int(part) for part in match.groups())
        year = 2000 + short_year
        today = datetime.now(timezone.utc)
        if (year, month) < (today.year, today.month):
            raise ValueError("The card has expired.")
        return f"{month:02d}/{short_year:02d}"


class DemoPaymentInput(DemoPaymentSelection):
    @model_validator(mode="after")
    def require_method(self):
        if self.payment_method_id is None and self.payment_method is None:
            raise ValueError("Choose a payment method.")
        return self


class PromoQuoteInput(BaseModel):
    code: str = Field(min_length=1, max_length=32)


class PromoClassCheckoutInput(DemoPaymentInput):
    promo_code: str | None = Field(default=None, min_length=1, max_length=32)
    promo_expected_total: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=2)


class CheckoutOut(BaseModel):
    # Kept nullable for the existing checkout response shape. Demo checkout
    # never redirects to an external payment provider.
    checkout_url: str | None = None
    payment_id: int


class PaymentMethodOut(BaseModel):
    id: int
    provider: str
    brand: str | None
    last4: str | None
    is_active: bool
    created_at: datetime | None


SecurityQuestionKey = Literal["first_school", "childhood_city", "favorite_teacher"]


class SecurityQuestionUpdate(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    question_key: SecurityQuestionKey
    answer: str = Field(min_length=2, max_length=200)

    @field_validator("answer")
    @classmethod
    def normalize_security_answer(cls, value: str) -> str:
        return " ".join(value.casefold().split())


class PasswordRecoveryRequest(BaseModel):
    email: str = Field(min_length=5, max_length=150)

    @field_validator("email")
    @classmethod
    def normalize_recovery_email(cls, value: str) -> str:
        return value.strip().lower()


class PasswordRecoveryReset(BaseModel):
    token: str = Field(min_length=32, max_length=256)
    new_password: str = Field(min_length=10, max_length=128)

    @field_validator("new_password")
    @classmethod
    def strong_recovery_password(cls, value: str) -> str:
        if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
            raise ValueError("Use at least one letter and one number in your password.")
        return value


class SecurityRecoveryReset(BaseModel):
    email: str = Field(min_length=5, max_length=150)
    question_key: SecurityQuestionKey
    answer: str = Field(min_length=2, max_length=200)
    new_password: str = Field(min_length=10, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_security_email(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("answer")
    @classmethod
    def normalize_security_recovery_answer(cls, value: str) -> str:
        return " ".join(value.casefold().split())

    @field_validator("new_password")
    @classmethod
    def strong_security_recovery_password(cls, value: str) -> str:
        if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
            raise ValueError("Use at least one letter and one number in your password.")
        return value


class SecurityRecoveryVerify(BaseModel):
    email: str = Field(min_length=5, max_length=150)
    question_key: SecurityQuestionKey
    answer: str = Field(min_length=2, max_length=200)

    @field_validator("email")
    @classmethod
    def normalize_security_verify_email(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("answer")
    @classmethod
    def normalize_security_verify_answer(cls, value: str) -> str:
        return " ".join(value.casefold().split())


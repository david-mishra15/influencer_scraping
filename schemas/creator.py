from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class CreatorBase(BaseModel):
    username: str
    profile_url: str
    followers: int | None = None
    following: int | None = None
    posts: int | None = None
    bio: str | None = None
    profile_image_url: str | None = None
    category: str | None = None
    city: str | None = None
    state: str | None = None
    country: str = "India"
    email: str | None = None
    website: str | None = None
    verified: bool = False
    business_account: bool = False
    language: str | None = None
    last_post: date | None = None
    last_scraped: datetime | None = None


class CreatorCreate(CreatorBase):
    profile_url: str | HttpUrl


class CreatorUpdate(BaseModel):
    followers: int | None = None
    following: int | None = None
    posts: int | None = None
    bio: str | None = None
    profile_image_url: str | None = None
    category: str | None = None
    city: str | None = None
    state: str | None = None
    country: str | None = None
    email: str | None = None
    website: str | None = None
    verified: bool | None = None
    business_account: bool | None = None
    language: str | None = None
    last_post: date | None = None
    last_scraped: datetime | None = None


class CreatorRead(CreatorBase):
    id: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CreatorFilters(BaseModel):
    category: str | None = None
    city: str | None = None
    min_followers: int | None = Field(default=None, ge=0)
    max_followers: int | None = Field(default=None, ge=0)
    verified: bool | None = None
    limit: int = Field(default=50, ge=1, le=500)
    offset: int = Field(default=0, ge=0)

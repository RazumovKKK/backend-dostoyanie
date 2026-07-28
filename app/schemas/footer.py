"""
app/schemas/footer.py
"""
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class FooterField(BaseModel):
    """A custom footer field an admin adds themselves (label + value)."""
    label: str = ""
    value: str = ""


class FooterContacts(BaseModel):
    name: str = ""
    address: str = ""
    phone: str = ""
    phone_href: str = ""
    email: str = ""
    hours: str = ""
    telegram: str = ""
    extra: list[FooterField] = Field(default_factory=list)


class FooterPhoto(BaseModel):
    url: str
    caption: str = ""


class FooterRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    contacts: FooterContacts
    photos: list[FooterPhoto] = Field(default_factory=list)
    updated_at: datetime | None = None


class FooterUpdate(BaseModel):
    """Full content overwrite (the admin sends everything at once)."""
    contacts: FooterContacts
    photos: list[FooterPhoto] = Field(default_factory=list)


class UploadedFile(BaseModel):
    url: str
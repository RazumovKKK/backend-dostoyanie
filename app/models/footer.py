"""
Footer content model.

The single footer content row (singleton, id=1).
Stores JSON fields: text contacts + a list of photos.
"""
from datetime import datetime
from sqlalchemy import Integer, DateTime, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class FooterContent(Base):
    __tablename__ = "footer_content"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)

    # {"name","address","phone","phone_href","email","hours","telegram"}
    contacts: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)

    # [{"url": "/uploads/footer/ab12.jpg", "caption": "Our yard"}, ...]
    photos: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
    )
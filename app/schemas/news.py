from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class NewsCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1)
    path_to_file: Optional[str] = Field(None, max_length=255)


class NewsResponse(BaseModel):
    id: int
    title: str
    content: str
    path_to_file: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True

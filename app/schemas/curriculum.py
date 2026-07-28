from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class TopicMaterial(BaseModel):
    title: str = ""
    url: str = ""
    kind: str = "file"          # file | link | photo | video | ...
    filename: Optional[str] = None


class TopicCreate(BaseModel):
    subject_id: int
    quarter_id: int
    parent_id: Optional[int] = None
    title: str = Field(min_length=1, max_length=255)
    note: Optional[str] = None
    position: int = 0
    materials: List[TopicMaterial] = Field(default_factory=list)


class TopicUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    note: Optional[str] = None
    parent_id: Optional[int] = None       # for moving within the tree
    position: Optional[int] = None
    materials: Optional[List[TopicMaterial]] = None


class TopicNode(BaseModel):
    """A tree node with its children (recursive)."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    subject_id: int
    quarter_id: int
    parent_id: Optional[int] = None
    title: str
    note: Optional[str] = None
    position: int
    materials: List[TopicMaterial] = Field(default_factory=list)
    children: List["TopicNode"] = []


TopicNode.model_rebuild()  # for the recursive reference
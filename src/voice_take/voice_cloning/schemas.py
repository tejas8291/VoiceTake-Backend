"""User-reviewed preview and approval contracts."""
from typing import Annotated, Literal
from pydantic import BaseModel, Field, StringConstraints


class PreviewRequest(BaseModel):
    language: Literal['hi', 'en', 'hinglish'] = 'hi'
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=300)]


class ApprovalRequest(BaseModel):
    preview_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    similarity_confirmed: Literal[True]

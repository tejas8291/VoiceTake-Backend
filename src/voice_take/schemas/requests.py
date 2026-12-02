"""Validated request contracts shared by the local narration endpoints."""
from typing import Annotated, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, model_validator

from voice_take.domain.voices import LanguageChoice

Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\r\n]+$")]
Alias = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\r\n\[\]]+$")]
CharacterId = Annotated[str, StringConstraints(
    min_length=36, max_length=36,
    pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$",
)]
Style = Literal["auto", "conversational", "curious", "suspenseful", "energetic", "warm", "storytelling", "horror", "sad", "happy", "angry", "warning", "reveal"]


class Scene(BaseModel):
    text: Line
    character_id: Optional[CharacterId] = None
    style: Style = "auto"
    kind: Literal["narration", "dialogue"] = "narration"
    speed: Literal["slow", "normal", "fast"] = "normal"
    speaker: Literal["narrator", "hindi-natural-female", "hindi-natural-male", "hindi-natural-male-psi"] = "narrator"
    gain_db: float = Field(default=0, ge=-12, le=6, allow_inf_nan=False)
    pause_before_ms: int = Field(default=0, ge=0, le=5000)
    pause_after_ms: int = Field(default=0, ge=0, le=5000)


class Generation(BaseModel):
    request_id: Optional[UUID] = None
    project_id: Optional[UUID] = None
    language: LanguageChoice = "en"
    voice_id: Optional[Annotated[str, StringConstraints(max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")]] = None
    segment_gap_ms: Optional[int] = Field(default=None, ge=0, le=5000)
    scenes: list[Scene] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def check_length(self):
        if sum(len(scene.text) for scene in self.scenes) > 20000:
            raise ValueError("The script exceeds 20000 characters.")
        return self


class SegmentPreview(Generation):
    index: int = Field(ge=0, lt=200)


class Retake(BaseModel):
    index: int = Field(ge=0, lt=200)
    scene: Scene
    keep_timing: bool = True


class LineRestore(BaseModel):
    source_take_id: UUID
    request_id: UUID
    keep_timing: bool = True


class Pronunciation(BaseModel):
    written: Alias
    spoken: Alias


class PronunciationPreview(SegmentPreview):
    pronunciation: Pronunciation



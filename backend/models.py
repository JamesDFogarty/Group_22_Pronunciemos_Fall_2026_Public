from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

UID = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=128)]
Sentence = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=1000)]
Identifier = Annotated[str, StringConstraints(min_length=1, max_length=64, pattern=r"^[\w -]+$")]
Counter = Annotated[int, Field(ge=0, le=1_000_000)]
Topic = Annotated[int, Field(ge=0, le=5)]
Dialect = Literal[
    "latam", "spain", "argentina", "puerto_rico", "mexico", "caribe",
    "a", "e", "i", "o", "u", "soft_consonants", "hard_consonants",
    "vowel_consonant_combos", "ñ", "rr", "ll", "ch", "qu",
    "ai", "ue", "eu", "au", "ei", "ia", "io", "oi", "ui", "ie", "accent_marks",
]


class APIModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class AudioData(APIModel):
    # Includes bounded optional data-URL metadata; decoded limit is enforced too.
    base64_data: Annotated[str, StringConstraints(min_length=1, max_length=2_796_400)]
    mime_type: Annotated[str, StringConstraints(min_length=1, max_length=100)] = "audio/webm"


class TranscriptionData(AudioData):
    sentence: Sentence
    dialect: Dialect
    difficulty: Identifier | None = None


FeedbackText = Annotated[str, StringConstraints(max_length=128)]
HeardText = Annotated[str, StringConstraints(max_length=1000)]
FeedbackRow = tuple[FeedbackText, Literal["True", "False"], Literal["True", "False"], FeedbackText] | tuple[FeedbackText, Literal["True", "False"], Literal["True", "False"], FeedbackText, HeardText | None]


class CoachingData(APIModel):
    sentence: Sentence
    dialect: Dialect = "latam"
    failed_letters: Annotated[list[FeedbackText], Field(max_length=1000)] = Field(default_factory=list)
    azure_results: Annotated[list[FeedbackRow], Field(max_length=1000)] = Field(default_factory=list)
    base64_data: Annotated[str, StringConstraints(min_length=1, max_length=2_796_400)] | None = None
    mime_type: Annotated[str, StringConstraints(min_length=1, max_length=100)] = "audio/webm"

    @field_validator("azure_results", mode="before")
    @classmethod
    def json_rows(cls, value):
        # JSON represents tuples as arrays. All member types stay strict.
        if isinstance(value, list):
            return [tuple(row) if isinstance(row, list) else row for row in value]
        return value

class SignUpSchema(BaseModel):
    email:str
    password:str
    displayName:str

class LoginSchema(BaseModel):
    email:str
    password:str

class ChunkSchema(BaseModel):
    lesson:str
    chunk:str
    completed:bool
    completionDate:str

class BaseSchema(APIModel):
    id: UID

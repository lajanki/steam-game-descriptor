# Data models for various message formats.

from dataclasses import dataclass
from typing import Literal, TypedDict

ReviewSentiment = Literal["positive", "negative"]


class SnapshotMetadata(TypedDict):
    """Source metadata for a snapshot."""
    source: str


class SnapshotReviews(TypedDict):
    """Review texts grouped by recommendation."""
    positive: list[str]
    negative: list[str]


class StoreSnapshot(TypedDict):
    """Formatted store data for a training snapshot."""
    detailed_description: str
    requirements: dict[str, set[str]]
    ratings: list[str]
    metadata: SnapshotMetadata


class TrainingSnapshot(StoreSnapshot):
    """Training snapshot combining store data and reviews."""
    reviews: SnapshotReviews


@dataclass
class _SystemRequirementsConfig:
    """Model for additional system requirements."""
    sound_card: bool
    additional_notes: bool

@dataclass
class DescriptionConfig:
    """Model for main description configuration."""
    extended_title: bool
    num_paragraphs: int
    num_features: int
    num_subsections: int
    tagline: bool
    review_sentiments: list[ReviewSentiment]
    system_requirements: _SystemRequirementsConfig

@dataclass
class GeneratedReview:
    """A generated review and its recommendation."""
    sentiment: ReviewSentiment
    text: str

@dataclass
class GameDescription:
    """Model for a generated game description."""
    description: str
    features: list[str]
    tagline: str
    tags: dict
    developer: str
    system_requirements: list[dict]
    screenshots: list[str]
    reviews: list[GeneratedReview]

@dataclass
class TagSet:
    """Model for a set of tags."""
    genre: str
    context: list[str]
    extra: list[str]
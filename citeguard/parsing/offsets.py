"""Character-level provenance, including explicit synthetic characters."""

from dataclasses import dataclass

from .locations import SourceSpan


@dataclass(frozen=True, slots=True)
class CharacterOrigin:
    source_spans: tuple[SourceSpan, ...] = ()


@dataclass(frozen=True)
class OffsetMap:
    origins: tuple[CharacterOrigin, ...]


@dataclass(frozen=True)
class LogicalTextWindow:
    window_id: str
    analysis_text: str
    character_origins: tuple[CharacterOrigin, ...]
    contributing_block_ids: tuple[str, ...]

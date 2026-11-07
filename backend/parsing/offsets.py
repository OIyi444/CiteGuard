"""将 analysis_text 的字符映射回文档 raw_text。

提取器可能标准化空白或组合 block；OffsetMap 保留原始范围，供 validation 与后续 finding 使用。"""

from dataclasses import dataclass

from .locations import SourceSpan


@dataclass(frozen=True, slots=True)
class CharacterOrigin:
    """Raw SourceSpans for one analysis character; empty for inserted text."""

    source_spans: tuple[SourceSpan, ...] = ()


@dataclass(frozen=True)
class OffsetMap:
    """TextBlock.analysis_text 每个字符对应一个 origin；跨 block 来源由 LogicalTextWindow 处理。"""

    origins: tuple[CharacterOrigin, ...]


@dataclass(frozen=True)
class LogicalTextWindow:
    """暂时组合已命名 TextBlock 的文字，同时保留各自 SourceSpan。"""

    window_id: str
    analysis_text: str
    character_origins: tuple[CharacterOrigin, ...]
    contributing_block_ids: tuple[str, ...]

"""Map analysis_text characters back to document raw_text. / 将分析文字的字符映射回文档原文。

Whitespace normalisation or block reconstruction must retain source ranges
for validation and findings. / 空白标准化或跨 block 重建仍须保留原文范围。
"""

from dataclasses import dataclass

from .locations import SourceSpan


@dataclass(frozen=True, slots=True)
class CharacterOrigin:
    """Store raw SourceSpans for one analysis character; empty for inserted text. / 保存一个分析字符的原文来源；插入字符则为空。"""

    source_spans: tuple[SourceSpan, ...] = ()


@dataclass(frozen=True)
class OffsetMap:
    """Map each TextBlock analysis character to an origin; LogicalTextWindow handles cross-block text. / 映射 TextBlock 每个分析字符的来源；跨 block 文字由 LogicalTextWindow 处理。"""

    origins: tuple[CharacterOrigin, ...]


@dataclass(frozen=True)
class LogicalTextWindow:
    """Combine named TextBlocks temporarily while retaining each SourceSpan. / 暂时组合指定 TextBlock，并保留各自的 SourceSpan。"""

    window_id: str
    analysis_text: str
    character_origins: tuple[CharacterOrigin, ...]
    contributing_block_ids: tuple[str, ...]

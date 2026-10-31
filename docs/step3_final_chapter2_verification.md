# Chapter 2 V6 real-document verification

Two project copies named `CiteGuard_Chapter_2_V6.docx` were verified with the actual Step 1 DOCX extractor and Step 3 pipeline:

| Copy | SHA-256 | Original nonempty reference paragraphs | Step 3 entries | Individually verified |
| --- | --- | ---: | ---: | --- |
| `sources/CiteGuard_Chapter_2_V6.docx` | `dda57237eaaae775db47f5173732991dc03c2555659f29eb443c052fa7f7a84b` | 29 | 29 | 29/29 |
| `output/CiteGuard_Chapter_2_V6.docx` | `4c6749aeec744ad8171112d5a0e0a7063a07c723a64a63181e8d3750020eb544` | 29 | 29 | 29/29 |

The copies differ as files, so each was checked separately. For every original nonempty paragraph after the unique References heading, `review_tools/verify_chapter2.py` asserted the corresponding entry index, exact `raw_text`, exactly one distinct source span, the span's original DOCX paragraph index, and byte-for-byte text recovered from the span's raw offsets. This checks boundaries, order, duplication and provenance in addition to count. The complete per-entry results, including paragraph indices, entry IDs, text hashes, status and source offsets, are in `test_results/step3_final_chapter2_verification.json`. The original DOCX files are not redistributed in the review ZIP.

The six previously missed starts now appear as independent entries in both copies:

| Entry | Start | Status |
| ---: | --- | --- |
| 11 | `dos Santos, E. A., ... (2024)` | `CONFIDENT` |
| 17 | `HumanFlow. (2026, August 15)` | `AMBIGUOUS` |
| 24 | `Recite. (n.d.-a)` | `AMBIGUOUS` |
| 25 | `Recite. (n.d.-b)` | `AMBIGUOUS` |
| 26 | `ScholarBits. (n.d.-a)` | `AMBIGUOUS` |
| 27 | `ScholarBits. (n.d.-b)` | `AMBIGUOUS` |

Both extractions were `PARTIAL` while the reference region was `FOUND`. The independent per-paragraph comparison confirmed all 29 entry texts and spans despite the document-level extraction status. The 24 author/date entries were `CONFIDENT`; the five organisation/date entries were `AMBIGUOUS` because their authorship boundary is less certain. This verification concerns these two files only and is not a corpus-level accuracy estimate.

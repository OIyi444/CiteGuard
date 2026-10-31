"""Fresh-process synthetic Step 3 timing and memory samples."""

import ctypes
import json
import sys
import time
import tracemalloc
from io import BytesIO

import pymupdf
from docx import Document

from citeguard.parsing import CitationStyle
from citeguard.parsing.docx_extractor import extract_docx
from citeguard.parsing.pdf_extractor import extract_pdf
from citeguard.parsing.reference_entry_segmenter import build_reference_parsing_result


class _ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_ulong), ("page_fault_count", ctypes.c_ulong),
                ("peak_working_set_size", ctypes.c_size_t),
                ("working_set_size", ctypes.c_size_t),
                ("quota_peak_paged_pool_usage", ctypes.c_size_t),
                ("quota_paged_pool_usage", ctypes.c_size_t),
                ("quota_peak_non_paged_pool_usage", ctypes.c_size_t),
                ("quota_non_paged_pool_usage", ctypes.c_size_t),
                ("pagefile_usage", ctypes.c_size_t),
                ("peak_pagefile_usage", ctypes.c_size_t)]


def working_set_mib():
    counters = _ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    get_process = ctypes.windll.kernel32.GetCurrentProcess
    get_process.restype = ctypes.c_void_p
    get_memory = ctypes.windll.psapi.GetProcessMemoryInfo
    get_memory.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong)
    if not get_memory(get_process(), ctypes.byref(counters), counters.cb):
        raise OSError("GetProcessMemoryInfo failed")
    return round(counters.working_set_size / 1048576, 2)


def docx_source(body_count, reference_count):
    document = Document()
    for index in range(body_count):
        document.add_paragraph(f"Body paragraph {index}: ordinary academic text.")
    document.add_heading("References", level=1)
    for index in range(reference_count):
        document.add_paragraph(f"Author{index}, A. (2022). Example study {index}. Journal, 2, 1-5.")
    stream = BytesIO()
    document.save(stream)
    return extract_docx(stream.getvalue(), document_id="bench-docx", filename="bench.docx",
                        citation_style=CitationStyle.APA7)


def pdf_source(body_count, reference_count):
    lines = [f"Body paragraph {index}: ordinary academic text." for index in range(body_count)]
    lines.append("References")
    lines.extend(f"[{index + 1}] A. Author, Example study {index}, Journal, 2022."
                 for index in range(reference_count))
    document = pymupdf.open()
    for start in range(0, len(lines), 28):
        page = document.new_page(width=600, height=800)
        for index, line in enumerate(lines[start:start + 28]):
            page.insert_text((40, 65 + index * 24), line, fontsize=10)
    payload = document.tobytes()
    document.close()
    return extract_pdf(payload, document_id="bench-pdf", filename="bench.pdf",
                       citation_style=CitationStyle.IEEE)


SCENARIOS = {
    "short_docx": lambda: docx_source(5, 2),
    "ordinary_docx": lambda: docx_source(100, 40),
    "long_docx": lambda: docx_source(300, 200),
    "ordinary_pdf": lambda: pdf_source(100, 40),
    "long_pdf": lambda: pdf_source(300, 200),
}


if __name__ == "__main__":
    scenario = sys.argv[1]
    source = SCENARIOS[scenario]()
    before = working_set_mib()
    started = time.perf_counter()
    result = build_reference_parsing_result(source)
    elapsed = time.perf_counter() - started
    tracemalloc.start()
    traced_started = time.perf_counter()
    traced_result = build_reference_parsing_result(source)
    traced_elapsed = time.perf_counter() - traced_started
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert traced_result == result
    print(json.dumps({"scenario": scenario, "format": source.document.file_type.value,
                      "blocks": len(source.text_blocks), "entries": len(result.reference_entries),
                      "status": result.reference_region.status.value,
                      "seconds_step3": round(elapsed, 3),
                      "seconds_step3_with_tracemalloc": round(traced_elapsed, 3),
                      "working_set_before_mib": before,
                      "working_set_after_mib": working_set_mib(),
                      "python_peak_allocated_mib": round(peak / 1048576, 2)}))

"""Run each DOCX length in a fresh Windows process; report live and peak memory."""

import ctypes
import gc
import json
import sys
import tracemalloc
from ctypes import wintypes
from io import BytesIO

from docx import Document

from citeguard.parsing import CitationStyle, extract_docx


class ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
        (name, ctypes.c_size_t) for name in (
            "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
            "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
            "PagefileUsage", "PeakPagefileUsage",
        )
    ]


def working_set_bytes():
    counters = ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    process = kernel.GetCurrentProcess()
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD)
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    if not psapi.GetProcessMemoryInfo(process, ctypes.byref(counters), counters.cb):
        raise OSError(ctypes.get_last_error(), "GetProcessMemoryInfo failed")
    return counters.WorkingSetSize, counters.PeakWorkingSetSize


def main(length):
    document = Document()
    document.add_paragraph("A" * length)
    stream = BytesIO()
    document.save(stream)
    data = stream.getvalue()
    del document, stream
    gc.collect()
    initial, _ = working_set_bytes()
    tracemalloc.start()
    result = extract_docx(data, document_id="memory-sample", filename="memory.docx",
                          citation_style=CitationStyle.APA7)
    gc.collect()
    final, process_peak = working_set_bytes()
    traced_current, traced_peak = tracemalloc.get_traced_memory()
    block = result.text_blocks[0]
    assert len(block.raw_text) == length
    assert len(block.offset_map.origins) == length
    assert block.offset_map.origins[length - 1].source_spans[0].end_offset == length
    print(json.dumps({
        "characters": length,
        "status": result.extraction_status.value,
        "initial_working_set_mb": round(initial / 1048576, 2),
        "final_working_set_mb": round(final / 1048576, 2),
        "peak_working_set_mb": round(process_peak / 1048576, 2),
        "extraction_working_set_delta_mb": round((final - initial) / 1048576, 2),
        "tracemalloc_current_mb": round(traced_current / 1048576, 2),
        "tracemalloc_peak_mb": round(traced_peak / 1048576, 2),
    }))


if __name__ == "__main__":
    main(int(sys.argv[1]))

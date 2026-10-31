"""Fresh-process Step 2 timing and working-set measurements on Windows."""

import ctypes
import gc
import json
import sys
from ctypes import wintypes
from io import BytesIO
from time import perf_counter

import pymupdf
from reportlab.pdfgen import canvas

from citeguard.parsing import CitationStyle
from citeguard.parsing.pdf_extractor import extract_pdf_with_geometry


class MemoryCounters(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
        (name, ctypes.c_size_t) for name in (
            "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
            "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
            "PagefileUsage", "PeakPagefileUsage",
        )
    ]


def memory_bytes():
    values = MemoryCounters()
    values.cb = ctypes.sizeof(values)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD)
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(values), values.cb):
        raise OSError(ctypes.get_last_error(), "GetProcessMemoryInfo failed")
    return values.WorkingSetSize, values.PeakWorkingSetSize


def make_input(scenario):
    if scenario == "many_spans":
        output = BytesIO()
        sheet = canvas.Canvas(output, pagesize=(600, 800))
        for page_index in range(10):
            for line in range(20):
                text = sheet.beginText(40, 760 - line * 25)
                for span in range(10):
                    text.setFont("Helvetica-Bold" if span % 2 else "Helvetica", 9)
                    text.textOut(f"S{page_index}-{line}-{span} ")
                sheet.drawText(text)
            sheet.showPage()
        sheet.save()
        return output.getvalue()
    specs = {"small": (1, 10), "academic": (20, 15), "complex": (5, 40)}
    pages, lines = specs[scenario]
    document = pymupdf.open()
    for page_index in range(pages):
        page = document.new_page(width=600, height=800)
        for line in range(lines):
            x = (40 if line % 2 == 0 else 340) if scenario == "complex" else 40
            y = 50 + (line // 2) * 30 if scenario == "complex" else 50 + line * 22
            page.insert_text((x, y), f"Page {page_index + 1} line {line + 1} reference text", fontsize=10)
    data = document.tobytes(no_new_id=True)
    document.close()
    return data


def main(scenario):
    data = make_input(scenario)
    gc.collect()
    before, _ = memory_bytes()
    start = perf_counter()
    result, geometry = extract_pdf_with_geometry(data, document_id=scenario,
                                                 filename=f"{scenario}.pdf",
                                                 citation_style=CitationStyle.APA7)
    elapsed = perf_counter() - start
    gc.collect()
    after, peak = memory_bytes()
    assert len(geometry.character_rects) == len(result.text_blocks)
    print(json.dumps({"scenario": scenario, "bytes": len(data),
                      "pages": result.document.page_count, "blocks": len(result.text_blocks),
                      "characters": sum(len(block.raw_text) for block in result.text_blocks),
                      "status": result.extraction_status.value,
                      "diagnostic_codes": sorted({item.code for item in result.diagnostics}),
                      "seconds": round(elapsed, 3),
                      "initial_working_set_mib": round(before / 1048576, 2),
                      "final_working_set_mib": round(after / 1048576, 2),
                      "peak_working_set_mib": round(peak / 1048576, 2)}))


if __name__ == "__main__":
    main(sys.argv[1])

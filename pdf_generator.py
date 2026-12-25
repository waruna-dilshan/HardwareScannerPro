from __future__ import annotations

from fpdf import FPDF
from fpdf.enums import XPos, YPos
from fpdf.fonts import FontFace
from PIL import Image

from branding import APP_NAME, APP_VERSION, DEVELOPER, DEVELOPER_LINE, resource_path
from scanner_engine import ADVISORY, MISMATCH, VERIFIED, compare_snapshots

NAVY = (11, 27, 51)
ACCENT = (37, 99, 235)
INK = (16, 24, 40)
MUTED = (102, 112, 133)
RULE = (221, 226, 233)
PANEL = (244, 246, 250)
WHITE = (255, 255, 255)
HEAD = (38, 50, 71)

TONES = {
    "ok": {"fg": (21, 113, 67), "bg": (230, 246, 237)},
    "warn": {"fg": (146, 64, 14), "bg": (254, 243, 220)},
    "bad": {"fg": (155, 28, 28), "bg": (254, 226, 226)},
}
STATUS_TONE = {VERIFIED: "ok", ADVISORY: "warn", MISMATCH: "bad"}
STATUS_LABEL = {VERIFIED: "Verified", ADVISORY: "Advisory", MISMATCH: "Mismatch"}

_REPLACE = {
    "\u2014": "-", "\u2013": "-", "\u2018": "'", "\u2019": "'", "\u201c": '"',
    "\u201d": '"', "\u2192": "->", "\u2022": "-", "\u2026": "...", "\u00a0": " ",
}


def _t(value) -> str:
    """The built-in PDF fonts are Latin-1 only; replace what they cannot draw instead of crashing."""
    text = "" if value is None else str(value)
    for src, dst in _REPLACE.items():
        text = text.replace(src, dst)
    return text.encode("latin-1", "replace").decode("latin-1")


def _load_logo():
    path = resource_path("logo.ico")
    if not path:
        return None
    try:
        img = Image.open(path)
        img.load()
        return img.convert("RGBA")
    except Exception:
        return None


def _load_lyra_mark():
    path = resource_path("lyra_logo.png")
    if not path:
        return None
    try:
        img = Image.open(path)
        img.load()
        return img.convert("RGBA")
    except Exception:
        return None


class AuditPDF(FPDF):
    BOTTOM = 18

    def __init__(self, title: str, subtitle: str, report_id: str, seal: str):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.doc_title = _t(title)
        self.doc_subtitle = _t(subtitle)
        self.report_id = _t(report_id)
        self.seal_short = _t(seal[:12]) if seal else "N/A"
        self.logo = _load_logo()
        self.set_margins(10, 10, 10)
        self.set_auto_page_break(True, margin=self.BOTTOM)
        self.alias_nb_pages()
        self.set_title(self.doc_title)
        self.set_author(DEVELOPER)
        self.set_creator(f"{APP_NAME} v{APP_VERSION}")
        self.set_subject("Hardware component integrity audit")

    # ---- page furniture
    def header(self):
        if self.page_no() == 1:
            self.set_fill_color(*NAVY)
            self.rect(0, 0, 210, 32, "F")
            self.set_fill_color(*ACCENT)
            self.rect(0, 32, 210, 1.2, "F")
            x = 12
            if self.logo is not None:
                self.image(self.logo, x=12, y=7, w=17, h=17)
                x = 33
            self.set_xy(x, 8)
            self.set_font("Helvetica", "B", 15)
            self.set_text_color(*WHITE)
            self.cell(120, 7, self.doc_title)
            self.set_xy(x, 16)
            self.set_font("Helvetica", "", 8.5)
            self.set_text_color(176, 192, 220)
            self.cell(120, 5, self.doc_subtitle)

            self.set_xy(150, 8)
            self.set_font("Helvetica", "", 7.5)
            self.cell(48, 4, "Report ID", align="R")
            self.set_xy(150, 12.5)
            self.set_font("Courier", "B", 9)
            self.set_text_color(*WHITE)
            self.cell(48, 5, self.report_id, align="R")
            self.set_xy(150, 22)
            self.set_font("Helvetica", "", 7.5)
            self.set_text_color(176, 192, 220)
            self.cell(48, 4, _t(DEVELOPER_LINE), align="R")
            self.set_y(41)
        else:
            self.set_fill_color(*NAVY)
            self.rect(0, 0, 210, 11, "F")
            self.set_fill_color(*ACCENT)
            self.rect(0, 11, 210, 0.7, "F")
            self.set_xy(12, 3)
            self.set_font("Helvetica", "B", 8.5)
            self.set_text_color(*WHITE)
            self.cell(120, 5, self.doc_title)
            self.set_font("Courier", "", 8)
            self.set_xy(150, 3)
            self.cell(48, 5, self.report_id, align="R")
            self.set_y(18)
        self.set_text_color(*INK)

    def footer(self):
        self.set_draw_color(*RULE)
        self.line(10, 297 - 14, 200, 297 - 14)
        self.set_y(-12.5)
        self.set_font("Helvetica", "", 7)
        self.set_text_color(*MUTED)
        self.cell(100, 5, _t(f"{APP_NAME} v{APP_VERSION}   |   {DEVELOPER_LINE}"))
        self.cell(45, 5, f"Seal {self.seal_short}", align="C")
        self.cell(45, 5, f"Page {self.page_no()} of {{nb}}", align="R")

    # ---- building blocks
    def need(self, height: float):
        if self.get_y() + height > 297 - self.BOTTOM:
            self.add_page()

    def section(self, title: str, need: float = 30):
        self.need(need)
        self.ln(4)
        y = self.get_y()
        self.set_fill_color(*ACCENT)
        self.rect(10, y, 1.2, 6.5, "F")
        self.set_xy(13.5, y)
        self.set_font("Helvetica", "B", 10)
        self.set_text_color(*NAVY)
        self.cell(0, 6.5, _t(title), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(1.5)
        self.set_text_color(*INK)

    def kv_table(self, rows):
        """rows: (label, value) or (label, value, True) when the value is an identifier."""
        self.set_draw_color(*RULE)
        self.set_fill_color(*WHITE)
        self.set_font("Helvetica", "", 8.5)
        with self.table(
            col_widths=(48, 142),
            first_row_as_headings=False,
            borders_layout="HORIZONTAL_LINES",
            line_height=5,
            padding=(1.3, 2),
            width=190,
        ) as table:
            for item in rows:
                label, value = item[0], item[1]
                mono = len(item) > 2 and item[2]
                row = table.row()
                row.cell(_t(label), style=FontFace(emphasis="B", color=HEAD, fill_color=PANEL))
                style = FontFace(family="Courier", size_pt=8.2, color=INK) if mono else FontFace(color=INK)
                row.cell(_t(value), style=style)

    def compare_table(self, section: dict):
        self.section(section["title"], need=38)
        self.set_draw_color(*RULE)
        self.set_fill_color(*WHITE)
        self.set_font("Helvetica", "", 8)
        with self.table(
            col_widths=(38, 60, 60, 32),
            text_align=("LEFT", "LEFT", "LEFT", "CENTER"),
            headings_style=FontFace(emphasis="B", color=WHITE, fill_color=HEAD),
            borders_layout="HORIZONTAL_LINES",
            line_height=4.6,
            padding=(1.4, 2),
            width=190,
        ) as table:
            head = table.row()
            for text in ("Component", "Before service (baseline)", "After service (current)", "Result"):
                head.cell(text)
            for r in section["rows"]:
                tone = TONES[STATUS_TONE[r["status"]]]
                bad = r["status"] == MISMATCH
                row = table.row()
                row.cell(_t(r["label"]), style=FontFace(emphasis="B", color=HEAD))
                row.cell(_t(r["before"]), style=FontFace(size_pt=7.8, color=INK))
                row.cell(
                    _t(r["after"]),
                    style=FontFace(emphasis="B" if bad else None, size_pt=7.8, color=tone["fg"] if bad else INK),
                )
                row.cell(
                    STATUS_LABEL[r["status"]],
                    style=FontFace(emphasis="B", color=tone["fg"], fill_color=tone["bg"]),
                )
                if r.get("note"):
                    ntone = TONES["bad" if r.get("note_type") == "critical" else "warn"]
                    note_row = table.row()
                    note_row.cell(
                        _t(r["note"]),
                        colspan=4,
                        style=FontFace(emphasis="I", size_pt=7.3, color=ntone["fg"], fill_color=ntone["bg"]),
                    )

    def verdict_panel(self, result: dict, integrity_ok: bool, seal_matches: bool | None):
        if not integrity_ok or seal_matches is False:
            tone, title = TONES["bad"], "Baseline file failed its integrity check"
            if seal_matches is False and integrity_ok:
                sub = "The seal inside the baseline file does not match the seal printed on your certificate. Treat this comparison as unverified."
            else:
                sub = "The baseline file was modified after it was captured. Treat this comparison as unverified."
        elif result["verdict"] == "FAIL":
            n = result["mismatch_count"]
            tone, title = TONES["bad"], f"{n} hardware discrepanc{'y' if n == 1 else 'ies'} detected"
            sub = "One or more identifiers differ from the baseline. Review the highlighted items below and confirm them by physical inspection."
        elif result["verdict"] == "ADVISORY":
            n = result["advisory_count"]
            tone, title = TONES["warn"], "No component replacement detected"
            sub = f"{n} item{'s' if n != 1 else ''} need a closer look, such as blank serials or components that moved position."
        else:
            tone, title = TONES["ok"], "All hardware identifiers match the baseline"
            sub = "No component replacement was detected between the two scans."

        self.need(44)
        y = self.get_y() + 1
        h = 30
        self.set_fill_color(*tone["bg"])
        self.rect(10, y, 190, h, "F")
        self.set_fill_color(*tone["fg"])
        self.rect(10, y, 2.2, h, "F")

        self.set_xy(16, y + 4)
        self.set_font("Helvetica", "B", 12)
        self.set_text_color(*tone["fg"])
        self.cell(100, 6, _t(title))
        self.set_xy(16, y + 12)
        self.set_font("Helvetica", "", 8.2)
        self.set_text_color(*INK)
        self.multi_cell(96, 4, _t(sub))

        stats = (
            (result["total_count"], "Checked", INK),
            (result["verified_count"], "Verified", TONES["ok"]["fg"]),
            (result["advisory_count"], "Advisory", TONES["warn"]["fg"]),
            (result["mismatch_count"], "Mismatch", TONES["bad"]["fg"]),
        )
        x = 120
        for value, label, color in stats:
            self.set_xy(x, y + 6)
            self.set_font("Helvetica", "B", 17)
            self.set_text_color(*color)
            self.cell(19, 9, str(value), align="C")
            self.set_xy(x, y + 16)
            self.set_font("Helvetica", "", 7.5)
            self.set_text_color(*MUTED)
            self.cell(19, 4, label, align="C")
            x += 20
        self.set_y(y + h + 3)
        self.set_text_color(*INK)

    def legend(self):
        y = self.get_y()
        x = 10
        items = (
            (TONES["ok"], "Verified: identifier matches the baseline"),
            (TONES["warn"], "Advisory: needs a closer look"),
            (TONES["bad"], "Mismatch: identifier differs or is missing"),
        )
        self.set_font("Helvetica", "", 7.3)
        for tone, text in items:
            self.set_fill_color(*tone["fg"])
            self.rect(x, y + 1.2, 2.6, 2.6, "F")
            self.set_xy(x + 4, y)
            self.set_text_color(*MUTED)
            self.cell(58, 5, text)
            x += 63.5
        self.set_y(y + 6)
        self.set_text_color(*INK)

    def verification_basis(self):
        self.section("VERIFICATION BASIS AND LIMITS", need=64)
        text = (
            "1. Data source. Identifiers are read through Windows CIM/WMI (Win32_BIOS, Win32_BaseBoard, Win32_Processor, "
            "Get-PhysicalDisk, Win32_PhysicalMemory, Win32_Battery, Get-NetAdapter). These report values exposed by SMBIOS tables, "
            "storage controller firmware, memory SPD data and network adapter hardware.\n"
            "2. Why identifiers matter. Serial numbers, part numbers and burned-in MAC addresses are programmed by the manufacturer. "
            "Windows updates, driver reinstalls, dust cleaning and formatting do not normally change them, so a mismatch is strong "
            "evidence of component replacement and should be confirmed by physical inspection.\n"
            "3. Limits. Some OEM parts report blank or generic serials; these are shown as Advisory rather than Verified. USB adapters "
            "and docks can change the network adapter list.\n"
            "4. Integrity seal. The baseline record carries a SHA-256 seal calculated at capture time and printed on the certificate. "
            "Editing the JSON file changes its seal. Keep the printed or PDF certificate as an independent reference of the original seal."
        )
        self.set_fill_color(*PANEL)
        self.set_draw_color(*RULE)
        self.set_font("Helvetica", "", 7.9)
        self.set_text_color(55, 65, 81)
        self.multi_cell(190, 4.2, _t(text), border=1, fill=True, padding=3, align="L")
        self.set_text_color(*INK)

    def signature_block(self, left: str, right: str):
        self.need(52)
        self.ln(7)
        y = self.get_y()
        for x, title in ((10, left), (108, right)):
            self.set_draw_color(*RULE)
            self.rect(x, y, 92, 38)
            self.set_xy(x + 3, y + 2.5)
            self.set_font("Helvetica", "B", 8.5)
            self.set_text_color(*NAVY)
            self.cell(86, 5, _t(title))
            for i, label in enumerate(("Name", "Signature", "Date")):
                yy = y + 12 + i * 8.5
                self.set_xy(x + 3, yy)
                self.set_font("Helvetica", "", 7.5)
                self.set_text_color(*MUTED)
                self.cell(18, 4, label)
                self.set_draw_color(150, 158, 172)
                self.line(x + 22, yy + 4, x + 88, yy + 4)
        self.set_y(y + 38)
        self.set_text_color(*INK)

    def about_block(self):
        self.need(22)
        self.ln(6)
        y = self.get_y()
        self.set_draw_color(*RULE)
        self.line(10, y, 200, y)
        mark = _load_lyra_mark()
        x = 10
        if mark is not None:
            self.image(mark, x=10, y=y + 3, h=9)
            x = 10 + 9 * mark.width / mark.height + 3
        self.set_xy(x, y + 3)
        self.set_font("Helvetica", "B", 8.5)
        self.set_text_color(*NAVY)
        self.cell(0, 4.5, _t(DEVELOPER_LINE), new_x=XPos.LEFT, new_y=YPos.NEXT)
        self.set_x(x)
        self.set_font("Helvetica", "", 7.5)
        self.set_text_color(*MUTED)
        self.cell(0, 4, _t(f"Generated by {APP_NAME} v{APP_VERSION}. This report is computer generated from the scans listed above."))
        self.set_text_color(*INK)

    def warnings_section(self, warnings: list[str]):
        if not warnings:
            return
        self.section("SCAN WARNINGS", need=24)
        self.kv_table([(f"Warning {i}", w) for i, w in enumerate(warnings, 1)])


# ------------------------------------------------------------------ exports

def _report_id(seal: str) -> str:
    return f"HSP-{seal[:12]}" if seal else "HSP-UNSEALED"


def export_pre_service_pdf(data: dict, output_path: str):
    seal = data.get("sha256_integrity_seal", "")
    pdf = AuditPDF(
        "Pre-service audit certificate",
        f"Captured {data['timestamp_local']}   |   Host {data['hostname']}",
        _report_id(seal),
        seal,
    )
    pdf.add_page()

    meta = data.get("audit_meta", {})
    pdf.section("AUDIT RECORD", need=60)
    pdf.kv_table([
        ("Device owner", meta.get("owner_name", "N/A")),
        ("Service center", meta.get("service_center", "N/A")),
        ("Condition / notes", meta.get("notes", "N/A")),
        ("Captured (local / UTC)", f"{data['timestamp_local']}   /   {data['timestamp_utc']}"),
        ("Operating system", data.get("os_build", "N/A")),
        ("SHA-256 seal", seal or "N/A", True),
    ])

    s = data["system"]
    pdf.section("1. SYSTEM, BIOS AND MOTHERBOARD")
    pdf.kv_table([
        ("Manufacturer / model", f"{s['manufacturer']} {s['model']}   (SKU {s.get('sku', 'N/A')})"),
        ("System / BIOS serial", s["bios_serial"], True),
        ("BIOS version", s["bios_version"]),
        ("Motherboard model", f"{s.get('board_maker', '')} {s['board_product']}".strip()),
        ("Motherboard serial", s["board_serial"], True),
    ])

    pdf.section("2. PROCESSOR AND GRAPHICS")
    rows = [
        ("CPU", f"{data['cpu']['name']}   ({data['cpu'].get('cores', 'N/A')} cores)"),
        ("CPU processor ID", data["cpu"]["id"], True),
    ]
    for i, g in enumerate(data["gpus"], 1):
        rows += [(f"GPU {i}", g["name"]), (f"GPU {i} PnP ID", g["pnp_id"], True)]
    pdf.kv_table(rows)

    pdf.section("3. INTERNAL STORAGE (NVMe / SSD / HDD)")
    rows = []
    for d in data["disks"]:
        rows += [
            (d["slot"], f"{d['model']}   ({d['size']}, {d['bus']}, health {d.get('health', 'N/A')})"),
            (f"{d['slot']} serial", d["serial"], True),
        ]
    pdf.kv_table(rows or [("Storage", "No drives reported")])

    pdf.section("4. MEMORY MODULES (RAM)")
    rows = []
    for r in data["rams"]:
        rows += [
            (r["slot"], f"{r['manufacturer']}   |   {r['specs']}   |   Part no. {r['part_number']}"),
            (f"{r['slot']} serial", r["serial"], True),
        ]
    pdf.kv_table(rows or [("Memory", "No modules reported")])

    pdf.section("5. BATTERY AND NETWORK ADAPTERS")
    rows = [("Battery", f"{data['battery']['name']}   |   ID {data['battery']['device_id']}")]
    for n in data["nics"]:
        rows += [(n["name"], n["desc"]), (f"{n['name']} MAC", n["mac"], True)]
    pdf.kv_table(rows)

    pdf.warnings_section(data.get("scan_warnings", []))
    pdf.verification_basis()
    pdf.signature_block("Device owner", "Service center representative")
    pdf.about_block()
    pdf.output(output_path)


def export_comparison_pdf(
    before: dict,
    after: dict,
    integrity_valid: bool,
    output_path: str,
    external_seal_match: bool | None = None,
    result: dict | None = None,
):
    result = result or compare_snapshots(before, after)
    seal = before.get("sha256_integrity_seal", "")
    pdf = AuditPDF(
        "Post-service comparison report",
        f"Baseline {before['timestamp_local']}   vs   Verification {after['timestamp_local']}",
        _report_id(seal),
        seal,
    )
    pdf.add_page()

    meta = before.get("audit_meta", {})
    host_b, host_a = before.get("hostname", "N/A"), after.get("hostname", "N/A")
    pdf.section("AUDIT RECORD", need=60)
    rows = [
        ("Device owner", meta.get("owner_name", "N/A")),
        ("Service center", meta.get("service_center", "N/A")),
        ("Baseline captured", before.get("timestamp_local", "N/A")),
        ("Verification scan", after.get("timestamp_local", "N/A")),
        ("Host name", host_b if host_b == host_a else f"{host_b}  ->  {host_a}  (changed)"),
        ("Baseline SHA-256 seal", seal or "N/A", True),
        ("File integrity check",
         "Passed. The baseline file matches its original SHA-256 seal."
         if integrity_valid else "FAILED. The baseline file does not match its SHA-256 seal."),
    ]
    if external_seal_match is not None:
        rows.append(("Printed certificate seal",
                     "Matches the seal printed on the original certificate."
                     if external_seal_match else "DOES NOT MATCH the seal printed on the original certificate."))
    pdf.kv_table(rows)

    pdf.section("RESULT SUMMARY", need=50)
    pdf.verdict_panel(result, integrity_valid, external_seal_match)
    pdf.legend()

    for section in result["sections"]:
        pdf.compare_table(section)

    pdf.warnings_section(list(before.get("scan_warnings", [])) + list(after.get("scan_warnings", [])))
    pdf.verification_basis()
    pdf.signature_block("Device owner", "Service center representative")
    pdf.about_block()
    pdf.output(output_path)

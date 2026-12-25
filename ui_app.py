import json
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk
from PIL import Image

from branding import APP_NAME, APP_TAGLINE, APP_VERSION, DEVELOPER, resource_path
from pdf_generator import export_comparison_pdf, export_pre_service_pdf
from scanner_engine import (
    ADVISORY, MISMATCH, VERIFIED,
    capture_hardware_snapshot, compare_snapshots, verify_snapshot_integrity,
)

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")

UI = "Segoe UI"
UI_SEMI = "Segoe UI Semibold"
MONO = "Consolas"

C = {
    "navy": "#0B1B33", "navy_hover": "#13294A", "nav_active": "#1A3560", "nav_text": "#AEBBD2",
    "canvas": "#F4F6F9", "panel": "#FFFFFF", "line": "#E4E7EC", "field": "#FFFFFF", "field_line": "#CBD2DC",
    "ink": "#101828", "body": "#344054", "muted": "#667085",
    "accent": "#2563EB", "accent_hover": "#1D4ED8", "accent_soft": "#DCE8FF",
    "ok": "#15713F", "ok_bg": "#E6F6ED", "warn": "#92400E", "warn_bg": "#FEF3DC",
    "bad": "#9B1C1C", "bad_bg": "#FEE2E2", "idle": "#98A2B3",
}
RESULT_WORD = {VERIFIED: "Verified", ADVISORY: "Advisory", MISMATCH: "Mismatch"}
RESULT_TAG = {VERIFIED: "ok", ADVISORY: "warn", MISMATCH: "bad"}


def _settings_path() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "HardwareScannerPro", "settings.json")


def _load_settings() -> dict:
    try:
        with open(_settings_path(), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_settings(data: dict) -> None:
    try:
        path = _settings_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception:
        pass


def _open_path(path: str) -> None:
    try:
        os.startfile(path)  # type: ignore[attr-defined]
    except AttributeError:
        subprocess.Popen(["xdg-open", path])
    except OSError as exc:
        messagebox.showerror("Cannot open file", str(exc))


def _show_in_folder(path: str) -> None:
    try:
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    except Exception:
        _open_path(os.path.dirname(path))


def font(size=12, weight="normal", family=UI):
    return ctk.CTkFont(family=family, size=size, weight=weight)


def semibold(size=12):
    return ctk.CTkFont(family=UI_SEMI, size=size)


class HardwareScannerProApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.configure(fg_color=C["canvas"])
        self.minsize(1060, 720)
        w, h = 1200, 860
        x = max((self.winfo_screenwidth() - w) // 2, 0)
        y = max((self.winfo_screenheight() - h) // 2 - 20, 0)
        self.geometry(f"{w}x{h}+{x}+{y}")

        self.settings = _load_settings()
        self.icon_path = resource_path("logo.ico")
        if self.icon_path:
            try:
                self.iconbitmap(self.icon_path)
                self.after(200, lambda p=self.icon_path: self.iconbitmap(p))
            except Exception:
                pass

        self._queue: queue.Queue = queue.Queue()
        self._busy = False
        self.baseline: dict | None = None
        self.baseline_ok = False
        self.baseline_path: str | None = None
        self.last_pdf: dict[str, str | None] = {"pre": None, "post": None}
        self.last_seal = ""
        self.row_data: dict[str, dict] = {}

        self._setup_tree_style()
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self.content = ctk.CTkFrame(self, fg_color="transparent", corner_radius=0)
        self.content.grid(row=0, column=1, sticky="nsew")
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(0, weight=1)

        self.pages = {
            "capture": (self._build_capture_page(), self.nav_buttons["capture"]),
            "verify": (self._build_verify_page(), self.nav_buttons["verify"]),
        }
        self._build_status_bar()
        self._show_page("capture")
        self._refresh_buttons()
        self.after(80, self._poll_queue)

    # ------------------------------------------------------------ styling
    def _setup_tree_style(self):
        try:
            scale = ctk.ScalingTracker.get_window_scaling(self)
        except Exception:
            scale = 1.0
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("HS.Treeview", background="#FFFFFF", fieldbackground="#FFFFFF", foreground=C["ink"],
                        rowheight=int(32 * scale), borderwidth=0, font=(UI, 10))
        style.configure("HS.Treeview.Heading", background="#F1F3F7", foreground="#475467",
                        font=(UI, 10, "bold"), relief="flat", padding=(10, 7), borderwidth=0)
        style.map("HS.Treeview", background=[("selected", C["accent_soft"])], foreground=[("selected", C["ink"])])
        style.map("HS.Treeview.Heading", background=[("active", "#E7EAF0")])
        style.layout("HS.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

    def _panel(self, parent, **kw):
        return ctk.CTkFrame(parent, fg_color=C["panel"], corner_radius=10, border_width=1, border_color=C["line"], **kw)

    def _page(self):
        page = ctk.CTkFrame(self.content, fg_color="transparent", corner_radius=0)
        page.grid(row=0, column=0, sticky="nsew", padx=32, pady=(26, 14))
        page.grid_columnconfigure(0, weight=1)
        return page

    def _page_title(self, page, title, subtitle):
        box = ctk.CTkFrame(page, fg_color="transparent")
        box.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        ctk.CTkLabel(box, text=title, font=semibold(23), text_color=C["ink"]).pack(anchor="w")
        ctk.CTkLabel(box, text=subtitle, font=font(12), text_color=C["muted"]).pack(anchor="w", pady=(3, 0))

    def _field(self, parent, label, row, col, placeholder="", colspan=1, padx=(0, 0)):
        ctk.CTkLabel(parent, text=label, font=semibold(12), text_color=C["body"]).grid(
            row=row, column=col, columnspan=colspan, sticky="w", padx=padx, pady=(0, 5))
        entry = ctk.CTkEntry(parent, placeholder_text=placeholder, height=38, corner_radius=7, font=font(12),
                             fg_color=C["field"], border_color=C["field_line"], text_color=C["ink"],
                             placeholder_text_color="#98A2B3")
        entry.grid(row=row + 1, column=col, columnspan=colspan, sticky="ew", padx=padx, pady=(0, 14))
        return entry

    def _primary_button(self, parent, text, command, **kw):
        return ctk.CTkButton(parent, text=text, command=command, height=42, corner_radius=8, font=semibold(13),
                             fg_color=C["accent"], hover_color=C["accent_hover"], text_color="#FFFFFF",
                             text_color_disabled="#E6ECFB", **kw)

    def _secondary_button(self, parent, text, command, width=140, **kw):
        return ctk.CTkButton(parent, text=text, command=command, height=34, width=width, corner_radius=7,
                             font=font(12), fg_color="#FFFFFF", hover_color="#F2F4F7", text_color=C["body"],
                             text_color_disabled="#B6BDC9", border_width=1, border_color=C["field_line"], **kw)

    def _make_tree(self, parent, columns, widths):
        """columns: [(id, heading)] for the data columns; the first tree column holds the component name."""
        holder = ctk.CTkFrame(parent, fg_color="#FFFFFF", corner_radius=0, border_width=1, border_color=C["line"])
        holder.grid_columnconfigure(0, weight=1)
        holder.grid_rowconfigure(0, weight=1)
        tree = ttk.Treeview(holder, columns=[c[0] for c in columns], show="tree headings",
                            style="HS.Treeview", selectmode="browse")
        tree.heading("#0", text="Component", anchor="w")
        tree.column("#0", width=widths[0], minwidth=150, stretch=False)
        for (cid, head), wd in zip(columns, widths[1:]):
            tree.heading(cid, text=head, anchor="w")
            tree.column(cid, width=wd, minwidth=90, stretch=True, anchor="w")
        sb = ctk.CTkScrollbar(holder, command=tree.yview, width=12)
        tree.configure(yscrollcommand=sb.set)
        tree.grid(row=0, column=0, sticky="nsew", padx=(1, 0), pady=1)
        sb.grid(row=0, column=1, sticky="ns", padx=(2, 2), pady=2)
        tree.tag_configure("sec", background="#F7F8FA", foreground=C["ink"], font=(UI, 10, "bold"))
        tree.tag_configure("ok", foreground=C["ink"])
        tree.tag_configure("warn", background=C["warn_bg"], foreground=C["warn"])
        tree.tag_configure("bad", background=C["bad_bg"], foreground=C["bad"])
        return holder, tree

    # ------------------------------------------------------------ sidebar
    def _build_sidebar(self):
        bar = ctk.CTkFrame(self, width=248, fg_color=C["navy"], corner_radius=0)
        bar.grid(row=0, column=0, sticky="nsew")
        bar.grid_propagate(False)
        bar.grid_rowconfigure(3, weight=1)

        brand = ctk.CTkFrame(bar, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="ew", padx=18, pady=(28, 4))
        self.logo_img = None
        if self.icon_path:
            try:
                pil = Image.open(self.icon_path).convert("RGBA")
                self.logo_img = ctk.CTkImage(light_image=pil, dark_image=pil, size=(32, 32))
                ctk.CTkLabel(brand, image=self.logo_img, text="").pack(side="left", padx=(0, 11))
            except Exception:
                self.logo_img = None
        names = ctk.CTkFrame(brand, fg_color="transparent")
        names.pack(side="left")
        ctk.CTkLabel(names, text=APP_NAME, font=semibold(14), text_color="#FFFFFF").pack(anchor="w")

        ctk.CTkLabel(bar, text=APP_TAGLINE, font=font(11), text_color=C["nav_text"], wraplength=200, justify="left",
                     ).grid(row=1, column=0, sticky="w", padx=18, pady=(8, 26))

        nav = ctk.CTkFrame(bar, fg_color="transparent")
        nav.grid(row=2, column=0, sticky="ew", padx=12)
        self.nav_buttons = {}
        for key, text in (("capture", "1    Capture baseline"), ("verify", "2    Verify after service")):
            btn = ctk.CTkButton(nav, text=text, anchor="w", height=42, corner_radius=8, font=font(13),
                                fg_color="transparent", hover_color=C["navy_hover"], text_color=C["nav_text"],
                                command=lambda k=key: self._show_page(k))
            btn.pack(fill="x", pady=2)
            self.nav_buttons[key] = btn

        foot = ctk.CTkFrame(bar, fg_color="transparent")
        foot.grid(row=4, column=0, sticky="ew", padx=22, pady=(0, 22))
        ctk.CTkFrame(foot, height=1, fg_color="#223A5E").pack(fill="x", pady=(0, 14))
        ctk.CTkLabel(foot, text="Developed by", font=font(10), text_color="#7F8FAA").pack(anchor="w")
        mark = resource_path("lyra_logo.png")
        shown = False
        if mark:
            try:
                pil = Image.open(mark).convert("RGBA")
                ratio = pil.width / pil.height
                self.lyra_img = ctk.CTkImage(light_image=pil, dark_image=pil, size=(int(22 * ratio), 22))
                ctk.CTkLabel(foot, image=self.lyra_img, text="").pack(anchor="w", pady=(4, 0))
                shown = True
            except Exception:
                pass
        if not shown:
            ctk.CTkLabel(foot, text=DEVELOPER, font=semibold(14), text_color="#FFFFFF").pack(anchor="w")
        row = ctk.CTkFrame(foot, fg_color="transparent")
        row.pack(fill="x", pady=(8, 0))
        ctk.CTkLabel(row, text=f"Version {APP_VERSION}", font=font(10), text_color="#7F8FAA").pack(side="left")
        about = ctk.CTkLabel(row, text="About", font=font(10, "bold"), text_color="#9DB4DB", cursor="hand2")
        about.pack(side="right")
        about.bind("<Button-1>", lambda _e: self._show_about())

    def _show_about(self):
        messagebox.showinfo(
            f"About {APP_NAME}",
            f"{APP_NAME} v{APP_VERSION}\n{APP_TAGLINE}\n\nDeveloped by {DEVELOPER}\n\n"
            "Records component serial numbers before a service visit and checks them again afterwards, "
            "so you can show exactly what changed.",
        )

    def _show_page(self, key):
        for k, (page, btn) in self.pages.items():
            if k == key:
                page.grid()
                btn.configure(fg_color=C["nav_active"], text_color="#FFFFFF")
            else:
                page.grid_remove()
                btn.configure(fg_color="transparent", text_color=C["nav_text"])

    # ------------------------------------------------------------ capture page
    def _build_capture_page(self):
        page = self._page()
        page.grid_rowconfigure(3, weight=1)
        self._page_title(page, "Capture baseline",
                         "Record this computer's hardware identifiers before you hand it over for service.")

        form = self._panel(page)
        form.grid(row=1, column=0, sticky="ew")
        inner = ctk.CTkFrame(form, fg_color="transparent")
        inner.pack(fill="x", padx=22, pady=(20, 6))
        inner.grid_columnconfigure((0, 1), weight=1, uniform="f")
        self.entry_owner = self._field(inner, "Owner name", 0, 0, "Name on the service job", padx=(0, 8))
        self.entry_center = self._field(inner, "Service center", 0, 1, "Where the computer is going", padx=(8, 0))
        ctk.CTkLabel(inner, text="Condition and notes", font=semibold(12), text_color=C["body"]).grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(0, 5))
        self.entry_notes = ctk.CTkTextbox(inner, height=56, corner_radius=7, font=font(12), fg_color=C["field"],
                                          border_width=1, border_color=C["field_line"], text_color=C["ink"], wrap="word")
        self.entry_notes.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 14))

        action = ctk.CTkFrame(page, fg_color="transparent")
        action.grid(row=2, column=0, sticky="ew", pady=(14, 14))
        self.btn_capture = self._primary_button(action, "Scan and save baseline", self._start_capture, width=230)
        self.btn_capture.pack(side="left")
        ctk.CTkLabel(action, text="Saves a JSON baseline and a PDF certificate in the folder you choose.",
                     font=font(12), text_color=C["muted"]).pack(side="left", padx=16)

        result = self._panel(page)
        result.grid(row=3, column=0, sticky="nsew")
        result.grid_columnconfigure(0, weight=1)
        result.grid_rowconfigure(1, weight=1)

        head = ctk.CTkFrame(result, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=18, pady=(14, 10))
        ctk.CTkLabel(head, text="Scan result", font=semibold(14), text_color=C["ink"]).pack(side="left")
        self.btn_open_pre = self._secondary_button(head, "Open certificate", lambda: self._open_last("pre"), width=130)
        self.btn_open_pre.pack(side="right")
        self.btn_folder_pre = self._secondary_button(head, "Show in folder", lambda: self._folder_last("pre"), width=120)
        self.btn_folder_pre.pack(side="right", padx=8)
        self.lbl_pre_notice = ctk.CTkLabel(head, text="", font=font(12), text_color=C["muted"])
        self.lbl_pre_notice.pack(side="left", padx=16)

        holder, self.tree_pre = self._make_tree(
            result, [("details", "Model and details"), ("serial", "Serial or ID")], [210, 400, 300])
        holder.grid(row=1, column=0, sticky="nsew", padx=18, pady=(0, 10))
        self.empty_pre = ctk.CTkLabel(holder, text="The scan result will appear here.\nFill in the details above, then choose Scan and save baseline.",
                                      font=font(12), text_color=C["muted"], fg_color="#FFFFFF", justify="center")
        self.empty_pre.place(relx=0.5, rely=0.55, anchor="center")

        seal = ctk.CTkFrame(result, fg_color="transparent")
        seal.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 16))
        seal.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(seal, text="SHA-256 seal", font=semibold(12), text_color=C["body"]).grid(row=0, column=0, padx=(0, 12))
        self.entry_seal = ctk.CTkEntry(seal, height=34, corner_radius=7, font=font(11, family=MONO), fg_color="#F7F8FA",
                                       border_color=C["line"], text_color=C["ink"], state="readonly")
        self.entry_seal.grid(row=0, column=1, sticky="ew")
        self.btn_copy_seal = self._secondary_button(seal, "Copy", self._copy_seal, width=72)
        self.btn_copy_seal.grid(row=0, column=2, padx=(8, 0))
        return page

    def _set_readonly(self, entry, text):
        entry.configure(state="normal")
        entry.delete(0, "end")
        entry.insert(0, text)
        entry.configure(state="readonly")

    def _copy_seal(self):
        if self.last_seal:
            self.clipboard_clear()
            self.clipboard_append(self.last_seal)
            self._set_status("Seal copied to the clipboard.", "ok")

    @staticmethod
    def _snapshot_groups(snap: dict):
        s = snap["system"]
        groups = [
            ("Computer and motherboard", [
                ("Computer", f"{s['manufacturer']} {s['model']}", s["bios_serial"]),
                ("BIOS firmware", s["bios_version"], ""),
                ("Motherboard", f"{s.get('board_maker', '')} {s['board_product']}".strip(), s["board_serial"]),
            ]),
            ("Processor and graphics", [
                ("Processor", f"{snap['cpu']['name']} ({snap['cpu'].get('cores', 'N/A')} cores)", snap["cpu"]["id"]),
            ] + [(f"Graphics {i}", g["name"], g["pnp_id"]) for i, g in enumerate(snap["gpus"], 1)]),
            ("Storage", [
                (d["slot"], f"{d['model']}  -  {d['size']}, {d['bus']}, {d.get('health', 'N/A')}", d["serial"])
                for d in snap["disks"]]),
            ("Memory", [
                (r["slot"], f"{r['manufacturer']}  -  {r['specs']}, part {r['part_number']}", r["serial"])
                for r in snap["rams"]]),
            ("Battery and network", [
                ("Battery", snap["battery"]["name"], snap["battery"]["device_id"]),
            ] + [(n["name"], n["desc"], n["mac"]) for n in snap["nics"]]),
        ]
        return groups

    def _fill_snapshot_tree(self, snap):
        self.tree_pre.delete(*self.tree_pre.get_children())
        for title, rows in self._snapshot_groups(snap):
            parent = self.tree_pre.insert("", "end", text=title, values=("", f"{len(rows)} item{'s' if len(rows) != 1 else ''}"),
                                          open=True, tags=("sec",))
            for comp, details, serial in rows:
                self.tree_pre.insert(parent, "end", text=comp, values=(details, serial), tags=("ok",))
        self.empty_pre.place_forget()

    def _start_capture(self):
        folder = filedialog.askdirectory(title="Choose where to save the baseline",
                                         initialdir=self.settings.get("last_dir") or None)
        if not folder:
            return
        self.settings["last_dir"] = folder
        _save_settings(self.settings)
        owner = self.entry_owner.get()
        center = self.entry_center.get()
        notes = self.entry_notes.get("1.0", "end").strip()
        self.lbl_pre_notice.configure(text="")

        def work():
            snap = capture_hardware_snapshot(owner, center, notes)
            ts = snap["timestamp_local"].replace(":", "-").replace(" ", "_")
            json_path = os.path.join(folder, f"PreService_Baseline_{ts}.json")
            pdf_path = os.path.join(folder, f"PreService_Audit_Certificate_{ts}.pdf")
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(snap, f, indent=2, ensure_ascii=False)
            export_pre_service_pdf(snap, pdf_path)
            return snap, json_path, pdf_path

        self._run_async("Reading hardware from Windows...", work, self._capture_done)

    def _capture_done(self, res):
        snap, json_path, pdf_path = res
        self.last_pdf["pre"] = pdf_path
        self.last_seal = snap["sha256_integrity_seal"]
        self._fill_snapshot_tree(snap)
        self._set_readonly(self.entry_seal, self.last_seal)
        warns = snap.get("scan_warnings") or []
        if warns:
            self.lbl_pre_notice.configure(
                text=f"Saved, but {len(warns)} item{'s' if len(warns) != 1 else ''} could not be read. See the certificate.",
                text_color=C["warn"])
        else:
            self.lbl_pre_notice.configure(text="Saved JSON baseline and PDF certificate.", text_color=C["ok"])
        self._set_busy(False)
        self._set_status("Baseline saved. Keep the JSON file safe; you need it after service.", "ok")

    # ------------------------------------------------------------ verify page
    def _build_verify_page(self):
        page = self._page()
        page.grid_rowconfigure(3, weight=1)
        self._page_title(page, "Verify after service",
                         "Load the baseline you saved earlier, then scan this computer and compare every identifier.")

        src = self._panel(page)
        src.grid(row=1, column=0, sticky="ew")
        inner = ctk.CTkFrame(src, fg_color="transparent")
        inner.pack(fill="x", padx=22, pady=16)
        inner.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(inner, text="Baseline file", font=semibold(12), text_color=C["body"]).grid(row=0, column=0, sticky="w", pady=(0, 5))
        self.lbl_file = ctk.CTkLabel(inner, text="No file chosen", anchor="w", height=38, corner_radius=7, padx=12,
                                     font=font(12), text_color=C["muted"], fg_color="#F7F8FA")
        self.lbl_file.grid(row=1, column=0, sticky="ew", padx=(0, 10))
        self.btn_choose = self._secondary_button(inner, "Choose file", self._choose_baseline, width=120, )
        self.btn_choose.configure(height=38)
        self.btn_choose.grid(row=1, column=1)
        self.pill = ctk.CTkLabel(inner, text="Not loaded", font=semibold(11), text_color=C["muted"],
                                 fg_color="#EEF1F5", corner_radius=12, height=26, padx=12)
        self.pill.grid(row=1, column=2, padx=(12, 0))

        ctk.CTkLabel(inner, text="Seal on your printed certificate (optional)", font=semibold(12),
                     text_color=C["body"]).grid(row=2, column=0, sticky="w", pady=(14, 5))
        self.entry_ext_seal = ctk.CTkEntry(inner, height=40, corner_radius=7, font=font(11, family=MONO),
                                           fg_color=C["field"], border_color=C["field_line"], text_color=C["ink"],
                                           placeholder_text="Paste the SHA-256 seal from the PDF to cross-check the file",
                                           placeholder_text_color="#98A2B3")
        self.entry_ext_seal.grid(row=3, column=0, sticky="ew", padx=(0, 10))
        self.btn_run = self._primary_button(inner, "Scan this computer and compare", self._start_compare)
        self.btn_run.configure(height=40)
        self.btn_run.grid(row=3, column=1, columnspan=2, sticky="ew", padx=(0, 0))

        # verdict + counters
        self.verdict_panel = self._panel(page)
        self.verdict_panel.grid(row=2, column=0, sticky="ew", pady=(14, 14))
        vp = ctk.CTkFrame(self.verdict_panel, fg_color="transparent")
        vp.pack(fill="x", padx=22, pady=12)
        vp.grid_columnconfigure(0, weight=1)
        left = ctk.CTkFrame(vp, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w")
        self.lbl_verdict = ctk.CTkLabel(left, text="Waiting for a comparison", font=semibold(16), text_color=C["muted"])
        self.lbl_verdict.pack(anchor="w")
        self.lbl_verdict_sub = ctk.CTkLabel(left, text="Results and a verdict will appear here.", font=font(12), text_color=C["muted"])
        self.lbl_verdict_sub.pack(anchor="w", pady=(2, 0))
        counters = ctk.CTkFrame(vp, fg_color="transparent")
        counters.grid(row=0, column=1, sticky="e")
        self.counter = {}
        for i, (key, label, color) in enumerate((("total", "Checked", C["ink"]), ("ok", "Verified", C["ok"]),
                                                 ("warn", "Advisory", C["warn"]), ("bad", "Mismatch", C["bad"]))):
            col = ctk.CTkFrame(counters, fg_color="transparent")
            col.grid(row=0, column=i * 2, padx=18)
            num = ctk.CTkLabel(col, text="-", font=semibold(24), text_color=color)
            num.pack()
            ctk.CTkLabel(col, text=label, font=font(11), text_color=C["muted"]).pack()
            self.counter[key] = num
            if i < 3:
                ctk.CTkFrame(counters, width=1, height=36, fg_color=C["line"]).grid(row=0, column=i * 2 + 1)

        result = self._panel(page)
        result.grid(row=3, column=0, sticky="nsew")
        result.grid_columnconfigure(0, weight=1)
        result.grid_rowconfigure(1, weight=1)
        head = ctk.CTkFrame(result, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=18, pady=(14, 10))
        ctk.CTkLabel(head, text="Comparison", font=semibold(14), text_color=C["ink"]).pack(side="left")
        self.btn_open_post = self._secondary_button(head, "Open report", lambda: self._open_last("post"), width=120)
        self.btn_open_post.pack(side="right")
        self.btn_folder_post = self._secondary_button(head, "Show in folder", lambda: self._folder_last("post"), width=120)
        self.btn_folder_post.pack(side="right", padx=8)

        holder, self.tree_post = self._make_tree(
            result, [("before", "Before service"), ("after", "After service"), ("result", "Result")], [280, 220, 220, 92])
        holder.grid(row=1, column=0, sticky="nsew", padx=18)
        self.tree_post.column("result", stretch=False, width=92, minwidth=92)
        self.tree_post.bind("<<TreeviewSelect>>", self._on_row_select)
        self.empty_post = ctk.CTkLabel(holder, text="Choose a baseline file, then run the comparison.",
                                       font=font(12), text_color=C["muted"], fg_color="#FFFFFF")
        self.empty_post.place(relx=0.5, rely=0.5, anchor="center")

        self.detail = ctk.CTkTextbox(result, height=108, corner_radius=7, font=font(12), fg_color="#F7F8FA",
                                     border_width=1, border_color=C["line"], text_color=C["body"], wrap="word")
        self.detail.grid(row=2, column=0, sticky="ew", padx=18, pady=(10, 14))
        self.detail._textbox.tag_configure("h", font=(UI, 10, "bold"), foreground=C["ink"])
        self._set_detail("Select a row to see the full values and what the result means.")
        return page

    def _set_detail(self, text, heading=None):
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        if heading:
            self.detail.insert("end", heading + "\n", "h")
        self.detail.insert("end", text)
        self.detail.configure(state="disabled")

    def _choose_baseline(self):
        path = filedialog.askopenfilename(title="Choose the baseline JSON",
                                          initialdir=self.settings.get("last_dir") or None,
                                          filetypes=[("Baseline snapshot", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as exc:
            messagebox.showerror("Cannot read file", f"This file could not be read as JSON.\n\n{exc}")
            return
        if not isinstance(data, dict) or "system" not in data or "disks" not in data:
            messagebox.showerror("Not a baseline file", f"This file is not a {APP_NAME} baseline snapshot.")
            return
        ok, info = verify_snapshot_integrity(data)
        self.baseline, self.baseline_ok, self.baseline_path = data, ok, path
        self.settings["last_dir"] = os.path.dirname(path)
        _save_settings(self.settings)
        self.lbl_file.configure(text=os.path.basename(path), text_color=C["ink"])
        if ok:
            self.pill.configure(text="Seal valid", text_color=C["ok"], fg_color=C["ok_bg"])
            self._set_status(f"Baseline loaded. Captured {data.get('timestamp_local', 'unknown')}; the seal is valid.", "ok")
        else:
            self.pill.configure(text="Seal does not match", text_color=C["bad"], fg_color=C["bad_bg"])
            self._set_status(f"Baseline loaded, but its integrity check failed. {info}", "bad")
        self._reset_results()
        self._refresh_buttons()

    def _reset_results(self):
        self.tree_post.delete(*self.tree_post.get_children())
        self.row_data.clear()
        self.empty_post.place(relx=0.5, rely=0.5, anchor="center")
        for k in self.counter.values():
            k.configure(text="-")
        self.lbl_verdict.configure(text="Ready to compare", text_color=C["ink"])
        self.lbl_verdict_sub.configure(text="Run the comparison to check every identifier against the baseline.")
        self._set_detail("Select a row to see the full values and what the result means.")
        self.last_pdf["post"] = None

    def _start_compare(self):
        if not self.baseline:
            return
        folder = filedialog.askdirectory(title="Choose where to save the comparison report",
                                         initialdir=self.settings.get("last_dir") or None)
        if not folder:
            return
        self.settings["last_dir"] = folder
        _save_settings(self.settings)

        before, baseline_ok = self.baseline, self.baseline_ok
        ext = "".join(self.entry_ext_seal.get().split()).upper()
        ext_match = None if not ext else (ext == str(before.get("sha256_integrity_seal", "")).upper())

        def work():
            now = capture_hardware_snapshot()
            result = compare_snapshots(before, now)
            ts = now["timestamp_local"].replace(":", "-").replace(" ", "_")
            pdf_path = os.path.join(folder, f"PostService_Comparison_Report_{ts}.pdf")
            export_comparison_pdf(before, now, baseline_ok and ext_match is not False, pdf_path,
                                  external_seal_match=ext_match, result=result)
            return result, pdf_path, ext_match

        self._run_async("Scanning this computer and comparing...", work, self._compare_done)

    def _compare_done(self, res):
        result, pdf_path, ext_match = res
        self.last_pdf["post"] = pdf_path
        self.tree_post.delete(*self.tree_post.get_children())
        self.row_data.clear()
        first_issue = first_bad = None
        for si, sec in enumerate(result["sections"]):
            issues = sum(1 for r in sec["rows"] if r["status"] != VERIFIED)
            summary = "All verified" if not issues else f"{issues} to review"
            parent = self.tree_post.insert("", "end", iid=f"s{si}", text=sec["name"], values=("", "", summary),
                                           open=True, tags=("sec",))
            for ri, r in enumerate(sec["rows"]):
                iid = f"r{si}_{ri}"
                self.row_data[iid] = r
                self.tree_post.insert(parent, "end", iid=iid, text=r["label"],
                                      values=(r["before"], r["after"], RESULT_WORD[r["status"]]),
                                      tags=(RESULT_TAG[r["status"]],))
                if r["status"] == MISMATCH and first_bad is None:
                    first_bad = iid
                if first_issue is None and r["status"] != VERIFIED:
                    first_issue = iid
        self.empty_post.place_forget()

        self.counter["total"].configure(text=str(result["total_count"]))
        self.counter["ok"].configure(text=str(result["verified_count"]))
        self.counter["warn"].configure(text=str(result["advisory_count"]))
        self.counter["bad"].configure(text=str(result["mismatch_count"]))

        if not self.baseline_ok or ext_match is False:
            self.lbl_verdict.configure(text="Baseline failed its integrity check", text_color=C["bad"])
            self.lbl_verdict_sub.configure(
                text="The file was edited after capture, or its seal differs from your printed certificate. Treat these results as unverified.")
            tone = "bad"
        elif result["verdict"] == "FAIL":
            n = result["mismatch_count"]
            self.lbl_verdict.configure(text=f"{n} hardware discrepanc{'y' if n == 1 else 'ies'} detected", text_color=C["bad"])
            self.lbl_verdict_sub.configure(text="Review the highlighted rows and confirm them by physical inspection.")
            tone = "bad"
        elif result["verdict"] == "ADVISORY":
            self.lbl_verdict.configure(text="No component replacement detected", text_color=C["warn"])
            self.lbl_verdict_sub.configure(text=f"{result['advisory_count']} item(s) need a closer look, such as blank serials or moved parts.")
            tone = "warn"
        else:
            self.lbl_verdict.configure(text="All hardware identifiers match the baseline", text_color=C["ok"])
            self.lbl_verdict_sub.configure(text="No component replacement was detected between the two scans.")
            tone = "ok"

        target = first_bad or first_issue
        if target:
            self.tree_post.selection_set(target)
            self.tree_post.see(target)
        else:
            self._set_detail("Every checked identifier matches the baseline.")
        self._set_busy(False)
        self._set_status("Comparison report saved.", tone)

    def _on_row_select(self, _event=None):
        sel = self.tree_post.selection()
        if not sel or sel[0] not in self.row_data:
            return
        r = self.row_data[sel[0]]
        body = f"Before service:  {r['before']}\nAfter service:    {r['after']}"
        if r.get("note"):
            body += f"\n\n{r['note']}"
        self._set_detail(body, heading=f"{r['label']}  -  {RESULT_WORD[r['status']]}")

    # ------------------------------------------------------------ status, threading, buttons
    def _build_status_bar(self):
        bar = ctk.CTkFrame(self, height=32, fg_color="#FFFFFF", corner_radius=0, border_width=1, border_color=C["line"])
        bar.grid(row=1, column=0, columnspan=2, sticky="ew")
        bar.grid_propagate(False)
        bar.grid_columnconfigure(1, weight=1)
        self.dot = ctk.CTkFrame(bar, width=9, height=9, corner_radius=5, fg_color=C["idle"])
        self.dot.grid(row=0, column=0, padx=(16, 8), pady=11)
        self.status_label = ctk.CTkLabel(bar, text="Ready", font=font(11), text_color=C["body"], anchor="w")
        self.status_label.grid(row=0, column=1, sticky="w")
        self.progress = ctk.CTkProgressBar(bar, mode="indeterminate", width=170, height=5, progress_color=C["accent"],
                                           fg_color="#E4E7EC")
        self.progress.grid(row=0, column=2, padx=16)
        self.progress.grid_remove()

    def _set_status(self, text, tone="idle"):
        color = {"ok": C["ok"], "warn": "#D97706", "bad": "#C0392B", "busy": C["accent"]}.get(tone, C["idle"])
        self.dot.configure(fg_color=color)
        self.status_label.configure(text=text)

    def _set_busy(self, flag):
        self._busy = flag
        if flag:
            self.progress.grid()
            self.progress.start()
        else:
            self.progress.stop()
            self.progress.grid_remove()
        self._refresh_buttons()

    def _refresh_buttons(self):
        idle = not self._busy
        self.btn_capture.configure(state="normal" if idle else "disabled",
                                   text="Scan and save baseline" if idle else "Scanning...")
        self.btn_choose.configure(state="normal" if idle else "disabled")
        self.btn_run.configure(state="normal" if idle and self.baseline else "disabled",
                               text="Scan this computer and compare" if idle else "Working...")
        for btn, key in ((self.btn_open_pre, "pre"), (self.btn_folder_pre, "pre"),
                         (self.btn_open_post, "post"), (self.btn_folder_post, "post")):
            btn.configure(state="normal" if self.last_pdf.get(key) else "disabled")
        self.btn_copy_seal.configure(state="normal" if self.last_seal else "disabled")

    def _run_async(self, status_text, work, on_ok):
        self._set_busy(True)
        self._set_status(status_text, "busy")

        def runner():
            try:
                self._queue.put((on_ok, (work(),)))
            except Exception as exc:  # message is captured now; 'exc' is unbound after this block
                self._queue.put((self._on_error, (str(exc) or exc.__class__.__name__,)))

        threading.Thread(target=runner, daemon=True).start()

    def _on_error(self, message):
        self._set_busy(False)
        self._set_status("The last action failed.", "bad")
        messagebox.showerror("Something went wrong", message)

    def _poll_queue(self):
        try:
            while True:
                fn, args = self._queue.get_nowait()
                try:
                    fn(*args)
                except Exception as exc:
                    print("UI callback failed:", exc, file=sys.stderr)
        except queue.Empty:
            pass
        self.after(80, self._poll_queue)

    def _open_last(self, key):
        if self.last_pdf.get(key):
            _open_path(self.last_pdf[key])

    def _folder_last(self, key):
        if self.last_pdf.get(key):
            _show_in_folder(self.last_pdf[key])

# Hardware Scanner Pro

<div align="center">

**Component Integrity Audit Utility for Laptop Service**

*Developed by **Lyra Intelligence***

[![Version](https://img.shields.io/badge/Version-2.0-2563EB?style=for-the-badge)](https://github.com/waruna-dilshan/HardwareScannerPro/releases)
[![Release](https://img.shields.io/badge/Release-Download%20EXE-10B981?style=for-the-badge&logo=github&logoColor=white)](https://github.com/waruna-dilshan/HardwareScannerPro/releases/latest)
[![Platform](https://img.shields.io/badge/Platform-Windows-0078D4?style=for-the-badge&logo=windows&logoColor=white)](https://www.microsoft.com/windows)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![GUI](https://img.shields.io/badge/GUI-CustomTkinter-0B1B33?style=for-the-badge)](https://github.com/TomSchimansky/CustomTkinter)
[![License: MIT](https://img.shields.io/badge/License-MIT-green?style=for-the-badge)](LICENSE)

</div>

---

## Table of Contents

- [What Is This?](#what-is-this)
- [The Problem It Solves](#the-problem-it-solves)
- [Key Features](#key-features)
- [How It Works](#how-it-works)
- [Project Structure](#project-structure)
- [Installation](#installation)
  - [Option 1: Download the Release (Recommended)](#option-1-download-the-release-recommended)
  - [Option 2: Run from Source](#option-2-run-from-source)
- [Usage Guide](#usage-guide)
- [Understanding the Results](#understanding-the-results)
- [The SHA-256 Integrity Seal](#the-sha-256-integrity-seal)
- [PDF Reports](#pdf-reports)
- [Configuration & Data Files](#configuration--data-files)
- [Notes & Limitations](#notes--limitations)
- [Troubleshooting](#troubleshooting)
- [License](#license)

---

## What Is This?

**Hardware Scanner Pro** is a Windows desktop utility built to protect laptop owners and service centers from hardware-swap disputes.

Before you hand your computer in for repair, cleaning, or a service visit, this app captures every physical component identifier on the machine — serial numbers, part numbers, MAC addresses, and firmware IDs — through Windows CIM/WMI. It then seals that record with a **SHA-256 integrity hash** and exports a printable **Pre-Service Audit Certificate (PDF)**.

After the service is complete, you run the app again, load the saved baseline, and it re-scans the machine and compares every identifier. You get a detailed **Post-Service Comparison Report (PDF)** that clearly shows what stayed the same, what needs a closer look, and what was definitely changed.

---

## The Problem It Solves

When a laptop goes in for service, it is almost impossible to prove afterwards whether the SSD, RAM, Wi-Fi card, or motherboard was swapped. Service centers have no easy way to demonstrate they did not change anything either.

**Hardware Scanner Pro solves this by:**

- **Recording** every hardware identifier at the moment you hand the device over.
- **Sealing** that record so it cannot be silently edited later.
- **Comparing** the same identifiers after service with a clear Verified / Advisory / Mismatch verdict.
- **Producing** printable, signable PDF certificates that both sides can keep.

It is useful for:

- **Laptop owners** — protect yourself before a warranty or paid repair.
- **Service centers** — prove your work honestly and avoid false accusations.
- **Technicians and resellers** — verify a device's identity before and after a repair or refurbishment.
- **Anyone buying or selling used hardware** — document what was inside the machine at a point in time.

---

## Key Features

### 🔍 Low-Level Hardware Auditing (`scanner_engine.py`)

- Collects **system/BIOS serials**, **motherboard product and serial**, **CPU ID and core count**, **GPUs**, **internal storage drives** (NVMe/SSD/HDD model, size, bus type, health, serial), **RAM modules** (slot, manufacturer, capacity/speed specs, part number, serial), **battery ID**, and **physical network adapter MAC addresses**.
- Uses a single PowerShell CIM/WMI session for speed and reliability.
- Isolates each query so a failing component is reported as a warning instead of crashing the whole scan.

### 🔐 Tamper-Evident SHA-256 Sealing

- Computes a canonical **SHA-256** integrity seal at capture time and embeds it inside the baseline JSON and the printed PDF certificate.
- Automatically detects if the baseline JSON file was edited after capture.
- Lets you optionally paste the seal printed on your PDF certificate to cross-check the JSON file — so a swapped or modified baseline is caught immediately.

### 🧠 Smart Slot-Independent Comparison

- Pairs drives, RAM sticks, GPUs, and network adapters by progressively weaker keys (**serial → part/model → position**).
- A reseated or moved component is flagged as **Advisory**, not as a false **Mismatch**.
- Filters out OEM placeholder serials (`To be filled by O.E.M`, `Default string`, `System Serial Number`, etc.) and marks them transparently as **Advisory**.
- Detects genuine replacements with **forensic notes** explaining exactly why a change is strong evidence.

### 📄 Forensic PDF Reporting (`pdf_generator.py`)

- Generates clean, print-ready A4 **Pre-Service Audit Certificates** and **Post-Service Comparison Reports** using `fpdf2`.
- Includes report IDs, summary verdict banners, color-coded tables, practical forensic notes, verification basis/limits, and dual signature blocks for the device owner and service center representative.
- Uses a neutral, professional layout suitable for handing over to a customer or attaching to a job record.

### 🖥️ Modern Desktop UI (`ui_app.py`)

- Clean two-step workflow (**Capture baseline** → **Verify after service**) built with **CustomTkinter**.
- Asynchronous background scanning keeps the interface responsive while hardware is being read.
- Runs in a single process with its own taskbar identity on Windows.

---

## How It Works

```text
┌────────────────────────────────────────────────────────────────────────────┐
│  BEFORE SERVICE                                                            │
│                                                                            │
│  1. Enter owner name, service center, and notes.                           │
│  2. Click "Scan and save baseline".                                        │
│  3. App reads hardware via CIM/WMI, seals with SHA-256, and saves:         │
│        • PreService_Baseline_<timestamp>.json                              │
│        • PreService_Audit_Certificate_<timestamp>.pdf                      │
└────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
                       ┌────────────────────────┐
                       │   Service Visit        │
                       └────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────────┐
│  AFTER SERVICE                                                             │
│                                                                            │
│  1. Open "Verify after service".                                           │
│  2. Load the saved baseline .json file.                                    │
│  3. (Optional) Paste the SHA-256 seal from the printed certificate.        │
│  4. Click "Scan this computer and compare".                                │
│  5. Review the comparison in the app and save:                             │
│        • PostService_Comparison_Report_<timestamp>.pdf                     │
└────────────────────────────────────────────────────────────────────────────┘
```

---

## Project Structure

```text
HardwareScannerPro/
├── main.py              # Entry point & Windows taskbar AppUserModelID setup
├── ui_app.py            # CustomTkinter desktop GUI & async workflow controller
├── scanner_engine.py    # CIM/WMI PowerShell collector, SHA-256 sealing & diff engine
├── pdf_generator.py     # A4 Pre-Service & Post-Service forensic PDF generator
├── branding.py          # Shared app metadata & PyInstaller resource path helper
├── logo.ico             # Application icon & PDF header badge
├── lyra_logo.png        # Developer branding mark
└── requirements.txt     # Python dependencies
```

---

## Installation

### Option 1: Download the Release (Recommended)

The easiest way to use **Hardware Scanner Pro** is to download the prebuilt Windows executable from the **Releases** page — no Python installation or command line required.

1. Go to the [**Releases**](https://github.com/waruna-dilshan/HardwareScannerPro/releases/latest) page.
2. Download the latest `HardwareScannerPro.exe` (or the release ZIP, if provided).
3. Run the executable directly.

> ✅ **Recommended for most users.** The release build includes all dependencies and the bundled icons/logos.

### Option 2: Run from Source

If you prefer to run from source or want to modify the code:

```bash
git clone https://github.com/waruna-dilshan/HardwareScannerPro.git
cd HardwareScannerPro
pip install -r requirements.txt
python main.py
```

> **Requirement:** Windows 10 or later, with PowerShell available. The app reads hardware through Windows CIM/WMI, so it cannot run on Linux or macOS.

### Requirements

| Package | Purpose |
|---|---|
| `customtkinter` | Modern desktop UI |
| `fpdf2` | PDF certificate and report generation |
| `pillow` | Image loading for icons and logos |

---

## Usage Guide

### Before Service — Capture Baseline

1. Launch **Hardware Scanner Pro**.
2. On the **Capture baseline** page, enter:
   - **Owner name** — the person handing over the device.
   - **Service center** — where the device is going.
   - **Condition and notes** — anything worth recording (existing damage, visible marks, etc.).
3. Click **Scan and save baseline** and choose an output folder.
4. The app reads every hardware identifier, computes the SHA-256 seal, and saves two files:
   - `PreService_Baseline_<timestamp>.json` — the sealed baseline record.
   - `PreService_Audit_Certificate_<timestamp>.pdf` — the printable certificate.

> 💡 **Tip:** Keep both files safe. The JSON is what you load after service, and the PDF is your independent reference for the seal. Printing the PDF and having both parties sign it is recommended for high-value devices.

### After Service — Verify

1. Open the **Verify after service** page.
2. Click **Choose file** and load the saved baseline `.json`.
   - The status pill shows **Seal valid** or **Seal does not match**.
3. *(Optional but recommended)* Paste the **SHA-256 seal** from your printed certificate into the field. The app will cross-check it against the JSON file.
4. Click **Scan this computer and compare** and choose where to save the report.
5. Review the results:
   - **Verdict banner** at the top summarizes the outcome.
   - **Counters** show Checked, Verified, Advisory, and Mismatch totals.
   - **Comparison table** lists each component with Before / After / Result.
   - **Detail panel** at the bottom shows the full values and the forensic note for any row you select.
6. A `PostService_Comparison_Report_<timestamp>.pdf` is saved alongside the app's view.

---

## Understanding the Results

Every component is classified into one of three states:

| State | Meaning | What to Do |
|---|---|---|
| **Verified** ✅ | The identifier matches the baseline. | No action needed. |
| **Advisory** ⚠️ | Needs a closer look — for example, a blank OEM serial, a reseated RAM stick, a moved drive slot, a BIOS update, or a USB network adapter that was unplugged. | Confirm physically. Many advisories are harmless and normal after service. |
| **Mismatch** ❌ | A hardware identifier differs or a component is missing/added. | Inspect the device physically. The note in the detail panel explains why this is strong evidence of a component change. |

### Verdict Banner

At the top of the results, one of three verdicts is shown:

- **All hardware identifiers match the baseline** — no replacement detected.
- **No component replacement detected (with advisories)** — nothing changed, but a few items need a closer look.
- **N hardware discrepancies detected** — one or more identifiers differ. Confirm by physical inspection.

### Forensic Notes

Each row can carry a short note explaining *why* a change is meaningful. For example:

> *"Storage serials are written by the factory and do not change through Windows updates, formatting, or software faults. A different serial proves a different physical drive."*

These notes help technicians, owners, and dispute handlers understand the evidence behind each result.

---

## The SHA-256 Integrity Seal

The baseline JSON includes a `sha256_integrity_seal` field. This is a SHA-256 hash computed over the entire baseline payload in canonical form (sorted keys, UTF-8).

**Why it matters:**

- If anyone edits the baseline JSON after capture — for example, to hide a swapped component — the seal will no longer match.
- The same seal is printed on the PDF certificate. This is your independent record.
- When you load the baseline, the app verifies the seal immediately and marks the file **Seal valid** or **Seal does not match**.
- You can also paste the seal from the printed certificate into the Verify page. If it does not match the JSON, the comparison is flagged as unverified.

**Practical advice:** Print the PDF certificate and keep it physically, or store it separately from the JSON. That gives you a second independent record of the original seal.

---

## PDF Reports

Two kinds of A4 reports are generated. Both are designed to be printed, signed, and kept as part of a service record.

### Pre-Service Audit Certificate

Generated at baseline capture time. Contains:

- Report ID (derived from the seal).
- Audit record: owner, service center, notes, timestamps (local and UTC), OS build, SHA-256 seal.
- Section 1: System, BIOS, and motherboard.
- Section 2: Processor and graphics.
- Section 3: Internal storage.
- Section 4: Memory modules.
- Section 5: Battery and network adapters.
- Scan warnings (if any).
- Verification basis and limits.
- Dual signature blocks: **Device owner** and **Service center representative**.

### Post-Service Comparison Report

Generated at verification time. Contains:

- Report ID and audit record (with integrity check result and optional printed-certificate seal cross-check).
- **Result summary** panel with the verdict and per-state counters.
- **Comparison tables** for each section: component, before, after, result, and any forensic note.
- Scan warnings from both scans.
- Verification basis and limits.
- Dual signature blocks.

### Export Compatibility

Reports use the built-in Helvetica and Courier fonts and are converted to Latin-1 with safe substitutions, so em-dashes, arrows, and curly quotes are rendered as plain ASCII instead of crashing the PDF. This keeps the files portable across systems.

---

## Configuration & Data Files

Hardware Scanner Pro stores a small amount of user state per Windows user, not per installation.

| File | Location | Purpose |
|---|---|---|
| `settings.json` | `%APPDATA%\HardwareScannerPro\settings.json` | Remembers the last output folder used for scans. |

The baseline JSON and both PDF reports are saved to whatever folder you choose. They are not stored in the app directory.

---

## Notes & Limitations

- **Windows only** — the app relies on Windows CIM/WMI (`Get-CimInstance`, `Get-PhysicalDisk`, `Get-NetAdapter`).
- **OEM placeholders** — some OEM parts expose blank or generic serial numbers. These are reported as **Advisory** rather than **Verified**, so the report is honest about what cannot be proven.
- **BIOS updates and reseating** — a firmware update, a reseated RAM stick, or an SSD moved to another slot will trigger **Advisory** notices. Confirm them during pickup.
- **USB adapters and docks** — USB network adapters can appear and disappear between scans. These are treated as **Advisory**.
- **Time of scan matters** — capture the baseline *before* handing the device over, and verify *immediately* after getting it back. This preserves the most useful evidence.
- **No remote/cloud component** — the tool is completely local. Nothing is uploaded anywhere.

---

## Troubleshooting

| Problem | Likely Cause | Fix |
|---|---|---|
| The scan finishes with warnings | One CIM/WMI query failed (a driver or device was busy). | Re-run the scan. Warnings are also listed in the PDF. |
| "Windows did not return any hardware data" | PowerShell returned nothing, or the app is not running with sufficient permissions. | Try running the app as Administrator. |
| "The hardware query did not finish within 90 seconds" | The system is very busy. | Close heavy programs and try again. |
| Baseline shows **Seal does not match** | The JSON was edited after capture, or a different file was loaded. | Load the correct baseline file. If you have the original PDF, compare its seal with the JSON. |
| A known-good component shows **Mismatch** | The component was replaced, or a firmware update changed its reported serial. | Read the forensic note. Confirm physically with a label check. |
| PDF has missing characters | Non-Latin characters are replaced with ASCII equivalents. | This is by design; the report prioritizes compatibility over typography. |
| The app cannot open a file or folder | The file was moved or deleted. | Use **Show in folder** to locate the file, or re-run the scan. |

---

## License

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.

---

<div align="center">

**Hardware Scanner Pro** — Component integrity audit for laptop service.

Developed by **Lyra Intelligence**

⭐ If this tool helped you protect your hardware, consider giving the repo a star!

</div>

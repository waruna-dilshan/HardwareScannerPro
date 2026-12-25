import base64
import datetime
import hashlib
import json
import platform
import re
import socket
import subprocess

from branding import APP_NAME, APP_VERSION, DEVELOPER

VERIFIED = "VERIFIED"
ADVISORY = "ADVISORY"
MISMATCH = "MISMATCH!"

_PLACEHOLDERS = {
    "", "N/A", "NA", "NONE", "NULL", "UNKNOWN", "NOT SPECIFIED", "NOT APPLICABLE",
    "TO BE FILLED BY O.E.M", "DEFAULT STRING", "SYSTEM SERIAL NUMBER", "SERIAL NUMBER",
    "BASE BOARD SERIAL NUMBER", "TYPE2 - BOARD SERIAL NUMBER", "123456789", "0123456789",
}


class ScanError(RuntimeError):
    """Raised when Windows cannot return hardware data."""


# One PowerShell session collects everything. Each query is isolated, so a failing
# query is reported as a warning instead of silently producing an empty section.
# Enum properties (BusType, MediaType, HealthStatus) are converted to text, because
# ConvertTo-Json would otherwise emit raw numbers such as 17 instead of "NVMe".
_PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$warnings = New-Object System.Collections.ArrayList
function Q([string]$name, [scriptblock]$block) {
    try { return ,@(& $block) }
    catch { [void]$warnings.Add("$name : $($_.Exception.Message)"); return ,@() }
}
$out = [ordered]@{
  bios = (Q 'BIOS' { Get-CimInstance Win32_BIOS | Select-Object SerialNumber, Manufacturer, SMBIOSBIOSVersion })
  cs   = (Q 'Computer system' { Get-CimInstance Win32_ComputerSystem | Select-Object Manufacturer, Model, SystemSKUNumber })
  bb   = (Q 'Motherboard' { Get-CimInstance Win32_BaseBoard | Select-Object Manufacturer, Product, SerialNumber })
  cpu  = (Q 'Processor' { Get-CimInstance Win32_Processor | Select-Object Name, ProcessorId, NumberOfCores })
  gpu  = (Q 'Graphics' { Get-CimInstance Win32_VideoController | Select-Object Name, PNPDeviceID })
  disk = (Q 'Storage' { Get-PhysicalDisk | Select-Object FriendlyName, SerialNumber, Size,
            @{n='MediaType';e={"$($_.MediaType)"}}, @{n='BusType';e={"$($_.BusType)"}}, @{n='HealthStatus';e={"$($_.HealthStatus)"}} })
  ram  = (Q 'Memory' { Get-CimInstance Win32_PhysicalMemory | Select-Object DeviceLocator, Manufacturer, PartNumber, SerialNumber, Capacity, Speed })
  bat  = (Q 'Battery' { Get-CimInstance Win32_Battery | Select-Object Name, DeviceID })
  nic  = (Q 'Network' { Get-NetAdapter -Physical | Select-Object Name, InterfaceDescription, MacAddress })
}
$out['warnings'] = @($warnings)
$out | ConvertTo-Json -Depth 6 -Compress
"""


def _run_scan_script() -> dict:
    if platform.system() != "Windows":
        raise ScanError("Hardware Scanner Pro reads Windows CIM/WMI data, so it can only scan a Windows computer.")

    encoded = base64.b64encode(_PS_SCRIPT.encode("utf-16-le")).decode("ascii")
    cmd = [
        "powershell.exe", "-NoProfile", "-NonInteractive",
        "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded,
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=90,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except FileNotFoundError as exc:
        raise ScanError("PowerShell was not found on this computer.") from exc
    except subprocess.TimeoutExpired as exc:
        raise ScanError("The hardware query did not finish within 90 seconds. Close heavy programs and try again.") from exc

    stdout = proc.stdout.decode("utf-8", errors="replace").lstrip("\ufeff").strip()
    stderr = proc.stderr.decode("utf-8", errors="replace").strip()
    start = stdout.find("{")
    if start < 0:
        detail = stderr.splitlines()[0] if stderr else "no output"
        raise ScanError(f"Windows did not return any hardware data ({detail}).")
    try:
        return json.loads(stdout[start:])
    except json.JSONDecodeError as exc:
        raise ScanError("Windows returned hardware data in an unreadable format.") from exc


def _as_list(value) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _s(value, default: str = "N/A") -> str:
    text = str(value).strip() if value is not None else ""
    return text or default


def _norm_serial(value) -> str:
    """Uppercase and drop the trailing dots/underscores that NVMe serials often carry."""
    return str(value or "").strip().upper().rstrip("._ ")


def _is_placeholder(value) -> bool:
    s = _norm_serial(value)
    return s in _PLACEHOLDERS or bool(re.fullmatch(r"[0_\-\. ]*", s))


def compute_payload_hash(payload_without_hash: dict) -> str:
    canonical = json.dumps(payload_without_hash, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest().upper()


def capture_hardware_snapshot(owner_name: str = "", service_center: str = "", notes: str = "") -> dict:
    """Reads physical hardware identifiers through Windows CIM/WMI and seals the record."""
    raw = _run_scan_script()
    now = datetime.datetime.now()

    bios = (_as_list(raw.get("bios")) or [{}])[0]
    cs = (_as_list(raw.get("cs")) or [{}])[0]
    bb = (_as_list(raw.get("bb")) or [{}])[0]
    cpu = (_as_list(raw.get("cpu")) or [{}])[0]
    bats = _as_list(raw.get("bat"))
    bat = bats[0] if bats else {}

    if not (bios or cs or cpu):
        raise ScanError("Windows returned empty hardware tables. Run the app again as administrator.")

    disks = []
    for i, d in enumerate(_as_list(raw.get("disk")), 1):
        size = int(d.get("Size") or 0)
        disks.append({
            "slot": f"Storage Drive {i}",
            "model": _s(d.get("FriendlyName")),
            "serial": _s(d.get("SerialNumber")),
            "bus": f"{_s(d.get('MediaType'), '')} / {_s(d.get('BusType'), '')}",
            "size": f"{round(size / (1024 ** 3), 1) if size else 0} GB",
            "health": _s(d.get("HealthStatus")),
        })

    rams = []
    for i, r in enumerate(_as_list(raw.get("ram")), 1):
        cap = int(r.get("Capacity") or 0)
        rams.append({
            "slot": _s(r.get("DeviceLocator"), f"DIMM {i}"),
            "manufacturer": _s(r.get("Manufacturer")),
            "part_number": _s(r.get("PartNumber")),
            "serial": _s(r.get("SerialNumber")),
            "specs": f"{round(cap / (1024 ** 3), 1) if cap else 0} GB @ {_s(r.get('Speed'))} MHz",
        })

    nics = [
        {"name": _s(n.get("Name")), "desc": _s(n.get("InterfaceDescription")), "mac": _s(n.get("MacAddress"))}
        for n in _as_list(raw.get("nic"))
    ]

    payload = {
        "tool_version": f"{APP_NAME} v{APP_VERSION}",
        "developer": DEVELOPER,
        "timestamp_local": now.strftime("%Y-%m-%d %H:%M:%S"),
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "hostname": socket.gethostname(),
        "os_build": f"{platform.system()} {platform.release()} (Build {platform.version()})",
        "audit_meta": {
            "owner_name": owner_name.strip() or "Not Specified",
            "service_center": service_center.strip() or "Not Specified",
            "notes": notes.strip() or "Baseline Pre-Service Hardware Audit",
        },
        "system": {
            "manufacturer": _s(cs.get("Manufacturer")),
            "model": _s(cs.get("Model")),
            "sku": _s(cs.get("SystemSKUNumber")),
            "bios_serial": _s(bios.get("SerialNumber")),
            "bios_version": _s(bios.get("SMBIOSBIOSVersion")),
            "board_maker": _s(bb.get("Manufacturer")),
            "board_product": _s(bb.get("Product")),
            "board_serial": _s(bb.get("SerialNumber")),
        },
        "cpu": {
            "name": _s(cpu.get("Name")),
            "id": _s(cpu.get("ProcessorId")),
            "cores": _s(cpu.get("NumberOfCores")),
        },
        "gpus": [
            {"name": _s(g.get("Name")), "pnp_id": _s(g.get("PNPDeviceID"))}
            for g in _as_list(raw.get("gpu"))
        ],
        "disks": disks,
        "rams": rams,
        "battery": {"name": _s(bat.get("Name")), "device_id": _s(bat.get("DeviceID"))},
        "nics": nics,
        "scan_warnings": [str(w) for w in _as_list(raw.get("warnings"))],
    }
    payload["sha256_integrity_seal"] = compute_payload_hash(payload)
    return payload


def verify_snapshot_integrity(snapshot: dict) -> tuple[bool, str]:
    if "sha256_integrity_seal" not in snapshot:
        return False, "This file has no SHA-256 seal."
    stored = snapshot["sha256_integrity_seal"]
    body = {k: v for k, v in snapshot.items() if k != "sha256_integrity_seal"}
    recomputed = compute_payload_hash(body)
    if stored == recomputed:
        return True, stored
    return False, f"File was edited after capture (stored {stored[:12]}, recalculated {recomputed[:12]})."


# ---------------------------------------------------------------- comparison

class _Collector:
    def __init__(self):
        self.verified = self.advisory = self.mismatch = 0

    def row(self, label, before, after, status, note=None, note_type="info"):
        if status == MISMATCH:
            self.mismatch += 1
        elif status == ADVISORY:
            self.advisory += 1
        else:
            self.verified += 1
        return {
            "label": label,
            "before": _s(before),
            "after": _s(after),
            "status": status,
            "note": note,
            "note_type": note_type,
        }


def _pair(before: list, after: list, *keys):
    """Pairs baseline and current items by progressively weaker keys, then by position.

    Returns (baseline_index | None, current_index | None) tuples, so a drive that moved
    slots is still matched by serial, while a swapped drive shows up as a mismatch.
    """
    b_free, a_free, matched = list(range(len(before))), list(range(len(after))), {}
    for key in keys:
        for bi in b_free[:]:
            kb = key(before[bi])
            if kb is None:
                continue
            for ai in a_free:
                if key(after[ai]) == kb:
                    matched[bi] = ai
                    b_free.remove(bi)
                    a_free.remove(ai)
                    break
    n = min(len(b_free), len(a_free))
    for bi, ai in zip(b_free[:n], a_free[:n]):
        matched[bi] = ai
    pairs = [(bi, matched.get(bi)) for bi in range(len(before))]
    pairs += [(None, ai) for ai in a_free[n:]]
    return pairs


def _serial_rows(c: _Collector, label: str, b, a, changed_note: str, blank_note: str, same_slot: bool = True, moved_note: str = ""):
    nb, na = _norm_serial(b), _norm_serial(a)
    if nb == na:
        if _is_placeholder(b):
            return c.row(label, b, a, ADVISORY, note=blank_note)
        if not same_slot:
            return c.row(label, b, a, ADVISORY, note=moved_note)
        return c.row(label, b, a, VERIFIED)
    if _is_placeholder(b) and _is_placeholder(a):
        return c.row(label, b, a, ADVISORY, note=blank_note)
    return c.row(label, b, a, MISMATCH, note=changed_note, note_type="critical")


def compare_snapshots(before: dict, after: dict) -> dict:
    c = _Collector()
    sections = []

    # 1. System & motherboard -------------------------------------------------
    rows = []
    bs, as_ = before.get("system", {}), after.get("system", {})

    def simple(rows, label, b, a, note, ntype="critical"):
        same = _s(b) == _s(a)
        rows.append(c.row(label, b, a, VERIFIED if same else MISMATCH, note=None if same else note, note_type=ntype))

    simple(rows, "System model", bs.get("model"), as_.get("model"),
           "Practical Note: The model string comes from SMBIOS Type 1. A different value means a different chassis or an incorrect replacement board.")
    rows.append(_serial_rows(
        c, "System / BIOS serial", bs.get("bios_serial"), as_.get("bios_serial"),
        "Practical Note: The system serial lives in motherboard SMBIOS/NVRAM and is not changed by cleaning or OS updates. After a board replacement it is sometimes left un-programmed. Compare it with the BIOS/UEFI screen and the factory sticker.",
        "Practical Note: The firmware reports a blank or generic serial both before and after service, so this item cannot prove identity. Use the factory sticker and photos instead."))
    simple(rows, "Motherboard model", bs.get("board_product"), as_.get("board_product"),
           "Practical Note: The baseboard product name comes from SMBIOS Type 2. A different value indicates a replaced mainboard.")
    rows.append(_serial_rows(
        c, "Motherboard serial", bs.get("board_serial"), as_.get("board_serial"),
        "Practical Note: The baseboard serial is programmed into board firmware. Software cannot invent a new one, so a change strongly indicates a mainboard swap.",
        "Practical Note: The firmware reports a blank or generic board serial both before and after service, so this item cannot prove identity."))
    if _s(bs.get("bios_version")) == _s(as_.get("bios_version")):
        rows.append(c.row("BIOS version", bs.get("bios_version"), as_.get("bios_version"), VERIFIED))
    else:
        rows.append(c.row("BIOS version", bs.get("bios_version"), as_.get("bios_version"), ADVISORY,
                          note="Practical Note: The BIOS version changed. Service centers sometimes update firmware, which is legitimate, but ask whether it was done on purpose."))
    sections.append({"name": "System and motherboard", "title": "1. SYSTEM & MOTHERBOARD VERIFICATION", "rows": rows})

    # 2. CPU & GPU ---------------------------------------------------------------
    rows = []
    bc, ac = before.get("cpu", {}), after.get("cpu", {})
    simple(rows, "CPU model", bc.get("name"), ac.get("name"),
           "Practical Note: The CPU model string comes from the CPUID instruction and cannot change through software or cleaning.")
    simple(rows, "CPU processor ID", bc.get("id"), ac.get("id"),
           "Practical Note: The processor ID is read from the CPU itself. A different value means a different processor.")
    bg, ag = before.get("gpus", []), after.get("gpus", [])
    for bi, ai in _pair(bg, ag, lambda g: g.get("name")):
        if bi is not None and ai is not None:
            n = bi + 1
            rows.append(c.row(f"GPU {n}", bg[bi]["name"], ag[ai]["name"],
                              VERIFIED if bg[bi]["name"] == ag[ai]["name"] else MISMATCH,
                              note=None if bg[bi]["name"] == ag[ai]["name"] else
                              "Practical Note: GPU identity comes from PCI/ACPI enumeration. Check GPU mode and BIOS settings first, then whether the GPU or board changed.",
                              note_type="critical"))
        elif bi is not None:
            rows.append(c.row(f"GPU {bi + 1}", bg[bi]["name"], "NOT DETECTED", MISMATCH,
                              note="Practical Note: A display adapter present before service is no longer detected. Check GPU mode and driver state, then the hardware.",
                              note_type="critical"))
        else:
            rows.append(c.row(f"GPU {len(bg) + 1} (new)", "NOT PRESENT", ag[ai]["name"], ADVISORY,
                              note="Practical Note: An additional display adapter is reported. This is often a virtual display driver, but confirm it is not new hardware."))
    sections.append({"name": "Processor and graphics", "title": "2. PROCESSOR & GRAPHICS VERIFICATION", "rows": rows})

    # 3. Storage ----------------------------------------------------------------
    rows = []
    bd, ad = before.get("disks", []), after.get("disks", [])

    def d_serial(d):
        return None if _is_placeholder(d.get("serial")) else _norm_serial(d.get("serial"))

    def d_model(d):
        return (d.get("model"), d.get("size")) if _is_placeholder(d.get("serial")) else None

    def d_info(d):
        return f"{d.get('model')} ({d.get('size', '')})"

    for bi, ai in _pair(bd, ad, d_serial, d_model):
        if bi is not None and ai is not None:
            b, a, n = bd[bi], ad[ai], bi + 1
            same = b.get("model") == a.get("model") and b.get("size") == a.get("size")
            rows.append(c.row(f"Drive {n} model and size", d_info(b), d_info(a), VERIFIED if same else MISMATCH,
                              note=None if same else
                              "Practical Note: Model and capacity come from the NVMe/SATA controller firmware. A change means a different drive was installed.",
                              note_type="critical"))
            rows.append(_serial_rows(
                c, f"Drive {n} serial", b.get("serial"), a.get("serial"),
                "Forensic Proof: Storage serials are written by the factory and do not change through Windows updates, formatting or software faults. A different serial proves a different physical drive (or a clone). Check the SSD label or run Get-PhysicalDisk to confirm.",
                "Practical Note: The drive reports no usable serial, so it was matched by model and size only.",
                same_slot=(bi == ai),
                moved_note="Practical Note: This serial is still present, but the drive now enumerates in a different position. This happens when an SSD is reseated or moved to another slot. Confirm all original serials are present."))
            if a.get("health") not in ("Healthy", "N/A", None, ""):
                rows.append(c.row(f"Drive {n} health", b.get("health"), a.get("health"), ADVISORY,
                                  note="Practical Note: Windows reports this drive as not Healthy. Back up data and have the drive checked."))
        elif bi is not None:
            b = bd[bi]
            rows.append(c.row(f"Drive {bi + 1}", f"{d_info(b)} [SN: {b.get('serial')}]", "NOT DETECTED", MISMATCH,
                              note="Practical Note: A drive present before service is no longer detected by the controller.",
                              note_type="critical"))
        else:
            a = ad[ai]
            rows.append(c.row(f"Drive {len(bd) + 1} (new)", "NOT PRESENT", f"{d_info(a)} [SN: {a.get('serial')}]", MISMATCH,
                              note="Practical Note: A drive that was not in the baseline is now installed.",
                              note_type="critical"))
    sections.append({"name": "Storage drives", "title": "3. STORAGE DRIVES (SSD / NVMe) VERIFICATION", "rows": rows})

    # 4. Memory -----------------------------------------------------------------
    rows = []
    br, ar = before.get("rams", []), after.get("rams", [])

    def r_serial(r):
        return None if _is_placeholder(r.get("serial")) else ("sn", _norm_serial(r.get("serial")), r.get("part_number"))

    def r_slot(r):
        return (r.get("slot"), r.get("part_number"))

    for bi, ai in _pair(br, ar, r_serial, r_slot):
        if bi is not None and ai is not None:
            b, a, n = br[bi], ar[ai], bi + 1
            tag = f"RAM {n} ({b.get('slot')})"
            same = b.get("specs") == a.get("specs")
            rows.append(c.row(f"{tag} size/speed", b.get("specs"), a.get("specs"), VERIFIED if same else MISMATCH,
                              note=None if same else
                              "Practical Note: Capacity and speed are read from the module's SPD chip. A change means a different stick or changed memory configuration.",
                              note_type="critical"))
            same = b.get("part_number") == a.get("part_number")
            rows.append(c.row(f"{tag} part no.", b.get("part_number"), a.get("part_number"), VERIFIED if same else MISMATCH,
                              note=None if same else
                              "Forensic Proof: The part number is programmed into the SPD chip at manufacture and cannot be altered by software. A mismatch means a different module.",
                              note_type="critical"))
            rows.append(_serial_rows(
                c, f"{tag} serial", b.get("serial"), a.get("serial"),
                "Forensic Proof: A valid RAM serial that changes belongs to a different module. Software faults do not generate a new valid serial. Check the physical label if disputed.",
                "Practical Note: The firmware reports a blank serial before and after service. Many OEM and SO-DIMM modules do not expose one, so rely on part number, size/speed and photos of the stick labels.",
                same_slot=(b.get("slot") == a.get("slot")),
                moved_note="Practical Note: This module's serial and part number match a stick that now sits in a different slot. Technicians often reseat RAM during fan or heatsink service. Confirm all original sticks are accounted for."))
        elif bi is not None:
            b = br[bi]
            rows.append(c.row(f"RAM {bi + 1} ({b.get('slot')})", f"{b.get('specs')} | PN {b.get('part_number')}", "NOT DETECTED", MISMATCH,
                              note="Practical Note: A memory module present before service is no longer detected.", note_type="critical"))
        else:
            a = ar[ai]
            rows.append(c.row(f"RAM {len(br) + 1} (new)", "NOT PRESENT", f"{a.get('specs')} | PN {a.get('part_number')}", MISMATCH,
                              note="Practical Note: A memory module that was not in the baseline is now installed.", note_type="critical"))
    sections.append({"name": "Memory modules", "title": "4. MEMORY MODULES (RAM) VERIFICATION", "rows": rows})

    # 5. Battery & network -------------------------------------------------------
    rows = []
    bb_id = before.get("battery", {}).get("device_id", "N/A")
    ab_id = after.get("battery", {}).get("device_id", "N/A")
    simple(rows, "Battery device ID", bb_id, ab_id,
           "Practical Note: The battery identifier comes from the smart-battery controller. If it changed, check cycle count and health to confirm whether the pack was replaced.")

    bn, an = before.get("nics", []), after.get("nics", [])

    def n_mac(n):
        m = _norm_serial(n.get("mac"))
        return None if _is_placeholder(m) else m.replace("-", ":")

    def is_usb(n):
        return "USB" in str(n.get("desc", "")).upper()

    for bi, ai in _pair(bn, an, n_mac, lambda n: n.get("name")):
        if bi is not None and ai is not None:
            b, a = bn[bi], an[ai]
            label = f"MAC ({b.get('name')})"
            mb = _norm_serial(b.get("mac")).replace("-", ":")
            ma = _norm_serial(a.get("mac")).replace("-", ":")
            if mb == ma:
                if b.get("name") == a.get("name"):
                    rows.append(c.row(label, mb, ma, VERIFIED))
                else:
                    rows.append(c.row(label, mb, ma, ADVISORY,
                                      note="Practical Note: This hardware MAC address is still present, but the adapter name changed (for example after a driver reinstall or network reset)."))
            else:
                rows.append(c.row(label, mb, ma, MISMATCH,
                                  note="Forensic Proof: A physical NIC's MAC address is assigned at the factory. A different permanent MAC indicates a different Wi-Fi/Ethernet card or a replaced motherboard.",
                                  note_type="critical"))
        elif bi is not None:
            b = bn[bi]
            if is_usb(b):
                rows.append(c.row(f"MAC ({b.get('name')})", b.get("mac"), "NOT DETECTED", ADVISORY,
                                  note="Practical Note: This was a USB network adapter, which is normally unplugged after service."))
            else:
                rows.append(c.row(f"MAC ({b.get('name')})", b.get("mac"), "NOT DETECTED", MISMATCH,
                                  note="Practical Note: A built-in network adapter present before service is no longer detected. Check that the Wi-Fi card is seated and enabled.",
                                  note_type="critical"))
        else:
            a = an[ai]
            rows.append(c.row(f"MAC ({a.get('name')}) (new)", "NOT PRESENT", a.get("mac"), ADVISORY,
                              note="Practical Note: An additional network adapter is reported. USB adapters, docks and Bluetooth devices can appear here. Confirm it is not a replacement card."))
    sections.append({"name": "Battery and network", "title": "5. BATTERY & NETWORK HARDWARE VERIFICATION", "rows": rows})

    verdict = "FAIL" if c.mismatch else ("ADVISORY" if c.advisory else "PASS")
    return {
        "sections": sections,
        "mismatch_count": c.mismatch,
        "advisory_count": c.advisory,
        "verified_count": c.verified,
        "total_count": c.verified + c.advisory + c.mismatch,
        "verdict": verdict,
    }

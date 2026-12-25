"""Phones Windows can see on USB, whether or not adb can. Ported from Triple Bot ``phone_usb.py``.

adb lists a phone only after USB debugging is on and "Allow" was tapped. Before that a plugged-in
phone is invisible to it, and "no phone found, plug in a cable" is the wrong sentence for somebody
looking at a cable that is plugged in. Windows still enumerates it:

* ``MS_COMP_MTP`` is Microsoft's own compatible ID for any MTP device, so no vendor list goes stale.
* ``CLASS_FF&SUBCLASS_42&PROT_01`` is the ADB interface itself. A Redmi in ADB-only mode carried no
  MTP marker and no "ADB" in its name, and only this caught it.
* The ``Enum\\USB`` key is a history of everything ever attached, not what is in the port now, so
  each candidate is asked of Windows with ``CM_Locate_DevNodeW``. Only "no such device" drops it.

This is a hint for the person and never something a decision depends on: every error returns [].
"""
from dataclasses import dataclass
import re
import sys

USB_ENUM = r"SYSTEM\CurrentControlSet\Enum\USB"
MTP_COMPAT = "MS_COMP_MTP"
WPD_SERVICES = ("WUDFWPDMTP", "WPDUSB")
ADB_HINTS = ("ADB", "ANDROID ADB")
ADB_COMPAT = "CLASS_FF&SUBCLASS_42&PROT_01"
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")
_CR_NO_SUCH_DEVNODE = 0x0000000D


@dataclass(frozen=True)
class UsbPhone:
    name: str
    instance_id: str            # usually the phone's serial, which is how it is matched to adb's list
    has_adb_interface: bool     # USB debugging is switched on


def _clean(text):
    """``@oem12.inf,%device%;Redmi Note 12`` -> ``Redmi Note 12``."""
    return str(text or "").split(";")[-1].strip()


def classify(instance, values):
    """Is this one enumerated USB device a phone? Pure."""
    compat = values.get("CompatibleIDs") or []
    compat = " ".join(map(str, compat)) if isinstance(compat, (list, tuple)) else str(compat)
    compat = compat.upper()
    service = str(values.get("Service") or "").upper()
    name = _clean(values.get("FriendlyName") or values.get("DeviceDesc"))
    is_adb = ADB_COMPAT in compat.replace(" ", "") or any(h in name.upper() for h in ADB_HINTS) \
        or "ANDROID" in service
    is_mtp = MTP_COMPAT in compat or service in WPD_SERVICES
    if not (is_adb or is_mtp):
        return None
    return UsbPhone(name or "โทรศัพท์", str(instance or "").strip(), is_adb)


def unseen_by_adb(phones, adb_serials):
    """The phones Windows sees and adb does not. A USB id that contains an adb serial, or the other
    way round, is the same phone: vendors decorate instance ids. Pure."""
    seen = [s.strip().upper() for s in adb_serials if s.strip()]
    return [p for p in phones
            if not any(p.instance_id and (p.instance_id.upper() in s or s in p.instance_id.upper()) for s in seen)]


def usb_key(instance_id):
    """A stable key for a phone adb cannot see. Prefixed so it can never pass for an adb serial."""
    return "usb:" + (_UNSAFE.sub("-", str(instance_id or "").strip()) or "unknown")[:60]


def instance_of(device_id):
    return str(device_id or "").rstrip("\\").rsplit("\\", 1)[-1].strip()


def _values(winreg, key):
    found = {}
    for name in ("FriendlyName", "DeviceDesc", "Service", "CompatibleIDs"):
        try:
            found[name] = winreg.QueryValueEx(key, name)[0]
        except OSError:
            pass
    return found


def _subkeys(winreg, key):
    names, index = [], 0
    while True:
        try:
            names.append(winreg.EnumKey(key, index))
        except OSError:
            return names
        index += 1


def _cfgmgr():
    import ctypes
    from ctypes import wintypes
    cfgmgr = ctypes.WinDLL("cfgmgr32")
    cfgmgr.CM_Locate_DevNodeW.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.LPCWSTR, wintypes.ULONG]
    cfgmgr.CM_Get_Parent.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.DWORD, wintypes.ULONG]
    cfgmgr.CM_Get_Device_IDW.argtypes = [wintypes.DWORD, wintypes.LPWSTR, wintypes.ULONG, wintypes.ULONG]
    return ctypes, wintypes, cfgmgr


def _present(device_id):
    """Plugged in now, or only remembered? Fails open: only Windows' explicit "no such device" says no."""
    try:
        ctypes, wintypes, cfgmgr = _cfgmgr()
        node = wintypes.DWORD()
        return cfgmgr.CM_Locate_DevNodeW(ctypes.byref(node), device_id, 0) != _CR_NO_SUCH_DEVNODE
    except Exception:       # a presence check must never break the list
        return True


def _parent_instance(device_id):
    """For one interface of a composite phone: the phone itself, whose instance id is its serial."""
    try:
        ctypes, wintypes, cfgmgr = _cfgmgr()
        child, parent = wintypes.DWORD(), wintypes.DWORD()
        if cfgmgr.CM_Locate_DevNodeW(ctypes.byref(child), device_id, 0) != 0:
            return None
        if cfgmgr.CM_Get_Parent(ctypes.byref(parent), child.value, 0) != 0:
            return None
        buffer = ctypes.create_unicode_buffer(512)
        if cfgmgr.CM_Get_Device_IDW(parent.value, buffer, len(buffer), 0) != 0:
            return None
        found = buffer.value or ""
        return instance_of(found) if found.upper().startswith("USB\\") else None
    except Exception:
        return None


def list_usb_phones():
    """Every phone-shaped device in a USB port right now. [] off Windows or on any error."""
    if sys.platform != "win32":
        return []
    try:
        import winreg
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, USB_ENUM)
    except OSError:
        return []
    found = {}
    with root:
        for vidpid in _subkeys(winreg, root):
            try:
                device = winreg.OpenKey(root, vidpid)
            except OSError:
                continue
            with device:
                for instance in _subkeys(winreg, device):
                    try:
                        with winreg.OpenKey(device, instance) as key:
                            phone = classify(instance, _values(winreg, key))
                    except OSError:
                        continue
                    device_id = f"USB\\{vidpid}\\{instance}"
                    if phone is None or not _present(device_id):
                        continue
                    if "&MI_" in vidpid.upper():
                        parent = _parent_instance(device_id)
                        if parent:
                            phone = UsbPhone(phone.name, parent, phone.has_adb_interface)
                    previous = found.get(phone.instance_id)
                    if previous is None or (phone.has_adb_interface and not previous.has_adb_interface):
                        found[phone.instance_id] = phone
    return sorted(found.values(), key=lambda p: p.name.lower())

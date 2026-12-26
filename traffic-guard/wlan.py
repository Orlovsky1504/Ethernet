"""Current Wi-Fi connection from the Windows WLAN API.

The API is used instead of "netsh wlan", whose output is translated.
Fixed-size types only, so the layouts can be checked on any system.
"""
import ctypes as C
import time
import uuid

u8, u16, u32, i32, u64 = (
    C.c_uint8, C.c_uint16, C.c_uint32, C.c_int32, C.c_uint64)

ACCESS_DENIED = 5
CONNECTED = 1
CURRENT_CONNECTION, CHANNEL_NUMBER, RSSI = 7, 8, 0x10000102
PLAINTEXT_KEY = 4       # ask for the password itself, administrators only
PROFILE_INFO_SIZE = 516  # a name of 256 characters and the flags

STANDARDS = {4: "802.11a", 5: "802.11b", 6: "802.11g", 7: "Wi-Fi 4 (802.11n)",
             8: "Wi-Fi 5 (802.11ac)", 10: "Wi-Fi 6 (802.11ax)",
             11: "Wi-Fi 7 (802.11be)"}
SECURITY = {1: "без пароля", 2: "WEP", 3: "WPA-Enterprise", 4: "WPA",
            6: "WPA2-Enterprise", 7: "WPA2", 8: "WPA3-Enterprise",
            9: "WPA3", 10: "OWE (без пароля, с шифрованием)",
            11: "WPA3-Enterprise"}


class SSID(C.Structure):
    _fields_ = [("length", u32), ("raw", u8 * 32)]

    def text(self):
        return bytes(self.raw[:min(self.length, 32)]).decode("utf-8", "replace")


class Association(C.Structure):
    _fields_ = [("ssid", SSID), ("bss_type", u32), ("bssid", u8 * 6),
                ("phy", u32), ("phy_index", u32), ("quality", u32),
                ("rx_kbit", u32), ("tx_kbit", u32)]


class Security(C.Structure):
    _fields_ = [("enabled", i32), ("onex", i32), ("auth", u32),
                ("cipher", u32)]


class Connection(C.Structure):
    _fields_ = [("state", u32), ("mode", u32), ("profile", u16 * 256),
                ("association", Association), ("security", Security)]


class Interface(C.Structure):
    _fields_ = [("guid", u8 * 16), ("description", u16 * 256), ("state", u32)]


class InterfaceList(C.Structure):
    _fields_ = [("count", u32), ("index", u32), ("first", Interface * 1)]


class BssEntry(C.Structure):
    _fields_ = [("ssid", SSID), ("phy_id", u32), ("bssid", u8 * 6),
                ("bss_type", u32), ("phy_type", u32), ("rssi", i32),
                ("quality", u32), ("in_domain", u8), ("beacon", u16),
                ("timestamp", u64), ("host_timestamp", u64),
                ("capability", u16), ("frequency_khz", u32),
                ("rate_count", u32), ("rates", u16 * 126),
                ("ie_offset", u32), ("ie_size", u32)]


class BssList(C.Structure):
    _fields_ = [("size", u32), ("count", u32), ("first", BssEntry * 1)]


def band(frequency_khz, channel=None):
    """"2,4 ГГц", "5 ГГц", "6 ГГц" or None if it cannot be told."""
    if frequency_khz:
        if frequency_khz < 3_000_000:
            return "2,4 ГГц"
        return "5 ГГц" if frequency_khz < 5_925_000 else "6 ГГц"
    # Channel numbers of the 6 GHz band repeat the others: only sure ones.
    if channel and 32 <= channel <= 177:
        return "5 ГГц"
    return None


def describe(connection, channel=None, rssi=None, frequency_khz=None):
    a, s = connection.association, connection.security
    return {"ssid": a.ssid.text(), "quality": min(a.quality, 100),
            "rssi": rssi, "channel": channel,
            "band": band(frequency_khz, channel),
            "standard": STANDARDS.get(a.phy),
            "security": SECURITY.get(s.auth) if s.enabled else "без пароля",
            "rx": a.rx_kbit * 1000, "tx": a.tx_kbit * 1000}


def wifi():
    """{interface GUID: details} of the connected Wi-Fi interfaces.

    Returns {} on a PC without Wi-Fi. Raises PermissionError if Windows does
    not let programs see the network (location access, Windows 11 24H2).
    """
    try:
        api = C.WinDLL("wlanapi", winmode=0x800)  # System32 only
    except OSError:
        return {}  # the wireless service is not installed
    pointer = C.c_void_p
    api.WlanOpenHandle.argtypes = [u32, pointer, C.POINTER(u32),
                                   C.POINTER(pointer)]
    api.WlanCloseHandle.argtypes = [pointer, pointer]
    api.WlanEnumInterfaces.argtypes = [pointer, pointer, C.POINTER(pointer)]
    api.WlanQueryInterface.argtypes = [
        pointer, pointer, u32, pointer, C.POINTER(u32), C.POINTER(pointer),
        pointer]
    api.WlanGetNetworkBssList.argtypes = [
        pointer, pointer, pointer, u32, i32, pointer, C.POINTER(pointer)]
    api.WlanFreeMemory.argtypes = [pointer]
    api.WlanFreeMemory.restype = None
    handle, version = pointer(), u32()
    if api.WlanOpenHandle(2, None, C.byref(version), C.byref(handle)):
        return {}  # the service is stopped

    def query(guid, opcode, kind):
        size, data = u32(), pointer()
        status = api.WlanQueryInterface(handle, guid, opcode, None,
                                        C.byref(size), C.byref(data), None)
        if status == ACCESS_DENIED:
            raise PermissionError("location access")
        if status or not data:
            return None
        try:
            if size.value < C.sizeof(kind):
                return None
            return kind.from_buffer_copy(C.string_at(data, C.sizeof(kind)))
        finally:
            api.WlanFreeMemory(data)

    def frequency(guid, bssid):
        data = pointer()
        if api.WlanGetNetworkBssList(handle, guid, None, 3, 0, None,
                                     C.byref(data)) or not data:
            return None
        try:
            count = u32.from_address(data.value + 4).value
            start = data.value + BssList.first.offset
            for i in range(count):
                entry = BssEntry.from_address(start + i * C.sizeof(BssEntry))
                if bytes(entry.bssid) == bssid:
                    return entry.frequency_khz
            return None
        finally:
            api.WlanFreeMemory(data)

    result = {}
    try:
        data = pointer()
        if api.WlanEnumInterfaces(handle, None, C.byref(data)) or not data:
            return {}
        try:
            count = u32.from_address(data.value).value
            start = data.value + InterfaceList.first.offset
            found = [Interface.from_buffer_copy(C.string_at(
                start + i * C.sizeof(Interface), C.sizeof(Interface)))
                for i in range(count)]
        finally:
            api.WlanFreeMemory(data)
        for item in found:
            if item.state != CONNECTED:
                continue
            guid = (u8 * 16)(*item.guid)
            connection = query(guid, CURRENT_CONNECTION, Connection)
            if not connection:
                continue
            channel = query(guid, CHANNEL_NUMBER, u32)
            rssi = query(guid, RSSI, i32)
            result[str(uuid.UUID(bytes_le=bytes(item.guid)))] = describe(
                connection,
                channel.value if channel else None,
                rssi.value if rssi else None,
                frequency(guid, bytes(connection.association.bssid)))
    finally:
        api.WlanCloseHandle(handle, None)
    return result


def profiles():
    """The XML of every saved Wi-Fi network, with its password.

    The text stays in memory: nothing with a password is written to disk.
    Returns [] on a PC without Wi-Fi. Raises OSError if Windows refuses.
    """
    try:
        api = C.WinDLL("wlanapi", winmode=0x800)  # System32 only
    except OSError:
        return []
    pointer = C.c_void_p
    api.WlanOpenHandle.argtypes = [u32, pointer, C.POINTER(u32),
                                   C.POINTER(pointer)]
    api.WlanCloseHandle.argtypes = [pointer, pointer]
    api.WlanEnumInterfaces.argtypes = [pointer, pointer, C.POINTER(pointer)]
    api.WlanGetProfileList.argtypes = [pointer, pointer, pointer,
                                       C.POINTER(pointer)]
    api.WlanGetProfile.argtypes = [
        pointer, pointer, pointer, pointer, C.POINTER(pointer),
        C.POINTER(u32), C.POINTER(u32)]
    api.WlanFreeMemory.argtypes = [pointer]
    api.WlanFreeMemory.restype = None
    handle, version = pointer(), u32()
    if api.WlanOpenHandle(2, None, C.byref(version), C.byref(handle)):
        return []

    def items(data, offset, size):
        """Copies of the entries of a list: DWORD count, ..., entries."""
        try:
            count = u32.from_address(data.value).value
            return [C.string_at(data.value + offset + i * size, size)
                    for i in range(count)]
        finally:
            api.WlanFreeMemory(data)

    found = []
    try:
        data = pointer()
        if api.WlanEnumInterfaces(handle, None, C.byref(data)) or not data:
            return []
        for raw in items(data, InterfaceList.first.offset,
                         C.sizeof(Interface)):
            guid = (u8 * 16).from_buffer_copy(raw[:16])
            names = pointer()
            status = api.WlanGetProfileList(handle, guid, None, C.byref(names))
            if status == ACCESS_DENIED:
                raise PermissionError("Windows не даёт прочитать сети Wi-Fi")
            if status or not names:
                continue
            for entry in items(names, 8, PROFILE_INFO_SIZE):
                name = C.create_string_buffer(entry[:512], 514)
                xml, flags, access = pointer(), u32(PLAINTEXT_KEY), u32()
                if api.WlanGetProfile(handle, guid, name, None, C.byref(xml),
                                      C.byref(flags), C.byref(access)) or not xml:
                    continue
                try:
                    found.append(_wide_text(xml.value))
                finally:
                    api.WlanFreeMemory(xml)
    finally:
        api.WlanCloseHandle(handle, None)
    return found


SCAN_WAIT = 4  # seconds Windows is given to hear the neighbours


def networks(wait=SCAN_WAIT):
    """[{"ssid", "quality", "khz"}] of every access point that is heard.

    Returns [] on a PC without Wi-Fi. Raises PermissionError without access.
    """
    try:
        api = C.WinDLL("wlanapi", winmode=0x800)  # System32 only
    except OSError:
        return []
    pointer = C.c_void_p
    api.WlanOpenHandle.argtypes = [u32, pointer, C.POINTER(u32),
                                   C.POINTER(pointer)]
    api.WlanCloseHandle.argtypes = [pointer, pointer]
    api.WlanEnumInterfaces.argtypes = [pointer, pointer, C.POINTER(pointer)]
    api.WlanScan.argtypes = [pointer, pointer, pointer, pointer, pointer]
    api.WlanGetNetworkBssList.argtypes = [
        pointer, pointer, pointer, u32, i32, pointer, C.POINTER(pointer)]
    api.WlanFreeMemory.argtypes = [pointer]
    api.WlanFreeMemory.restype = None
    handle, version = pointer(), u32()
    if api.WlanOpenHandle(2, None, C.byref(version), C.byref(handle)):
        return []
    found = []
    try:
        data = pointer()
        if api.WlanEnumInterfaces(handle, None, C.byref(data)) or not data:
            return []
        try:
            count = u32.from_address(data.value).value
            guids = [(u8 * 16).from_buffer_copy(C.string_at(
                data.value + InterfaceList.first.offset
                + i * C.sizeof(Interface), 16)) for i in range(count)]
        finally:
            api.WlanFreeMemory(data)
        for guid in guids:
            api.WlanScan(handle, guid, None, None, None)
        if guids:
            time.sleep(wait)  # the list is filled meanwhile
        for guid in guids:
            data = pointer()
            status = api.WlanGetNetworkBssList(
                handle, guid, None, 3, 0, None, C.byref(data))
            if status == ACCESS_DENIED:
                raise PermissionError("location access")
            if status or not data:
                continue
            try:
                found += bss_entries(data.value)
            finally:
                api.WlanFreeMemory(data)
    finally:
        api.WlanCloseHandle(handle, None)
    return found


def bss_entries(address):
    """The access points of a WLAN_BSS_LIST at the address."""
    count = u32.from_address(address + 4).value
    start = address + BssList.first.offset
    entries = (BssEntry.from_address(start + i * C.sizeof(BssEntry))
               for i in range(count))
    return [{"ssid": e.ssid.text(), "quality": min(e.quality, 100),
             "khz": e.frequency_khz} for e in entries]


def _wide_text(address, limit=1 << 16):
    """A zero terminated UTF-16 string of Windows (wchar_t is 4 bytes on
    other systems, so ctypes.wstring_at cannot be checked there)."""
    units = bytearray()
    while len(units) < 2 * limit:
        unit = C.string_at(address + len(units), 2)
        if unit == b"\0\0":
            break
        units += unit
    return units.decode("utf-16-le", "replace")

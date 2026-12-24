"""Windows helpers: ping, adapters, firewall, process names."""
import ctypes as C
import hashlib
import json
import os
import socket
import struct
import subprocess

NO_WINDOW = 0x08000000


def system_dll(name):
    """Load a DLL from System32 only, never from the program folder."""
    return C.WinDLL(name, winmode=0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32


def system_exe(*parts):
    """Full path of a system tool.

    We run elevated: a bare name would let a netsh.exe or powershell.exe placed
    next to the program run as administrator.
    """
    buf = C.create_unicode_buffer(260)
    system_dll("kernel32").GetSystemDirectoryW(buf, len(buf))
    return os.path.join(buf.value, *parts)


def run(args):
    return subprocess.run(args, capture_output=True, creationflags=NO_WINDOW,
                          timeout=60)


def netsh(*args):
    return run([system_exe("netsh.exe"), "advfirewall", "firewall", *args])


def powershell(script):
    script = ("$ErrorActionPreference='Stop';"
              "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script)
    p = run([system_exe("WindowsPowerShell", "v1.0", "powershell.exe"),
             "-NoProfile", "-NonInteractive", "-Command", script])
    if p.returncode:
        raise OSError(p.stderr.decode("utf-8", "replace").strip()[:600])
    return p.stdout.decode("utf-8-sig", "replace").strip()


def process_path(pid):
    k = system_dll("kernel32")
    k.OpenProcess.restype = C.c_void_p
    k.OpenProcess.argtypes = [C.c_uint32, C.c_int, C.c_uint32]
    k.QueryFullProcessImageNameW.argtypes = [
        C.c_void_p, C.c_uint32, C.c_wchar_p, C.POINTER(C.c_uint32)]
    k.CloseHandle.argtypes = [C.c_void_p]
    handle = k.OpenProcess(0x1000, False, pid)  # query limited information
    if not handle:
        return None
    try:
        buf = C.create_unicode_buffer(32768)
        size = C.c_uint32(len(buf))
        if k.QueryFullProcessImageNameW(handle, 0, buf, C.byref(size)):
            return buf.value
        return None
    finally:
        k.CloseHandle(handle)


class IPOptions(C.Structure):
    _fields_ = [("Ttl", C.c_uint8), ("Tos", C.c_uint8), ("Flags", C.c_uint8),
                ("OptionsSize", C.c_uint8), ("OptionsData", C.c_void_p)]


def ping(source, target, payload=32, dont_fragment=False, timeout=1000):
    """Round trip in ms from a given source IPv4 address, or None."""
    ip = system_dll("iphlpapi")
    ip.IcmpCreateFile.restype = C.c_void_p
    ip.IcmpCloseHandle.argtypes = [C.c_void_p]
    ip.IcmpSendEcho2Ex.argtypes = [
        C.c_void_p, C.c_void_p, C.c_void_p, C.c_void_p, C.c_uint32,
        C.c_uint32, C.c_char_p, C.c_uint16, C.c_void_p, C.c_void_p,
        C.c_uint32, C.c_uint32]

    def address(text):
        return struct.unpack("<I", socket.inet_aton(text))[0]

    handle = ip.IcmpCreateFile()
    try:
        options = IPOptions(128, 0, 2 if dont_fragment else 0, 0, None)
        reply = C.create_string_buffer(payload + 256)
        count = ip.IcmpSendEcho2Ex(
            handle, None, None, None, address(source), address(target),
            b"x" * payload, payload, C.byref(options), reply, len(reply),
            timeout)
        if not count:
            return None
        _, status, rtt = struct.unpack_from("<III", reply.raw)
        return max(rtt, 1) if status == 0 else None
    finally:
        ip.IcmpCloseHandle(handle)


def adapters():
    """Connected IPv4 adapters that have a default gateway."""
    out = powershell(
        "$r=foreach($c in Get-NetIPConfiguration){"
        "if($c.IPv4DefaultGateway -and $c.IPv4Address){"
        "$i=Get-NetIPInterface -InterfaceIndex $c.InterfaceIndex -AddressFamily IPv4;"
        "$g=@($c.IPv4DefaultGateway)[0];"
        "$m=(Get-NetRoute -InterfaceIndex $c.InterfaceIndex "
        "-DestinationPrefix '0.0.0.0/0' | Measure-Object RouteMetric -Minimum).Minimum;"
        "[pscustomobject]@{index=$c.InterfaceIndex;name=$c.InterfaceAlias;"
        "ip=@($c.IPv4Address)[0].IPAddress;gateway=$g.NextHop;"
        "metric=[int]$i.InterfaceMetric;total=[int]$i.InterfaceMetric+[int]$m;"
        "auto=($i.AutomaticMetric -eq 'Enabled');mtu=[int]$i.NlMtu}}};"
        "ConvertTo-Json -Compress -InputObject @($r)")
    return [a for a in json.loads(out or "[]") if a]


def interfaces():
    """{name: index} of all IPv4 interfaces, including disconnected ones."""
    out = powershell(
        "$r=@(Get-NetIPInterface -AddressFamily IPv4 | "
        "Select-Object InterfaceAlias,InterfaceIndex);"
        "ConvertTo-Json -Compress -InputObject $r")
    return {i["InterfaceAlias"]: i["InterfaceIndex"]
            for i in json.loads(out or "[]")}


def dark_title_bar(window_id, dark):
    """Match the title bar to the theme (Windows 10 2004+; else ignored)."""
    user = system_dll("user32")
    user.GetParent.restype = C.c_void_p
    user.GetParent.argtypes = [C.c_void_p]
    api = system_dll("dwmapi")
    api.DwmSetWindowAttribute.argtypes = [
        C.c_void_p, C.c_uint32, C.c_void_p, C.c_uint32]
    value = C.c_int(bool(dark))
    api.DwmSetWindowAttribute(user.GetParent(window_id), 20,
                              C.byref(value), C.sizeof(value))


def set_metric(index, metric=None):
    value = ("-AutomaticMetric Enabled" if metric is None
             else f"-InterfaceMetric {int(metric)}")
    powershell(f"Set-NetIPInterface -InterfaceIndex {int(index)} "
               f"-AddressFamily IPv4 {value}")


def set_mtu(index, mtu):
    powershell(f"Set-NetIPInterface -InterfaceIndex {int(index)} "
               f"-AddressFamily IPv4 -NlMtuBytes {int(mtu)}")


def rule_name(path):
    return "TrafficGuard_" + hashlib.sha1(path.lower().encode()).hexdigest()[:12]


def long_path(path):
    """netsh rejects short 8.3 names such as C:\\PROGRA~1."""
    k = system_dll("kernel32")
    k.GetLongPathNameW.argtypes = [C.c_wchar_p, C.c_wchar_p, C.c_uint32]
    buf = C.create_unicode_buffer(32768)
    return buf.value if k.GetLongPathNameW(path, buf, len(buf)) else path


def is_blocked(path):
    return netsh("show", "rule", f"name={rule_name(path)}").returncode == 0


def block(path):
    try:
        for direction in ("out", "in"):
            p = netsh("add", "rule", f"name={rule_name(path)}",
                      f"dir={direction}", "action=block",
                      f"program={long_path(path)}")
            if p.returncode:
                raise OSError("Брандмауэр Windows отклонил правило")
    except (OSError, subprocess.SubprocessError):
        # Also after a timeout: a half-made rule would not be listed anywhere.
        unblock(path)
        raise


def unblock(path):
    # "delete" also fails when there is nothing to delete, so check the result.
    netsh("delete", "rule", f"name={rule_name(path)}")
    if is_blocked(path):
        raise OSError("Не удалось удалить правило брандмауэра")


DO_KEY = r"SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization"


def get_p2p_policy():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, DO_KEY, 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            return winreg.QueryValueEx(key, "DODownloadMode")[0]
    except FileNotFoundError:
        return None


def set_p2p_policy(value):
    """0 disables sharing Windows updates with other PCs; None removes."""
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, DO_KEY, 0,
                            winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as key:
        if value is None:
            try:
                winreg.DeleteValue(key, "DODownloadMode")
            except FileNotFoundError:
                pass
        else:
            winreg.SetValueEx(key, "DODownloadMode", 0, winreg.REG_DWORD, value)

"""Windows helpers: ping, adapters, firewall, process names."""
import ctypes as C
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import time
import urllib.parse

import tools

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
    try:
        return subprocess.run(args, capture_output=True,
                              creationflags=NO_WINDOW, timeout=60)
    except subprocess.TimeoutExpired:
        # An ordinary OSError, so that no caller can overlook a timeout.
        raise OSError("Windows не ответила на команду за 60 секунд") from None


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


def keep_awake(on):
    """Put off the sleep of the computer, or allow it again. The request
    belongs to the calling thread and ends with it."""
    k = system_dll("kernel32")
    k.SetThreadExecutionState.restype = C.c_uint32
    k.SetThreadExecutionState.argtypes = [C.c_uint32]
    continuous, system_required = 0x80000000, 0x00000001
    if not k.SetThreadExecutionState(
            continuous | (system_required if on else 0)):
        raise OSError("Windows не приняла запрет сна")


def end_program(paths):
    """Terminate every process that runs one of these files, except this one.
    Returns (ended, failed)."""
    wanted = {os.path.normcase(long_path(p)) for p in paths}
    k = system_dll("kernel32")
    k.OpenProcess.restype = C.c_void_p
    k.OpenProcess.argtypes = [C.c_uint32, C.c_int, C.c_uint32]
    k.TerminateProcess.argtypes = [C.c_void_p, C.c_uint32]
    k.CloseHandle.argtypes = [C.c_void_p]
    pids, size = (C.c_uint32 * 16384)(), C.c_uint32()
    k.K32EnumProcesses.argtypes = [C.c_void_p, C.c_uint32,
                                   C.POINTER(C.c_uint32)]
    if not k.K32EnumProcesses(pids, C.sizeof(pids), C.byref(size)):
        raise OSError("Не удалось получить список процессов")

    def ours(pid):
        path = process_path(pid)
        return bool(path) and os.path.normcase(long_path(path)) in wanted

    ended = failed = 0
    for pid in pids[:size.value // C.sizeof(C.c_uint32)]:
        if pid in (0, 4, os.getpid()) or not ours(pid):
            continue
        # terminate and query: while the handle is open the PID is not reused
        handle = k.OpenProcess(0x0001 | 0x1000, False, pid)
        if not handle:
            failed += 1
            continue
        try:
            if not ours(pid):
                continue
            if k.TerminateProcess(handle, 1):
                ended += 1
            else:
                failed += 1
        finally:
            k.CloseHandle(handle)
    return ended, failed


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


TTL_EXPIRED = 11013  # IP_TTL_EXPIRED_TRANSIT


def trace_hop(source, target, ttl, timeout=1000):
    """(address or None, ms or None, reached) for one step of the route."""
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
        options = IPOptions(ttl, 0, 0, 0, None)
        reply = C.create_string_buffer(32 + 256)
        started = time.perf_counter()
        count = ip.IcmpSendEcho2Ex(
            handle, None, None, None, address(source), address(target),
            b"x" * 32, 32, C.byref(options), reply, len(reply), timeout)
        # Windows gives no round trip time for an expired packet.
        ms = max((time.perf_counter() - started) * 1000, 1)
        if not count:
            return None, None, False
        sender, status = struct.unpack_from("<4sI", reply.raw)
        if status not in (0, TTL_EXPIRED):
            return None, None, False
        return socket.inet_ntoa(sender), ms, status == 0
    finally:
        ip.IcmpCloseHandle(handle)


# One adapter as the program sees it: $c address, $i interface, $g default
# route, $m the smallest metric of that route.
_ADAPTER = (
    "[pscustomobject]@{index=$i.InterfaceIndex;name=$i.InterfaceAlias;"
    "ip=$c;gateway=$g.NextHop;metric=[int]$i.InterfaceMetric;"
    "total=[int]$i.InterfaceMetric+[int]$m;"
    "auto=($i.AutomaticMetric -eq 'Enabled');mtu=[int]$i.NlMtu}")

ADAPTERS_BY_CONFIGURATION = (
    "$r=foreach($n in Get-NetIPConfiguration){"
    "if($n.IPv4DefaultGateway -and $n.IPv4Address){"
    "$i=Get-NetIPInterface -InterfaceIndex $n.InterfaceIndex -AddressFamily IPv4;"
    "$g=@($n.IPv4DefaultGateway)[0];"
    "$m=(Get-NetRoute -InterfaceIndex $n.InterfaceIndex "
    "-DestinationPrefix '0.0.0.0/0' | Measure-Object RouteMetric -Minimum).Minimum;"
    "$c=@($n.IPv4Address)[0].IPAddress;" + _ADAPTER + "}};")

# Get-NetIPConfiguration itself fails on some systems ("Cannot convert
# System.Object[] to CimInstance"): the same from the routing table.
ADAPTERS_BY_ROUTE = (
    "$r=foreach($d in Get-NetRoute -AddressFamily IPv4 "
    "-DestinationPrefix '0.0.0.0/0' | Group-Object InterfaceIndex){"
    "$i=@(Get-NetIPInterface -InterfaceIndex ([int]$d.Name) "
    "-AddressFamily IPv4)[0];"
    "$a=@(Get-NetIPAddress -InterfaceIndex ([int]$d.Name) -AddressFamily IPv4 "
    "-ErrorAction SilentlyContinue)[0];"
    "if($i.ConnectionState -eq 'Connected' -and $a){"
    "$g=@($d.Group | Sort-Object RouteMetric)[0];"
    "$m=$g.RouteMetric;$c=$a.IPAddress;" + _ADAPTER + "}};")


def adapters(query=None):
    """Connected IPv4 adapters that have a default gateway."""
    query = query or ("try{" + ADAPTERS_BY_CONFIGURATION + "}catch{"
                      + ADAPTERS_BY_ROUTE + "};")
    out = powershell(query + "ConvertTo-Json -Compress -InputObject @($r)")
    return [a for a in json.loads(out or "[]") if a]


def interfaces():
    """{name: index} of all IPv4 interfaces, including disconnected ones."""
    out = powershell(
        "$r=@(Get-NetIPInterface -AddressFamily IPv4 | "
        "Select-Object InterfaceAlias,InterfaceIndex);"
        "ConvertTo-Json -Compress -InputObject $r")
    return {i["InterfaceAlias"]: i["InterfaceIndex"]
            for i in json.loads(out or "[]")}


def links():
    """{interface index: details of the network card}."""
    out = powershell(
        "$r=@(Get-NetAdapter | Select-Object ifIndex,InterfaceDescription,"
        "InterfaceGuid,TransmitLinkSpeed,ReceiveLinkSpeed);"
        "ConvertTo-Json -Compress -InputObject $r")
    return {a["ifIndex"]: {
        "card": a.get("InterfaceDescription") or "",
        "guid": (a.get("InterfaceGuid") or "").strip("{}").lower(),
        "tx": a.get("TransmitLinkSpeed") or 0,
        "rx": a.get("ReceiveLinkSpeed") or 0}
        for a in json.loads(out or "[]") if a}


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


def restart_adapter(name):
    """Off and on again. The name is matched literally: no wildcards."""
    powershell("$a=@(Get-NetAdapter | Where-Object Name -ceq "
               f"{quoted(name)});"
               "if(-not $a){throw 'adapter not found'};"
               "$a | Restart-NetAdapter -Confirm:$false")


def set_mtu(index, mtu):
    powershell(f"Set-NetIPInterface -InterfaceIndex {int(index)} "
               f"-AddressFamily IPv4 -NlMtuBytes {int(mtu)}")


def rule_name(path):
    # NTFS allows names that strict UTF-8 cannot encode.
    data = path.lower().encode("utf-8", "surrogatepass")
    return "TrafficGuard_" + hashlib.sha1(data).hexdigest()[:12]


def long_path(path):
    """netsh rejects short 8.3 names such as C:\\PROGRA~1."""
    k = system_dll("kernel32")
    k.GetLongPathNameW.argtypes = [C.c_wchar_p, C.c_wchar_p, C.c_uint32]
    buf = C.create_unicode_buffer(32768)
    return buf.value if k.GetLongPathNameW(path, buf, len(buf)) else path


def is_blocked(path):
    """Raises OSError when the firewall cannot be asked at all."""
    if netsh("show", "rule", f"name={rule_name(path)}").returncode == 0:
        return True
    # The same code means "no such rule" and "firewall service not running".
    if run([system_exe("netsh.exe"), "advfirewall", "show",
            "currentprofile"]).returncode:
        raise OSError("Брандмауэр Windows не отвечает")
    return False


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


def connections():
    """[(protocol, local, remote, state, pid)] of all programs."""
    p = run([system_exe("netstat.exe"), "-ano"])
    if p.returncode:
        raise OSError("netstat завершился с ошибкой")
    # The data is ASCII; only the translated headings are not.
    return tools.parse_netstat(p.stdout.decode("ascii", "replace"))


def arp(source):
    """The table of neighbours of the adapter with this address."""
    p = run([system_exe("arp.exe"), "-a", "-N", source])
    if p.returncode:
        raise OSError("arp завершился с ошибкой")
    # The data is ASCII; only the translated headings are not.
    return p.stdout.decode("ascii", "replace")


def file_info(path):
    """{"CompanyName": …, "FileDescription": …} from the properties of a file.

    Anyone can write anything there: it helps to recognise a program and is no
    proof of its origin.
    """
    version = system_dll("version")
    version.GetFileVersionInfoSizeW.argtypes = [C.c_wchar_p, C.c_void_p]
    version.GetFileVersionInfoW.argtypes = [
        C.c_wchar_p, C.c_uint32, C.c_uint32, C.c_void_p]
    version.VerQueryValueW.argtypes = [
        C.c_void_p, C.c_wchar_p, C.POINTER(C.c_void_p), C.POINTER(C.c_uint32)]
    size = version.GetFileVersionInfoSizeW(path, None)
    if not size:
        return {}
    block = C.create_string_buffer(size)
    if not version.GetFileVersionInfoW(path, 0, size, block):
        return {}
    pointer, length = C.c_void_p(), C.c_uint32()

    def query(key):
        return version.VerQueryValueW(
            block, key, C.byref(pointer), C.byref(length)) and length.value

    languages = []
    if query("\\VarFileInfo\\Translation") and length.value >= 4:
        words = C.cast(pointer, C.POINTER(C.c_uint16))
        languages.append(f"{words[0]:04x}{words[1]:04x}")
    result = {}
    for name in ("CompanyName", "FileDescription"):
        for language in (*languages, "040904b0", "040904e4"):
            if query(f"\\StringFileInfo\\{language}\\{name}"):
                text = C.wstring_at(pointer, length.value).split("\0")[0].strip()
                if text:
                    result[name] = text[:120]
                    break
    return result


def shutdown_pc():
    """With no delay Windows does not force programs with unsaved work."""
    if run([system_exe("shutdown.exe"), "/s", "/t", "0"]).returncode:
        raise OSError("Windows отказалась выключить компьютер")


def sleep_pc():
    powershell("Add-Type -AssemblyName System.Windows.Forms;"
               "[void][System.Windows.Forms.Application]::SetSuspendState("
               "'Suspend',$false,$false)")


def end_program(name):
    """Force every process of this exe name to close."""
    if run([system_exe("taskkill.exe"), "/F", "/IM", name]).returncode:
        raise OSError(f"Windows не смогла завершить {name}: программа уже "
                      "закрыта или защищена системой.")


def open_page(url):
    """Open a web page without giving the browser our administrator rights."""
    system32 = os.path.normpath(system_exe())
    explorer = os.path.join(os.path.dirname(system32), "explorer.exe")
    subprocess.Popen([explorer, url])


def open_tool(name, *arguments):
    """Start a tool of Windows by its full path."""
    subprocess.Popen([system_exe(name), *arguments])


def search_web(query):
    """Search the web, without giving the browser our administrator rights."""
    system32 = os.path.normpath(system_exe())
    explorer = os.path.join(os.path.dirname(system32), "explorer.exe")
    # Percent encoded: nothing in the query can end the quotes. Explorer reads
    # "=" as a separator of its own arguments unless the address is quoted.
    url = "https://www.google.com/search?q=" + urllib.parse.quote(query, safe="")
    subprocess.Popen(f'"{explorer}" "{url}"')


FIREWALL_PROFILES = (("DomainProfile", "домен"),
                     ("StandardProfile", "частные сети"),
                     ("PublicProfile", "общедоступные сети"))
FIREWALL_KEYS = (  # group policy wins over the local setting
    r"SOFTWARE\Policies\Microsoft\WindowsFirewall",
    r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy")


def firewall_off():
    """Names of the profiles in which Windows Firewall is switched off."""
    import winreg

    def enabled(profile):
        for root in FIREWALL_KEYS:
            try:
                with winreg.OpenKey(
                        winreg.HKEY_LOCAL_MACHINE, f"{root}\\{profile}", 0,
                        winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
                    return winreg.QueryValueEx(key, "EnableFirewall")[0]
            except OSError:
                pass
        return 1  # unknown is not reported

    return [title for profile, title in FIREWALL_PROFILES
            if not enabled(profile)]


TASK = "TrafficGuard"


def install_dir():
    """Program Files\\TrafficGuard, taken from the registry.

    Not from %ProgramFiles%: a user without rights can set that variable.
    """
    import winreg
    with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows\CurrentVersion", 0,
            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
        return os.path.join(winreg.QueryValueEx(key, "ProgramFilesDir")[0], TASK)


def quoted(text):
    """A PowerShell single-quoted string."""
    for mark in "'\u2018\u2019\u201a\u201b":  # all of them end such a string
        text = text.replace(mark, mark * 2)
    return f"'{text}'"


def enable_autostart(source):
    """Copy the exe to Program Files and start that copy at logon.

    The task runs elevated without asking, so it must not point to a file that
    any program of the user could replace.
    """
    folder = install_dir()
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, "TrafficGuard.exe")
    if os.path.normcase(os.path.abspath(source)) != os.path.normcase(target):
        shutil.copyfile(source, target)
    powershell(
        "$u=[Security.Principal.WindowsIdentity]::GetCurrent().Name;"
        f"$a=New-ScheduledTaskAction -Execute {quoted(target)} "
        "-Argument '--minimized';"
        "$t=New-ScheduledTaskTrigger -AtLogOn -User $u;"
        "$p=New-ScheduledTaskPrincipal -UserId $u -LogonType Interactive "
        "-RunLevel Highest;"
        # The defaults would stop the task after 3 days and skip it on battery.
        "$s=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries "
        "-DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero);"
        f"Register-ScheduledTask -TaskName {quoted(TASK)} -Action $a "
        "-Trigger $t -Principal $p -Settings $s -Force | Out-Null")


def autostart_enabled():
    return bool(powershell(
        f"Get-ScheduledTask | Where-Object TaskName -eq {quoted(TASK)} "
        "| ForEach-Object TaskName"))


def disable_autostart():
    """Remove the task. The copy in Program Files stays: it may be running."""
    if autostart_enabled():
        powershell(f"Unregister-ScheduledTask -TaskName {quoted(TASK)} "
                   "-Confirm:$false")


DO_KEY = r"SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization"


def _get_do(name):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, DO_KEY, 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            return winreg.QueryValueEx(key, name)[0]
    except FileNotFoundError:
        return None


def _set_do(name, value):
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, DO_KEY, 0,
                            winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as key:
        if value is None:
            try:
                winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass
        else:
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, value)


def get_p2p_policy():
    return _get_do("DODownloadMode")


def set_p2p_policy(value):
    """0 disables sharing Windows updates with other PCs; None removes."""
    _set_do("DODownloadMode", value)


UPDATE_LIMIT = "DOMaxBackgroundDownloadBandwidth"  # KB/s


def get_update_limit():
    return _get_do(UPDATE_LIMIT)


def set_update_limit(kb):
    """Cap background downloads of Windows Update and Store; None removes."""
    _set_do(UPDATE_LIMIT, kb)


def apps_use_light():
    """True if Windows shows programs in the light theme."""
    import winreg
    with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows"
            r"\CurrentVersion\Themes\Personalize") as key:
        return bool(winreg.QueryValueEx(key, "AppsUseLightTheme")[0])


def foreground_name():
    """Lower case exe name of the program in the front window, or None."""
    user = system_dll("user32")
    user.GetForegroundWindow.restype = C.c_void_p
    user.GetWindowThreadProcessId.argtypes = [C.c_void_p,
                                              C.POINTER(C.c_uint32)]
    window = user.GetForegroundWindow()
    if not window:
        return None
    pid = C.c_uint32()
    user.GetWindowThreadProcessId(window, C.byref(pid))
    path = process_path(pid.value)
    return os.path.basename(path).lower() if path else None


class LastInput(C.Structure):
    _fields_ = [("size", C.c_uint32), ("tick", C.c_uint32)]


class PowerStatus(C.Structure):
    _fields_ = [("ac", C.c_ubyte), ("battery_flag", C.c_ubyte),
                ("percent", C.c_ubyte), ("saver", C.c_ubyte),
                ("lifetime", C.c_uint32), ("full_lifetime", C.c_uint32)]


def on_battery():
    """True if the computer runs without its charger. A desktop: False."""
    status = PowerStatus()
    if not system_dll("kernel32").GetSystemPowerStatus(C.byref(status)):
        raise OSError("GetSystemPowerStatus failed")
    return status.ac == 0  # 1: plugged in, 255: unknown


def idle_seconds():
    """Seconds since the last key press or mouse move."""
    info = LastInput(C.sizeof(LastInput), 0)
    if not system_dll("user32").GetLastInputInfo(C.byref(info)):
        raise OSError("GetLastInputInfo failed")
    kernel = system_dll("kernel32")
    kernel.GetTickCount.restype = C.c_uint32
    return ((kernel.GetTickCount() - info.tick) & 0xFFFFFFFF) / 1000


# ----- QoS policies -----------------------------------------------------
# Kept in ActiveStore only: a restart of Windows removes whatever was left.
QOS_PREFIX = "TrafficGuard_qos_"
DSCP_PRIORITY = 46             # "expedited forwarding"; Wi-Fi: voice queue
THROTTLE_BITS = 1_000_000      # upload of one background program


def qos_script(policies):
    """PowerShell that replaces all our policies with the given ones."""
    script = (
        "Get-NetQosPolicy -PolicyStore ActiveStore -ErrorAction SilentlyContinue"
        f" | Where-Object Name -like '{QOS_PREFIX}*' | ForEach-Object {{"
        "Remove-NetQosPolicy -Name $_.Name -PolicyStore ActiveStore "
        "-Confirm:$false};")
    for program, kind in policies:
        action = (f"-DSCPAction {DSCP_PRIORITY}" if kind == "priority"
                  else "-ThrottleRateActionBitsPerSecond "
                  f"{THROTTLE_BITS if kind == 'throttle' else int(kind)}")
        name = QOS_PREFIX + hashlib.sha1(program.lower().encode(
            "utf-8", "surrogatepass")).hexdigest()[:12]
        script += (f"New-NetQosPolicy -Name '{name}' -PolicyStore ActiveStore "
                   f"-AppPathNameMatchCondition {quoted(program)} {action} "
                   "| Out-Null;")
    return script


def set_qos(policies):
    powershell(qos_script(policies))


def qos_names():
    out = powershell(
        "Get-NetQosPolicy -PolicyStore ActiveStore -ErrorAction SilentlyContinue"
        f" | Where-Object Name -like '{QOS_PREFIX}*' "
        "| ForEach-Object AppPathNameMatchCondition")
    return sorted(out.splitlines())  # names may contain spaces


NLA_KEY = r"SYSTEM\CurrentControlSet\Services\Tcpip\QoS"
NLA_VALUE = "Do not use NLA"


def get_nla():
    """Without "1" here Windows marks packets only on domain networks."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, NLA_KEY, 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            return str(winreg.QueryValueEx(key, NLA_VALUE)[0])
    except FileNotFoundError:
        return None


def set_nla(value):
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, NLA_KEY, 0,
                            winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as key:
        if value is None:
            try:
                winreg.DeleteValue(key, NLA_VALUE)
            except FileNotFoundError:
                pass
        else:
            winreg.SetValueEx(key, NLA_VALUE, 0, winreg.REG_SZ, value)

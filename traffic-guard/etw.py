"""Per-process traffic accounting via ETW (Microsoft-Windows-Kernel-Network).

Counts TCP and UDP (including QUIC) bytes. Requires administrator rights.
Only packet sizes and PIDs are read, never packet contents.
"""
import ctypes as C
import socket
import struct
import threading
import uuid

u8, u16, u32, u64, i32, i64 = (
    C.c_uint8, C.c_uint16, C.c_uint32, C.c_uint64, C.c_int32, C.c_int64)

SESSION_NAME = "TrafficGuardSession"
PROVIDER = "7dd42a49-5329-4832-8dfd-43d979153a88"

SEND_V4 = {10, 42}
RECV_V4 = {11, 43}
SEND_V6 = {26, 58}
RECV_V6 = {27, 59}
UDP = {42, 43, 58, 59}


class GUID(C.Structure):
    _fields_ = [("raw", u8 * 16)]

    @classmethod
    def parse(cls, text):
        return cls((u8 * 16)(*uuid.UUID(text).bytes_le))


class WNODE_HEADER(C.Structure):
    _fields_ = [("BufferSize", u32), ("ProviderId", u32),
                ("HistoricalContext", u64), ("TimeStamp", i64),
                ("Guid", GUID), ("ClientContext", u32), ("Flags", u32)]


class EVENT_TRACE_PROPERTIES(C.Structure):
    _fields_ = [("Wnode", WNODE_HEADER)] + [(n, u32) for n in (
        "BufferSize", "MinimumBuffers", "MaximumBuffers", "MaximumFileSize",
        "LogFileMode", "FlushTimer", "EnableFlags", "AgeLimit",
        "NumberOfBuffers", "FreeBuffers", "EventsLost", "BuffersWritten",
        "LogBuffersLost", "RealTimeBuffersLost")] + [
        ("LoggerThreadId", C.c_void_p), ("LogFileNameOffset", u32),
        ("LoggerNameOffset", u32)]


class EVENT_DESCRIPTOR(C.Structure):
    _fields_ = [("Id", u16), ("Version", u8), ("Channel", u8), ("Level", u8),
                ("Opcode", u8), ("Task", u16), ("Keyword", u64)]


class EVENT_HEADER(C.Structure):
    _fields_ = [("Size", u16), ("HeaderType", u16), ("Flags", u16),
                ("EventProperty", u16), ("ThreadId", u32), ("ProcessId", u32),
                ("TimeStamp", i64), ("ProviderId", GUID),
                ("EventDescriptor", EVENT_DESCRIPTOR), ("ProcessorTime", u64),
                ("ActivityId", GUID)]


class EVENT_RECORD(C.Structure):
    _fields_ = [("EventHeader", EVENT_HEADER), ("BufferContext", u32),
                ("ExtendedDataCount", u16), ("UserDataLength", u16),
                ("ExtendedData", C.c_void_p), ("UserData", C.c_void_p),
                ("UserContext", C.c_void_p)]


class EVENT_TRACE(C.Structure):
    # Legacy structure: only its size (88 bytes on x64) matters here.
    _fields_ = [("opaque", u64 * 11)]


class TRACE_LOGFILE_HEADER(C.Structure):
    # Unused by us: only its size (280 bytes on x64) matters.
    _fields_ = [("opaque", u64 * 35)]


class EVENT_TRACE_LOGFILEW(C.Structure):
    _fields_ = [("LogFileName", C.c_wchar_p), ("LoggerName", C.c_wchar_p),
                ("CurrentTime", i64), ("BuffersRead", u32),
                ("ProcessTraceMode", u32), ("CurrentEvent", EVENT_TRACE),
                ("LogfileHeader", TRACE_LOGFILE_HEADER),
                ("BufferCallback", C.c_void_p), ("BufferSize", u32),
                ("Filled", u32), ("EventsLost", u32),
                ("EventRecordCallback", C.c_void_p), ("IsKernelTrace", u32),
                ("Context", C.c_void_p)]


def is_local(addr):
    """An address of the local network: private, link-local or for many."""
    if len(addr) == 16:
        if addr[:12] == bytes(10) + b"\xff\xff":  # IPv4 written as IPv6
            return is_local(addr[12:])
        return (addr[0] in (0xfc, 0xfd, 0xff)
                or (addr[0] == 0xfe and addr[1] & 0xc0 == 0x80))
    first, second = addr[0], addr[1]
    return (first == 10 or (first == 172 and 16 <= second <= 31)
            or (first, second) in ((192, 168), (169, 254))
            or 224 <= first <= 239 or addr == b"\xff" * 4)


def parse_event(event_id, data, skip_lan=False):
    """Return (pid, sent, received) or None for irrelevant/loopback events.

    skip_lan: also None when both ends are in the local network. Traffic to
    the internet keeps a public address at one end, also behind a router.
    """
    v4 = event_id in SEND_V4 or event_id in RECV_V4
    v6 = event_id in SEND_V6 or event_id in RECV_V6
    if not (v4 or v6):
        return None
    addr_len = 4 if v4 else 16
    if len(data) < 8 + 2 * addr_len:
        return None
    pid, size = struct.unpack_from("<II", data)
    for offset in (8, 8 + addr_len):
        addr = data[offset:offset + addr_len]
        mapped = v6 and addr[:13] == bytes(10) + b"\xff\xff\x7f"  # ::ffff:127.x
        if (v4 and addr[0] == 127) or mapped or (v6 and addr == bytes(15) + b"\x01"):
            return None
    if skip_lan and all(is_local(data[at:at + addr_len])
                        for at in (8, 8 + addr_len)):
        return None
    if event_id in SEND_V4 or event_id in SEND_V6:
        return pid, size, 0
    return pid, 0, size


def remote_address(event_id, data):
    """The public address at one end of a UDP event, or None.

    Whichever of the two addresses is not of this network is the other side,
    in both directions.
    """
    if event_id not in UDP:
        return None
    family, length = ((socket.AF_INET, 4) if event_id in (42, 43)
                      else (socket.AF_INET6, 16))
    if len(data) < 8 + 2 * length:
        return None
    for offset in (8, 8 + length):
        address = data[offset:offset + length]
        if not is_local(address):
            return socket.inet_ntop(family, address)
    return None


class TrafficMonitor:
    skip_lan = False  # set by the window
    watch_pids = frozenset()  # whose servers are wanted (the game mode)

    def __init__(self):
        self._lock = threading.Lock()
        self._counts = {}
        self._remote = {}  # address -> bytes of the watched programs
        self._session = u64(0)
        self._trace = None
        self._thread = None

    def alive(self):
        """False if not started or if the session was stopped from outside."""
        return self._thread is not None and self._thread.is_alive()

    def drain(self):
        """Return {pid: [sent, received]} accumulated since the last call."""
        with self._lock:
            result, self._counts = self._counts, {}
        return result

    def drain_remote(self):
        """{address: bytes over UDP} of watch_pids since the last call."""
        with self._lock:
            result, self._remote = self._remote, {}
        return result

    def _on_event(self, record_ptr):
        try:
            record = record_ptr.contents
            data = C.string_at(record.UserData,
                               min(record.UserDataLength, 40))
            parsed = parse_event(record.EventHeader.EventDescriptor.Id, data,
                                 self.skip_lan)
            if parsed:
                pid, sent, received = parsed
                with self._lock:
                    item = self._counts.setdefault(pid, [0, 0])
                    item[0] += sent
                    item[1] += received
                    if pid in self.watch_pids:
                        address = remote_address(
                            record.EventHeader.EventDescriptor.Id, data)
                        if address:
                            self._remote[address] = (
                                self._remote.get(address, 0)
                                + sent + received)
        except Exception:
            pass  # an exception must never escape into ETW

    def _properties(self):
        size = C.sizeof(EVENT_TRACE_PROPERTIES) + 2048
        buf = C.create_string_buffer(size)
        props = EVENT_TRACE_PROPERTIES.from_buffer(buf)
        props.Wnode.BufferSize = size
        props.Wnode.Flags = 0x00020000      # WNODE_FLAG_TRACED_GUID
        props.Wnode.ClientContext = 1
        props.LogFileMode = 0x100           # real time
        props.LoggerNameOffset = C.sizeof(EVENT_TRACE_PROPERTIES)
        return buf, props

    def start(self):
        adv = C.WinDLL("advapi32", winmode=0x800)  # System32 only
        adv.StartTraceW.argtypes = [C.POINTER(u64), C.c_wchar_p, C.c_void_p]
        adv.ControlTraceW.argtypes = [u64, C.c_wchar_p, C.c_void_p, u32]
        adv.EnableTraceEx2.argtypes = [u64, C.POINTER(GUID), u32, u8, u64,
                                       u64, u32, C.c_void_p]
        adv.OpenTraceW.argtypes = [C.POINTER(EVENT_TRACE_LOGFILEW)]
        adv.OpenTraceW.restype = u64
        adv.ProcessTrace.argtypes = [C.POINTER(u64), u32, C.c_void_p,
                                     C.c_void_p]
        adv.CloseTrace.argtypes = [u64]
        self._adv = adv

        self._stop_session()  # a session may survive an earlier crash
        buf, props = self._properties()
        status = adv.StartTraceW(C.byref(self._session), SESSION_NAME,
                                 C.byref(props))
        if status:
            raise OSError(f"StartTrace: error {status} (run as administrator)")

        guid = GUID.parse(PROVIDER)
        status = adv.EnableTraceEx2(self._session, C.byref(guid), 1, 5,
                                    0x10 | 0x20, 0, 0, None)
        if status:
            self._stop_session()
            raise OSError(f"EnableTraceEx2: error {status}")

        callback_type = C.WINFUNCTYPE(None, C.POINTER(EVENT_RECORD))
        self._callback = callback_type(self._on_event)  # keep referenced
        logfile = EVENT_TRACE_LOGFILEW()
        logfile.LoggerName = SESSION_NAME
        logfile.ProcessTraceMode = 0x100 | 0x10000000  # real time, records
        logfile.EventRecordCallback = C.cast(self._callback, C.c_void_p)
        handle = adv.OpenTraceW(C.byref(logfile))
        if handle in (0xFFFFFFFFFFFFFFFF, 0xFFFFFFFF):
            self._stop_session()
            raise OSError("OpenTrace failed")
        self._trace = u64(handle)
        self._thread = threading.Thread(
            target=adv.ProcessTrace,
            args=(C.byref(self._trace), 1, None, None), daemon=True)
        self._thread.start()

    def _stop_session(self):
        buf, props = self._properties()
        self._adv.ControlTraceW(0, SESSION_NAME, C.byref(props), 1)

    def stop(self):
        if self._trace is None:
            return
        self._stop_session()
        self._thread.join(timeout=3)
        self._adv.CloseTrace(self._trace)
        self._trace = None

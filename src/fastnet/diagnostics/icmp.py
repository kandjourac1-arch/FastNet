"""Écho ICMP sans droit administrateur ni analyse de texte localisé."""

import os
import socket
import struct
import sys
import time

_PAYLOAD = b"fastnet-probe-32-octets-de-test!"


class IcmpUnavailable(OSError):
    """Le système n'autorise pas l'ICMP non privilégié."""


def _checksum(data: bytes) -> int:
    total = sum(struct.unpack(f"!{len(data) // 2}H", data))
    total = (total >> 16) + (total & 0xFFFF)
    total += total >> 16
    return ~total & 0xFFFF


def _echo_posix(address: str, timeout: float, sequence: int) -> float | None:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP)
    except OSError as error:
        raise IcmpUnavailable(str(error)) from None
    with sock:
        header = struct.pack("!BBHHH", 8, 0, 0, os.getpid() & 0xFFFF, sequence)
        header = header[:2] + struct.pack("!H", _checksum(header + _PAYLOAD)) + header[4:]
        started = time.perf_counter()
        deadline = started + timeout
        try:
            sock.sendto(header + _PAYLOAD, (address, 0))
            while True:
                remaining = deadline - time.perf_counter()
                if remaining <= 0:
                    return None
                sock.settimeout(remaining)
                packet = sock.recv(1024)
                elapsed = (time.perf_counter() - started) * 1000
                # macOS livre aussi l'en-tête IP, Linux non.
                offset = (packet[0] & 0x0F) * 4 if packet and packet[0] >> 4 == 4 else 0
                reply = packet[offset:]
                if len(reply) >= 8 and reply[0] == 0 and struct.unpack("!H", reply[6:8])[0] == sequence:
                    return elapsed
        except OSError:
            return None


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _iphlpapi = ctypes.WinDLL("iphlpapi", use_last_error=True)
    _iphlpapi.IcmpCreateFile.restype = wintypes.HANDLE
    _iphlpapi.IcmpCloseHandle.argtypes = [wintypes.HANDLE]
    _iphlpapi.IcmpSendEcho.argtypes = [
        wintypes.HANDLE,
        ctypes.c_uint32,
        ctypes.c_char_p,
        wintypes.WORD,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
    ]
    _iphlpapi.IcmpSendEcho.restype = wintypes.DWORD

    def _echo_windows(address: str, timeout: float) -> float | None:
        handle = _iphlpapi.IcmpCreateFile()
        if handle in (None, wintypes.HANDLE(-1).value):
            raise IcmpUnavailable("IcmpCreateFile a échoué")
        try:
            reply = ctypes.create_string_buffer(256)
            destination = struct.unpack("<I", socket.inet_aton(address))[0]
            started = time.perf_counter()
            count = _iphlpapi.IcmpSendEcho(
                handle, destination, _PAYLOAD, len(_PAYLOAD), None, reply, len(reply), max(1, int(timeout * 1000))
            )
            elapsed = (time.perf_counter() - started) * 1000
            # Champ Status d'ICMP_ECHO_REPLY : 0 = réponse de la cible.
            if not count or struct.unpack_from("<I", reply.raw, 4)[0] != 0:
                return None
            return elapsed
        finally:
            _iphlpapi.IcmpCloseHandle(handle)


def echo(address: str, timeout: float = 1.0, sequence: int = 1) -> float | None:
    """Aller-retour en ms, ``None`` si pas de réponse."""
    if sys.platform == "win32":
        return _echo_windows(address, timeout)
    return _echo_posix(address, timeout, sequence & 0xFFFF)

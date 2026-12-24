#!/usr/bin/python3
"""Select software or the original hardware IP TX checksum for this board's LAN MAC."""
import ctypes
import fcntl
import json
from pathlib import Path
import socket
import struct
import sys

DEVICE = "eth0"
DRIVER = "meson8b-dwmac"
TARGETS = ("tx-checksum-ipv4", "tx-checksum-ipv6")


def request(sock, payload):
    data = ctypes.create_string_buffer(payload, len(payload))
    ifreq = struct.pack("@16sP", DEVICE.encode(), ctypes.addressof(data)).ljust(40, b"\0")
    fcntl.ioctl(sock.fileno(), 0x8946, ifreq)
    return data.raw


def layout(sock):
    mask, count = struct.unpack_from("=QI", request(sock, struct.pack("=IIQI", 0x37, 0, 1 << 4, 0)), 8)
    if not mask & (1 << 4) or not 1 <= count <= 2048:
        raise RuntimeError("cannot read ethtool feature names")
    raw = request(sock, struct.pack("=III", 0x1b, 4, count) + bytes(32 * count))[12:]
    names = [raw[i*32:(i+1)*32].split(b"\0", 1)[0].decode() for i in range(count)]
    return (count+31)//32, {name:names.index(name) for name in TARGETS}


def inspect(sock, blocks, indexes):
    raw = request(sock, struct.pack("=II", 0x3a, blocks) + bytes(16 * blocks))[8:]
    result = {}
    for name, index in indexes.items():
        a, wanted, active, fixed = struct.unpack_from("=4I", raw, 16*(index//32))
        bit = 1 << (index%32)
        result[name] = {"available":bool(a & bit), "wanted":bool(wanted & bit),
                        "active":bool(active & bit), "fixed":bool(fixed & bit)}
    return result


def configure(mode):
    if (Path("/sys/class/net")/DEVICE/"device/driver").resolve().name != DRIVER:
        raise RuntimeError("LAN MAC driver differs from the verified board")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        blocks, indexes = layout(sock)
        current = inspect(sock, blocks, indexes)
        changed = False
        if mode != "status":
            active = mode == "hardware"
            changes = [[0, 0] for _ in range(blocks)]
            for name, index in indexes.items():
                v = current[name]
                if v["wanted"] == active and v["active"] == active:
                    continue
                if not v["available"] or v["fixed"]:
                    raise RuntimeError("cannot change "+name)
                block = changes[index//32]
                bit = 1 << (index%32)
                block[0] |= bit
                if active: block[1] |= bit
                changed = True
            if changed:
                payload = struct.pack("=II", 0x3b, blocks) + b"".join(struct.pack("=II", *b) for b in changes)
                request(sock, payload)
            current = inspect(sock, blocks, indexes)
            if any(v["active"] != active or v["wanted"] != active for v in current.values()):
                raise RuntimeError(f"requested {mode} checksum was not applied: {current}")
    return {"device":DEVICE,"driver":DRIVER,"changed":changed,"active":{k:v["active"] for k,v in current.items()}}


if __name__ == "__main__":
    if sys.argv[1:] not in (["software"], ["hardware"], ["status"]):
        raise SystemExit("choose software, hardware or status")
    print(json.dumps(configure(sys.argv[1])))

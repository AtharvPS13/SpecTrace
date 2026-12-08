"""Task-side Linux write policy for model-issued commands and acceptance scripts."""

from __future__ import annotations

import ctypes
import os
import platform
import sys
from pathlib import Path


def restrict_writes(directory: Path) -> bool:
    """Allow filesystem writes only in directory, when supported by the task kernel."""
    if sys.platform != "linux" or platform.machine() not in {"x86_64", "aarch64"}:
        return False
    libc = ctypes.CDLL(None, use_errno=True)
    syscall = libc.syscall
    abi = syscall(444, 0, 0, 1)  # landlock_create_ruleset(VERSION)
    if abi < 3:  # Include truncation rights for pre-existing files.
        return False
    write_mask = (1 << 1) | sum(1 << bit for bit in range(4, 15))

    class Ruleset(ctypes.Structure):
        _fields_ = [("handled_access_fs", ctypes.c_uint64)]

    class Beneath(ctypes.Structure):
        _pack_ = 1
        _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]

    rules = Ruleset(write_mask)
    fd = syscall(444, ctypes.byref(rules), ctypes.sizeof(rules), 0)
    if fd < 0:
        raise OSError(ctypes.get_errno(), "could not create write policy")
    parent = os.open(directory, os.O_PATH | os.O_CLOEXEC)
    try:
        location = Beneath(write_mask, parent)
        if syscall(445, fd, 1, ctypes.byref(location), 0) < 0:
            raise OSError(ctypes.get_errno(), "could not add scratch path")
        if libc.prctl(38, 1, 0, 0, 0) or syscall(446, fd, 0):
            raise OSError(ctypes.get_errno(), "could not apply write policy")
    finally:
        os.close(parent)
        os.close(fd)
    return True


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    enforced = restrict_writes(directory)
    if sys.argv[2] == "--probe":
        sys.exit(0 if enforced else 1)
    os.execvp("bash", ["bash", "-c", sys.argv[2]])

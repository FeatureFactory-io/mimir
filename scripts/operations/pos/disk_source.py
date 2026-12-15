"""Exercise an isolated loop-mounted filesystem inside a private Linux mount namespace."""

import os
import re
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

MIB = 1024**2
LIMIT = 16 * MIB


def free_percent(sample: dict) -> float:
    """Return available blocks as a percentage of measured capacity."""
    free, total = sample["free"], sample["total"]
    if not 0 <= free <= total or not 0 < total <= LIMIT:
        raise ValueError("Invalid disposable filesystem sample")
    return 100.0 * free / total


def fill_bytes(free: int, total: int) -> int:
    """Leave one sixteenth of verified disposable capacity available."""
    free_percent({"free": free, "total": total})
    size = free - total // 16
    if size <= 0:
        raise ValueError("Disposable filesystem already under pressure")
    return size


def capacity_guard() -> None:
    """Ensure that /run is memory backed and the host has sufficient headroom."""
    fs_type = subprocess.check_output(
        ["findmnt", "-n", "-o", "FSTYPE", "-T", "/run"], text=True
    ).strip()
    mem_kib = int(
        re.search(
            r"^MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text(), re.MULTILINE
        )[1]
    )
    info = os.statvfs("/run")
    if (
        fs_type != "tmpfs"
        or mem_kib < 256 * 1024
        or info.f_bavail * info.f_frsize < 64 * MIB
    ):
        raise RuntimeError("Insufficient verified headroom on staging host")


def run_phase(key: str, phase: str, sample_filesystems: Callable[[], dict]) -> dict:
    """Sample or remove only this exercise's private filesystem."""
    if not re.fullmatch("[0-9a-f]{32}", key) or phase not in (
        "baseline",
        "pressure",
        "recover",
        "cleanup",
    ):
        raise ValueError("Invalid exercise or phase")
    base = Path("/run", "mimir-pos-disk-" + key)
    image, mountpoint = base / "volume.img", base / "mount"
    if phase == "baseline":
        capacity_guard()
        base.mkdir(mode=0o700)
        mountpoint.mkdir(mode=0o700)
        with image.open("xb") as stream:
            stream.truncate(LIMIT)
        subprocess.run(["mkfs.ext4", "-q", "-F", "-m", "0", str(image)], check=True)
    if base.is_symlink() or (
        base.exists() and (base.stat().st_uid != 0 or base.stat().st_mode & 0o077)
    ):
        raise ValueError("Disposable directory has unexpected ownership or permissions")
    if image.is_symlink() or mountpoint.is_symlink() or os.path.ismount(mountpoint):
        raise ValueError("Unexpected links or mount in the disposable directory")
    if phase == "cleanup":
        if base.exists():
            image.unlink(missing_ok=True)
            if mountpoint.exists():
                mountpoint.rmdir()
            base.rmdir()
        return {"cleanup": True}
    if (
        image.stat().st_size != LIMIT
        or base.stat().st_uid != 0
        or base.is_symlink()
        or image.is_symlink()
    ):
        raise ValueError("Disposable filesystem identity changed")
    return sample_phase(image, mountpoint, phase, sample_filesystems)


def sample_phase(
    image: Path, mountpoint: Path, phase: str, sample_filesystems: Callable[[], dict]
) -> dict:
    """Mount the bounded image, act on it, measure actual free bytes, then unmount."""
    subprocess.run(
        ["mount", "-o", "loop,nodev,nosuid,noexec", str(image), str(mountpoint)],
        check=True,
    )
    try:
        if not os.path.ismount(mountpoint):
            raise RuntimeError("Missing private mount")
        measure = lambda: sample_filesystems()[str(mountpoint)]
        initial = measure()
        free_percent(initial)
        pressure = mountpoint / "pressure.bin"
        if phase == "pressure":
            size = fill_bytes(initial["free"], initial["total"])
            with pressure.open("xb") as stream:
                os.posix_fallocate(stream.fileno(), 0, size)
                os.fsync(stream.fileno())
        if phase == "recover":
            pressure.unlink()
        sample = measure()
        return {
            **sample,
            "phase": phase,
            "timestamp": time.time(),
            "percent": free_percent(sample),
            "uuid": subprocess.check_output(
                ["blkid", "-s", "UUID", "-o", "value", str(image)], text=True
            ).strip(),
        }
    finally:
        subprocess.run(["umount", str(mountpoint)], check=True)

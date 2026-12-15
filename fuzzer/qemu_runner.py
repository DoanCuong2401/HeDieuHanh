"""Run prebuilt xv6 in a fresh QEMU process (Python 3.10+, POSIX).

Example::

    from fuzzer.qemu_runner import run_qemu
    result = run_qemu(["echo hello", "usertests -q"], timeout=120)
    print(result.stdout, result.exit_code, result.pcs)

Commands name programs already installed in fs.img; this low-level module does
not build or upload host source/binaries. The syscall adapter is xv6_runner.py.

Each invocation boots from the supplied disk using -snapshot: guest writes are
discarded, not committed to the original image. stdout includes merged stderr.
PCs are hexadecimal integers, in log order, including duplicates. Only explicit
pc/sepc/mepc labels are parsed; arbitrary addresses are not treated as coverage.
Normal completion requests QEMU's Ctrl-A x exit; timeout terminates, then kills
if necessary. exit_code is always the actual QEMU return code (negative for a
signal), not the exit status of a guest command. timed_out distinguishes expiry
from completion; boot errors and premature QEMU exits retain their logs/status.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import asdict, dataclass
import json
import math
import os
from pathlib import Path
import re
import selectors
import subprocess
from time import monotonic


_PC = re.compile(
    r"\b(?:pc|sepc|mepc)\b\s*(?:[:=]\s*|\s+)"
    r"(0x[0-9a-f]+|[0-9a-f]+)\b", re.IGNORECASE
)
_PROMPT = re.compile(rb"(?:^|[\r\n])\$ $")


def positive_timeout(value: object, name: str = "timeout") -> float:
    if type(value) not in (int, float):
        raise ValueError(f"{name} must be finite and positive")
    try:
        converted = float(value)
    except OverflowError as error:
        raise ValueError(f"{name} must be finite and positive") from error
    if not math.isfinite(converted) or converted <= 0:
        raise ValueError(f"{name} must be finite and positive")
    return converted


def executable_name(value: object) -> str:
    if not isinstance(value, str) or not value or "\0" in value:
        raise ValueError("executable must be a non-empty string without NUL")
    return value


@dataclass
class QemuResult:
    stdout: str
    exit_code: int
    pcs: list[int]
    timed_out: bool = False


def extract_pcs(log: str) -> list[int]:
    """Extract hex values such as 'pc=0x80001234' or 'sepc 0000000080001234'."""
    return [int(match.group(1), 16) for match in _PC.finditer(log)]


def run_qemu(
    commands: str | Sequence[str] = (),
    *,
    cwd: str | Path | None = None,
    timeout: float = 30.0,
    shutdown_timeout: float = 2.0,
    qemu_binary: str = "qemu-system-riscv64",
    kernel: str | Path = "kernel/kernel",
    disk_image: str | Path = "fs.img",
    cpus: int = 1,
    stop_pattern: bytes | None = None,
) -> QemuResult:
    """Send newline-separated shell commands, waiting for each shell prompt.

    timeout covers boot and all commands together. Non-returning programs and
    panics run until this deadline, preserving their output. Each command must
    fit xv6 sh's 128-byte input buffer; control characters are rejected so input
    cannot accidentally invoke the QEMU monitor. Empty input just boots/exits.
    stop_pattern optionally requests mux shutdown on a complete console record
    (e.g. a panic line), without waiting for the shell prompt or timeout.
    Launch errors (e.g. missing QEMU) raise OSError; invalid options raise
    ValueError. No host shell is used.
    """
    timeout = positive_timeout(timeout)
    shutdown_timeout = positive_timeout(shutdown_timeout, "shutdown_timeout")
    executable_name(qemu_binary)
    if type(cpus) is not int or not 1 <= cpus <= 8:
        raise ValueError("cpus must be an integer within [1, 8] (xv6 NCPU)")
    if not isinstance(commands, (str, Sequence)) or isinstance(commands, (bytes, bytearray)):
        raise ValueError("commands must be a string or ordered sequence of strings")
    if isinstance(commands, str) and any(
        (ord(char) < 32 and char != "\n") or ord(char) == 127 for char in commands
    ):
        raise ValueError("only newline may separate commands")
    lines = commands.splitlines() if isinstance(commands, str) else list(commands)
    payloads = []
    if stop_pattern is not None and (not isinstance(stop_pattern, bytes) or not stop_pattern):
        raise ValueError("stop_pattern must be non-empty bytes")
    try:
        stop_regex = re.compile(stop_pattern) if stop_pattern is not None else None
    except re.error as error:
        raise ValueError("invalid stop_pattern regex") from error
    for line in lines:
        if not isinstance(line, str):
            raise ValueError("each command must be a string")
        if any(ord(char) < 32 or ord(char) == 127 for char in line):
            raise ValueError("commands must be single lines without control characters")
        try:
            payload = line.encode("utf-8") + b"\n"
        except UnicodeEncodeError as error:
            raise ValueError("commands must be valid UTF-8") from error
        if len(payload) > 127:
            raise ValueError("command plus newline must not exceed 127 UTF-8 bytes")
        payloads.append(payload)

    try:
        root = Path(cwd) if cwd is not None else Path(__file__).resolve().parents[1]
        kernel, disk_image = Path(kernel), Path(disk_image)
        if any("\0" in str(path) for path in (root, kernel, disk_image)):
            raise ValueError("paths must not contain NUL")
    except TypeError as error:
        raise ValueError("cwd, kernel and disk_image must be paths") from error
    argv = [
        qemu_binary, "-machine", "virt", "-bios", "none",
        "-kernel", str(kernel), "-m", "128M", "-smp", str(cpus),
        "-nographic", "-snapshot", "-no-reboot",
        "-global", "virtio-mmio.force-legacy=false",
        "-drive", f"file={str(disk_image).replace(',', ',,')},if=none,format=raw,id=x0",
        "-device", "virtio-blk-device,drive=x0,bus=virtio-mmio-bus.0",
    ]
    output = bytearray()
    timed_out = False
    with subprocess.Popen(
        argv, cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, bufsize=0,
    ) as process:
        assert process.stdin is not None and process.stdout is not None
        try:
            deadline = monotonic() + timeout
            cursor = 0
            next_command = 0
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        timed_out = True
                        break
                    if not selector.select(remaining):
                        timed_out = True
                        break
                    chunk = os.read(process.stdout.fileno(), 65536)
                    if not chunk:
                        break
                    output.extend(chunk)
                    if next_command and stop_regex is not None and stop_regex.search(output):
                        try:
                            process.stdin.write(b"\x01x")
                        except BrokenPipeError:
                            pass
                        break
                    if _PROMPT.search(output, cursor):
                        cursor = len(output)
                        try:
                            if next_command == len(payloads):
                                # The stdio mux consumes this, not the guest.
                                process.stdin.write(b"\x01x")
                                break
                            process.stdin.write(payloads[next_command])
                        except BrokenPipeError:
                            break
                        next_command += 1
            if timed_out:
                process.terminate()
            try:
                tail, _ = process.communicate(timeout=shutdown_timeout)
            except subprocess.TimeoutExpired:
                process.kill()
                tail, _ = process.communicate()
            output.extend(tail)
        except BaseException:
            # Reap the child even on cancellation or an unexpected I/O error.
            process.kill()
            process.communicate()
            raise
        exit_code = process.returncode
    log = output.decode("utf-8", errors="replace")
    return QemuResult(log, exit_code, extract_pcs(log), timed_out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("commands", nargs="*", help="guest shell commands, one per argument")
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--cwd", type=Path)
    options = parser.parse_args()
    try:
        result = run_qemu(options.commands, cwd=options.cwd, timeout=options.timeout)
    except (ValueError, OSError) as error:
        parser.exit(2, f"QEMU launch/configuration failed: {error}\n")
    print(json.dumps(asdict(result), ensure_ascii=False, indent=2))
    if result.timed_out or result.exit_code != 0:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

"""Binary syscall scenarios, real QEMU outcomes, and bounded kernel PC traces.

Uses a dedicated fuzzkernel; the normal kernel and fs.img are never replaced.
See README.md in this directory for the wire protocol and coverage scope.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import subprocess
import tempfile

if __package__:
    from .grammar import Operation
    from .qemu_runner import QemuResult, run_qemu
else:
    from grammar import Operation
    from qemu_runner import QemuResult, run_qemu


CODES = {"open": 1, "read": 2, "write": 3, "close": 4,
         "pipe": 5, "fork": 6, "kill": 7, "sbrk": 8}
_ARITY = {"open": 2, "read": 2, "write": 3, "close": 1,
          "pipe": 0, "fork": 0, "kill": 1, "sbrk": 1}
_MASK = (1 << 64) - 1


@dataclass(frozen=True)
class CoverageTrace:
    pid: int
    operation: int
    pcs: tuple[int, ...]
    complete: bool
    dropped: int = 0


@dataclass(frozen=True)
class RunResult:
    coverage: frozenset[str]
    case_id: str | None = None
    status: str = "completed"
    stdout: str = ""
    exit_code: int = 0
    guest_exit: int | None = None
    timed_out: bool = False
    panic: str | None = None
    traces: tuple[CoverageTrace, ...] = ()
    returns: tuple[tuple[int, int], ...] = ()
    pcs: tuple[int, ...] = ()


def encode_operations(operations: Sequence[Operation]) -> bytes:
    """Encode raw syscall arguments, never interpolate them into C/shell text.

    Numeric boundary values are retained modulo 2**64 on the wire; xv6's
    int-taking syscalls consume their low 32 bits, as in the native ABI.
    """
    payload = bytearray(b"XFU1" + struct.pack("<I", len(operations)))
    for operation in operations:
        name, args = operation["name"], operation["args"]
        if name not in CODES or len(args) != _ARITY[name]:
            raise ValueError(f"unsupported operation/arity: {operation!r}")
        text = b""
        numbers = list(args)
        if name == "open":
            if not isinstance(args[0], str) or "\0" in args[0]:
                raise ValueError("open path must be a string without NUL")
            text = args[0].encode("utf-8")
            numbers = [args[1]]
        elif name == "write":
            if not isinstance(args[1], str):
                raise ValueError("write data must be a string")
            text = args[1].encode("utf-8")
            numbers = [args[0], args[2]]
        if len(text) >= 65536 or any(not isinstance(n, int) for n in numbers):
            raise ValueError("invalid argument type or text larger than guest buffer")
        numbers += [0] * (3 - len(numbers))
        payload.extend(struct.pack("<IIQQQ", CODES[name], len(text),
                                   *(number & _MASK for number in numbers)))
        payload.extend(text)
    if len(payload) > 131072:
        raise ValueError("encoded scenario exceeds guest input capacity (131072 bytes)")
    return bytes(payload)


def parse_coverage(log: str) -> tuple[CoverageTrace, ...]:
    """Validate dump counts/indices and retain live prefixes of blocked syscalls.

    No edges are made across operations, processes, or truncated/missing items.
    Panic sepc diagnostics are deliberately NOT accepted as coverage.
    """
    live: dict[tuple[int, int], list[int]] = {}
    completed: dict[tuple[int, int], CoverageTrace] = {}
    pending = None
    values: list[int] = []
    for line in log.splitlines():
        hit = re.fullmatch(r"KCOV_HIT pid=(\d+) op=(\d+) index=(\d+) pc=(0x[\da-fA-F]+)", line)
        begin = re.fullmatch(r"KCOV_BEGIN pid=(\d+) op=(\d+) count=(\d+) dropped=(\d+)", line)
        item = re.fullmatch(r"KCOV_PC index=(\d+) pc=(0x[\da-fA-F]+)", line)
        if hit:
            pid, op, index = map(int, hit.group(1, 2, 3))
            pcs = live.setdefault((pid, op), [])
            if index != len(pcs) or index >= 256:
                raise ValueError("noncontiguous or oversized live coverage trace")
            pcs.append(int(hit[4], 16))
        elif begin:
            if pending is not None:
                raise ValueError("nested coverage dump")
            pending = tuple(map(int, begin.groups()))
            if pending[2] > 256:
                raise ValueError("coverage count exceeds kernel buffer capacity")
            values = []
        elif item:
            if pending is None or int(item[1]) != len(values) or len(values) >= pending[2]:
                raise ValueError("invalid coverage dump index")
            values.append(int(item[2], 16))
        elif line == "KCOV_END":
            if pending is None or len(values) != pending[2]:
                raise ValueError("coverage dump count mismatch")
            pid, op, _, dropped = pending
            if (pid, op) in live and live[pid, op] != values:
                raise ValueError("live trace disagrees with coverage dump")
            completed[pid, op] = CoverageTrace(pid, op, tuple(values), True, dropped)
            pending = None
    # A timeout can interrupt a dump. Live items remain usable, marked partial.
    traces = {key: CoverageTrace(*key, tuple(pcs), False) for key, pcs in live.items()}
    traces.update(completed)
    return tuple(traces[key] for key in sorted(traces, key=lambda key: (key[1], key[0])))


def classify_result(raw: QemuResult, operations: Sequence[Operation]) -> RunResult:
    traces = parse_coverage(raw.stdout)
    # These are observed transitions between GCC trace-pc sites in instrumented
    # kernel units, not syscall-name labels or full-kernel CFG coverage.
    edges = frozenset(f"{a:016x}->{b:016x}"
                      for trace in traces for a, b in zip(trace.pcs, trace.pcs[1:]))
    done = re.findall(r"^FUZZ_DONE status=(-?\d+)\s*$", raw.stdout, re.MULTILINE)
    guest_exit = int(done[-1]) if done else None
    returns = tuple((int(i), int(value)) for i, value in re.findall(
        r"^FUZZ_RET index=(\d+) value=(-?\d+)\s*$", raw.stdout, re.MULTILINE))
    panics = re.findall(r"^panic: ([^\r\n]*)", raw.stdout, re.MULTILINE)
    panic = panics[-1] if panics else None
    case_id = None
    if panic:
        status, symptom = "kernel_panic", panic
    elif re.search(r"^kcov_san: WARNING", raw.stdout, re.MULTILINE):
        status = "sanitizer_warning"
        symptom = re.sub(r"(?:0x[\da-fA-F]+|\d+)", "#", next(
            line for line in raw.stdout.splitlines() if line.startswith("kcov_san: WARNING")))
    elif raw.timed_out:
        status = "timeout"
        starts = re.findall(r"^FUZZ_OP index=(\d+) code=\d+", raw.stdout, re.MULTILINE)
        index = int(starts[-1]) if starts else -1
        # Timeouts are hang candidates (blocking read/pipe is not proof of a bug).
        symptom = json.dumps(operations[index], sort_keys=True) if 0 <= index < len(operations) else "boot"
    elif raw.exit_code != 0:
        status, symptom = "qemu_error", ""
    elif guest_exit is None:
        status, symptom = "incomplete", ""
    elif guest_exit == -1:
        status, symptom = "guest_fault_or_killed", ""
    elif guest_exit != 0:
        status, symptom = "guest_error", ""
    else:
        status, symptom = "completed", ""
    if status in {"kernel_panic", "sanitizer_warning", "timeout"}:
        case_id = status + ":" + hashlib.sha256(symptom.encode()).hexdigest()[:20]
    return RunResult(edges, case_id, status, raw.stdout, raw.exit_code, guest_exit,
                     raw.timed_out, panic, traces, returns,
                     tuple(pc for trace in traces for pc in trace.pcs))


class Xv6Runner:
    """Build once, then boot a fresh private filesystem on EVERY invocation.

    This includes minimizer probes. Only the parent's generated operations run;
    fork children exit immediately and are reaped outside the coverage scope.
    stdin reads and full pipes may legitimately block until the host timeout.
    """

    def __init__(self, *, root: Path | None = None, timeout: float = 5.0,
                 build: bool = True, runs_dir: Path | None = None,
                 qemu_binary: str = "qemu-system-riscv64"):
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        self.root = (root or Path(__file__).resolve().parents[1]).resolve()
        self.timeout = timeout
        self.build = build
        self.runs_dir = runs_dir
        self.qemu_binary = qemu_binary
        self._prepared = False

    def prepare(self) -> None:
        if self._prepared:
            return
        if self.build:
            result = subprocess.run(["make", "fuzz-build"], cwd=self.root,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, timeout=180)
            if result.returncode:
                raise RuntimeError("xv6 fuzz build failed:\n" + result.stdout)
        for name in ("kernel/fuzzkernel", "user/_fuzzexec", "user/_init", "user/_sh", "mkfs/mkfs"):
            if not (self.root / name).is_file():
                raise FileNotFoundError(f"missing {name}; run make fuzz-build")
        self._prepared = True

    def __call__(self, operations: Sequence[Operation]) -> RunResult:
        payload = encode_operations(operations)
        self.prepare()
        with tempfile.TemporaryDirectory(prefix="xv6-fuzz-") as directory:
            stage = Path(directory)
            (stage / "user").mkdir()
            for name in ("user/_init", "user/_sh", "user/_fuzzexec", "README"):
                (stage / name).symlink_to(self.root / name)
            (stage / "scenario").write_bytes(payload)
            image = subprocess.run(
                [str(self.root / "mkfs/mkfs"), "fs.img", "README", "user/_init",
                 "user/_sh", "user/_fuzzexec", "scenario"], cwd=stage,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=10)
            if image.returncode:
                raise RuntimeError("private mkfs failed:\n" + image.stdout)
            raw = run_qemu(["fuzzexec scenario"], cwd=self.root, timeout=self.timeout,
                           kernel=self.root / "kernel/fuzzkernel", disk_image=stage / "fs.img",
                           qemu_binary=self.qemu_binary, cpus=1,
                           stop_pattern=rb"(?:^|\n)(?:panic: [^\r\n]*|FUZZ_DONE status=-?\d+)[\r\n]")
        result = classify_result(raw, operations)
        if self.runs_dir is not None:
            self.runs_dir.mkdir(parents=True, exist_ok=True)
            record = asdict(result)
            record["coverage"] = sorted(result.coverage)
            record["operations"] = list(operations)
            # Exclusive names preserve logs of earlier campaigns and probes.
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".json",
                                             prefix="run_", dir=self.runs_dir, delete=False) as stream:
                json.dump(record, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
        if result.status in {"qemu_error", "incomplete", "guest_error"}:
            raise RuntimeError(f"xv6 runner failed ({result.status}):\n{result.stdout}")
        return result

"""Seeded, stateful syscall scenarios for the xv6 test runner (Python 3.10+).

Operations are JSON-friendly ``{"name": str, "args": list[int | str]}`` dicts.
Read uses [fd, count], write uses [fd, data, count], and pipe/fork use [].
Read buffers and pipe output pointers are implicit: this is a scenario format,
not raw syscall ABI arguments or commands executable by the xv6 shell.

The FD model assumes open/pipe succeed and receive the lowest unused FD(s).
It tracks only the parent after fork. A real runner must reconcile actual
results; paths, permissions, resource limits and allocation failure can differ.
No host syscalls, subprocesses or QEMU instances are executed by this module.
"""

from __future__ import annotations

import argparse
import json
import random
from collections.abc import Mapping, Sequence
from typing import TypedDict


Argument = int | str


class Operation(TypedDict):
    name: str
    args: list[Argument]


DEFAULT_BOUNDARY_VALUES: tuple[int, ...] = (0, 1, -1, 16, 64, 4096, 65535)
MAX_OPERATIONS = 4096
MAX_FDS = 16  # kernel/param.h: NOFILE
SYSCALLS: tuple[str, ...] = (
    "open", "read", "write", "close", "pipe", "fork", "kill", "sbrk"
)

# xv6 kernel/fcntl.h: access bits, O_CREATE=0x200, O_TRUNC=0x400.
O_RDONLY = 0
O_WRONLY = 1
O_RDWR = 2
DEFAULT_OPEN_FLAGS: tuple[int, ...] = (O_RDONLY, O_WRONLY, O_RDWR, 0x202, 0x602)


def _sequence(value: object, name: str) -> tuple:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        raise ValueError(f"{name} must be an ordered sequence")
    return tuple(value)


def _text(value: object, name: str, *, nonempty: bool = False,
          allow_nul: bool = False) -> None:
    if not isinstance(value, str) or (not allow_nul and "\0" in value) or (nonempty and not value):
        raise ValueError(f"{name} must be a valid {'non-empty ' if nonempty else ''}string")
    try:
        size = len(value.encode("utf-8"))
    except UnicodeEncodeError as error:
        raise ValueError(f"{name} must be valid UTF-8") from error
    if size >= 65536:
        raise ValueError(f"{name} exceeds the guest text buffer")


def serialize_operations(operations: Sequence[Operation]) -> str:
    """Canonical JSON for scenario storage; does not assert resource validity.

    Custom commands are allowed. Use validate_workload for modeled dependencies
    and the runner's encoder for its separate total wire-size limit.
    """
    operations = _sequence(operations, "operations")
    if len(operations) > MAX_OPERATIONS:
        raise ValueError("too many operations")
    for operation in operations:
        if not isinstance(operation, Mapping) or set(operation) != {"name", "args"}:
            raise ValueError("each operation must contain exactly name and args")
        _text(operation["name"], "operation name", nonempty=True)
        if not isinstance(operation["args"], list):
            raise ValueError("operation args must be a list")
        for value in operation["args"]:
            if type(value) is not int:
                _text(value, "argument", allow_nul=True)
    return json.dumps(list(operations), sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False)


class SyscallGrammar:
    """Generate independent scenarios using a private PRNG and a basic FD model.

    Equal seeds/configurations and equal method-call sequences yield equal
    output. Each generate() starts from initial_fds but advances the PRNG, so
    repeated calls produce a reproducible stream of fresh scenarios. reset()
    rewinds both PRNG and FD state. next_operation() continues the current FD
    context instead of starting a new scenario. Each scenario is capped by
    max_operations (default/hard maximum 4096); generate/reset renews this
    budget. The runner separately limits total encoded scenario bytes.

    ``commands`` adds custom names with one candidate pool per argument, e.g.:
        {"trigger_planted_bug": ((1, 2, 3, 4, 5), (0, 4096), (0, 255))}
    An empty list of pools defines a zero-argument command. Custom commands
    cannot override builtins and do not modify the modeled FD state.
    """

    def __init__(
        self,
        seed: int = 0,
        *,
        boundary_values: Sequence[int] = DEFAULT_BOUNDARY_VALUES,
        hex_constants: Sequence[int | str] = (),
        commands: Mapping[str, Sequence[Sequence[Argument]]] | None = None,
        paths: Sequence[str] = ("README", "fuzz.tmp"),
        open_flags: Sequence[int] = DEFAULT_OPEN_FLAGS,
        initial_fds: Sequence[int] = (0, 1, 2),
        max_fds: int = 16,
        write_data: str = "fuzz",
        max_operations: int = MAX_OPERATIONS,
    ) -> None:
        if type(seed) is not int:
            raise ValueError("seed must be an integer")
        if type(max_operations) is not int or not 1 <= max_operations <= MAX_OPERATIONS:
            raise ValueError(f"max_operations must be within [1, {MAX_OPERATIONS}]")
        if type(max_fds) is not int or not 1 <= max_fds <= MAX_FDS:
            raise ValueError(f"max_fds must be within [1, {MAX_FDS}]")
        paths = _sequence(paths, "paths")
        open_flags = _sequence(open_flags, "open_flags")
        initial_fds = _sequence(initial_fds, "initial_fds")
        boundary_values = _sequence(boundary_values, "boundary_values")
        hex_constants = _sequence(hex_constants, "hex_constants")
        if not paths:
            raise ValueError("paths must not be empty")
        for path in paths:
            _text(path, "path", nonempty=True)
        _text(write_data, "write_data", allow_nul=True)
        if not open_flags or any(type(flag) is not int or flag < 0 or
                                 flag & ~0x603 or flag & 3 == 3 for flag in open_flags):
            raise ValueError("open_flags must have valid xv6 access bits")
        if any(type(fd) is not int or not 0 <= fd < max_fds for fd in initial_fds) or \
                len(set(initial_fds)) != len(initial_fds):
            raise ValueError("initial_fds must be unique and within [0, max_fds)")
        if any(type(value) is not int for value in boundary_values):
            raise ValueError("boundary_values must contain integers")

        parsed_hex: list[int] = []
        for constant in hex_constants:
            if type(constant) is int:
                parsed_hex.append(constant)
            elif isinstance(constant, str):
                # base 0 accepts 0x..., -0x..., and decimal CLI values.
                parsed_hex.append(int(constant, 0))
            else:
                raise ValueError("hex_constants must contain integers or numeric strings")
        self.boundary_values: tuple[int, ...] = tuple(
            dict.fromkeys((*boundary_values, *parsed_hex))
        )
        if not self.boundary_values:
            raise ValueError("at least one boundary value is required")

        self._commands: dict[str, tuple[tuple[Argument, ...], ...]] = {}
        if commands is not None and not isinstance(commands, Mapping):
            raise ValueError("commands must be a mapping")
        for name, pools in (commands if commands is not None else {}).items():
            _text(name, "custom command name", nonempty=True)
            if not isinstance(name, str) or not name or name in SYSCALLS:
                raise ValueError("custom command names must be non-empty and not builtin")
            copied_pools = tuple(_sequence(pool, "argument pool")
                                 for pool in _sequence(pools, "command pools"))
            if any(not pool for pool in copied_pools) or any(
                type(value) not in (int, str)
                for pool in copied_pools
                for value in pool
            ):
                raise ValueError("each argument pool must contain int/str choices")
            for pool in copied_pools:
                for value in pool:
                    if isinstance(value, str):
                        _text(value, "custom argument", allow_nul=True)
            self._commands[name] = copied_pools
        # Mapping insertion order is not part of the grammar configuration.
        self._commands = dict(sorted(self._commands.items()))

        self._seed: int = seed
        self._rng: random.Random = random.Random(seed)
        self._paths: tuple[str, ...] = tuple(paths)
        self._open_flags: tuple[int, ...] = tuple(open_flags)
        self._initial_fds: tuple[int, ...] = tuple(initial_fds)
        self._max_fds: int = max_fds
        self._write_data: str = write_data
        self._max_operations = max_operations
        self._fds: dict[int, int] = {}
        self._reset_fds()

    @property
    def open_fds(self) -> list[int]:
        """Return a copy of currently modeled open descriptors."""
        return sorted(self._fds)

    def _reset_fds(self) -> None:
        self._operation_count = 0
        self._fds = {
            fd: O_RDONLY if fd == 0 else O_WRONLY if fd in (1, 2) else O_RDWR
            for fd in self._initial_fds
        }

    def reset(self, seed: int | None = None) -> None:
        """Rewind to the original seed, or install a new reproducible seed."""
        if seed is not None:
            if type(seed) is not int:
                raise ValueError("seed must be an integer")
            self._seed = seed
        self._rng.seed(self._seed)
        self._reset_fds()

    def next_operation(self) -> Operation:
        """Generate one operation, updating the current parent-side FD model."""
        if self._operation_count >= self._max_operations:
            raise ValueError("scenario operation limit reached; generate() or reset() first")
        free_fds = [fd for fd in range(self._max_fds) if fd not in self._fds]
        readable = [fd for fd in self.open_fds if self._fds[fd] != O_WRONLY]
        writable = [fd for fd in self.open_fds if self._fds[fd] != O_RDONLY]
        eligible = [name for name in SYSCALLS if (
            (name != "open" or bool(free_fds))
            and (name != "pipe" or len(free_fds) >= 2)
            and (name != "read" or bool(readable))
            and (name != "write" or bool(writable))
            and (name != "close" or bool(self._fds))
        )]
        name = self._rng.choice(eligible + list(self._commands))
        args: list[Argument]
        if name == "open":
            flags = self._rng.choice(self._open_flags)
            args = [self._rng.choice(self._paths), flags]
            self._fds[free_fds[0]] = flags & 3
        elif name == "pipe":
            args = []
            self._fds[free_fds[0]] = O_RDONLY
            self._fds[free_fds[1]] = O_WRONLY
        elif name == "read":
            args = [self._rng.choice(readable), self._rng.choice(self.boundary_values)]
        elif name == "write":
            # Never allocate data proportional to a fuzzed (possibly huge or
            # negative) count. The runner must handle data/count mismatch.
            args = [self._rng.choice(writable), self._write_data,
                    self._rng.choice(self.boundary_values)]
        elif name == "close":
            fd = self._rng.choice(self.open_fds)
            args = [fd]
            del self._fds[fd]
        elif name in ("kill", "sbrk"):
            args = [self._rng.choice(self.boundary_values)]
        elif name == "fork":
            args = []  # No fabricated child PID or duplicated parent FD set.
        else:
            args = [self._rng.choice(pool) for pool in self._commands[name]]
        self._operation_count += 1
        return {"name": name, "args": args}

    def generate(self, length: int = 32) -> list[Operation]:
        """Start a fresh FD context and return exactly length operations."""
        if type(length) is not int or not 0 <= length <= self._max_operations:
            raise ValueError(f"length must be within [0, {self._max_operations}]")
        self._reset_fds()
        return [self.next_operation() for _ in range(length)]

    def validate_workload(self, operations: Sequence[Operation]) -> bool:
        """Check shape, arity and modeled FD lifetimes without changing state.

        Raises ValueError for invalid scenarios, otherwise returns True. A
        minimizer guard should catch ValueError and return False. Like generation,
        assumes successful open/pipe and parent-only fork. Boundary arguments can
        still fail/block in xv6; this does not guarantee successful or nonblocking
        guest execution.
        """
        serialize_operations(operations)
        if len(operations) > self._max_operations:
            raise ValueError("scenario operation limit exceeded")
        fds = {fd: 0 if fd == 0 else 1 if fd in (1, 2) else 2
               for fd in self._initial_fds}
        arities = dict(zip(SYSCALLS, (2, 2, 3, 1, 0, 0, 1, 1)))
        for operation in operations:
            name, args = operation["name"], operation["args"]
            arity = arities.get(name, len(self._commands[name]) if name in self._commands else -1)
            if len(args) != arity:
                raise ValueError(f"unsupported operation or arity: {name}")
            if name in self._commands:
                if any(value not in pool for value, pool in zip(args, self._commands[name])):
                    raise ValueError("custom argument outside configured pool")
                continue
            numbers = args[1:] if name == "open" else \
                [args[0], args[2]] if name == "write" else args
            if any(type(value) is not int for value in numbers):
                raise ValueError("syscall numeric arguments must be integers")
            free = [fd for fd in range(self._max_fds) if fd not in fds]
            if name == "open":
                _text(args[0], "path", nonempty=True)
                flags = args[1]
                if not free or flags < 0 or flags & ~0x603 or flags & 3 == 3:
                    raise ValueError("invalid open flags or exhausted descriptor table")
                fds[free[0]] = flags & 3
            elif name == "pipe":
                if len(free) < 2:
                    raise ValueError("pipe requires two free descriptors")
                fds[free[0]], fds[free[1]] = O_RDONLY, O_WRONLY
            elif name in ("read", "write", "close"):
                fd = args[0]
                if fd not in fds or (name == "read" and fds[fd] == O_WRONLY) or \
                        (name == "write" and fds[fd] == O_RDONLY):
                    raise ValueError("descriptor is closed or has incompatible access mode")
                if name == "write":
                    _text(args[1], "write payload", allow_nul=True)
                if name == "close":
                    del fds[fd]
        return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--length", type=int, default=32)
    parser.add_argument("--hex", dest="hex_constants", action="append", default=[],
                        help="extra boundary constant, e.g. --hex 0xffffffff (repeatable)")
    options = parser.parse_args()
    try:
        grammar = SyscallGrammar(seed=options.seed, hex_constants=options.hex_constants)
        operations = grammar.generate(options.length)
    except ValueError as error:
        parser.error(str(error))
    print(serialize_operations(operations))


if __name__ == "__main__":
    main()

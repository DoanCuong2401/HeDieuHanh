"""Seeded, stateful syscall scenarios for a future xv6 test runner (Python 3.10+).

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
SYSCALLS: tuple[str, ...] = (
    "open", "read", "write", "close", "pipe", "fork", "kill", "sbrk"
)

# xv6 kernel/fcntl.h: access bits, O_CREATE=0x200, O_TRUNC=0x400.
O_RDONLY = 0
O_WRONLY = 1
O_RDWR = 2
DEFAULT_OPEN_FLAGS: tuple[int, ...] = (O_RDONLY, O_WRONLY, O_RDWR, 0x202, 0x602)


class SyscallGrammar:
    """Generate independent scenarios using a private PRNG and a basic FD model.

    Equal seeds/configurations and equal method-call sequences yield equal
    output. Each generate() starts from initial_fds but advances the PRNG, so
    repeated calls produce a reproducible stream of fresh scenarios. reset()
    rewinds both PRNG and FD state. next_operation() continues the current FD
    context instead of starting a new scenario.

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
    ) -> None:
        if max_fds < 1:
            raise ValueError("max_fds must be positive")
        if not paths or any(not isinstance(path, str) or not path for path in paths):
            raise ValueError("paths must contain non-empty strings")
        if not open_flags or any(flag < 0 or flag & 3 == 3 for flag in open_flags):
            raise ValueError("open_flags must have valid xv6 access bits")
        if len(set(initial_fds)) != len(initial_fds) or any(
            fd < 0 or fd >= max_fds for fd in initial_fds
        ):
            raise ValueError("initial_fds must be unique and within [0, max_fds)")
        if any(not isinstance(value, int) for value in boundary_values):
            raise ValueError("boundary_values must contain integers")

        parsed_hex: list[int] = []
        for constant in hex_constants:
            if isinstance(constant, int):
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
        for name, pools in (commands or {}).items():
            if not isinstance(name, str) or not name or name in SYSCALLS:
                raise ValueError("custom command names must be non-empty and not builtin")
            copied_pools = tuple(tuple(pool) for pool in pools)
            if any(not pool for pool in copied_pools) or any(
                not isinstance(value, (int, str))
                for pool in copied_pools
                for value in pool
            ):
                raise ValueError("each argument pool must contain int/str choices")
            self._commands[name] = copied_pools

        self._seed: int = seed
        self._rng: random.Random = random.Random(seed)
        self._paths: tuple[str, ...] = tuple(paths)
        self._open_flags: tuple[int, ...] = tuple(open_flags)
        self._initial_fds: tuple[int, ...] = tuple(initial_fds)
        self._max_fds: int = max_fds
        self._write_data: str = write_data
        self._fds: dict[int, int] = {}
        self._reset_fds()

    @property
    def open_fds(self) -> list[int]:
        """Return a copy of currently modeled open descriptors."""
        return sorted(self._fds)

    def _reset_fds(self) -> None:
        self._fds = {
            fd: O_RDONLY if fd == 0 else O_WRONLY if fd in (1, 2) else O_RDWR
            for fd in self._initial_fds
        }

    def reset(self, seed: int | None = None) -> None:
        """Rewind to the original seed, or install a new reproducible seed."""
        if seed is not None:
            self._seed = seed
        self._rng.seed(self._seed)
        self._reset_fds()

    def next_operation(self) -> Operation:
        """Generate one operation, updating the current parent-side FD model."""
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
        return {"name": name, "args": args}

    def generate(self, length: int = 32) -> list[Operation]:
        """Start a fresh FD context and return exactly length operations."""
        if length < 0:
            raise ValueError("length must be non-negative")
        self._reset_fds()
        return [self.next_operation() for _ in range(length)]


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
    print(json.dumps(operations, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

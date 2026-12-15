#!/usr/bin/env bash
# Replay a saved case with the same simulator used by the fuzzer.
set -euo pipefail

usage() {
    printf 'Usage: %s <case.json>\n' "$0" >&2
}

if [[ $# -ne 1 ]]; then
    usage
    exit 1
fi
if [[ ! -f "$1" ]]; then
    printf 'File not found: %s\n' "$1" >&2
    usage
    exit 1
fi

# Resolve imports relative to this script, without changing the caller's cwd.
repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cat -- "$1"
printf '\n'

python3 - "$repo_root" "$1" <<'PY'
import json
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from fuzzer.fuzzer import simulate


class ReplayOperations(list):
    """Count consumed operations, including early simulator termination."""

    def __init__(self, operations):
        super().__init__(operations)
        self.executed = 0

    def __iter__(self):
        for operation in super().__iter__():
            self.executed += 1
            yield operation


try:
    with Path(sys.argv[2]).open(encoding="utf-8") as stream:
        payload = json.load(stream)
    # Saved fuzzer cases use an object; also accept a bare operation list.
    operations = payload.get("operations") if isinstance(payload, dict) else payload
    if not isinstance(operations, list) or any(
        not isinstance(op, dict)
        or not isinstance(op.get("name"), str)
        or not isinstance(op.get("args"), list)
        or any(type(arg) not in (int, str) for arg in op["args"])
        for op in operations
    ):
        raise ValueError("expected an operation list with name/args fields")
    replay = ReplayOperations(operations)
    result = simulate(replay)
except (OSError, ValueError) as error:
    print(f"Replay failed: {error}", file=sys.stderr)
    sys.exit(1)

print(f"steps_executed={replay.executed} total_cov_edges={len(result.coverage)}")
print(f"case_id={result.case_id or 'none'}")
PY

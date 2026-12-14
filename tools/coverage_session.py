import csv
import re
import sys
from pathlib import Path


def parse_session(text):
    rows = [(0, "start", 0, 0, 0)]

    pattern = re.compile(
        r"^--- Testcase (\d+) ---\s*$"
        r"(.*?)"
        r"(?=^--- Testcase \d+ ---|"
        r"^=== CORPUS REPLAY ===|\Z)",
        re.MULTILINE | re.DOTALL,
    )

    cumulative = 0

    for match in pattern.finditer(text):
        testcase = int(match.group(1))
        block = match.group(2)

        if testcase != len(rows):
            raise ValueError("Invalid testcase order")

        for status in ("BEGIN", "END"):
            marker = (
                f"[FUZZ-CASE] id={testcase} "
                f"phase=FUZZ status={status}"
            )

            if block.count(marker) != 1:
                raise ValueError(
                    f"TC {testcase}: invalid {status}"
                )

        def read_counter(label):
            values = re.findall(
                rf"^{re.escape(label)}:\s*(\d+)\s*$",
                block,
                re.MULTILINE,
            )

            if len(values) != 1:
                raise ValueError(
                    f"TC {testcase}: invalid {label}"
                )

            return int(values[0])

        recorded = read_counter(
            "Kernel coverage points"
        )

        new = read_counter(
            "New coverage points"
        )

        if new > recorded:
            raise ValueError(
                f"TC {testcase}: invalid new coverage"
            )

        if not re.search(
            r"^Validation: PASS\s*$",
            block,
            re.MULTILINE,
        ):
            raise ValueError(
                f"TC {testcase}: validation not PASS"
            )

        cumulative += new

        rows.append((
            testcase,
            f"TC{testcase}",
            recorded,
            new,
            cumulative,
        ))

    if len(rows) < 2:
        raise ValueError("No executed testcases")

    def summary_counter(label):
        values = re.findall(
            rf"^{re.escape(label)}:\s*(\d+)\s*$",
            text,
            re.MULTILINE,
        )

        if len(values) != 1:
            raise ValueError(
                f"Invalid summary: {label}"
            )

        return int(values[0])

    executed = len(rows) - 1

    for label in (
        "Testcases requested",
        "Testcases validated",
        "Validation PASS",
    ):
        if summary_counter(label) != executed:
            raise ValueError(
                f"Summary mismatch: {label}"
            )

    if summary_counter("Validation FAIL") != 0:
        raise ValueError("Validation failures")

    if summary_counter("Coverage errors") != 0:
        raise ValueError("Coverage errors")

    if summary_counter(
        "Total unique kernel coverage points"
    ) != cumulative:
        raise ValueError("Final coverage mismatch")

    if "=== WEEK 7 FUZZING COMPLETED ===" not in text:
        raise ValueError("Incomplete session")

    return rows


def main():
    if len(sys.argv) != 3:
        raise SystemExit(
            "Usage: coverage_session.py input.log output.csv"
        )

    source = Path(sys.argv[1])
    destination = Path(sys.argv[2])

    try:
        rows = parse_session(source.read_text())

        destination.parent.mkdir(
            parents=True, exist_ok=True
        )

        with destination.open("w", newline="") as f:
            writer = csv.writer(f)

            writer.writerow([
                "testcase",
                "name",
                "recorded",
                "new_unique",
                "cumulative_unique",
            ])

            writer.writerows(rows)

        print("CSV:", destination)
        print("TESTCASES:", len(rows) - 1)
        print("FINAL UNIQUE:", rows[-1][-1])
        print("RESULT: PASS")

    except (ValueError, OSError) as exc:
        print("RESULT: FAIL")
        print(exc)
        sys.exit(1)


if __name__ == "__main__":
    main()

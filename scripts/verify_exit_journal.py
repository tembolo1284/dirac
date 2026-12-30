"""Run a fresh paper process for every call and verify the disk format."""
import json
import shutil
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))

from verify_exit_intent import (
    expected, fp, replay, require, root, SpotPlan, strict_json
)


def binary():
    result = subprocess.check_output([
        "cargo", "build",
        "--offline", "--locked",
        "--message-format=json",
        "--manifest-path",
        "integrations/exit-intent/Cargo.toml",
        "--example", "acceptance",
    ], cwd=root)

    paths = [
        v["executable"]
        for v in map(json.loads, result.splitlines())
        if v.get("executable")
        and v["target"]["name"] == "acceptance"
    ]

    require(len(paths) == 1, "paper binary")
    return paths[0]


def verify(out, exe):
    def call(folder, *args, want=None):
        p = subprocess.run(
            [exe, "--journal", folder, *args],
            capture_output=True,
        )

        if want is None:
            require(
                p.returncode == 2 and not p.stdout,
                f"expected refusal {folder} {args}",
            )
        else:
            require(
                p.returncode == 0 and p.stdout == want,
                f"{folder} {args} {p.stderr[:200]} {p.stdout[:100]}",
            )

    config = strict_json(root/"fixtures/exit10a.json")

    plans = {
        k: SpotPlan.parse(
            config["entry"],
            {**config["exit"], **v},
        )
        for k, v in config["variants"].items()
    }

    rows, _, cases = replay(
        plans,
        (root/"fixtures/exit10a.txt").read_bytes(),
    )

    base = plans["partial"].created_ms

    out.mkdir()
    counts = [0, 0, 0]

    for case, variant in cases.items():
        if variant != "partial":
            continue

        folder = out/case
        docs = iter(expected(case))
        tip, files = "-", {}
        commands = []

        for row in [None] + [
            r for r in rows
            if r[0] == case and r[5] != "restart"
        ]:
            if row is None:
                cmd, status, args = "plan", "created", ("init",)
            else:
                key, ms, kind, *a = row[4].split()

                if kind == "bid":
                    a[1] = str(base + int(a[1]))

                cmd = " ".join([
                    key,
                    str(base + int(ms)),
                    kind,
                    *a,
                ])

                status, args = row[5], (tip, cmd)

            if status in ("reject", "duplicate"):
                call(
                    folder,
                    *args,
                    want=b"duplicate "+result
                    if status == "duplicate" else None,
                )

                counts[2] += 1

            else:
                doc = next(docs)

                require(
                    doc["execution_authorized"] is False,
                    "authorization",
                )

                wire = fp.encode(doc)
                i = len(files)

                data = (
                    f"dirac-exit-log-v1 {i} {tip}\n"
                    f"{cmd}\n{wire}\n"
                ).encode()

                files[f"{i:04}.rec"] = data

                old, tip = tip, sha256(data).hexdigest()
                result = f"{tip}\n{wire}\n".encode()

                call(
                    folder,
                    *args,
                    want=status.encode()+b" "+result,
                )

                counts[0] += 1

                if row is not None:
                    commands.append(cmd)

                    # A stale checkpoint cannot open a newer journal.
                    call(folder, old)

                    # A different command cannot advance a stale checkpoint.
                    call(folder, old, "999 1704074400100 clock")

                    # Simulate a lost acknowledgement.
                    call(
                        folder,
                        old,
                        cmd,
                        want=b"duplicate "+result,
                    )

                    # Retry after acknowledgement.
                    call(
                        folder,
                        tip,
                        cmd,
                        want=b"duplicate "+result,
                    )

                    counts[1] += 1

            # Recover in a fresh process after every observation.
            call(folder, tip, want=b"recovered "+result)

            require(
                {p.name: p.read_bytes() for p in folder.iterdir()}
                == files,
                "disk drift",
            )

        require(next(docs, None) is None, "missing state")

        # Refuse reinitialization and conflicting historical reports.
        call(folder, "init")

        call(
            folder,
            tip,
            commands[0],
            want=b"duplicate "+result,
        )

        call(folder, tip, commands[0]+"0")
        call(folder, tip, "090 1704074400100 clock")

        call(folder, tip, want=b"recovered "+result)

        print(case, len(files), tip)

        if case == "acceptance":
            stream = b"".join(
                data.split(b"\n", 2)[2]
                for data in files.values()
            )

            require(
                stream == (
                    root/"fixtures/exit10c1/reviews.jsonl"
                ).read_bytes(),
                "10C.1",
            )

            for mode in (
                "rollback",
                "torn",
                "missing",
                "extra",
                "forged",
            ):
                with TemporaryDirectory() as temp:
                    copy = shutil.copytree(
                        folder,
                        Path(temp)/"log",
                    )

                    last = copy/"0014.rec"
                    pin = tip

                    if mode == "rollback":
                        last.unlink()

                    elif mode == "torn":
                        last.write_bytes(
                            last.read_bytes()[:-1]
                        )

                    elif mode == "missing":
                        (copy/"0005.rec").unlink()

                    elif mode == "extra":
                        (copy/"extra").write_bytes(b"")

                    else:
                        last.write_bytes(
                            last.read_bytes().replace(
                                b'"execution_authorized":false',
                                b'"execution_authorized":true',
                            )
                        )

                        pin = sha256(
                            last.read_bytes()
                        ).hexdigest()

                        require(pin != tip, "mutation")

                    call(copy, pin)
                    call(copy, pin, commands[-1])

    require(counts == [65, 59, 15], str(counts))

    print(
        "PASS: 65 durable records, 59 lost replies, "
        "15 fixture refusals or duplicates, 5 damage cases."
    )


if __name__ == "__main__":
    if len(sys.argv) == 2:
        verify(Path(sys.argv[1]), binary())
    else:
        with TemporaryDirectory() as tmp:
            verify(Path(tmp)/"paper", binary())

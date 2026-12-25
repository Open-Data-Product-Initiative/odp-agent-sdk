"""Build or select one wheel, install it normally, and run vendor acceptance tests."""

import argparse
import hashlib
import json
import os
import platform
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import venv
from urllib.parse import urlsplit
from xml.etree import ElementTree

SDK_BASELINE = "open-data-products==0.9.0"
ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    artifact = parser.add_mutually_exclusive_group(required=True)
    artifact.add_argument(
        "--project", type=Path, help="Build a vendor source checkout."
    )
    artifact.add_argument(
        "--wheel", type=Path, help="Test this existing release artifact."
    )
    artifact.add_argument(
        "--pypi", metavar="NAME==VERSION", help="Test a free release from public PyPI."
    )
    parser.add_argument(
        "--sdk", help="Override the SDK requirement or supply a local SDK wheel."
    )
    parser.add_argument(
        "--tests", type=Path, help="Vendor tests (default: PROJECT/tests)."
    )
    parser.add_argument(
        "--test-requirements", type=Path, help="Additional test dependencies."
    )
    parser.add_argument("--out", type=Path, default=ROOT / "evidence")
    args = parser.parse_args()
    if args.pypi:
        pin = re.fullmatch(
            r"([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)(?:\[([a-z0-9]+(?:-[a-z0-9]+)*)\])?==([A-Za-z0-9][A-Za-z0-9.!+_-]*)",
            args.pypi,
        )
        if not pin:
            parser.error(
                "--pypi requires one package name and exact published version."
            )
    project = args.project.resolve() if args.project else None
    if project is None and args.tests is None:
        parser.error(
            "--wheel and --pypi require --tests pointing to vendor acceptance tests."
        )
    sdk = args.sdk or (SDK_BASELINE if args.pypi else str(ROOT.parents[1]))
    if Path(sdk).exists():
        sdk = str(Path(sdk).resolve())
    tests = (args.tests or project / "tests").resolve()
    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    # A failed retry must never leave a previous passing report in its place.
    run = Path(tempfile.mkdtemp(prefix="run-", dir=output))
    print(f"Evidence directory: {run}", flush=True)
    with tempfile.TemporaryDirectory() as directory:
        env_dir = Path(directory) / "env"
        venv.create(env_dir, with_pip=True)
        scripts = env_dir / ("Scripts" if os.name == "nt" else "bin")
        python = str(scripts / ("python.exe" if os.name == "nt" else "python"))
        env = dict(os.environ, PATH=str(scripts) + os.pathsep + os.environ["PATH"])
        env.pop("PYTHONPATH", None)
        env["ODPS_DISABLE_INSTALL_METRICS"] = "1"

        def execute(*arguments):
            subprocess.run(
                [python, "-m", *arguments], cwd=directory, env=env, check=True
            )

        if args.pypi:
            package = args.pypi
            distribution = re.sub(r"[-_.]+", "-", pin[1]).lower()
            selected = f"{distribution}[{pin[2]}]" if pin[2] else distribution
            identity = {"kind": "pypi", "artifact": f"{selected}=={pin[3]}"}
            env.update(
                VENDOR_TEST_DISTRIBUTION=distribution,
                VENDOR_TEST_VERSION=pin[3],
                VENDOR_TEST_EXTRA=pin[2] or "",
            )
            contract = ROOT / "testkit/test_pypi.py"
        else:
            if args.wheel:
                wheel = args.wheel.resolve(strict=True)
            else:
                execute("pip", "wheel", "--no-deps", "-w", str(run), str(project))
                (wheel,) = run.glob("*.whl")
            if wheel.suffix != ".whl":
                parser.error("--wheel must name a wheel distribution")
            with wheel.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            package = str(wheel)
            identity = {"kind": "commercial", "artifact": digest}
            env.update(
                VENDOR_TEST_DISTRIBUTION=wheel.name.split("-", 1)[0],
                VENDOR_WHEEL_SHA256=digest,
            )
            contract = ROOT / "testkit/test_installed.py"
        extra = (
            ["-r", str(args.test_requirements.resolve())]
            if args.test_requirements
            else []
        )
        pip_report = Path(directory) / "pip-report.json"
        index_args = ["--index-url", "https://pypi.org/simple"] if args.pypi else []
        execute(
            "pip",
            "install",
            "--report",
            str(pip_report),
            *index_args,
            sdk,
            package,
            "pytest",
            "packaging",
            *extra,
        )
        if args.pypi:
            downloads = [
                item["download_info"]
                for item in json.loads(pip_report.read_text())["install"]
                if re.sub(r"[-_.]+", "-", item["metadata"]["name"]).lower()
                == distribution
            ]
            if (
                len(downloads) != 1
                or urlsplit(downloads[0]["url"]).netloc != "files.pythonhosted.org"
            ):
                raise SystemExit(
                    "The selected package must be installed from public PyPI."
                )
            identity["file_sha256"] = downloads[0]["archive_info"]["hashes"]["sha256"]
        execute("pip", "check")
        installed = json.loads(
            subprocess.check_output(
                [python, "-m", "pip", "list", "--format=json"], cwd=directory, env=env
            )
        )
        versions = {
            re.sub(r"[-_.]+", "-", row["name"]).lower(): row["version"]
            for row in installed
        }
        distribution = re.sub(r"[-_.]+", "-", env["VENDOR_TEST_DISTRIBUTION"]).lower()
        evidence = {
            "schema": 1,
            **identity,
            "distribution": distribution,
            "version": versions[distribution],
            "sdk": versions["open-data-products"],
            "python": platform.python_version(),
            "os": platform.system(),
            "architecture": platform.machine(),
            "suites": {},
        }
        for name, path in (
            ("contract", contract),
            ("workflow", tests),
        ):
            report = run / f"{name}.xml"
            execute(
                "pytest",
                "-q",
                "--import-mode=importlib",
                "-o",
                "junit_family=xunit2",
                f"--junitxml={report}",
                str(path),
            )
            cases = ElementTree.parse(report).findall(".//testcase")
            if not cases or any(
                any(
                    case.find(tag) is not None
                    for tag in ("skipped", "failure", "error")
                )
                for case in cases
            ):
                raise SystemExit(f"No passing {name} tests. See {report}.")
            evidence["suites"][name] = [
                {"name": case.get("name"), "result": "passed"} for case in cases
            ]
        (run / "release-evidence.json").write_text(
            json.dumps(evidence, indent=2) + "\n", encoding="utf-8"
        )
    print(f"Passed. Submit {run / 'release-evidence.json'}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)

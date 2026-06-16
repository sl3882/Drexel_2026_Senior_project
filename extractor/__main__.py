from __future__ import annotations

from importlib.util import find_spec
import sys


REQUIRED_PACKAGES = (
    ("requests", "requests"),
    ("beautifulsoup4", "bs4"),
    ("lxml", "lxml"),
    ("openpyxl", "openpyxl"),
)


def main() -> None:
    missing = _missing_required_packages()
    if missing:
        _write_missing_dependency_message(missing)
        raise SystemExit(1)

    from extractor.cli.execution import main as cli_main

    cli_main()


def _missing_required_packages() -> list[tuple[str, str]]:
    return [
        (package_name, module_name)
        for package_name, module_name in REQUIRED_PACKAGES
        if find_spec(module_name) is None
    ]


def _write_missing_dependency_message(missing: list[tuple[str, str]]) -> None:
    package_names = ", ".join(package_name for package_name, _module_name in missing)
    divider = "-" * 64
    sys.stderr.write(
        "\n"
        "Extractor cannot start because required Python packages are missing.\n\n"
        f"Missing package(s): {package_names}\n\n"
        "From the project folder, install the required packages first:\n"
        f"{divider}\n"
        "  python -m pip install -r requirements.txt\n"
        f"{divider}\n\n"
        "Then run Extractor again:\n"
        "  python -m extractor --app\n"
    )


if __name__ == "__main__":
    main()

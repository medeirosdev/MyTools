"""Entry point: no arguments opens the GUI, otherwise runs the CLI."""

import logging
import os
import sys
import warnings


def _quiet_libraries() -> None:
    os.environ.setdefault("PYMUPDF_SUGGEST_LAYOUT_ANALYZER", "0")
    warnings.filterwarnings("ignore", message="The `fitz` API is deprecated")
    logging.basicConfig(level=logging.WARNING)  # pdf2docx logs every step at INFO


def main() -> None:
    _quiet_libraries()
    if len(sys.argv) <= 1:
        from .gui.app import run

        sys.exit(run())
    from .cli import main as cli_main

    sys.exit(cli_main())


if __name__ == "__main__":
    main()

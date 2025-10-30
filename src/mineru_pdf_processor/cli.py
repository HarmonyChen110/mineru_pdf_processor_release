"""Command line interface for the Mineru PDF processor."""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path
from typing import List, Optional

from .processor import MineruPDFProcessor


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Upload PDFs to Mineru and download the generated HTML outputs.",
    )
    parser.add_argument("--api-token", help="Mineru API token. Falls back to MINERU_API_TOKEN env var if omitted.")
    parser.add_argument("--base-url", default="https://mineru.net", help="Base URL of the Mineru service.")
    parser.add_argument("--pdf-folder", required=True, help="Directory containing PDF files to upload.")
    parser.add_argument("--output-folder", required=True, help="Directory to store the generated HTML and assets.")
    parser.add_argument("--language", default="ch", help="Language hint passed to the Mineru API.")
    parser.add_argument(
        "--extra-format",
        dest="extra_formats",
        action="append",
        default=None,
        help="Additional output formats (repeat flag to supply multiple). Defaults to only html.",
    )
    parser.add_argument("--poll-interval", type=float, default=3.0, help="Polling interval in seconds.")
    parser.add_argument("--request-timeout", type=int, default=30, help="Timeout for metadata requests in seconds.")
    parser.add_argument("--upload-timeout", type=int, default=600, help="Timeout for file uploads in seconds.")
    parser.add_argument("--download-timeout", type=int, default=300, help="Timeout for downloads in seconds.")
    parser.add_argument("--download-retries", type=int, default=3, help="Retry attempts for downloading result archives.")
    parser.add_argument("--disable-ocr", action="store_true", help="Disable OCR for the uploaded files.")
    parser.add_argument("--no-table", action="store_true", help="Disable table extraction.")
    parser.add_argument("--no-rename-assets", action="store_true", help="Keep original asset filenames.")
    parser.add_argument("--log-level", default="INFO", help="Python logging level (e.g. INFO, DEBUG).")
    return parser


def main(argv: Optional[List[str]] = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    token = args.api_token or os.getenv("MINERU_API_TOKEN")
    if not token:
        parser.error("An API token must be provided via --api-token or MINERU_API_TOKEN environment variable.")

    logging.basicConfig(level=getattr(logging, args.log_level.upper(), logging.INFO))

    extra_formats = args.extra_formats if args.extra_formats is not None else ["html"]

    processor = MineruPDFProcessor(
        api_token=token,
        base_url=args.base_url,
        enable_table=not args.no_table,
        language=args.language,
        extra_formats=extra_formats,
        poll_interval=args.poll_interval,
        request_timeout=args.request_timeout,
        upload_timeout=args.upload_timeout,
        download_timeout=args.download_timeout,
        download_retries=args.download_retries,
        rename_assets=not args.no_rename_assets,
    )

    processor.process_directory(
        pdf_folder=Path(args.pdf_folder),
        output_folder=Path(args.output_folder),
        is_ocr=not args.disable_ocr,
    )


if __name__ == "__main__":
    main()

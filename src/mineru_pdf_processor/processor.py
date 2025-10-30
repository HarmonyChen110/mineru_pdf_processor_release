"""Core logic for interacting with the Mineru PDF extraction service."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import io
import json
import logging
import os
from pathlib import Path
import shutil
import time
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple
import zipfile

import requests


logger = logging.getLogger(__name__)


class MineruAPIError(RuntimeError):
    """Raised when the Mineru API returns an unexpected response."""


class MineruTaskState(str, Enum):
    """Known task states returned by the Mineru API."""

    WAITING = "waiting"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"

    @classmethod
    def from_raw(cls, value: Optional[str]) -> "MineruTaskState":
        try:
            return cls(value or "")
        except ValueError:
            return cls.FAILED if value == "error" else cls.WAITING


@dataclass
class MineruFile:
    """Describes a file that will be uploaded for extraction."""

    name: str
    is_ocr: bool = True

    def to_payload(self) -> Dict[str, object]:
        return {"name": self.name, "is_ocr": self.is_ocr}


class MineruPDFProcessor:
    """High-level client that uploads PDFs to Mineru and downloads HTML outputs."""

    def __init__(
        self,
        api_token: str,
        *,
        base_url: str = "https://mineru.net",
        session: Optional[requests.Session] = None,
        enable_table: bool = True,
        language: str = "ch",
        extra_formats: Optional[Sequence[str]] = ("html",),
        poll_interval: float = 3.0,
        request_timeout: int = 30,
        upload_timeout: int = 600,
        download_timeout: int = 300,
        download_retries: int = 3,
        rename_assets: bool = True,
    ) -> None:
        if not api_token or api_token.strip() == "在此处粘贴您从官网申请的API_TOKEN":
            raise ValueError("A valid Mineru API token must be provided.")

        self.api_token = api_token.strip()
        self.base_url = base_url.rstrip("/")
        self.session = session or requests.Session()
        self.enable_table = enable_table
        self.language = language
        self.extra_formats = list(extra_formats or [])
        self.poll_interval = poll_interval
        self.request_timeout = request_timeout
        self.upload_timeout = upload_timeout
        self.download_timeout = download_timeout
        self.download_retries = max(1, download_retries)
        self.rename_assets = rename_assets

    # ---------------------------------------------------------------------
    # Public orchestration helpers
    # ---------------------------------------------------------------------
    @staticmethod
    def find_pdf_files(folder: Path, *, is_ocr: bool = True) -> List[MineruFile]:
        """Return a list of PDF files within ``folder`` suitable for upload."""
        folder = Path(folder)
        if not folder.is_dir():
            raise FileNotFoundError(f"Folder does not exist: {folder}")

        pdfs = [
            MineruFile(name=item.name, is_ocr=is_ocr)
            for item in sorted(folder.iterdir())
            if item.is_file() and item.suffix.lower() == ".pdf"
        ]
        return pdfs

    def process_directory(
        self,
        pdf_folder: Path,
        output_folder: Path,
        *,
        is_ocr: bool = True,
        on_progress: Optional[Callable[[str, MineruTaskState], None]] = None,
    ) -> None:
        """Upload every PDF in ``pdf_folder`` and download the generated HTML.

        Parameters
        ----------
        pdf_folder:
            Directory that contains the PDF files to upload.
        output_folder:
            Directory that will receive the generated HTML and asset folders.
        is_ocr:
            Whether OCR should be enabled for every file discovered in ``pdf_folder``.
        on_progress:
            Optional callback invoked as ``on_progress(filename, state)`` every polling cycle.
        """
        pdf_folder = Path(pdf_folder)
        output_folder = Path(output_folder)
        output_folder.mkdir(parents=True, exist_ok=True)
        pdf_folder.mkdir(parents=True, exist_ok=True)

        files = self.find_pdf_files(pdf_folder, is_ocr=is_ocr)
        if not files:
            logger.info("No PDF files discovered in %s", pdf_folder)
            return

        batch_id, upload_urls = self.request_upload_urls(files)
        self.upload_files(upload_urls, files, pdf_folder)
        self.wait_for_results(batch_id, output_folder, on_progress=on_progress)

    # ---------------------------------------------------------------------
    # HTTP helpers
    # ---------------------------------------------------------------------
    def request_upload_urls(self, files: Sequence[MineruFile]) -> Tuple[str, List[str]]:
        """Request upload URLs for the provided files."""
        payload = {
            "enable_table": self.enable_table,
            "language": self.language,
            "extra_formats": self.extra_formats,
            "files": [file.to_payload() for file in files],
        }
        url = f"{self.base_url}/api/v4/file-urls/batch"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_token}",
        }

        logger.debug("Requesting upload URLs for %d files", len(files))
        response = self.session.post(
            url,
            headers=headers,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            timeout=self.request_timeout,
        )
        response.raise_for_status()
        data = response.json()
        if data.get("code") != 0:
            raise MineruAPIError(f"Mineru API error: {data.get('msg')} (code={data.get('code')})")

        batch_id = data.get("data", {}).get("batch_id")
        file_urls = data.get("data", {}).get("file_urls")
        if not batch_id or not file_urls:
            raise MineruAPIError("Mineru API response is missing batch_id or file_urls")

        return batch_id, list(file_urls)

    def upload_files(
        self,
        file_urls: Sequence[str],
        files: Sequence[MineruFile],
        pdf_folder: Path,
    ) -> None:
        """Upload the PDFs to the presigned URLs provided by Mineru."""
        if len(file_urls) != len(files):
            raise ValueError("Number of upload URLs does not match number of files")

        for upload_url, file in zip(file_urls, files):
            local_path = Path(pdf_folder) / file.name
            if not local_path.is_file():
                raise FileNotFoundError(f"PDF file not found: {local_path}")

            logger.info("Uploading %s", local_path)
            with local_path.open("rb") as stream:
                response = self.session.put(
                    upload_url,
                    data=stream,
                    timeout=self.upload_timeout,
                )
            response.raise_for_status()

    def wait_for_results(
        self,
        batch_id: str,
        output_folder: Path,
        *,
        on_progress: Optional[Callable[[str, MineruTaskState], None]] = None,
    ) -> None:
        """Poll the API until every file in the batch is processed."""
        status_endpoint = f"{self.base_url}/api/v4/extract-results/batch/{batch_id}"
        headers = {"Authorization": f"Bearer {self.api_token}"}
        processed: Dict[str, MineruTaskState] = {}

        while True:
            response = self.session.get(status_endpoint, headers=headers, timeout=self.request_timeout)
            response.raise_for_status()
            payload = response.json()
            if payload.get("code") != 0:
                logger.warning("Mineru API returned an error while polling: %s", payload.get("msg"))
                time.sleep(self.poll_interval)
                continue

            extract_results = payload.get("data", {}).get("extract_result", []) or []
            for task in extract_results:
                file_name = task.get("file_name")
                if not file_name:
                    continue

                state = MineruTaskState.from_raw(task.get("state"))
                if on_progress:
                    on_progress(file_name, state)

                if processed.get(file_name) == state:
                    continue

                if state is MineruTaskState.DONE:
                    zip_url = task.get("full_zip_url")
                    if not zip_url:
                        logger.warning("Task %s is done but no download URL was provided", file_name)
                    else:
                        self._download_and_process_zip(zip_url, output_folder, file_name)
                    processed[file_name] = state
                elif state is MineruTaskState.FAILED:
                    err_msg = task.get("err_msg", "Unknown error")
                    logger.error("Task %s failed: %s", file_name, err_msg)
                    processed[file_name] = state
                else:
                    processed[file_name] = state

            if extract_results and all(state in {MineruTaskState.DONE, MineruTaskState.FAILED} for state in processed.values()):
                break

            logger.debug("Waiting %.1f seconds before next polling cycle", self.poll_interval)
            time.sleep(self.poll_interval)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _download_and_process_zip(self, zip_url: str, output_folder: Path, original_pdf_name: str) -> None:
        logger.info("Downloading results for %s", original_pdf_name)
        response = self._get_with_retry(zip_url, timeout=self.download_timeout, total_attempts=self.download_retries)

        zip_buffer = io.BytesIO(response.content)
        pdf_base = Path(original_pdf_name).stem
        temp_dir = Path(output_folder) / f"__mineru_tmp_{pdf_base}"
        if temp_dir.exists():
            shutil.rmtree(temp_dir)
        temp_dir.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(zip_buffer) as archive:
            archive.extractall(temp_dir)

        html_path: Optional[Path] = None
        asset_folders: List[Path] = []
        for root, dirs, files in os.walk(temp_dir):
            root_path = Path(root)
            for file_name in files:
                if file_name.lower().endswith(".html"):
                    html_path = root_path / file_name
            for folder in dirs:
                if folder.lower() in {"figure", "images", "assets"}:
                    asset_folders.append(root_path / folder)

        if not html_path or not html_path.is_file():
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise MineruAPIError(f"No HTML file found for {original_pdf_name}")

        rename_map: Dict[str, str] = {}
        if self.rename_assets:
            for asset_folder in asset_folders:
                self._rename_assets(asset_folder, pdf_base, rename_map)

        if rename_map:
            html_path.write_text(self._replace_asset_references(html_path.read_text(encoding="utf-8"), rename_map), encoding="utf-8")

        final_html = Path(output_folder) / f"{pdf_base}.html"
        shutil.move(str(html_path), final_html)
        logger.info("Saved HTML to %s", final_html)

        for asset_folder in asset_folders:
            target_folder = Path(output_folder) / asset_folder.name
            if target_folder.exists():
                shutil.copytree(asset_folder, target_folder, dirs_exist_ok=True)
                shutil.rmtree(asset_folder)
            else:
                shutil.move(str(asset_folder), target_folder)
            logger.debug("Moved asset folder %s", target_folder)

        shutil.rmtree(temp_dir, ignore_errors=True)

    def _get_with_retry(self, url: str, *, timeout: int, total_attempts: int) -> requests.Response:
        last_error: Optional[requests.exceptions.RequestException] = None
        backoff = max(1.0, self.poll_interval)
        for attempt in range(1, total_attempts + 1):
            try:
                response = self.session.get(url, timeout=timeout)
                response.raise_for_status()
                return response
            except requests.exceptions.RequestException as exc:
                last_error = exc
                logger.warning(
                    "Download attempt %d/%d failed for %s: %s",
                    attempt,
                    total_attempts,
                    url,
                    exc,
                )
                if attempt < total_attempts:
                    time.sleep(backoff)
                    backoff = min(backoff * 2, 60.0)

        if last_error is not None:
            raise last_error
        raise MineruAPIError(f"Failed to download {url} after {total_attempts} attempts")

    def _rename_assets(self, asset_folder: Path, prefix: str, rename_map: Dict[str, str]) -> None:
        image_files = sorted(path for path in asset_folder.iterdir() if path.is_file())
        counter = 1
        for image_path in image_files:
            if image_path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".svg"}:
                continue
            new_name = f"{prefix}_{counter}{image_path.suffix.lower()}"
            counter += 1
            new_path = image_path.with_name(new_name)
            image_path.rename(new_path)
            old_relative = f"{asset_folder.name}/{image_path.name}"
            new_relative = f"{asset_folder.name}/{new_name}"
            rename_map[old_relative] = new_relative

    @staticmethod
    def _replace_asset_references(html: str, rename_map: Dict[str, str]) -> str:
        for old, new in rename_map.items():
            html = html.replace(f'"{old}"', f'"{new}"').replace(f"'{old}'", f"'{new}'")
        return html

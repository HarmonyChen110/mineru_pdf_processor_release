"""Entry point for ``python -m mineru_pdf_processor``."""

from .cli import main

__all__ = ["main"]

if __name__ == "__main__":  # pragma: no cover
    main()

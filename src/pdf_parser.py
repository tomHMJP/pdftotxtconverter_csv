"""
PDF Parser for medical case reports.

Uses pdfminer.six as primary extractor for better text quality,
with fallback options for problematic PDFs.

Handles:
- Multi-column layout detection and merging
- Header/footer removal
- Text block extraction with coordinates
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
from typing import Optional

from pdfminer.high_level import extract_text_to_fp
from pdfminer.layout import LAParams


@dataclass
class TextBlock:
    """Represents a text block with its position."""
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    page_num: int

    @property
    def center_x(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def center_y(self) -> float:
        return (self.y0 + self.y1) / 2


@dataclass
class PageLayout:
    """Detected page layout information."""
    width: float
    height: float
    num_columns: int
    column_boundary: Optional[float]  # X coordinate separating columns
    header_boundary: float  # Y coordinate below which is content
    footer_boundary: float  # Y coordinate above which is content


class PDFParser:
    """Parse PDF documents with intelligent layout handling."""

    # Patterns for header/footer detection
    PAGE_NUMBER_PATTERNS = [
        r"^\d+$",  # Just a number
        r"^Page\s+\d+",  # Page X
        r"^\d+\s+of\s+\d+",  # X of Y
        r"^-\s*\d+\s*-$",  # - X -
    ]

    # Common header/footer text patterns
    HEADER_FOOTER_PATTERNS = [
        r"©\s*\d{4}",  # Copyright
        r"doi:\s*10\.",  # DOI
        r"ISSN\s*[\d-]+",  # ISSN
        r"www\..+\.(com|org|net)",  # URLs
        r"All rights reserved",
        r"Open Access",
    ]

    def __init__(
        self,
        header_margin_ratio: float = 0.08,
        footer_margin_ratio: float = 0.08,
        column_gap_threshold: float = 20.0,
    ):
        """
        Initialize the PDF parser.

        Args:
            header_margin_ratio: Fraction of page height to consider as header area
            footer_margin_ratio: Fraction of page height to consider as footer area
            column_gap_threshold: Minimum gap (in points) to detect column separation
        """
        self.header_margin_ratio = header_margin_ratio
        self.footer_margin_ratio = footer_margin_ratio
        self.column_gap_threshold = column_gap_threshold

    def parse(self, pdf_path: str | Path) -> str:
        """
        Parse a PDF file and return cleaned, continuous text.

        Uses pdfminer.six as primary extractor for best quality.
        Falls back to column-aware PyMuPDF extraction if interleaving
        from multi-column layout is detected.

        Args:
            pdf_path: Path to the PDF file

        Returns:
            Extracted text with proper reading order
        """
        pdf_path = Path(pdf_path)
        if not pdf_path.exists():
            raise FileNotFoundError(f"PDF file not found: {pdf_path}")

        # Try pdfminer.six first (best quality for most PDFs)
        text = self._extract_with_pdfminer(pdf_path)

        # Check if extraction was successful
        if text and len(text.strip()) > 100:
            text = self._clean_extracted_text(text)
            # Detect column interleaving and retry with column-aware extraction
            if self._has_column_interleaving(pdf_path):
                col_text = self._extract_with_pymupdf_columns(pdf_path)
                if col_text and len(col_text.strip()) > 100:
                    col_text = self._clean_extracted_text(col_text)
                    return col_text
            return text

        # Fallback to pdftext if pdfminer fails
        text = self._extract_with_pdftext(pdf_path)
        if text and len(text.strip()) > 100:
            text = self._clean_extracted_text(text)
            return text

        # Last resort: PyMuPDF
        text = self._extract_with_pymupdf(pdf_path)
        text = self._clean_extracted_text(text)
        return text

    def _extract_with_pdfminer(self, pdf_path: Path) -> str:
        """
        Extract text using pdfminer.six.

        pdfminer.six provides the best text extraction quality for most PDFs,
        especially for handling font encoding correctly.
        """
        try:
            output = StringIO()

            # Configure layout analysis parameters for better column handling
            laparams = LAParams(
                line_margin=0.5,  # Group lines with small vertical gaps
                word_margin=0.1,  # Space between words
                char_margin=2.0,  # Characters in same line
                boxes_flow=0.5,  # Balance between reading order and layout
                detect_vertical=False,  # Ignore vertical text
            )

            with open(pdf_path, "rb") as f:
                extract_text_to_fp(
                    f,
                    output,
                    laparams=laparams,
                    output_type="text",
                    codec="utf-8",
                )

            return output.getvalue()
        except Exception as e:
            return ""

    def _extract_with_pdftext(self, pdf_path: Path) -> str:
        """
        Extract text using pdftext library.

        Good for PDFs with complex layouts, as a fallback.
        """
        try:
            from pdftext.extraction import plain_text_output
            return plain_text_output(str(pdf_path))
        except Exception:
            return ""

    def _has_column_interleaving(self, pdf_path: Path) -> bool:
        """
        Detect if a PDF has two-column layout that causes interleaved text.

        Uses PyMuPDF to check if any page has significant numbers of text
        blocks in both left and right halves, indicating two-column layout.
        """
        try:
            import fitz
            doc = fitz.open(str(pdf_path))
            for page in doc:
                blocks = page.get_text('blocks')
                text_blocks = [b for b in blocks if b[6] == 0]
                page_width = page.rect.width
                mid_x = page_width / 2

                left_count = 0
                right_count = 0
                for b in text_blocks:
                    x0, x1 = b[0], b[2]
                    block_width = x1 - x0
                    center_x = (x0 + x1) / 2
                    # Skip full-width blocks
                    if block_width > page_width * 0.6:
                        continue
                    if center_x < mid_x:
                        left_count += 1
                    else:
                        right_count += 1

                # Two-column if both sides have significant blocks
                if left_count >= 5 and right_count >= 5:
                    doc.close()
                    return True
            doc.close()
        except Exception:
            pass
        return False

    def _extract_with_pymupdf_columns(self, pdf_path: Path) -> str:
        """
        Extract text using PyMuPDF with column-aware block sorting.

        For two-column PDFs, extracts text blocks with coordinates,
        separates left and right columns, and reads each column
        top-to-bottom before moving to the next.
        """
        try:
            import fitz
            doc = fitz.open(str(pdf_path))
            full_text_parts = []

            for page in doc:
                blocks = page.get_text('blocks')
                text_blocks = [b for b in blocks if b[6] == 0]

                page_width = page.rect.width
                mid_x = page_width / 2

                left_col = []
                right_col = []
                full_width = []

                for b in text_blocks:
                    x0, y0, x1, y1, text = b[0], b[1], b[2], b[3], b[4]
                    block_width = x1 - x0
                    center_x = (x0 + x1) / 2

                    if block_width > page_width * 0.6:
                        full_width.append((y0, text.strip()))
                    elif center_x < mid_x:
                        left_col.append((y0, text.strip()))
                    else:
                        right_col.append((y0, text.strip()))

                # Sort each group by vertical position
                full_width.sort()
                left_col.sort()
                right_col.sort()

                if left_col and right_col:
                    # Two-column: full-width first, then left column, then right
                    page_text = '\n'.join(t for _, t in full_width)
                    if page_text:
                        page_text += '\n'
                    page_text += '\n'.join(t for _, t in left_col)
                    page_text += '\n'
                    page_text += '\n'.join(t for _, t in right_col)
                else:
                    # Single column: sort all by position
                    all_blocks = full_width + left_col + right_col
                    all_blocks.sort()
                    page_text = '\n'.join(t for _, t in all_blocks)

                full_text_parts.append(page_text)

            doc.close()
            return '\n\n'.join(full_text_parts)
        except Exception:
            return ""

    def _extract_with_pymupdf(self, pdf_path: Path) -> str:
        """
        Extract text using PyMuPDF as last resort.
        """
        try:
            import fitz
            doc = fitz.open(pdf_path)
            text_parts = []

            for page in doc:
                text_parts.append(page.get_text())

            doc.close()
            return "\n\n".join(text_parts)
        except Exception:
            return ""

    def _clean_extracted_text(self, text: str) -> str:
        """
        Clean up extracted text.

        Removes common artifacts and normalizes formatting.
        """
        if not text:
            return ""

        lines = text.split("\n")
        cleaned_lines = []
        prev_line_empty = False

        for line in lines:
            line = line.strip()

            # Skip empty lines (but preserve paragraph breaks)
            if not line:
                if not prev_line_empty:
                    cleaned_lines.append("")
                    prev_line_empty = True
                continue

            prev_line_empty = False

            # Skip header/footer patterns
            if self._is_header_footer(line):
                continue

            # Skip page number lines
            if self._is_page_number(line):
                continue

            cleaned_lines.append(line)

        return "\n".join(cleaned_lines)

    def _is_header_footer(self, line: str) -> bool:
        """Check if a line is a header or footer."""
        for pattern in self.HEADER_FOOTER_PATTERNS:
            if re.search(pattern, line, re.IGNORECASE):
                return True
        return False

    def _is_page_number(self, line: str) -> bool:
        """Check if a line is just a page number."""
        for pattern in self.PAGE_NUMBER_PATTERNS:
            if re.match(pattern, line.strip(), re.IGNORECASE):
                return True
        return False


def extract_text_from_pdf(pdf_path: str | Path) -> str:
    """
    Convenience function to extract text from a PDF.

    Args:
        pdf_path: Path to the PDF file

    Returns:
        Extracted and cleaned text
    """
    parser = PDFParser()
    return parser.parse(pdf_path)

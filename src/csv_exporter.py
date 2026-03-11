"""
CSV Exporter for extracted case report data.

Exports structured data to human-readable CSV format with:
- Summary columns for quick scanning
- Full text columns for detailed analysis
- Proper handling of multi-value fields
"""

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .extractor import ExtractedData


@dataclass
class ExportConfig:
    """Configuration for CSV export."""
    summary_max_length: int = 500  # Max chars for summary columns
    delimiter: str = ","
    quoting: int = csv.QUOTE_ALL
    include_full_text: bool = True
    include_raw_json: bool = False


class CSVExporter:
    """Export extracted case report data to CSV."""

    # Column definitions
    COLUMNS = [
        # Metadata
        ("file_name", "Source file name"),
        ("processing_status", "Processing status (success/error)"),
        ("error_message", "Error message if processing failed"),

        # Bibliographic
        ("title", "Article title"),
        ("authors", "Authors (semicolon-separated)"),
        ("journal", "Journal name"),
        ("year", "Publication year"),
        ("volume", "Volume number"),
        ("issue", "Issue number"),
        ("pages", "Page range"),
        ("doi", "DOI"),
        ("pmid", "PubMed ID"),

        # Content summaries (for quick scanning)
        ("abstract_summary", "Abstract (first 500 chars)"),
        ("case_summary", "Case presentation (first 500 chars)"),
        ("discussion_summary", "Discussion (first 500 chars)"),

        # Diagnoses
        ("interim_diagnoses_count", "Number of interim diagnoses"),
        ("interim_diagnoses", "Interim diagnoses (JSON array)"),
        ("final_diagnosis", "Final diagnosis"),
        ("confirmation_method", "How final diagnosis was confirmed"),

        # Full text columns
        ("abstract_full", "Full abstract"),
        ("case_full", "Full case presentation"),
        ("discussion_full", "Full discussion"),
    ]

    def __init__(self, config: Optional[ExportConfig] = None):
        """
        Initialize the CSV exporter.

        Args:
            config: Export configuration options
        """
        self.config = config or ExportConfig()

    def export(
        self,
        data: list[tuple[str, ExtractedData]],
        output_path: str | Path,
    ) -> None:
        """
        Export extracted data to CSV.

        Args:
            data: List of (filename, ExtractedData) tuples
            output_path: Path to output CSV file
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Determine columns to include
        columns = self._get_columns()

        with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=[col[0] for col in columns],
                delimiter=self.config.delimiter,
                quoting=self.config.quoting,
            )

            # Write header
            writer.writeheader()

            # Write data rows
            for filename, extracted in data:
                row = self._format_row(filename, extracted)
                writer.writerow(row)

    def _get_columns(self) -> list[tuple[str, str]]:
        """Get columns to include based on config."""
        columns = []
        for col_name, col_desc in self.COLUMNS:
            # Skip full text columns if not configured
            if col_name.endswith("_full") and not self.config.include_full_text:
                continue
            columns.append((col_name, col_desc))

        return columns

    def _format_row(self, filename: str, data: ExtractedData) -> dict:
        """Format a single row of data."""
        bib = data.bibliographic_info

        # Format authors
        authors = "; ".join(bib.authors) if bib.authors else ""

        # Format interim diagnoses
        interim_diag_list = []
        for diag in data.interim_diagnoses:
            diag_entry = {"diagnosis": diag.diagnosis}
            if diag.basis:
                diag_entry["basis"] = diag.basis
            if diag.timing:
                diag_entry["timing"] = diag.timing
            interim_diag_list.append(diag_entry)

        interim_diagnoses_json = json.dumps(interim_diag_list, ensure_ascii=False) if interim_diag_list else ""

        # Build row
        row = {
            # Metadata
            "file_name": filename,
            "processing_status": "error" if data.error else "success",
            "error_message": data.error or "",

            # Bibliographic
            "title": data.title or "",
            "authors": authors,
            "journal": bib.journal or "",
            "year": bib.year or "",
            "volume": bib.volume or "",
            "issue": bib.issue or "",
            "pages": bib.pages or "",
            "doi": bib.doi or "",
            "pmid": bib.pmid or "",

            # Summaries
            "abstract_summary": self._truncate(data.abstract),
            "case_summary": self._truncate(data.case_presentation),
            "discussion_summary": self._truncate(data.discussion),

            # Diagnoses
            "interim_diagnoses_count": len(data.interim_diagnoses),
            "interim_diagnoses": interim_diagnoses_json,
            "final_diagnosis": data.final_diagnosis.diagnosis if data.final_diagnosis else "",
            "confirmation_method": data.final_diagnosis.confirmation_method if data.final_diagnosis else "",
        }

        # Full text columns (also cleaned for CSV)
        if self.config.include_full_text:
            row.update({
                "abstract_full": self._clean_for_csv(data.abstract),
                "case_full": self._clean_for_csv(data.case_presentation),
                "discussion_full": self._clean_for_csv(data.discussion),
            })

        return row

    def _clean_for_csv(self, text: Optional[str]) -> str:
        """
        Clean text for CSV export by removing unnecessary whitespace.

        Args:
            text: Text to clean

        Returns:
            Cleaned text suitable for CSV
        """
        if not text:
            return ""

        import re

        # Replace multiple newlines with single space (CSV is single-line per cell ideally)
        text = re.sub(r"\n+", " ", text)

        # Replace multiple spaces with single space
        text = re.sub(r"[ \t]+", " ", text)

        # Remove leading/trailing whitespace
        text = text.strip()

        return text

    def _truncate(self, text: Optional[str]) -> str:
        """Truncate text to summary length."""
        if not text:
            return ""

        # Clean text first
        text = self._clean_for_csv(text)

        if len(text) <= self.config.summary_max_length:
            return text

        # Truncate at word boundary
        truncated = text[:self.config.summary_max_length]
        last_space = truncated.rfind(" ")
        if last_space > self.config.summary_max_length * 0.8:
            truncated = truncated[:last_space]

        return truncated + "..."


class CSVReader:
    """Read back exported CSV data."""

    def read(self, csv_path: str | Path) -> list[dict]:
        """
        Read CSV file back into list of dictionaries.

        Args:
            csv_path: Path to CSV file

        Returns:
            List of row dictionaries
        """
        csv_path = Path(csv_path)
        if not csv_path.exists():
            raise FileNotFoundError(f"CSV file not found: {csv_path}")

        with open(csv_path, "r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            return list(reader)


def export_to_csv(
    data: list[tuple[str, ExtractedData]],
    output_path: str | Path,
    config: Optional[ExportConfig] = None,
) -> None:
    """
    Convenience function to export data to CSV.

    Args:
        data: List of (filename, ExtractedData) tuples
        output_path: Path to output CSV file
        config: Export configuration options
    """
    exporter = CSVExporter(config)
    exporter.export(data, output_path)

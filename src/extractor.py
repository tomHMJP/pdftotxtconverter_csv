"""
Information Extractor using Claude API.

Extracts structured information from medical case reports using
Claude's language understanding capabilities.
"""

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from anthropic import Anthropic


@dataclass
class BibliographicInfo:
    """Bibliographic information for a case report."""
    authors: list[str] = field(default_factory=list)
    journal: Optional[str] = None
    year: Optional[str] = None
    volume: Optional[str] = None
    issue: Optional[str] = None
    pages: Optional[str] = None
    doi: Optional[str] = None
    pmid: Optional[str] = None


@dataclass
class InterimDiagnosis:
    """An interim/working diagnosis during the case."""
    diagnosis: str
    basis: Optional[str] = None
    timing: Optional[str] = None


@dataclass
class FinalDiagnosis:
    """The final/confirmed diagnosis."""
    diagnosis: str
    confirmation_method: Optional[str] = None


@dataclass
class ExtractedData:
    """Complete extracted data from a case report."""
    bibliographic_info: BibliographicInfo
    title: Optional[str] = None
    abstract: Optional[str] = None
    case_presentation: Optional[str] = None
    interim_diagnoses: list[InterimDiagnosis] = field(default_factory=list)
    final_diagnosis: Optional[FinalDiagnosis] = None
    discussion: Optional[str] = None
    raw_response: Optional[dict] = None
    error: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "bibliographic_info": {
                "authors": self.bibliographic_info.authors,
                "journal": self.bibliographic_info.journal,
                "year": self.bibliographic_info.year,
                "volume": self.bibliographic_info.volume,
                "issue": self.bibliographic_info.issue,
                "pages": self.bibliographic_info.pages,
                "doi": self.bibliographic_info.doi,
            },
            "title": self.title,
            "abstract": self.abstract,
            "case_presentation": self.case_presentation,
            "interim_diagnoses": [
                {"diagnosis": d.diagnosis, "basis": d.basis, "timing": d.timing}
                for d in self.interim_diagnoses
            ],
            "final_diagnosis": {
                "diagnosis": self.final_diagnosis.diagnosis,
                "confirmation_method": self.final_diagnosis.confirmation_method,
            } if self.final_diagnosis else None,
            "discussion": self.discussion,
            "error": self.error,
        }


class CaseReportExtractor:
    """Extract structured information from medical case reports using Claude API."""

    DEFAULT_MODEL = "claude-sonnet-4-20250514"

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = DEFAULT_MODEL,
        prompt_path: Optional[str | Path] = None,
    ):
        """
        Initialize the extractor.

        Args:
            api_key: Anthropic API key. If None, uses ANTHROPIC_API_KEY env var.
            model: Claude model to use.
            prompt_path: Path to the extraction prompt file.
        """
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not self.api_key:
            raise ValueError(
                "Anthropic API key required. Set ANTHROPIC_API_KEY environment variable "
                "or pass api_key parameter."
            )

        self.client = Anthropic(api_key=self.api_key)
        self.model = model
        self.system_prompt = self._load_prompt(prompt_path)

    def _load_prompt(self, prompt_path: Optional[str | Path]) -> str:
        """Load the extraction prompt."""
        if prompt_path:
            path = Path(prompt_path)
            if path.exists():
                return path.read_text(encoding="utf-8")

        # Try default location
        default_path = Path(__file__).parent.parent / "prompts" / "extraction_prompt.md"
        if default_path.exists():
            return default_path.read_text(encoding="utf-8")

        # Fallback to minimal prompt
        return """Extract structured information from the medical case report.
Return a JSON object with: bibliographic_info, title, abstract, case_presentation,
interim_diagnoses, final_diagnosis, and discussion."""

    def extract(self, text: str) -> ExtractedData:
        """
        Extract structured information from case report text.

        Args:
            text: The full text of the case report

        Returns:
            ExtractedData object with all extracted information
        """
        try:
            # Call Claude API
            response = self.client.messages.create(
                model=self.model,
                max_tokens=8192,
                system=self.system_prompt,
                messages=[
                    {
                        "role": "user",
                        "content": f"Extract information from this medical case report:\n\n{text}"
                    }
                ]
            )

            # Parse response
            response_text = response.content[0].text
            extracted = self._parse_response(response_text)

            return extracted

        except Exception as e:
            return ExtractedData(
                bibliographic_info=BibliographicInfo(),
                error=str(e)
            )

    def _parse_response(self, response_text: str) -> ExtractedData:
        """Parse Claude's response into structured data."""
        # Extract JSON from response
        json_data = self._extract_json(response_text)

        if not json_data:
            return ExtractedData(
                bibliographic_info=BibliographicInfo(),
                error="Failed to parse JSON from response",
                raw_response={"text": response_text}
            )

        # Build ExtractedData from JSON
        bib_info = json_data.get("bibliographic_info", {})
        bibliographic = BibliographicInfo(
            authors=bib_info.get("authors", []) or [],
            journal=bib_info.get("journal"),
            year=bib_info.get("year"),
            volume=bib_info.get("volume"),
            issue=bib_info.get("issue"),
            pages=bib_info.get("pages"),
            doi=bib_info.get("doi"),
        )

        # Parse interim diagnoses
        interim_diagnoses = []
        for diag in json_data.get("interim_diagnoses", []) or []:
            if isinstance(diag, dict) and diag.get("diagnosis"):
                interim_diagnoses.append(InterimDiagnosis(
                    diagnosis=diag["diagnosis"],
                    basis=diag.get("basis"),
                    timing=diag.get("timing"),
                ))

        # Parse final diagnosis
        final_diag = json_data.get("final_diagnosis")
        final_diagnosis = None
        if final_diag and isinstance(final_diag, dict) and final_diag.get("diagnosis"):
            final_diagnosis = FinalDiagnosis(
                diagnosis=final_diag["diagnosis"],
                confirmation_method=final_diag.get("confirmation_method"),
            )

        return ExtractedData(
            bibliographic_info=bibliographic,
            title=json_data.get("title"),
            abstract=json_data.get("abstract"),
            case_presentation=json_data.get("case_presentation"),
            interim_diagnoses=interim_diagnoses,
            final_diagnosis=final_diagnosis,
            discussion=json_data.get("discussion"),
            raw_response=json_data,
        )

    def _extract_json(self, text: str) -> Optional[dict]:
        """Extract JSON object from text that may contain other content."""
        # Try to find JSON in code block
        code_block_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
        if code_block_match:
            try:
                return json.loads(code_block_match.group(1))
            except json.JSONDecodeError:
                pass

        # Try to find raw JSON object
        json_match = re.search(r"\{.*\}", text, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group(0))
            except json.JSONDecodeError:
                pass

        # Try parsing entire text as JSON
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        return None


def extract_case_report(
    text: str,
    api_key: Optional[str] = None,
    model: str = CaseReportExtractor.DEFAULT_MODEL,
) -> ExtractedData:
    """
    Convenience function to extract information from a case report.

    Args:
        text: The full text of the case report
        api_key: Anthropic API key (uses env var if not provided)
        model: Claude model to use

    Returns:
        ExtractedData object with all extracted information
    """
    extractor = CaseReportExtractor(api_key=api_key, model=model)
    return extractor.extract(text)

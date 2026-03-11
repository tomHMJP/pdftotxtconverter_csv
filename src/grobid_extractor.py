"""
GROBID-based PDF Extractor for medical case reports.

Uses GROBID server to convert PDF to TEI XML, then extracts:
- Bibliographic information (title, authors, journal, year, DOI, etc.)
- Abstract
- Sections (Introduction, Case Presentation, Discussion)

GROBID provides much more accurate extraction than pattern matching,
especially for multi-column layouts and complex PDF structures.
"""

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import requests
from lxml import etree

from .extractor import (
    BibliographicInfo,
    ExtractedData,
    FinalDiagnosis,
    InterimDiagnosis,
)
from .diagnosis_patterns import DiagnosisDetector


TEI_NS = {"tei": "http://www.tei-c.org/ns/1.0"}


@dataclass
class GROBIDConfig:
    """Configuration for GROBID extractor."""
    grobid_url: str = "http://localhost:8070"
    timeout: int = 180
    enable_ocr: bool = False
    ocr_cache_dir: str = "_ocr_cache"


class GROBIDExtractor:
    """
    Extract information from medical case reports using GROBID.

    GROBID converts PDF to TEI XML with structured sections,
    providing much better extraction than raw text parsing.
    """

    # Section name mappings for case reports
    SECTION_MAPPINGS = {
        "introduction": [
            "introduction", "background", "intro"
        ],
        "case_presentation": [
            "case presentation", "case report", "case description", "case",
            "case summary", "case history", "clinical presentation", "patient",
            "clinical case", "case study"
        ],
        "discussion": [
            "discussion", "conclusion", "conclusions", "comment", "commentary"
        ],
        "abstract": [
            "abstract", "summary", "synopsis"
        ],
    }

    def __init__(
        self,
        config: Optional[GROBIDConfig] = None,
        diagnosis_config_path: Optional[str | Path] = None,
    ):
        """
        Initialize the GROBID extractor.

        Args:
            config: GROBID configuration
            diagnosis_config_path: Path to diagnosis terms YAML config
        """
        self.config = config or GROBIDConfig()
        self.diagnosis_detector = DiagnosisDetector(diagnosis_config_path)

    def extract(self, pdf_path: str | Path) -> ExtractedData:
        """
        Extract structured information from a PDF using GROBID.

        Args:
            pdf_path: Path to the PDF file

        Returns:
            ExtractedData object with all extracted information
        """
        pdf_path = Path(pdf_path)

        try:
            # Step 1: OCR if needed
            src_pdf = self._ocr_if_needed(pdf_path) if self.config.enable_ocr else pdf_path

            # Step 2: Call GROBID API
            tei_xml = self._call_grobid(src_pdf)

            # Step 3: Parse TEI XML
            tree = etree.fromstring(tei_xml.encode("utf-8", errors="ignore"))

            # Step 4: Extract bibliographic info
            bib_info = self._extract_biblio(tree)

            # Step 5: Extract title (from header or body)
            title = self._extract_title(tree)

            # Step 6: Extract abstract
            abstract = self._extract_abstract(tree)

            # Step 7: Extract sections
            sections = self._extract_sections(tree)

            # Step 8: Clean up text
            abstract = self._clean_text(abstract)
            case_presentation = self._clean_text(sections.get("case_presentation", ""))
            discussion = self._clean_text(sections.get("discussion", ""))

            # Step 9: Detect diagnoses from case presentation text
            full_text = f"{abstract}\n\n{case_presentation}\n\n{discussion}"
            diagnosis_matches = self.diagnosis_detector.detect_diagnoses(full_text)

            # Separate interim and final diagnoses
            interim_diagnoses = self._process_interim_diagnoses(diagnosis_matches)
            final_diagnosis = self._process_final_diagnosis(diagnosis_matches)

            return ExtractedData(
                bibliographic_info=bib_info,
                title=title,
                abstract=abstract if abstract else None,
                case_presentation=case_presentation if case_presentation else None,
                interim_diagnoses=interim_diagnoses,
                final_diagnosis=final_diagnosis,
                discussion=discussion if discussion else None,
            )

        except Exception as e:
            return ExtractedData(
                bibliographic_info=BibliographicInfo(),
                error=f"GROBID extraction error: {str(e)}"
            )

    def extract_from_text(self, text: str) -> ExtractedData:
        """
        For compatibility with local extractor interface.
        Note: GROBID works with PDFs directly, not text.
        This method is a fallback that uses the local extractor logic.
        """
        # Import here to avoid circular dependency
        from .local_extractor import LocalExtractor
        local = LocalExtractor()
        return local.extract(text)

    def _ocr_if_needed(self, pdf_path: Path) -> Path:
        """
        Run OCRmyPDF if the PDF lacks text layer.

        Args:
            pdf_path: Path to the PDF file

        Returns:
            Path to the OCR'd PDF (or original if OCR not needed)
        """
        if self._pdf_has_text(pdf_path):
            return pdf_path

        ocr_dir = Path(self.config.ocr_cache_dir)
        ocr_dir.mkdir(parents=True, exist_ok=True)
        out_pdf = ocr_dir / (pdf_path.stem + ".ocr.pdf")

        cmd = ["ocrmypdf", "--skip-text", "--deskew", str(pdf_path), str(out_pdf)]
        try:
            subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            return out_pdf if out_pdf.exists() else pdf_path
        except Exception:
            return pdf_path

    def _pdf_has_text(self, pdf_path: Path, max_pages: int = 2) -> bool:
        """Check if PDF has extractable text in first few pages."""
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(pdf_path))
            for page in reader.pages[:max_pages]:
                txt = page.extract_text() or ""
                if txt.strip():
                    return True
        except Exception:
            pass
        return False

    def _call_grobid(self, pdf_path: Path) -> str:
        """
        Call GROBID processFulltextDocument API.

        Args:
            pdf_path: Path to the PDF file

        Returns:
            TEI XML string
        """
        endpoint = self.config.grobid_url.rstrip("/") + "/api/processFulltextDocument"

        with pdf_path.open("rb") as f:
            files = {"input": (pdf_path.name, f, "application/pdf")}
            response = requests.post(
                endpoint,
                files=files,
                timeout=self.config.timeout,
            )

        response.raise_for_status()
        return response.text

    def _norm_space(self, s: str) -> str:
        """Normalize whitespace in text."""
        return re.sub(r"\s+", " ", s or "").strip()

    def _join_paragraph_text(self, nodes) -> str:
        """Join text from multiple paragraph nodes."""
        parts = []
        for n in nodes:
            txt = "".join(n.itertext())
            txt = self._norm_space(txt)
            if txt:
                parts.append(txt)
        return "\n".join(parts).strip()

    def _tei_first_text(self, tree, xpath: str) -> str:
        """Extract first text from XPath match."""
        node = tree.find(xpath, namespaces=TEI_NS)
        if node is None:
            return ""
        return self._norm_space("".join(node.itertext()))

    def _extract_biblio(self, tree) -> BibliographicInfo:
        """Extract bibliographic information from TEI header."""
        # DOI and PMID
        doi = ""
        pmid = ""
        idnos = tree.findall(".//tei:teiHeader//tei:sourceDesc//tei:idno", namespaces=TEI_NS)
        for x in idnos:
            t = (x.get("type") or "").lower()
            v = self._norm_space("".join(x.itertext()))
            if t == "doi" and not doi:
                doi = v
            if t in {"pmid", "pubmed"} and not pmid:
                pmid = v

        # Authors
        authors = []
        author_nodes = tree.findall(
            ".//tei:teiHeader//tei:sourceDesc//tei:biblStruct//tei:analytic//tei:author",
            namespaces=TEI_NS
        )
        for auth in author_nodes:
            forename = self._tei_first_text(auth, ".//tei:persName/tei:forename")
            surname = self._tei_first_text(auth, ".//tei:persName/tei:surname")
            if forename and surname:
                authors.append(f"{forename} {surname}")
            elif surname:
                authors.append(surname)

        # Journal info
        journal = self._tei_first_text(
            tree, ".//tei:teiHeader//tei:sourceDesc//tei:monogr//tei:title"
        )
        year = self._tei_first_text(
            tree, ".//tei:teiHeader//tei:sourceDesc//tei:imprint//tei:date"
        )
        # Try to extract just the year if full date
        year_match = re.search(r"\b(19|20)\d{2}\b", year)
        if year_match:
            year = year_match.group(0)

        volume = self._tei_first_text(
            tree, ".//tei:teiHeader//tei:sourceDesc//tei:biblScope[@unit='volume']"
        )
        issue = self._tei_first_text(
            tree, ".//tei:teiHeader//tei:sourceDesc//tei:biblScope[@unit='issue']"
        )
        pages = self._tei_first_text(
            tree, ".//tei:teiHeader//tei:sourceDesc//tei:biblScope[@unit='page']"
        )

        return BibliographicInfo(
            authors=authors,
            journal=journal if journal else None,
            year=year if year else None,
            volume=volume if volume else None,
            issue=issue if issue else None,
            pages=pages if pages else None,
            doi=doi if doi else None,
            pmid=pmid if pmid else None,
        )

    def _extract_title(self, tree) -> Optional[str]:
        """Extract title from TEI header."""
        # Try titleStmt first
        title = self._tei_first_text(tree, ".//tei:teiHeader//tei:titleStmt/tei:title")
        if title:
            return title

        # Try analytic title in biblStruct
        title = self._tei_first_text(
            tree, ".//tei:teiHeader//tei:sourceDesc//tei:biblStruct//tei:analytic//tei:title"
        )
        return title if title else None

    def _extract_abstract(self, tree) -> str:
        """Extract abstract from TEI."""
        # Try profileDesc first
        abs_nodes = tree.findall(".//tei:profileDesc//tei:abstract//tei:p", namespaces=TEI_NS)
        txt = self._join_paragraph_text(abs_nodes)
        if txt:
            return txt

        # Try front matter
        abs_nodes = tree.findall(".//tei:text//tei:front//tei:abstract//tei:p", namespaces=TEI_NS)
        return self._join_paragraph_text(abs_nodes)

    def _classify_section(self, heading: str) -> str:
        """Classify section heading into canonical category."""
        h = (heading or "").strip().lower()
        h = re.sub(r"[^a-z0-9\s]", " ", h)
        h = re.sub(r"\s+", " ", h).strip()

        for category, keywords in self.SECTION_MAPPINGS.items():
            for kw in keywords:
                if h == kw or h.startswith(kw):
                    return category

        return "other"

    def _extract_sections(self, tree) -> dict:
        """Extract body sections from TEI."""
        buckets = {
            "introduction": [],
            "case_presentation": [],
            "discussion": [],
            "other": [],
        }

        divs = tree.findall(".//tei:text//tei:body//tei:div", namespaces=TEI_NS)
        for div in divs:
            head = div.find("tei:head", namespaces=TEI_NS)
            head_txt = self._norm_space("".join(head.itertext())) if head is not None else ""
            category = self._classify_section(head_txt)

            ps = div.findall(".//tei:p", namespaces=TEI_NS)
            body_txt = self._join_paragraph_text(ps)

            if body_txt:
                if head_txt:
                    buckets[category].append(f"{head_txt}\n{body_txt}")
                else:
                    buckets[category].append(body_txt)

        return {k: "\n\n".join(v).strip() for k, v in buckets.items()}

    def _clean_text(self, text: str) -> str:
        """Remove residual headers/footers and clean up text."""
        if not text:
            return ""

        lines = [l.strip() for l in text.splitlines()]
        cleaned = []

        for l in lines:
            if not l:
                cleaned.append("")
                continue

            # Skip page number lines
            if re.fullmatch(r"(page\s*)?\d+(\s*/\s*\d+)?", l.lower()):
                continue

            # Skip common boilerplate
            if re.search(r"(downloaded from|copyright|©|all rights reserved)", l.lower()):
                continue

            cleaned.append(l)

        # Collapse excessive blank lines
        out = "\n".join(cleaned)
        out = re.sub(r"\n{3,}", "\n\n", out).strip()
        return out

    def _process_interim_diagnoses(self, matches) -> list[InterimDiagnosis]:
        """Process diagnosis matches into InterimDiagnosis objects."""
        interim = []
        seen = set()

        for match in matches:
            if match.diagnosis_type == "interim":
                key = match.diagnosis.lower()
                if key not in seen:
                    seen.add(key)
                    interim.append(InterimDiagnosis(
                        diagnosis=match.diagnosis,
                        basis=None,
                        timing=self._extract_timing(match.context),
                    ))

        return interim

    def _process_final_diagnosis(self, matches) -> Optional[FinalDiagnosis]:
        """Process diagnosis matches to find the final diagnosis."""
        final_matches = [m for m in matches if m.diagnosis_type == "final"]

        if not final_matches:
            return None

        best = max(final_matches, key=lambda m: m.confidence)

        return FinalDiagnosis(
            diagnosis=best.diagnosis,
            confirmation_method=best.method,
        )

    def _extract_timing(self, context: str) -> Optional[str]:
        """Extract timing information from context."""
        timing_patterns = [
            (r"(?i)at\s+presentation", "at presentation"),
            (r"(?i)on\s+admission", "on admission"),
            (r"(?i)initially", "initially"),
            (r"(?i)on\s+day\s+(\d+)", "day {}"),
            (r"(?i)after\s+(\d+)\s+days?", "after {} days"),
        ]

        for pattern, template in timing_patterns:
            match = re.search(pattern, context)
            if match:
                if "{}" in template and match.groups():
                    return template.format(match.group(1))
                return template

        return None


def check_grobid_available(grobid_url: str = "http://localhost:8070") -> bool:
    """Check if GROBID server is available."""
    try:
        response = requests.get(f"{grobid_url}/api/isalive", timeout=5)
        return response.status_code == 200
    except Exception:
        return False


def extract_with_grobid(
    pdf_path: str | Path,
    grobid_url: str = "http://localhost:8070",
    enable_ocr: bool = False,
) -> ExtractedData:
    """
    Convenience function to extract information using GROBID.

    Args:
        pdf_path: Path to the PDF file
        grobid_url: GROBID server URL
        enable_ocr: Whether to run OCR on scanned PDFs

    Returns:
        ExtractedData object with all extracted information
    """
    config = GROBIDConfig(grobid_url=grobid_url, enable_ocr=enable_ocr)
    extractor = GROBIDExtractor(config=config)
    return extractor.extract(pdf_path)

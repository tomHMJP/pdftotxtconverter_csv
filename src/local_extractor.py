"""
Local Information Extractor (No API Required).

Extracts structured information from medical case reports using
pattern matching and heuristics - no external API needed.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .diagnosis_patterns import DiagnosisDetector, DiagnosisMatch
from .extractor import (
    BibliographicInfo,
    ExtractedData,
    FinalDiagnosis,
    InterimDiagnosis,
)


class LocalExtractor:
    """Extract information from medical case reports using local pattern matching."""

    # Section header patterns
    SECTION_PATTERNS = {
        "abstract": [
            r"(?i)^\s*(?:ABSTRACT|SUMMARY|SYNOPSIS)\s*$",
            r"(?i)^\s*(?:ABSTRACT|SUMMARY)\s*[:.]?\s*$",
        ],
        "introduction": [
            r"(?i)^\s*(?:INTRODUCTION|BACKGROUND)\s*$",
        ],
        "case_presentation": [
            r"(?i)^\s*(?:CASE\s+(?:REPORT|PRESENTATION|DESCRIPTION|SUMMARY))\s*$",
            r"(?i)^\s*(?:CLINICAL\s+(?:CASE|PRESENTATION))\s*$",
            r"(?i)^\s*(?:PATIENT\s+(?:PRESENTATION|INFORMATION))\s*$",
            r"(?i)^\s*(?:CASE)\s*$",
        ],
        "discussion": [
            r"(?i)^\s*(?:DISCUSSION|CONCLUSIONS?|COMMENT(?:ARY)?)\s*$",
        ],
        "references": [
            r"(?i)^\s*(?:REFERENCES|BIBLIOGRAPHY)\s*$",
        ],
    }

    # Bibliographic patterns
    DOI_PATTERN = re.compile(r"(?:doi[:\s]*|https?://doi\.org/)(10\.\d{4,}/[^\s]+)", re.IGNORECASE)
    YEAR_PATTERN = re.compile(r"\b(?:19|20)\d{2}\b")
    # Multiple author patterns for different formats
    AUTHOR_PATTERNS = [
        # "Firstname Lastname1) | Firstname Lastname2)" format
        re.compile(r"([A-Z][a-z]+\s+[A-Z][a-z]+)\d*\)?(?:\s*\|\s*|\s*,\s*|\s+and\s+)"),
        # "Firstname M. Lastname, ..." format
        re.compile(r"([A-Z][a-z]+(?:\s+[A-Z]\.?)*\s+[A-Z][a-z]+)(?:\s*,|\s+and\s+|\s*;)"),
        # Japanese style "Lastname Firstname" with superscript
        re.compile(r"([A-Z][a-z]+\s+[A-Z][a-z]+)(?:\d+\)|\s*※|\s*\*)"),
    ]
    JOURNAL_PATTERNS = [
        re.compile(r"(?:published\s+in|journal[:\s]*)\s*([A-Z][A-Za-z\s&]+)", re.IGNORECASE),
        re.compile(r"([A-Z][A-Za-z\s&]+?)\s+\d{4}\s*[;:]\s*\d+", re.IGNORECASE),
    ]
    AUTHOR_STOP_WORDS = {
        "intractable", "hiccups", "nausea", "syndrome", "disease", "infection",
        "campylobacter", "neuromyelitis", "optica", "journal", "general", "medicine",
        "case", "report", "presentation", "discussion", "abstract", "introduction",
    }
    TITLE_BODY_MARKERS = [
        r"\bA\s+\d{1,3}-year-old\b",
        r"\bAn\s+\d{1,3}-year-old\b",
        r"\bThe\s+patient\b",
        r"\bCase\s+Presentation\b",
        r"\bIntroduction\b",
        r"\bAbstract\b",
        r"\bKey\s*Words?\b",
        r"\bWhite\s+blood\s+cells\b",
        r"\bHematology\b",
    ]

    def __init__(self, config_path: Optional[str | Path] = None):
        """
        Initialize the local extractor.

        Args:
            config_path: Path to diagnosis terms YAML config.
        """
        self.diagnosis_detector = DiagnosisDetector(config_path)
        self._compile_section_patterns()

    def _compile_section_patterns(self) -> None:
        """Compile section header patterns."""
        self._section_regexes = {}
        for section, patterns in self.SECTION_PATTERNS.items():
            self._section_regexes[section] = [
                re.compile(p, re.MULTILINE) for p in patterns
            ]

    def extract(self, text: str) -> ExtractedData:
        """
        Extract structured information from case report text.

        Args:
            text: The full text of the case report

        Returns:
            ExtractedData object with all extracted information
        """
        try:
            # Extract bibliographic information
            bib_info = self._extract_bibliographic_info(text)

            # Extract title (usually first significant line)
            title = self._extract_title(text)

            # Split text into sections
            sections = self._split_into_sections(text)

            # Extract section content
            abstract = sections.get("abstract", "")
            case_presentation = sections.get("case_presentation", "")
            discussion = sections.get("discussion", "")

            # If case_presentation exists but starts with table/non-case content,
            # try to find actual case within it or extract from full text
            if case_presentation:
                # Check if case section starts with table-like or non-case content
                is_table_content = bool(re.match(
                    r'(?i)^\s*(?:Roger|Harada|et\s+al|Age/Sex|Table\s+\d|\d+/[MF]\s)',
                    case_presentation
                ))
                case_start = re.search(
                    r'(?i)(?:a\s+\d+[- ]*year[- ]*old|(?:^|\n)\s*\d+[- ]*year[- ]*old|a\s+(?:man|woman|male|female|patient),?\s+aged\s+\d+|we\s+(?:report|present)\s+(?:a\s+)?case|\[Case\])',
                    case_presentation
                )
                if case_start and case_start.start() > 50:
                    case_presentation = case_presentation[case_start.start():]
                elif is_table_content or not case_start:
                    # Section is table content, extract from full text instead
                    case_presentation = self._extract_case_from_full_text(text)

            # If no clear sections found, try to extract from full text
            if not case_presentation or len(case_presentation) < 100:
                extracted_case = self._extract_case_from_full_text(text)
                if extracted_case and len(extracted_case) > len(case_presentation):
                    case_presentation = extracted_case

            # If case is still short but abstract is long and contains case content,
            # extract case from abstract (common in short case reports)
            # Also check if case appears to be incomplete/fragmented (contains duplicates or is too short)
            case_seems_incomplete = (
                len(case_presentation) < 1000 or
                self._text_has_duplicates(case_presentation)
            )
            if case_seems_incomplete and abstract and len(abstract) > 500:
                case_from_abstract = self._extract_case_from_abstract(abstract)
                if case_from_abstract and len(case_from_abstract) > len(case_presentation) * 0.8:
                    case_presentation = case_from_abstract

            # Always clean up case content (remove Discussion, tables, duplicates, etc.)
            case_presentation = self._clean_case_content(case_presentation)

            # Detect diagnoses from full text (more comprehensive)
            diagnosis_matches = self.diagnosis_detector.detect_diagnoses(text)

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
                error=f"Extraction error: {str(e)}"
            )

    def _extract_bibliographic_info(self, text: str) -> BibliographicInfo:
        """Extract bibliographic information from text."""
        # Get first part of text (usually contains metadata)
        header_text = text[:8000]

        # Extract DOI
        doi = None
        doi_match = self.DOI_PATTERN.search(text)
        if doi_match:
            doi = doi_match.group(1)

        # Extract year
        year = None
        citation_year = re.search(
            r"(?is)(?:Journal\s+of|JHGM|J\s+Hosp\s+Gen\s+Med).{0,60}\b((?:19|20)\d{2})\b",
            header_text,
        )
        if citation_year:
            year = citation_year.group(1)
        else:
            year_matches = self.YEAR_PATTERN.findall(header_text)
            if year_matches:
                # Prefer years in reasonable range
                for y in year_matches:
                    year_int = int(y)
                    if 1990 <= year_int <= 2030:
                        year = y
                        break

        # Extract authors (from first few lines)
        authors = []
        first_lines = header_text.split("\n")[:60]

        # Skip patterns - lines that are NOT author lines
        skip_line_patterns = [
            r"^\s*(Case\s+Report|Abstract|Introduction|Keywords|Key\s*Words)",
            r"^\s*(Department|University|Hospital|Institute)\s+of",
            r"^\s*\d+\s*\)",  # Affiliation like "1) Department"
            r"^\s*JHGM\s*$",
            r"^\s*\d{4}\s*[:;]\s*\d+[-–]\d+\s*$",
            r"@|\.com|\.org",  # Email
            r"^(Received|Accepted|Published)",
            r"^\s*Correspondence",
        ]

        for line in first_lines:
            line = line.strip()
            if not line:
                continue

            # Skip non-author lines
            skip = False
            for pattern in skip_line_patterns:
                if re.search(pattern, line, re.IGNORECASE):
                    skip = True
                    break
            if skip:
                continue

            line_has_strong_marker = bool(
                re.search(r"\b(MD|PhD|MPH|MRCP|MBBS|BSc)\b", line) or
                re.search(r"\d+\)", line) or
                "|" in line
            )

            # Try each author pattern
            for pattern in self.AUTHOR_PATTERNS:
                author_matches = pattern.findall(line)
                if author_matches and len(author_matches) >= 1:
                    # Clean up author names
                    cleaned = []
                    for a in author_matches:
                        name = a.strip()
                        # Remove trailing numbers/symbols
                        name = re.sub(r"\d+\)?\s*$", "", name).strip()
                        name_tokens = {tok.lower() for tok in re.findall(r"[A-Za-z]+", name)}
                        if name_tokens & self.AUTHOR_STOP_WORDS:
                            continue
                        if len(name) > 5 and len(name.split()) >= 2:
                            # Validate: should have at least two words, both starting with caps
                            parts = name.split()
                            if all(p[0].isupper() for p in parts if p):
                                cleaned.append(name)

                    if cleaned:
                        # Deduplicate while preserving order
                        unique_cleaned = []
                        seen = set()
                        for n in cleaned:
                            key = n.lower()
                            if key not in seen:
                                seen.add(key)
                                unique_cleaned.append(n)

                        # Guard against title/body false positives.
                        if len(unique_cleaned) == 1 and not line_has_strong_marker:
                            continue

                        authors = unique_cleaned
                        break
            if authors:
                break

        # Fallback for one-name-per-line formats with affiliation superscripts.
        if not authors:
            fallback_names = []
            for line in first_lines[:30]:
                line = line.strip()
                if not line:
                    continue
                if re.search(r"(?i)(department|journal|abstract|keywords|introduction|discussion|references)", line):
                    continue
                if not re.search(r"\d+\)|\b(MD|PhD|MPH|MRCP|MBBS|BSc)\b", line):
                    continue
                matches = re.findall(r"[A-Z][a-zA-Z'`\-]+\s+[A-Z][a-zA-Z'`\-]+", line)
                for m in matches:
                    tokens = {tok.lower() for tok in re.findall(r"[A-Za-z]+", m)}
                    if tokens & self.AUTHOR_STOP_WORDS:
                        continue
                    fallback_names.append(m)
            if fallback_names:
                deduped = []
                seen = set()
                for n in fallback_names:
                    key = n.lower()
                    if key not in seen:
                        seen.add(key)
                        deduped.append(n)
                authors = deduped[:12]

        # Extract journal name
        journal = self._extract_journal_name(header_text)

        return BibliographicInfo(
            authors=authors,
            journal=journal,
            year=year,
            doi=doi,
        )

    def _extract_journal_name(self, header_text: str) -> Optional[str]:
        """Extract and normalize journal name from header text."""
        j_match = re.search(
            r"(?im)\b(Journal\s+of\s+[A-Za-z][A-Za-z\s&\-/]{4,})\b",
            header_text,
        )
        if j_match:
            journal = re.sub(r"\s+", " ", j_match.group(1)).strip()
            return journal

        if re.search(r"(?im)^\s*JHGM\s*$", header_text):
            return "JHGM"

        for pattern in self.JOURNAL_PATTERNS:
            match = pattern.search(header_text)
            if not match:
                continue
            candidate = re.sub(r"\s+", " ", match.group(1)).strip(" .;,:")
            if re.search(r"(?i)^(department|university|hospital)\b", candidate):
                continue
            if len(candidate) < 4:
                continue
            return candidate

        return None

    def _extract_title(self, text: str) -> Optional[str]:
        """Extract the title from the text."""
        lines = text.strip().split("\n")

        # Patterns that indicate metadata (skip these)
        skip_patterns = [
            r"^(doi|http|www\.|©|\d{4}|vol\.|issue|ISSN)",
            r"^\d+\s*\)\s*[A-Z]",  # Numbered affiliation like "1) Department"
            r"^(Department|Center|University|Hospital|Institute|School|Faculty)\s+of",
            r"@|gmail|\.com|\.org",  # Email
            r"^(Received|Accepted|Published|Submitted)",
            r"^(Keywords|Key\s*Words|Abstract|Summary)[\s:]+",
            r"^Corresponding\s+author",
            r"^―.*―$",  # Dashes around text like "― Short Case Report ―"
            r"^(Short\s+)?Case\s+(Report|Presentation)s?$",  # Just "Case Report"
            r"^(Original|Review)\s+(Article|Paper)$",
            r"^Acknowledgments?",
            r"^Introduction\s",  # Lines starting with "Introduction "
            r"^\d+\s*\|\s*Introduction",  # "1 | Introduction" style
            r"^(Hematology|Urinalysis|Arterial|Laboratory)",  # Lab data headers
            r"^\*+\s*Correspondence",  # Correspondence markers
            r"^Journal\s+of\s+",  # Journal name lines
            r"^\w+\s+\d{4},?\s*vol",  # Journal citation like "... 2016, vol. 17"
            r"^Case\s+Reports?\s*$",  # Just "Case Reports"
            r"^JHGM\s*$",
            r"^\d{4}\s*[:;]\s*\d+[-–]\d+\s*$",
        ]

        # Author name pattern - multiple names with separators
        author_pattern = re.compile(
            r"^[A-Z][a-z]+\s+[A-Z][a-z]+\d*\)?\s*[,|]\s*[A-Z][a-z]+\s+[A-Z]"
        )

        # Strategy 0: detect a top multi-line title before author/metadata block.
        top_title_parts = []
        started = False
        for line in lines[:20]:
            line = line.strip()
            if not line:
                continue
            if started and re.match(r"(?i)^(?:A\s+)?Case\s+Report$", line):
                top_title_parts.append(line)
                break
            if any(re.match(p, line, re.IGNORECASE) for p in skip_patterns):
                if started:
                    break
                continue
            if self._looks_like_author_name_line(line):
                if started:
                    break
                continue
            if author_pattern.match(line) or re.search(r"\b(MD|PhD|MPH|MRCP|MBBS|BSc)\b", line):
                break
            if re.match(r"^[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3}\d+\)?[※*]?$", line):
                if started:
                    break
                continue
            if len(re.findall(r"\d+\)", line)) >= 2:
                if started:
                    break
                continue
            if re.match(r"^\d+\s*(?:Department|School|Faculty|Hospital|University|Institute|Clinical)\b", line, re.IGNORECASE):
                if started:
                    break
                continue
            if re.match(r"^\d+\s+[A-Z].*(?:Department|School|Faculty|Hospital|University|Institute|Center|Clinical)\b", line):
                if started:
                    break
                continue
            if re.match(r"^\d+\s*\)", line):
                break
            if len(line) < 8 or len(line) > 140:
                if started:
                    break
                continue
            if self._is_sentence_like_title_line(line):
                if started:
                    break
                continue
            if line[0].islower():
                if not (started and re.match(r"(?i)^(of|with|in|for|and|by|to|from|on|as|than|a|an|the|or|at|after|before)\b", line)):
                    if started:
                        break
                    continue

            top_title_parts.append(line)
            started = True
            if len(" ".join(top_title_parts)) > 220:
                break

        if len(top_title_parts) >= 2:
            top_title = re.sub(r"\s+", " ", " ".join(top_title_parts)).strip()
            if 30 <= len(top_title) <= 260:
                top_title = self._sanitize_title_candidate(top_title)
                if top_title:
                    return top_title

        # Look for title patterns
        title_candidates: list[tuple[int, str, int]] = []

        # Strategy 1: Look for line after "Case Report(s)" marker
        for i, line in enumerate(lines[:15]):
            line_stripped = line.strip()
            # Match various "Case Report" patterns including "CASE REPORT OPEN ACCESS"
            # Also match Japanese-style brackets 【 】
            if re.match(r"^[【\[―]?\s*(Short\s+)?Case\s+(Reports?|Presentation)(\s+OPEN\s+ACCESS)?\s*[】\]―]?$", line_stripped, re.IGNORECASE):
                # Check next few non-empty lines - may need to combine multiple lines for title
                title_parts = []
                for j in range(i + 1, min(i + 8, len(lines))):
                    next_line = lines[j].strip()
                    if len(next_line) < 3:
                        continue
                    # Skip if it's author names (contains MD, PhD, or multiple commas with names)
                    if author_pattern.match(next_line):
                        break
                    if re.search(r"\b(MD|PhD|DTMH|MPH)\d*[,\s]", next_line):
                        break
                    # Skip if it looks like author names with superscript numbers
                    if re.match(r"^[A-Z][a-z]+\s+[A-Z][a-z]+\s*[,\d\)]+", next_line):
                        break
                    skip = False
                    for pattern in skip_patterns:
                        if re.match(pattern, next_line, re.IGNORECASE):
                            skip = True
                            break
                    if skip:
                        break
                    # This is likely part of the title
                    title_parts.append(next_line)
                    # Check if title seems complete (doesn't start with lowercase continuation)
                    combined = " ".join(title_parts)
                    # If we have a good length and line doesn't seem to continue, stop
                    if len(combined) > 50 and not next_line.lower().endswith(("for", "with", "in", "of", "and", "a", "the", ":")):
                        # Check if next line looks like a continuation
                        if j + 1 < len(lines):
                            peek_next = lines[j + 1].strip()
                            # If next line starts with lowercase "for", "with" etc, include it
                            if peek_next and peek_next[0].islower():
                                continue
                        break
                if title_parts:
                    combined = " ".join(title_parts)
                    combined = re.sub(r"\s+", " ", combined).strip()
                    candidate = self._extend_split_title_fragment(combined, lines, skip_patterns, author_pattern)
                    candidate = self._sanitize_title_candidate(candidate)
                    if candidate:
                        return candidate
                break

        # Strategy 2: Look for clear two-line title blocks in early text.
        for i in range(min(70, len(lines) - 1)):
            line = lines[i].strip()
            next_line = lines[i + 1].strip()
            if not line or not next_line:
                continue
            if any(re.match(p, line, re.IGNORECASE) for p in skip_patterns):
                continue
            if any(re.match(p, next_line, re.IGNORECASE) for p in skip_patterns):
                continue
            if self._looks_like_author_name_line(line) or self._looks_like_author_name_line(next_line):
                continue
            if author_pattern.match(line) or author_pattern.match(next_line):
                continue
            if re.search(r"\b(MD|PhD|MPH|MRCP|MBBS|BSc)\b", line):
                continue
            if len(re.findall(r"\d+\)", line)) >= 2 or len(re.findall(r"\d+\)", next_line)) >= 2:
                continue
            if re.match(r"^[A-Z][a-z]+\s+[A-Z][a-z]+\d+\)?[※*]?$", line):
                continue
            if len(line) < 10 or len(next_line) < 8:
                continue
            if len(line) > 120 or len(next_line) > 120:
                continue
            if line[0].islower() or next_line[0].islower():
                continue
            if self._is_sentence_like_title_line(line) or self._is_sentence_like_title_line(next_line):
                continue

            combined = re.sub(r"\s+", " ", f"{line} {next_line}").strip()
            if len(combined) < 25 or len(combined) > 240:
                continue
            if re.search(r"(?i)(rhabdomyolysis|infection|syndrome|disease|cholangitis|nephropathy|neuromyelitis|pheochromocytoma|campylobacter)", combined):
                title_candidates.append((15, combined, i))

        # Strategy 3: Look for multi-line title patterns (title split across lines)
        for i, line in enumerate(lines[:40]):
            line = line.strip()
            # Check if this could be first part of a multi-line title
            if 20 <= len(line) <= 100 and not any(re.match(p, line, re.IGNORECASE) for p in skip_patterns):
                # Check if next line continues the title
                if i + 1 < len(lines):
                    next_line = lines[i + 1].strip()
                    # Combined title pattern: "... for|with|in|of ..." continuation
                    if next_line and len(next_line) > 10:
                        combined = f"{line} {next_line}"
                        if self._is_sentence_like_title_line(combined):
                            continue
                        # Check for title patterns in combined text
                        if re.search(r"(?i)(case|report|syndrome|disease)\s", combined):
                            if re.search(r"(?i)(therapy|treatment|management|combination|presenting|associated)\s", combined):
                                if not re.search(r"\.\s+[A-Z]", combined):  # Not running sentences
                                    combined = re.sub(r"\s+", " ", combined).strip()
                                    candidate = self._extend_split_title_fragment(combined, lines, skip_patterns, author_pattern)
                                    candidate = self._sanitize_title_candidate(candidate)
                                    if candidate:
                                        return candidate

        # Strategy 4: Look for title-like line in first 50 lines
        for i, line in enumerate(lines[:50]):
            line = line.strip()

            # Skip empty or very short lines
            if len(line) < 15:
                continue

            # Skip lines matching metadata patterns
            skip = False
            for pattern in skip_patterns:
                if re.match(pattern, line, re.IGNORECASE):
                    skip = True
                    break
            if skip:
                continue

            # Skip lines that look like author affiliations
            if re.match(r"^\d+\s*\)", line):
                continue

            # Skip lines that look like author names (multiple names with separators)
            if author_pattern.match(line):
                continue
            if self._looks_like_author_name_line(line):
                continue
            if len(re.findall(r"\d+\)", line)) >= 2:
                continue
            if re.match(r"^[A-Z][a-z]+\s+[A-Z][a-z]+\d+\)?[※*]?$", line):
                continue
            if (
                len(re.findall(r"[A-Z][a-z]+\s+[A-Z][a-z]+", line)) >= 3
                and not re.search(r"(?i)(rhabdomyolysis|infection|syndrome|disease|cholangitis|nephropathy|neuromyelitis|pheochromocytoma|campylobacter)", line)
            ):
                continue

            # Skip lines that are clearly body text (start with common words)
            if re.match(r"^(The|A|An|This|These|There|It|We|He|She|They|Although|However|Moreover)\s+[a-z]", line):
                continue

            # Skip lines that start with lowercase
            if line and line[0].islower():
                continue

            # Skip lines that look like content fragments (ending mid-sentence)
            if re.match(r"^[a-z]", line) or re.search(r"\s+(and|or|the|of|in|with|for|a|an|to|by)$", line):
                continue

            # Check for title-like characteristics
            title_score = 0

            # Strong positive: Contains colon with medical terms
            if re.search(r"(?i)(case|report|syndrome|disease|infection|diagnosis|patient).*:", line):
                title_score += 5

            # Strong positive: Contains "Case Report" phrase within line
            if re.search(r"(?i):\s*(A\s+)?Case\s+Report", line):
                title_score += 4

            # Strong positive: Matches common title patterns
            if re.search(r"(?i)^[A-Z][\w\s\-']+(?:with|in|of|presenting|associated|caused|due)\s", line):
                title_score += 3

            # Medical condition/disease keywords
            if re.search(r"(?i)(syndrome|disease|infection|carcinoma|lymphoma|adenoma|fibrosis|nephropathy|cholangitis|mutation|paralysis|deficiency|toxicity|necrolysis|rhabdomyolysis)", line):
                title_score += 3

            # Length check (titles are typically 30-200 chars)
            if 40 <= len(line) <= 200:
                title_score += 2
            elif 25 <= len(line) < 40:
                title_score += 1

            # Contains colon (common in titles)
            if ":" in line and not line.startswith("Key"):
                title_score += 2

            # Starts with capital letter and no period at start
            if re.match(r"^[A-Z][A-Za-z\-']", line):
                title_score += 1

            # Negative: Ends with period followed by more sentence
            if re.search(r"\.\s+[A-Z][a-z]", line):
                title_score -= 2

            # Negative: Contains numbered references like (1,2) or [1]
            if re.search(r"[\(\[]\d+[\)\]]", line):
                title_score -= 1

            # Negative: Looks like running text
            if len(line) > 150 and line.count(".") > 2:
                title_score -= 2
            if self._is_sentence_like_title_line(line):
                title_score -= 4
            if re.search(r"(?i)\b(which|because|therefore|however)\b", line):
                title_score -= 3

            # Prefer earlier lines
            if i < 5:
                title_score += 2
            elif i < 15:
                title_score += 1

            if title_score >= 4:
                title_candidates.append((title_score, line, i))

        # Return best candidate
        if title_candidates:
            title_candidates.sort(key=lambda x: (-x[0], x[2]))  # Highest score, earliest position
            best = title_candidates[0][1]
            best = re.sub(r"\s+", " ", best).strip()
            candidate = self._extend_split_title_fragment(best, lines, skip_patterns, author_pattern)
            candidate = self._sanitize_title_candidate(candidate)
            if candidate:
                return candidate

        # Fallback: first reasonably long line that isn't metadata
        for line in lines[:25]:
            line = line.strip()
            if 25 <= len(line) <= 250:
                skip = False
                for pattern in skip_patterns:
                    if re.match(pattern, line, re.IGNORECASE):
                        skip = True
                        break
                if not skip and not author_pattern.match(line):
                    candidate = re.sub(r"\s+", " ", line).strip()
                    candidate = self._extend_split_title_fragment(candidate, lines, skip_patterns, author_pattern)
                    candidate = self._sanitize_title_candidate(candidate)
                    if candidate:
                        return candidate

        return None

    def _is_sentence_like_title_line(self, line: str) -> bool:
        """Return True if a line looks like running body text, not a title."""
        lowered = line.lower()
        if re.search(r"\b(because|therefore|however|whereas|although)\b", lowered):
            return True
        if len(line.split()) >= 16 and re.search(r"\b(is|are|was|were|can|may|should)\b", lowered):
            return True
        if "," in line and re.search(r"\b(which|that|who)\b", lowered):
            return True
        return False

    def _looks_like_author_name_line(self, line: str) -> bool:
        """Return True if a line strongly looks like an author list fragment."""
        stripped = line.strip()
        if not stripped:
            return False
        if re.search(r"\b(MD|PhD|MPH|MRCP|MBBS|BSc)\b", stripped):
            return True
        if re.search(r"\d+\)", stripped):
            return True
        if re.search(r"\d+\s*,", stripped):
            return True
        if "," in stripped and re.search(r"\band\b", stripped, re.IGNORECASE):
            name_count = len(re.findall(r"[A-Z][a-z]+(?:[-'][A-Za-z]+)?\s+[A-Z][a-z]+(?:[-'][A-Za-z]+)?", stripped))
            if name_count >= 2:
                return True
        if re.fullmatch(r"[A-Z][a-z]+(?:[-'][A-Za-z]+)?\s+[A-Z][a-z]+(?:[-'][A-Za-z]+)?", stripped):
            return True
        return False

    def _sanitize_title_candidate(self, title: str) -> str:
        """Normalize and trim common metadata contamination from title text."""
        if not title:
            return ""

        title = re.sub(r"\s+", " ", title).strip(" .;,:")

        # Reject obvious metadata lines.
        if re.match(r"(?i)^\d+\s*(?:department|school|faculty|hospital|university|institute|journal)\b", title):
            return ""
        if re.match(r"(?i)^(?:department|school|faculty|hospital|university|institute|journal)\b", title):
            return ""

        # Cut at body markers accidentally attached to title.
        for marker in self.TITLE_BODY_MARKERS:
            m = re.search(marker, title, re.IGNORECASE)
            if m and m.start() > 20:
                title = title[:m.start()].strip(" .;,:")
                break

        # Remove affiliation tails.
        title = re.sub(
            r"(?i)\s+\d+\s*(?:\)|)?\s*(?:Department|School|Faculty|Hospital|University|Institute|Center|Clinical|Laboratory)\b.*$",
            "",
            title,
        ).strip(" .;,:")
        title = re.sub(
            r"(?i)\s+\d+\s+[A-Z].*(?:Department|School|Faculty|Hospital|University|Institute|Center|Clinical|Laboratory)\b.*$",
            "",
            title,
        ).strip(" .;,:")

        # Remove author-list tails after title phrase.
        title = re.sub(
            r"\s+[A-Z][a-z]+(?:[-'][A-Za-z]+)?\s+[A-Z][a-z]+(?:[-'][A-Za-z]+)?\s*\d+\s*(?:,|and|$).*$",
            "",
            title,
        ).strip(" .;,:")

        # Remove dangling conjunctions or separators.
        title = re.sub(r"(?i)\s+(and|or|with|in|of|for|by|to|from|on|as)$", "", title).strip(" .;,:")

        if len(title) < 12:
            return ""
        return title

    def _extend_split_title_fragment(
        self,
        title: str,
        lines: list[str],
        skip_patterns: list[str],
        author_pattern: re.Pattern[str],
    ) -> str:
        """Append split title continuation like 'by ...' if available."""
        title = re.sub(r"\s+", " ", title).strip()
        if not re.search(
            r"(?i)\b(with|in|of|for|by|due|caused|triggered|associated|induced|presenting|accompanied)$",
            title,
        ):
            return title

        for line in lines[:80]:
            fragment = line.strip()
            if len(fragment) < 8 or len(fragment) > 120:
                continue
            if any(re.match(p, fragment, re.IGNORECASE) for p in skip_patterns):
                continue
            if self._looks_like_author_name_line(fragment):
                continue
            if author_pattern.match(fragment):
                continue
            if re.search(r"\b(MD|PhD|MPH|MRCP|MBBS|BSc)\b", fragment):
                continue
            if not re.match(r"(?i)^(by|with|in|of|for|due|caused|triggered)\b", fragment):
                continue
            if self._is_sentence_like_title_line(fragment):
                continue
            return re.sub(r"\s+", " ", f"{title} {fragment}").strip()

        # Also handle title splits where the continuation is an uppercase noun phrase.
        for fragment in lines[:80]:
            fragment = fragment.strip()
            if len(fragment) < 8 or len(fragment) > 90:
                continue
            if any(re.match(p, fragment, re.IGNORECASE) for p in skip_patterns):
                continue
            if self._looks_like_author_name_line(fragment):
                continue
            if author_pattern.match(fragment):
                continue
            if re.match(r"^[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3}\d+\)?[※*]?$", fragment):
                continue
            if len(re.findall(r"\d+\)", fragment)) >= 2:
                continue
            if self._is_sentence_like_title_line(fragment):
                continue
            if not re.match(r"^[A-Z]", fragment):
                continue
            return re.sub(r"\s+", " ", f"{title} {fragment}").strip()

        return title

    def _split_into_sections(self, text: str) -> dict[str, str]:
        """Split text into sections based on headers."""
        sections = {}
        lines = text.split("\n")

        current_section = None
        current_content = []

        for line in lines:
            # Check if this line is a section header
            found_section = None
            for section_name, patterns in self._section_regexes.items():
                for pattern in patterns:
                    if pattern.match(line.strip()):
                        found_section = section_name
                        break
                if found_section:
                    break

            if found_section:
                # Save previous section
                if current_section and current_content:
                    sections[current_section] = "\n".join(current_content).strip()

                current_section = found_section
                current_content = []
            elif current_section:
                current_content.append(line)

        # Save last section
        if current_section and current_content:
            sections[current_section] = "\n".join(current_content).strip()

        return sections

    def _extract_case_from_full_text(self, text: str) -> str:
        """Try to extract case presentation from unstructured text."""
        # Find "present/report the/a case of" pattern which often precedes the case
        case_intro = re.search(
            r'(?i)(?:present|report|describe)\s+(?:the\s+)?(?:a\s+)?case\s+of\s+',
            text
        )
        search_start = case_intro.end() if case_intro else 0

        # Look for common case presentation indicators
        indicators = [
            (r"(?i)a\s+\d+[- ]*year[- ]*old\s+(?:Japanese\s+)?(?:man|woman|male|female|patient|boy|girl)", 1),
            (r"(?i)a\s+\d+[- ]*year[- ]*old", 2),
            (r"(?i)a\s+(?:man|woman|male|female|patient),?\s+aged\s+\d+", 2),
            (r"(?i)we\s+(?:report|present)\s+(?:a\s+)?case\s+of\s+a", 3),
            (r"(?i)the\s+patient\s+(?:is|was)\s+a\s+\d+", 4),
            (r"(?i)\[Case\]", 5),
        ]

        best_start = None
        best_priority = 999
        search_text = text[search_start:]
        for indicator, priority in indicators:
            match = re.search(indicator, search_text)
            if match:
                actual_pos = search_start + match.start()
                if best_start is None or priority < best_priority:
                    best_start = actual_pos
                    best_priority = priority

        # If no match found after case_intro, search from beginning
        if best_start is None and search_start > 0:
            for indicator, priority in indicators:
                match = re.search(indicator, text)
                if match:
                    if best_start is None or priority < best_priority:
                        best_start = match.start()
                        best_priority = priority

        if best_start is not None:
            # Extract from start to discussion/references or other section markers
            end_patterns = [
                r"(?i)\n\s*(?:DISCUSSION|CONCLUSIONS?|REFERENCES|ACKNOWLEDGMENT)\s*(?:\n|$)",
                r"(?i)\n\s*\d+\.\s*(?:DISCUSSION|CONCLUSIONS?)\s*(?:\n|$)",
                r"(?i)(?:^|\n)Discussion\s+[A-Z]",  # Discussion followed by capital letter
                r"(?i)\s+Discussion\s+Good\s+syndrome",  # Specific pattern for medical discussions
                r"(?i)\s+Discussion\s+[A-Z][a-z]+\s+syndrome",  # Discussion + syndrome name
            ]

            end_pos = len(text)
            for pattern in end_patterns:
                match = re.search(pattern, text[best_start:])
                if match:
                    end_pos = min(end_pos, best_start + match.start())

            # Also look for reference numbers indicating end of case
            ref_pattern = r"\n\s*(?:References|Bibliography)\s*\n"
            ref_match = re.search(ref_pattern, text[best_start:], re.IGNORECASE)
            if ref_match:
                end_pos = min(end_pos, best_start + ref_match.start())

            # Limit to reasonable length
            end_pos = min(end_pos, best_start + 15000)

            extracted = text[best_start:end_pos].strip()

            # Remove trailing references if they sneaked in
            extracted = re.sub(r"\n\s*\d+\.\s*[A-Z][^.]+\.\s*\d{4}.*$", "", extracted, flags=re.MULTILINE)

            # Clean up extracted case content
            extracted = self._clean_case_content(extracted)

            return extracted

        return ""

    def _clean_case_content(self, text: str) -> str:
        """
        Clean up case content:
        - Remove Discussion section if mixed in
        - Remove Introduction-like content at the start
        - Extract and preserve figure legends (append at end)
        - Remove table data noise
        - Remove journal headers/footers
        - Remove corresponding author blocks
        - Handle hyphenated words split by figures/tables
        """
        if not text:
            return ""

        # Store extracted figure legends to append at end
        figure_legends = []

        # 1. Remove Discussion/Conclusion section if mixed in
        end_markers = [
            (r"(?:^|\n)\s*\d+\s*\|\s*Discussion", 300),
            (r"(?:^|\n)\s*Discussion\s*\n", 300),
            (r"\.\s*Discussion\s+[A-Z][a-z]", 500),
            (r"(?:^|\n)\s*\d+\s*\|\s*Conclusion", 300),
            (r"(?:^|\n)\s*Conclusions?\s*\n", 300),
            (r"(?:^|\s)In\s+conclusion[,\s]", 2000),
        ]
        for p, min_pos in end_markers:
            m = re.search(p, text, re.IGNORECASE)
            if m and m.start() > min_pos:
                text = text[:m.start()].strip()
                if text and text[-1] not in '.!?':
                    lp = text.rfind('.')
                    if lp > len(text) - 100:
                        text = text[:lp+1]
                break

        # 1b. Detect Discussion-like content in continuous text (no headers)
        # Pattern: general medical statements with citations [N] after case narrative ending
        # Case narratives typically end with patient outcomes like "died", "discharged", "improved"
        outcome_patterns = [
            r"(?:he|she|the\s+patient)\s+(?:died|passed\s+away)\s+on\s+(?:hospital\s+)?day\s+\d+\.\s*\n\s*\n",
            r"(?:he|she|the\s+patient)\s+was\s+discharged\s+[^.]+\.\s*\n\s*\n",
            r"palliative\s+care\s+was\s+initiated[^.]*\.\s*\n\s*\n",
        ]
        for p in outcome_patterns:
            m = re.search(p, text, re.IGNORECASE)
            if m:
                # Check if what follows looks like Discussion (general statements with citations)
                after = text[m.end():]
                # Discussion indicators: starts with general medical term + citation [N]
                if re.match(r"[A-Z][a-z]+\s+[a-z]+\s+(?:is|are|arises|occurs|can|may|should)", after):
                    if re.search(r"\[\d+\]", after[:500]):
                        text = text[:m.end()].strip()
                        break

        # 2. Remove Introduction-like content
        # For interleaved PDFs, find the actual case start and remove everything before
        case_start_match = re.search(r"(?i)(A\s+\d+[- ]year[- ]old\s+(?:man|woman|male|female|patient))", text)
        if case_start_match:
            # Check if there's intro content before the case start
            before_case = text[:case_start_match.start()]
            # If there's significant intro-like content before case, remove it
            intro_indicators = [
                r"(?:is|are)\s+a\s+(?:genetic|rare|common|chronic|acquired)",
                r"(?:is|are)\s+(?:defined|characterized|caused)\s+by",
                r"In\s+(?:individuals|patients|people)\s+with",
                r"The\s+(?:factor|mutation|protein)\s+",
                r"[Ww]e\s+(?:report|present|describe)\s+(?:a\s+)?(?:case|patient|rare|unusual)",
                r"[Hh]ere(?:in)?,?\s+we\s+(?:report|present|describe)",
                r"[Tt]his\s+(?:is\s+a\s+)?(?:report|case)\s+(?:of|presents?)",
            ]
            has_intro = any(re.search(p, before_case, re.IGNORECASE) for p in intro_indicators)
            if has_intro and len(before_case.strip()) > 20:
                text = text[case_start_match.start():].strip()

        # 3. Remove table content (patient lists, data tables, comparison tables)
        table_patterns = [
            r"Pt\.\s*No\..*?(?=\n\n|Discussion|\Z)",
            r"Table\s+\d+[.\s][^(]*?(?=\n\n|\Z)",
            r"Table\.\s+(?:Laboratory|Clinical)[^.]+\.\s+(?:CBC|WBC|RBC)[^.]+",
            r"Continued on next page.*?(?=\n\n|\Z)",
            r"Continued:.*?(?=\n\n|\Z)",
            r"(?:^|\s)\d+\s+\d{2,3}\s+[MF]\s+(?:pneumonia|bacteremia|NA|no infection)[^.]*",
            r"thymoma[1⁄4¼]+HGG\s*\([^)]+\)[^.]*",
            r"(?:\d+\.\d+\s+){4,}[\d.\-\s]+",
            r"(?:CBC|WBC|RBC|Neutrophil|Lymphocyte|Monocyte)\s+(?:WBC|RBC|Neutrophil|Lymphocyte|Eosinophil)[^.]+",
            r"Roger,\s*et\s*al\..*?(?:Treatment|Outcome)[^.]*",
            r"(?:Age/Sex|BA\s+history|Cancer\s+type)[^.]+(?:months?|weeks?)\s+[A-Z]",
            r"^\s*\d+/[MF]\s+(?:No|Yes)\s+",
            # Lab data table blocks (test names followed by values)
            r"(?:Chemistry|Hematology|Biochemistry|Coagulation)\s+(?:TP|WBC|RBC|Hb|Alb|PT)[\s\S]*?(?:pg/mL|μg/mL|mg/dL|mEq/L|U/L|mL/min)[^.]*",
            r"(?:Urinalysis|Dipstick)\s+(?:urine\s+test\s+)?(?:Protein|Hematuria|Ketone|Nitrite|Sediment)[\s\S]*?(?:pg/mL|μg/mL|mg/dL|mg/mL)",
            r"Laboratory\s+Data\s+at\s+the\s+[^.]+\.\s*(?:CBC|WBC|RBC|TP|Alb)[:\s][\s\S]*?(?:Ca:|Cl:|K:)[^.]*",
            # Figure with embedded table data (e.g., Figure 1 Clinical course + lab values)
            r"Figure\s+\d+\s+[A-Z][\s\S]*?(?:Vanillylmandelic|Metanephrine|Adrenaline|catecholamine|Noradrenaline)[\s\S]*?(?=(?:supporting\s+)?a\s+diagnosis|We\s+initiated|The\s+patient|On\s+admission|\Z)",
            # Common contamination blocks seen in interleaved case sections
            r"Table\s+\d+\s+Hematology[\s\S]*?(?=reported\s+severe|Clinical\s+course|Discussion|\Z)",
            r"The\s+time\s+course\s+of\s+WBC[\s\S]*?(?=reported\s+severe|had\s+eaten|Discussion|\Z)",
            r"The\s+time\s+course\s+of\s+serum\s+creatine[\s\S]*?(?=reported\s+severe|had\s+eaten|Discussion|\Z)",
            r"WBC;\s*white\s+blood\s+cell[\s\S]*?(?=reported\s+severe|Discussion|\Z)",
        ]
        for pattern in table_patterns:
            text = re.sub(pattern, " ", text, flags=re.MULTILINE | re.DOTALL)

        # 4. Extract and preserve figure legends (will append at end)
        # First: handle hyphenated words split by figure/table references
        # e.g., "dem-\nFigure 2.\nonstrated" → "demonstrated"
        text = re.sub(
            r'(\w+)-\s*\n\s*(?:Figure|Table)\s+\d+[a-z]?\.?\s*\n(\w+)',
            r'\1\2',
            text
        )
        # Also handle: "circu-\n\nTable 1.\n...\nlatory" pattern (words split by table/figure blocks)
        # This catches hyphenated words split across table legends and abbreviation sections
        def rejoin_hyphenated(match):
            prefix = match.group(1)
            suffix = match.group(2)
            # Only rejoin if combined forms a likely word (lowercase suffix)
            if suffix and suffix[0].islower():
                return prefix + suffix
            return match.group(0)

        text = re.sub(
            r'(\w{3,})-\s*\n\s*(?:JMA\s+Journal[^\n]*\n\s*)?(?:(?:Table|Abbreviations?)[^\n]*\n(?:[^\n]*\n){0,20}?)([a-z]{3,}\b)',
            rejoin_hyphenated,
            text,
            flags=re.IGNORECASE
        )

        # Extract figure legends to preserve at end
        fig_legend_pattern = r'(?:^|\n)\s*((?:Figure|Fig\.?)\s+\d+[a-z]?[.-]?\s*[A-Z][^.]*(?:\([^)]+\))?\.)'
        for m in re.finditer(fig_legend_pattern, text, re.IGNORECASE | re.MULTILINE):
            legend = m.group(1).strip()
            if len(legend) <= 20:
                continue
            if re.search(r"(?i)\b(had\s+eaten|the\s+patient|reported|admission)\b", legend):
                continue
            if not re.search(r"(?i)\b(show|demonstrat|image|scan|mri|ct|histology|arrow|stain|clinical\s+course)\b", legend):
                continue
            figure_legends.append(legend)

        # Remove figure legends from main text (to avoid inline duplicates)
        # But only remove standalone legends, not inline references like "(Figure 1)"
        fp = [
            r"(?:^|\n)\s*Figure\s+\d+[a-z]?\.\s*[A-Z][^.]*(?:\([^)]+\))?\.(?:\s*[A-Z]:[\s\S]*?(?:thrombus|staining|arrow[^.]*|magnification[^.]*)\.)?",
            r"(?:^|\n)\s*Figure\s+\d+[a-z]?[-.]\s*[A-Z][^.]*\.",
            r"(?:^|\n)\s*Fig\.?\s+\d+[a-z]?[-.]\s*[A-Z][^.]*\.",
            r"\(A\)\s*[A-Z][^.()]*(?:showing|demonstrating)[^.]*\.\s*\(B\)\s*[A-Z][^.]*\.",
            r"(?:showing|demonstrating)\s+\([A-Z]\)[^.]*\([A-Z]\)[^.]*\.",
            r"\b[A-Z]:\s+(?:Duplex|Electrocardiogram|Chest\s+X-ray|Pulmonary|CT\s+scan|MRI|Ultrasound)[^.]*\.\s*(?:[A-Z]:\s+[A-Z][^.]*\.\s*)*",
            r"(?:^|\s)\d[A-D]\s+\d[A-D]\s+\d[A-D]\s+\d[A-D]\s*",
        ]
        for p in fp:
            text = re.sub(p, " ", text, flags=re.IGNORECASE | re.MULTILINE)

        # 5. Remove journal headers/footers, page numbers, URLs, licenses
        jp = [
            r"-\s*\d{3}\s*-",
            r"Journal of General and Family Medicine\s+\d{4}[^.]*",
            r"JHGM\s+\d{4}[:\d\-]+",
            r"vol\.\s*\d+,\s*no\.\s*\d+",
            r"J\s+Hosp\s+Gen\s+Med\s+\d{4}[;:]\d+\(\d+\)[:\d\-]+",
            r"https?://[^\s]+",
            r"doi[.\s]*org/[^\s]+",
            r"[a-z]+\s*\.\s*org/licenses/[^\s)]+\)?",
            r"©\s*\d{4}[^.]*(?:reserved|access)[^.]*\.?",
            r"Open\s+Access\s+article[^.]*\.",
        ]
        for p in jp:
            text = re.sub(p, " ", text, flags=re.IGNORECASE)

        # 6. Remove author blocks, affiliations, acknowledgments, disclosures
        ap = [
            # Floating header blocks (MUST come FIRST - remove entire block before partial matches)
            r"Department\s+of[^.]+(?:Japan|USA|UK|China|Korea)\s*\n\s*Corresponding\s+author:[^\n]+\n\s*JMA\s+J\.[\s\S]*?(?:Advance\s+Publication[^\n]*|Copy)",
            r"Department\s+of[^,]+,\s*[^,]+,\s*(?:Japan|USA|UK)\s*\n[^\n]*@[^\n]*\n\s*JMA\s+J\.[^\n]*",
            # Correspondence blocks (MUST come before generic email patterns)
            r"Correspondence\s+to\s+Dr\.\s*[A-Z][a-z]+\s+[A-Z][a-z]+,\s*\S+@\S+(?:\.\s*\S+)*",
            r"Correspondence\s+to\s+Dr\.\s*[A-Z][a-z]+\s+[A-Z][a-z]+[^@]*@[^\n]+",
            r"Corresponding\s+author:\s*[A-Z][^.]+(?:Japan|USA|UK|China|Korea)[^.]*\.\s*(?:\d+[,\s]*(?:no\.\s*\d+)?\.?)?",
            r"Corresponding\s+author:[^.]+?(?:@[^\n]+|\.jp|\.com)",
            r"Corresponding\s+author:[^@]+@\S+",
            # Received/Accepted dates
            r"Received\s+for\s+publication[^.]+accepted[^.]+\d{4}",
            r"Received:\s*[A-Za-z]+\s+\d+,\s+\d{4}[^.]+Accepted:[^.]+\d{4}[^.]+",
            # Emails (generic)
            r"E-?Mail:\s*\S+@\S+",
            r"[A-Z][a-z]+\s+[A-Z][a-z]+,\s*[a-z0-9._-]+@[a-z0-9.-]+\.[a-z]{2,}\.?",
            r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}",
            r"[a-z0-9._-]+@[a-z0-9.-]+\.?(?:\s|$|[,)])",
            r"[A-Za-z0-9._-]+@[A-Za-z0-9.-]+",
            # Institutional email remnants (after @ stripped: "Name, med. domain. ac. jp")
            r"[A-Z][a-z]+\s+[A-Z][a-z]+,\s*(?:\w+\.\s*)*(?:med|ac|edu|co)\.\s*(?:toho-u|keio|u-tokyo|osaka-u|kyoto-u|[a-z-]+)\.\s*ac\.\s*jp",
            r"[A-Z][a-z]+\s+[A-Z][a-z]+,\s*\w+(?:\.\s*\w+)*\.\s*(?:ac|med|edu|co)\.\s*(?:jp|com|org)",
            # Acknowledgments, disclosures
            r"JMA\s+J\.\s+\d{4}[;:]\d+\(\d+\)[:\d\-]+",
            r"Acknowledgments?:.*?(?=Author|Conflict|Consent|$)",
            r"Author\s+Contributions?:.*?(?=Conflict|Consent|Acknowledgment|$)",
            r"Conflicts?\s+of\s+Interest:.*?(?=Consent|Acknowledgment|Author|$)",
            r"Consent\s+for\s+Publication:.*?(?=Acknowledgment|Author|Conflict|$)",
            r"(?:www\.|editage)[^\s]*\s*(?:for\s+)?(?:English\s+)?(?:language\s+)?editing\.?",
            # Department affiliations
            r"\d+\)\s*Department\s+of[^.]+(?:Japan|USA|UK|China|Korea|Hospital|Center|University)[^.]*\.?",
            r"\d+\s*Department\s+of[^.]+(?:Japan|USA|UK|China|Korea)[^.]*\.?",
            r"\d+\s*Department\s+of[^.]+(?:University|Hospital|Center|School)[^.]+(?:Japan|USA|UK)[^.]*\.?",
            r"with\s+\d+\)\s*Department[^.]+\.\s*\d+\)",
            # Misc cleanup
            r"\(\s*[a-z]\s+[a-z]\s+[a-z]\s+[a-z]\s+[a-z]\s+[a-z]+\s*\)",
            r"[a-z]\s+[a-z]\s+[a-z]\s+[a-z]\s+[a-z]\s+[a-z]\s+[a-z]\s+[A-Z]",
            r"Scale\s+bar\s+is\s+\d+μm\.?",
            r"JMA\s+Journal[^.]+\.",
            r"\d+[A-Z][a-z]+\s+[A-Z][a-z]+,\s*[a-z0-9._-]+\s*\.\s*[a-z]+\s*\.\s*jp",
            r"\d+\)\s*[A-Z][a-z]+\s+(?:Cinic|Clinic|Hospital)[^.]+(?:Japan|USA|UK)[^.]*\.?",
            r"[A-Z][a-z]+\s+[A-Z][a-z]+,\s*(?:com|jp|org)[\s.]\d+",
            # Wiley download info
            r"Downloaded\s+from\s+wiley[^.]+",
            r"Clinical\s+Case\s+Reports,\s*\d{4}[^.]+wiley[^.]+",
            r"See\s+the\s+Terms\s+and\s+Conditions[^.]+",
            r"Wiley\s+Online\s+Library[^.]+",
            r"properly\s+cited\.\s*Clinical\s+Case\s+Reports[^.]+",
            r"\*At\s+the\s+time\s+of[^.]+\.\s*<\s*[\d.]+\s+[\d.]+\s+[-\s]+supporting",
            r"<\s*[\d.]+\s+[\d.]+\s+-\s+-\s+-\s+-\s+-\s+-\s+-",
            r"\d+\s*,\s*\d+\s*,\s*Downloaded\s+from\s+wiley\s*\.\s*com[^.]+",
            r"by\s+[A-Z][a-z]+\s+[A-Z][a-z]+,\s*Wiley[^.]+",
            r",\s*(?:Japan|USA)\.\s*[A-Z][a-z]+\s+[A-Z][a-z]+,\s*com",
            # Specific contamination blocks
            r"Department\s+of\s+Gastroenterology[^.]+Hospital,\s*Japan\s*[\s\S]*?(?=of\s+SASP)",
            r"Table\.\s*Laboratory\s+Data[^.]*\.\s*(?:WBC|CBC|Hematology)[\s\S]*?(?=of\s+SASP|\s+The\s+patient\s+|\s*$)",
            # Orphaned figure legend remnants
            r"The\s+arrows?\s+indicate[^.]*(?:thrombus|defect|lesion|mass)[^.]*\.",
            # Orphaned domain fragments (after email patterns strip partial content)
            r"\b[a-z0-9-]+\.\s*ac\.\s*jp\b",
            r"\b[a-z0-9-]+\.\s*(?:med|edu|co)\.\s*[a-z-]+\.\s*ac\.\s*jp\b",
            r"\bmed\.\s*[a-z-]+\.\s*ac\.\s*jp\b",
        ]
        for p in ap:
            text = re.sub(p, " ", text, flags=re.IGNORECASE | re.DOTALL)

        # 7. Remove repeated sentences and duplicate fragments
        text = self._remove_duplicate_sentences(text)
        text = self._remove_duplicate_fragments(text)

        # 8. Clean up
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\s+([.,;:!?])", r"\1", text)
        text = re.sub(r"(?i)\b(?:Figure|Table)\s+\d+[a-z]?\b", " ", text)
        text = re.sub(r"\b(?:WBC|RBC|PLT|AST|ALT|LDH|CPK)\s+\d{2,}[^\s,;:]*", " ", text)
        text = re.sub(r"\s{2,}", " ", text)

        # 9. Append preserved figure legends at end
        text = text.strip()
        if figure_legends:
            # Deduplicate legends
            unique_legends = []
            seen_prefixes = set()
            for legend in figure_legends:
                # Use first 40 chars as dedup key
                key = legend[:40].lower()
                if key not in seen_prefixes:
                    seen_prefixes.add(key)
                    unique_legends.append(legend)
            if unique_legends:
                text += "\n\n[Figure Legends]\n" + "\n".join(unique_legends)

        return text

    def _remove_duplicate_fragments(self, text: str) -> str:
        if not text or len(text) < 100:
            return text
        # Remove exact duplicate phrases (6+ words)
        words = text.split()
        if len(words) < 20:
            return text
        for wlen in [12, 10, 8, 6]:
            seen, result, i = {}, [], 0
            while i < len(words):
                if i + wlen <= len(words):
                    phrase = " ".join(words[i:i+wlen]).lower()
                    phrase = re.sub(r"[^\w\s]", "", phrase)
                    if phrase in seen and i - seen[phrase] > wlen:
                        i += wlen
                        while i < len(words) and i + wlen <= len(words):
                            next_phrase = " ".join(words[i:i+wlen]).lower()
                            next_phrase = re.sub(r"[^\w\s]", "", next_phrase)
                            if next_phrase in seen:
                                i += wlen
                            else:
                                break
                        continue
                    seen[phrase] = i
                result.append(words[i])
                i += 1
            words = result
        return " ".join(words)

    def _remove_duplicate_sentences(self, text: str) -> str:
        if not text:
            return ""
        sentences = re.split(r"(?<=[.!?])\s+", text)
        seen, out = set(), []
        for s in sentences:
            k = re.sub(r"\s+", "", s[:80].lower())
            if k and k not in seen:
                seen.add(k)
                out.append(s)
        return " ".join(out)

    def _text_has_duplicates(self, text: str) -> bool:
        """
        Check if text contains duplicate fragments, indicating extraction issues.

        This helps detect when PDF multi-column extraction has interleaved text.
        """
        if not text or len(text) < 100:
            return False

        # Split into sentences
        sentences = re.split(r'[.!?]\s+', text)
        sentences = [s.strip().lower() for s in sentences if len(s) > 30]

        if len(sentences) < 2:
            return False

        # Check for duplicate sentences
        seen = set()
        for s in sentences:
            # Check first 50 chars of each sentence for duplicates
            key = s[:50]
            if key in seen:
                return True
            seen.add(key)

        return False

    def _extract_case_from_abstract(self, abstract: str) -> str:
        """
        Extract case presentation content from abstract.

        Many short case reports include the case description in the abstract.
        This method extracts case-related content from abstract text.
        """
        if not abstract:
            return ""

        # Find where case description starts in abstract
        indicators = [
            (r"(?i)a\s+\d+[- ]year[- ]old\s+(?:man|woman|male|female|patient|boy|girl)", 1),
            (r"(?i)a\s+\d+[- ]year[- ]old", 2),
            (r"(?i)we\s+(?:report|present|describe)\s+(?:a\s+)?(?:case|patient)", 3),
            (r"(?i)the\s+patient\s+(?:is|was|presented)", 4),
            (r"(?i)(?:here|herein),?\s+we", 5),
        ]

        best_start = None
        best_priority = 999
        for indicator, priority in indicators:
            match = re.search(indicator, abstract)
            if match:
                if best_start is None or priority < best_priority:
                    best_start = match.start()
                    best_priority = priority

        if best_start is not None:
            # Extract from start of case, trying to get as much case content as possible
            # Only stop at clear conclusion markers, not descriptive phrases
            conclusion_patterns = [
                r"(?i)\.\s*(?:in\s+)?conclusion[s,:]",
                r"(?i)\.\s*key\s*words?\s*:",
                r"(?i)\.\s*this\s+case\s+(?:report\s+)?(?:highlights?|demonstrates?|shows?)\s+(?:the|that)",
            ]

            end_pos = len(abstract)
            for pattern in conclusion_patterns:
                match = re.search(pattern, abstract[best_start:])
                if match:
                    # Include the sentence ending (the period)
                    end_pos = min(end_pos, best_start + match.start() + 1)
                    break

            extracted = abstract[best_start:end_pos].strip()

            # If extracted text is too short, use more of the abstract
            if len(extracted) < 200 and len(abstract) - best_start > 200:
                extracted = abstract[best_start:].strip()

            return extracted

        return ""

    def _process_interim_diagnoses(
        self, matches: list[DiagnosisMatch]
    ) -> list[InterimDiagnosis]:
        """Process diagnosis matches into InterimDiagnosis objects."""
        interim = []
        seen = set()

        for match in matches:
            if match.diagnosis_type == "interim":
                # Avoid duplicates
                key = match.diagnosis.lower()
                if key not in seen:
                    seen.add(key)
                    interim.append(InterimDiagnosis(
                        diagnosis=match.diagnosis,
                        basis=None,  # Would need more context analysis
                        timing=self._extract_timing(match.context),
                    ))

        return interim

    def _process_final_diagnosis(
        self, matches: list[DiagnosisMatch]
    ) -> Optional[FinalDiagnosis]:
        """Process diagnosis matches to find the final diagnosis."""
        final_matches = [m for m in matches if m.diagnosis_type == "final"]

        if not final_matches:
            return None

        # Get highest confidence match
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


def extract_locally(
    text: str,
    config_path: Optional[str | Path] = None,
) -> ExtractedData:
    """
    Convenience function to extract information locally (no API).

    Args:
        text: The full text of the case report
        config_path: Path to diagnosis terms YAML config

    Returns:
        ExtractedData object with all extracted information
    """
    extractor = LocalExtractor(config_path)
    return extractor.extract(text)

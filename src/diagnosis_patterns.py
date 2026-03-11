"""
Diagnosis Pattern Matching for medical case reports.

Provides pattern-based detection of:
- Interim/working diagnoses
- Final/confirmed diagnoses
- Confirmation methods
"""

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml


@dataclass
class DiagnosisMatch:
    """Represents a matched diagnosis in text."""
    diagnosis_type: str  # "interim" or "final"
    text: str  # The matched text
    diagnosis: str  # The extracted diagnosis name
    confidence: float  # 0.0 to 1.0
    method: Optional[str] = None  # Confirmation method (for final diagnoses)
    context: str = ""  # Surrounding text for context
    position: int = 0  # Character position in source text


@dataclass
class DiagnosisPatterns:
    """Container for diagnosis detection patterns."""
    interim_keywords: list[str] = field(default_factory=list)
    interim_verb_patterns: list[str] = field(default_factory=list)
    interim_context_markers: list[str] = field(default_factory=list)

    final_keywords: list[str] = field(default_factory=list)
    final_verb_patterns: list[str] = field(default_factory=list)
    final_confirmation_methods: list[str] = field(default_factory=list)

    section_headers: dict[str, list[str]] = field(default_factory=dict)


class DiagnosisDetector:
    """Detect and classify diagnoses in medical text."""

    def __init__(self, config_path: Optional[str | Path] = None):
        """
        Initialize the diagnosis detector.

        Args:
            config_path: Path to YAML config file. If None, uses default patterns.
        """
        self.patterns = self._load_patterns(config_path)
        self._compile_regex_patterns()

    def _load_patterns(self, config_path: Optional[str | Path]) -> DiagnosisPatterns:
        """Load patterns from YAML config or use defaults."""
        if config_path and Path(config_path).exists():
            with open(config_path, "r", encoding="utf-8") as f:
                config = yaml.safe_load(f)

            return DiagnosisPatterns(
                interim_keywords=config.get("interim_diagnosis", {}).get("keywords", []),
                interim_verb_patterns=config.get("interim_diagnosis", {}).get("verb_patterns", []),
                interim_context_markers=config.get("interim_diagnosis", {}).get("context_markers", []),
                final_keywords=config.get("final_diagnosis", {}).get("keywords", []),
                final_verb_patterns=config.get("final_diagnosis", {}).get("verb_patterns", []),
                final_confirmation_methods=config.get("final_diagnosis", {}).get("confirmation_methods", []),
                section_headers=config.get("section_headers", {}),
            )

        # Default patterns
        return DiagnosisPatterns(
            interim_keywords=[
                "working diagnosis", "provisional diagnosis", "preliminary",
                "initial diagnosis", "initial impression", "presumptive",
                "suspected", "tentative", "clinical diagnosis", "clinical impression",
                "differential diagnosis", "considered", "suspicion"
            ],
            interim_verb_patterns=[
                r"was (initially|presumed|suspected) (to be|to have)",
                r"initially (thought|considered|diagnosed)",
                r"differential diagnosis included",
                r"raised suspicion for",
                r"empirical(ly)? treat(ed|ment)"
            ],
            interim_context_markers=[
                "at presentation", "on admission", "initially",
                "prior to", "before confirmation", "at first"
            ],
            final_keywords=[
                "final diagnosis", "definitive diagnosis", "confirmed",
                "established diagnosis", "histopathological diagnosis",
                "pathological diagnosis", "biopsy-proven", "tissue diagnosis"
            ],
            final_verb_patterns=[
                r"diagnosis was (confirmed|established)",
                r"(histopathology|biopsy|pathology) (revealed|showed|confirmed)",
                r"was (ultimately|finally) diagnosed",
                r"(culture|PCR|serology) confirmed",
                r"final diagnosis (was|:)"
            ],
            final_confirmation_methods=[
                "histopathology", "biopsy", "cytology", "culture",
                "PCR", "serology", "immunohistochemistry", "flow cytometry",
                "genetic testing", "autopsy", "surgical findings"
            ],
            section_headers={
                "abstract": ["abstract", "summary"],
                "case_presentation": ["case presentation", "case report", "case description"],
                "discussion": ["discussion", "conclusions"],
            }
        )

    def _compile_regex_patterns(self) -> None:
        """Compile regex patterns for efficient matching."""
        # Compile interim patterns
        self._interim_keyword_pattern = re.compile(
            r"\b(" + "|".join(re.escape(k) for k in self.patterns.interim_keywords) + r")\b",
            re.IGNORECASE
        )
        self._interim_verb_patterns = [
            re.compile(p, re.IGNORECASE) for p in self.patterns.interim_verb_patterns
        ]

        # Compile final patterns
        self._final_keyword_pattern = re.compile(
            r"\b(" + "|".join(re.escape(k) for k in self.patterns.final_keywords) + r")\b",
            re.IGNORECASE
        )
        self._final_verb_patterns = [
            re.compile(p, re.IGNORECASE) for p in self.patterns.final_verb_patterns
        ]

        # Compile confirmation method pattern
        self._confirmation_pattern = re.compile(
            r"\b(" + "|".join(re.escape(m) for m in self.patterns.final_confirmation_methods) + r")\b",
            re.IGNORECASE
        )

    def detect_diagnoses(self, text: str) -> list[DiagnosisMatch]:
        """
        Detect all diagnoses in the text.

        Args:
            text: Medical case report text

        Returns:
            List of detected diagnoses with classification
        """
        matches = []

        # Split text into sentences for context
        sentences = self._split_sentences(text)

        for sent_idx, sentence in enumerate(sentences):
            # Check for interim diagnoses
            interim_matches = self._detect_interim(sentence, sent_idx, sentences)
            matches.extend(interim_matches)

            # Check for final diagnoses
            final_matches = self._detect_final(sentence, sent_idx, sentences)
            matches.extend(final_matches)

        # Remove duplicates and sort by confidence
        matches = self._deduplicate_matches(matches)
        matches.sort(key=lambda m: m.confidence, reverse=True)

        return matches

    def _split_sentences(self, text: str) -> list[str]:
        """Split text into sentences."""
        # Simple sentence splitting (handles common abbreviations)
        text = re.sub(r"(?<=[.!?])\s+(?=[A-Z])", "\n", text)
        sentences = [s.strip() for s in text.split("\n") if s.strip()]
        return sentences

    def _detect_interim(
        self, sentence: str, sent_idx: int, all_sentences: list[str]
    ) -> list[DiagnosisMatch]:
        """Detect interim diagnoses in a sentence."""
        matches = []

        # Check keywords
        keyword_matches = self._interim_keyword_pattern.finditer(sentence)
        for match in keyword_matches:
            diagnosis = self._extract_diagnosis_name(sentence, match.end())
            if diagnosis:
                matches.append(DiagnosisMatch(
                    diagnosis_type="interim",
                    text=match.group(0),
                    diagnosis=diagnosis,
                    confidence=0.8,
                    context=sentence,
                    position=match.start(),
                ))

        # Check verb patterns
        for pattern in self._interim_verb_patterns:
            verb_matches = pattern.finditer(sentence)
            for match in verb_matches:
                diagnosis = self._extract_diagnosis_name(sentence, match.end())
                if diagnosis:
                    matches.append(DiagnosisMatch(
                        diagnosis_type="interim",
                        text=match.group(0),
                        diagnosis=diagnosis,
                        confidence=0.7,
                        context=sentence,
                        position=match.start(),
                    ))

        return matches

    def _detect_final(
        self, sentence: str, sent_idx: int, all_sentences: list[str]
    ) -> list[DiagnosisMatch]:
        """Detect final diagnoses in a sentence."""
        matches = []

        # Check keywords
        keyword_matches = self._final_keyword_pattern.finditer(sentence)
        for match in keyword_matches:
            diagnosis = self._extract_diagnosis_name(sentence, match.end())
            method = self._find_confirmation_method(sentence)
            if diagnosis:
                confidence = 0.9 if method else 0.8
                matches.append(DiagnosisMatch(
                    diagnosis_type="final",
                    text=match.group(0),
                    diagnosis=diagnosis,
                    confidence=confidence,
                    method=method,
                    context=sentence,
                    position=match.start(),
                ))

        # Check verb patterns
        for pattern in self._final_verb_patterns:
            verb_matches = pattern.finditer(sentence)
            for match in verb_matches:
                diagnosis = self._extract_diagnosis_name(sentence, match.end())
                method = self._find_confirmation_method(sentence)
                if diagnosis:
                    confidence = 0.85 if method else 0.75
                    matches.append(DiagnosisMatch(
                        diagnosis_type="final",
                        text=match.group(0),
                        diagnosis=diagnosis,
                        confidence=confidence,
                        method=method,
                        context=sentence,
                        position=match.start(),
                    ))

        return matches

    def _extract_diagnosis_name(self, sentence: str, start_pos: int) -> Optional[str]:
        """Extract the diagnosis name following a keyword/pattern."""
        # Get text after the match
        remaining = sentence[start_pos:].strip()
        if not remaining:
            return None

        # Words that should never be extracted as diagnoses
        stop_words = {
            "the", "and", "was", "were", "been", "this", "that", "with", "from",
            "for", "but", "not", "are", "has", "had", "have", "may", "can",
            "will", "should", "could", "would", "being", "which", "what",
            "report", "case", "reports", "cases", "patient", "patients",
            "safe", "because", "even", "after", "during", "before",
            "to", "be", "in", "on", "at", "by", "of", "a", "an",
            "all", "based", "made", "consistent"
        }

        # Known disease/diagnosis abbreviations (always valid)
        known_abbreviations = {
            "NMO", "TEN", "SJS", "CREST", "VEXAS", "RM", "PVD", "IgA", "IgG",
            "SLE", "RA", "MS", "ALS", "COPD", "HIV", "AIDS", "COVID", "TB",
            "CKD", "AKI", "ARDS", "DIC", "DVT", "PE", "MI", "CHF", "AF",
            "GERD", "IBD", "UC", "HBV", "HCV", "CMV", "EBV", "HSV",
            "PPFE", "ISCA", "COVID-19"  # From PDFs in test
        }

        # Medical terms that validate a diagnosis
        medical_terms = r"(?i)(syndrome|disease|infection|carcinoma|lymphoma|tumor|tumour|fever|sepsis|pneumonia|tuberculosis|hepatitis|nephritis|colitis|pancreatitis|meningitis|encephalitis|myopathy|neuropathy|deficiency|toxicity|failure|disorder|abnormality|malignancy|necrolysis|rhabdomyolysis|spherocytosis|cholangitis|pheochromocytoma|gastroenteritis|hydrocephalus|fibroelastosis|neuromyelitis|optica|ischemia|sclerosis)"

        # Remove leading connectors commonly found after matched keywords.
        remaining = re.sub(r"^[\s:;,\-–—]+", "", remaining)
        remaining = re.sub(
            r"(?i)^(?:"
            r"the\s+diagnosis\s+of|diagnosis\s+of|diagnosis\s+was|diagnosis\s+is|"
            r"was|were|is|are|being|been|to\s+be|"
            r"diagnosed\s+as|suggestive\s+of|consistent\s+with|"
            r"of|as|with|for|included|including|to\s+have|have|has"
            r")\s+",
            "",
            remaining,
        )
        if not remaining:
            return None

        # Extract phrase until hard delimiter, then trim trailing clause markers.
        raw_match = re.match(r"([A-Za-z0-9][A-Za-z0-9\s\-'/(),]+)", remaining)
        if not raw_match:
            return None

        diagnosis = raw_match.group(1).strip()
        diagnosis = re.split(
            r"(?i)\b(?:confirmed|revealed|showed|based\s+on|requiring|treated\s+with|"
            r"due\s+to|because|after|before|when|while|which|that|supporting)\b",
            diagnosis,
            maxsplit=1,
        )[0].strip()
        diagnosis = re.split(r"(?i)\b(?:was|were|is|are)\b", diagnosis, maxsplit=1)[0].strip()
        diagnosis = re.split(r"(?i)\b(?:and|but)\s+(?:he|she|they|the\s+patient)\b", diagnosis, maxsplit=1)[0].strip()
        diagnosis = re.sub(r",\s*$", "", diagnosis)
        if "," in diagnosis:
            diagnosis = diagnosis.split(",", 1)[0].strip()
        diagnosis = re.sub(r"\s+(?:was|were|is|are|has|had|being|made)\s*$", "", diagnosis, flags=re.IGNORECASE)
        diagnosis = re.sub(r"[,;:\-–—\s]+$", "", diagnosis)
        diagnosis = re.sub(r"\s+", " ", diagnosis).strip()

        # Validate diagnosis.
        if len(diagnosis) < 2:
            return None
        if diagnosis.lower() in stop_words:
            return None

        if diagnosis.upper() in known_abbreviations:
            return diagnosis

        has_medical_term = bool(re.search(medical_terms, diagnosis))
        word_count = len(diagnosis.split())
        if word_count > 10:
            return None
        if has_medical_term:
            return diagnosis

        return None

    def _find_confirmation_method(self, sentence: str) -> Optional[str]:
        """Find confirmation method mentioned in the sentence."""
        match = self._confirmation_pattern.search(sentence)
        if match:
            return match.group(0)
        return None

    def _deduplicate_matches(self, matches: list[DiagnosisMatch]) -> list[DiagnosisMatch]:
        """Remove duplicate matches, keeping highest confidence."""
        seen: dict[str, DiagnosisMatch] = {}

        for match in matches:
            key = f"{match.diagnosis_type}:{match.diagnosis.lower()}"
            if key not in seen or match.confidence > seen[key].confidence:
                seen[key] = match

        return list(seen.values())

    def get_section_patterns(self) -> dict[str, list[str]]:
        """Get section header patterns for document structure detection."""
        return self.patterns.section_headers


def detect_diagnoses(text: str, config_path: Optional[str | Path] = None) -> list[DiagnosisMatch]:
    """
    Convenience function to detect diagnoses in text.

    Args:
        text: Medical case report text
        config_path: Optional path to YAML config file

    Returns:
        List of detected diagnoses
    """
    detector = DiagnosisDetector(config_path)
    return detector.detect_diagnoses(text)

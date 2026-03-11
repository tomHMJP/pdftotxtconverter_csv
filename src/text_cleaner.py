"""
Text Cleaner for PDF-extracted text.

Handles:
- Whitespace normalization
- Hyphenation repair
- PDF artifact removal
- Unicode normalization
"""

import re
import unicodedata


class TextCleaner:
    """Clean and normalize text extracted from PDFs."""

    # Common PDF artifacts to remove
    ARTIFACTS = [
        r"\x00",  # Null bytes
        r"\ufffd",  # Replacement character
        r"[\x01-\x08\x0b\x0c\x0e-\x1f]",  # Control characters
        r"\u2028",  # Line separator
        r"\u2029",  # Paragraph separator
        r"\(cid:\d+\)",  # CID encoded characters (unreadable glyphs)
    ]

    # Ligatures to expand
    LIGATURES = {
        "\ufb00": "ff",
        "\ufb01": "fi",
        "\ufb02": "fl",
        "\ufb03": "ffi",
        "\ufb04": "ffl",
        "\ufb05": "st",
        "\ufb06": "st",
    }

    # Common OCR/PDF errors
    OCR_CORRECTIONS = {
        r"\bl\b(?=\s*\d)": "1",  # 'l' before numbers often means '1'
        r"(?<=\d)l(?=\d)": "1",  # 'l' between digits
        r"(?<=\d)O(?=\d)": "0",  # 'O' between digits
    }

    def __init__(self, fix_hyphenation: bool = True, normalize_unicode: bool = True):
        """
        Initialize the text cleaner.

        Args:
            fix_hyphenation: Whether to repair line-end hyphenation
            normalize_unicode: Whether to normalize Unicode characters
        """
        self.fix_hyphenation = fix_hyphenation
        self.normalize_unicode = normalize_unicode

    def clean(self, text: str) -> str:
        """
        Clean and normalize text.

        Args:
            text: Raw text from PDF extraction

        Returns:
            Cleaned text
        """
        if not text:
            return ""

        # Step 1: Remove PDF artifacts
        text = self._remove_artifacts(text)

        # Step 2: Normalize Unicode
        if self.normalize_unicode:
            text = self._normalize_unicode(text)

        # Step 3: Expand ligatures
        text = self._expand_ligatures(text)

        # Step 4: Fix hyphenation
        if self.fix_hyphenation:
            text = self._fix_hyphenation(text)

        # Step 5: Join spurious line breaks (from PDF column extraction)
        text = self._join_broken_lines(text)

        # Step 6: Normalize whitespace
        text = self._normalize_whitespace(text)

        # Step 7: Fix common issues
        text = self._fix_common_issues(text)

        return text.strip()

    def _remove_artifacts(self, text: str) -> str:
        """Remove PDF extraction artifacts."""
        for pattern in self.ARTIFACTS:
            text = re.sub(pattern, "", text)
        return text

    def _normalize_unicode(self, text: str) -> str:
        """Normalize Unicode characters."""
        # Fix garbled Shift-JIS characters BEFORE NFKC normalization
        g = {
            "ﾂｩ": "×", "ﾎｼ": "μ", "ﾂｾ": "±", "ﾂｰ": "°", "ﾃ": "×",
            "ﾎｳ": "γ", "竏": "-", "ﾂｫ": "×", "ﾂｬ": "±",
            "ツゥ": "×", "ホシ": "μ", "ツェ": "±", "ツー": "°", "テ": "×", "ホウ": "γ",
        }
        for o, n in g.items():
            text = text.replace(o, n)

        # NFKC normalization: compatibility decomposition + canonical composition
        text = unicodedata.normalize("NFKC", text)

        # Replace common Unicode variants
        replacements = {
            "\u2018": "'",  # Left single quote
            "\u2019": "'",  # Right single quote
            "\u201c": '"',  # Left double quote
            "\u201d": '"',  # Right double quote
            "\u2013": "-",  # En dash
            "\u2014": " - ",  # Em dash
            "\u2026": "...",  # Ellipsis
            "\u00a0": " ",  # Non-breaking space
            "\u200b": "",  # Zero-width space
            "\u200c": "",  # Zero-width non-joiner
            "\u200d": "",  # Zero-width joiner
            "\ufeff": "",  # BOM
        }

        for old, new in replacements.items():
            text = text.replace(old, new)

        # Fix scientific notation patterns
        # Pattern: "18.3 × 104/μL" -> "18.3 × 10^4/μL"
        text = re.sub(r"(\d+\.?\d*)\s*[×x]\s*10(\d)(/μL)", r"\1 × 10^\2\3", text)

        # Fix © used as multiplication sign in scientific notation
        # Pattern: number © number (e.g., "251 © 104" -> "251 × 10^4")
        text = re.sub(r"(\d+)\s*©\s*10(\d)", r"\1 × 10^\2", text)

        # Fix © used as magnification in microscopy (e.g., "©40" -> "×40", "©100" -> "×100")
        text = re.sub(r"\(©(\d+)\)", r"(×\1)", text)
        text = re.sub(r"©(\d{2,3})\)", r"×\1)", text)
        text = re.sub(r"\(ﾃ(\d+)\)", r"(×\1)", text)  # Garbled × in parentheses

        # Fix trademark/registered symbols
        # "Seiroganµ" is likely "Seirogan®" (registered trademark)
        text = re.sub(r"(\w+)µ\)", r"\1®)", text)
        text = re.sub(r"(\w+)μ\)", r"\1®)", text)  # Also check for μ as ®

        return text

    def _expand_ligatures(self, text: str) -> str:
        """Expand typographic ligatures."""
        for ligature, expansion in self.LIGATURES.items():
            text = text.replace(ligature, expansion)
        return text

    def _fix_hyphenation(self, text: str) -> str:
        """
        Repair words split across lines with hyphens.

        Handles patterns like:
        - "diag-\nnosis" -> "diagnosis"
        - "pre-\n  sentation" -> "presentation"
        """
        # Pattern: word-part + hyphen + newline + optional spaces + word-continuation
        # Only join if the result looks like a valid word (lowercase continuation)
        pattern = r"(\w+)-\s*\n\s*([a-z]+)"

        def should_join(match: re.Match) -> str:
            """Decide whether to join hyphenated words."""
            before = match.group(1)
            after = match.group(2)

            # Don't join if 'after' starts with capital (likely new sentence)
            if after[0].isupper():
                return match.group(0)

            # Don't join common hyphenated prefixes
            hyphenated_prefixes = {
                "pre", "post", "anti", "non", "self", "co", "ex", "re",
                "multi", "semi", "sub", "super", "trans", "ultra", "under",
                "well", "ill", "cross", "high", "low", "mid", "full"
            }
            if before.lower() in hyphenated_prefixes:
                return f"{before}-{after}"

            # Join the words
            return f"{before}{after}"

        text = re.sub(pattern, should_join, text)

        return text

    def _join_broken_lines(self, text: str) -> str:
        """
        Join lines that were incorrectly split by PDF column extraction.

        PDF extraction from multi-column layouts often breaks lines mid-sentence.
        This method rejoins them by detecting patterns like:
        - Line ending without sentence-ending punctuation
        - Next line starting with lowercase letter or continuation words
        """
        lines = text.split("\n")
        result = []
        i = 0

        # Patterns that indicate line should NOT be joined
        # (these are likely section headers or special lines)
        header_patterns = [
            r"^(?:Abstract|Introduction|Background|Case|Discussion|Conclusion|References|Methods|Results|Keywords|Acknowledgment)",
            r"^(?:Figure|Table|Fig\.)\s*\d+",
            r"^\d+\.\s+[A-Z]",  # Numbered sections like "1. Introduction"
            r"^[A-Z][A-Z\s]+$",  # ALL CAPS headers
        ]

        while i < len(lines):
            current = lines[i].strip()

            if not current:
                result.append("")
                i += 1
                continue

            # Check if this is a header line that shouldn't be joined
            is_header = any(re.match(p, current, re.IGNORECASE) for p in header_patterns)

            # Look ahead to potentially join with next line
            while i + 1 < len(lines) and not is_header:
                next_line = lines[i + 1].strip()

                if not next_line:
                    break

                # Check if next line is a header
                next_is_header = any(re.match(p, next_line, re.IGNORECASE) for p in header_patterns)
                if next_is_header:
                    break

                # Conditions to join lines:
                # 1. Current line doesn't end with sentence-ending punctuation
                # 2. Next line starts with lowercase OR continuation word
                # 3. Current line is not too short (likely a title/header)

                ends_sentence = bool(re.search(r"[.!?:;]\s*$", current))
                ends_with_comma = current.endswith(",")
                next_starts_lower = next_line and next_line[0].islower()
                next_is_continuation = bool(re.match(
                    r"^(?:and|or|but|for|with|in|of|to|the|a|an|that|which|who|where|when|as|by|from|at|on|into|through|during|before|after|above|below|between|under|over|out|up|down|off|away|about|against|along|among|around|behind|beneath|beside|besides|beyond|despite|except|inside|outside|since|toward|towards|upon|within|without)\s",
                    next_line, re.IGNORECASE
                ))

                # Join if:
                # - doesn't end sentence and next starts with lowercase
                # - ends with comma (list continuation)
                # - next line is a continuation word
                should_join = (
                    (not ends_sentence and next_starts_lower) or
                    ends_with_comma or
                    (not ends_sentence and next_is_continuation)
                )

                # Don't join very short lines (likely headers) unless it ends with comma
                if len(current) < 20 and not ends_with_comma:
                    should_join = False

                # Don't join if current line looks complete (has period and good length)
                if ends_sentence and len(current) > 50:
                    should_join = False

                if should_join:
                    # Join with space
                    current = current + " " + next_line
                    i += 1
                else:
                    break

            result.append(current)
            i += 1

        return "\n".join(result)

    def _normalize_whitespace(self, text: str) -> str:
        """Normalize whitespace while preserving paragraph structure."""
        # Replace multiple spaces with single space
        text = re.sub(r"[ \t]+", " ", text)

        # Normalize line endings
        text = text.replace("\r\n", "\n").replace("\r", "\n")

        # Remove space before punctuation
        text = re.sub(r"\s+([.,;:!?)])", r"\1", text)

        # Add space after punctuation if missing (but not for decimals)
        text = re.sub(r"([.,;:!?])([A-Za-z])", r"\1 \2", text)

        # Collapse multiple newlines to max 2 (paragraph break)
        text = re.sub(r"\n{3,}", "\n\n", text)

        # Remove leading/trailing whitespace from lines
        lines = [line.strip() for line in text.split("\n")]
        text = "\n".join(lines)

        return text

    def _fix_common_issues(self, text: str) -> str:
        """Fix common PDF extraction issues."""
        # Fix spacing around parentheses
        text = re.sub(r"\(\s+", "(", text)
        text = re.sub(r"\s+\)", ")", text)

        # Fix spacing around brackets
        text = re.sub(r"\[\s+", "[", text)
        text = re.sub(r"\s+\]", "]", text)

        # Fix multiple periods
        text = re.sub(r"\.{2,}", ".", text)

        # Fix spacing issues with references like "[1]"
        text = re.sub(r"\s+(\[\d+\])", r" \1", text)

        # Remove isolated single characters (often artifacts)
        text = re.sub(r"\n\s*[a-zA-Z]\s*\n", "\n", text)

        # Fix common medical abbreviations spacing
        text = re.sub(r"(\d+)\s*mg\b", r"\1 mg", text, flags=re.IGNORECASE)
        text = re.sub(r"(\d+)\s*ml\b", r"\1 mL", text, flags=re.IGNORECASE)
        text = re.sub(r"(\d+)\s*kg\b", r"\1 kg", text, flags=re.IGNORECASE)

        return text


def clean_text(text: str) -> str:
    """
    Convenience function to clean text.

    Args:
        text: Raw text from PDF extraction

    Returns:
        Cleaned text
    """
    cleaner = TextCleaner()
    return cleaner.clean(text)

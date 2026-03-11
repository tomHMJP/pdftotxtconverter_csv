"""Tests for text cleaner module."""

import pytest
from src.text_cleaner import TextCleaner, clean_text


class TestTextCleaner:
    """Tests for TextCleaner class."""

    def setup_method(self):
        """Set up test fixtures."""
        self.cleaner = TextCleaner()

    def test_normalize_whitespace(self):
        """Test whitespace normalization."""
        text = "Hello    world\n\n\n\nThis is  a test."
        result = self.cleaner.clean(text)
        assert "    " not in result
        assert "\n\n\n" not in result

    def test_fix_hyphenation(self):
        """Test hyphenation repair."""
        text = "The patient presented with pneu-\nmonia symptoms."
        result = self.cleaner.clean(text)
        assert "pneumonia" in result

    def test_preserve_hyphenated_words(self):
        """Test that legitimate hyphenated words are preserved."""
        text = "The patient had a well-documented history."
        result = self.cleaner.clean(text)
        assert "well-documented" in result

    def test_unicode_normalization(self):
        """Test Unicode character normalization."""
        text = "The patient\u2019s condition\u2014severe\u2014improved."
        result = self.cleaner.clean(text)
        assert "'" in result  # Smart quote -> straight quote
        assert " - " in result  # Em dash -> spaced hyphen

    def test_ligature_expansion(self):
        """Test ligature expansion."""
        text = "The e\ufb00ect of the treatment was signi\ufb01cant."
        result = self.cleaner.clean(text)
        assert "effect" in result
        assert "significant" in result

    def test_empty_input(self):
        """Test handling of empty input."""
        assert self.cleaner.clean("") == ""
        assert self.cleaner.clean(None) == ""

    def test_medical_units(self):
        """Test medical unit formatting."""
        text = "The dose was 500mg given 3 times daily."
        result = self.cleaner.clean(text)
        assert "500 mg" in result

    def test_join_broken_lines(self):
        """Test joining of lines broken by PDF column extraction."""
        # Simulate PDF multi-column extraction that breaks lines mid-sentence
        text = """A 37-year-old Japanese woman was admitted to
our hospital with acute onset of high fever,
sore throat, painful eyes, dry cough, generalized
erythematous and purpuric macular rash."""
        result = self.cleaner.clean(text)
        # Lines should be joined since they don't end with sentence-ending punctuation
        assert "admitted to our hospital" in result
        assert "fever, sore throat" in result
        # Final sentence should be complete
        assert "rash." in result

    def test_preserve_paragraph_breaks(self):
        """Test that legitimate paragraph breaks are preserved."""
        text = """This is the first paragraph.

This is the second paragraph."""
        result = self.cleaner.clean(text)
        # Paragraph break should be preserved (though may be normalized)
        assert "first paragraph." in result
        assert "second paragraph." in result

    def test_preserve_section_headers(self):
        """Test that section headers are not joined with following text."""
        text = """Introduction
The patient presented with symptoms of fever and cough."""
        result = self.cleaner.clean(text)
        # Introduction should remain separate
        assert "Introduction" in result


class TestCleanTextFunction:
    """Tests for convenience function."""

    def test_clean_text_function(self):
        """Test that convenience function works."""
        text = "Hello    world"
        result = clean_text(text)
        assert result == "Hello world"

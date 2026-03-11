"""Tests for diagnosis patterns module."""

import pytest
from src.diagnosis_patterns import DiagnosisDetector, detect_diagnoses


class TestDiagnosisDetector:
    """Tests for DiagnosisDetector class."""

    def setup_method(self):
        """Set up test fixtures."""
        self.detector = DiagnosisDetector()

    def test_detect_interim_diagnosis_keyword(self):
        """Test detection of interim diagnosis via keyword."""
        text = "The working diagnosis was community-acquired pneumonia."
        matches = self.detector.detect_diagnoses(text)

        interim_matches = [m for m in matches if m.diagnosis_type == "interim"]
        assert len(interim_matches) >= 1
        assert any("pneumonia" in m.diagnosis.lower() for m in interim_matches)

    def test_detect_final_diagnosis_keyword(self):
        """Test detection of final diagnosis via keyword."""
        text = "The final diagnosis was pulmonary tuberculosis confirmed by culture."
        matches = self.detector.detect_diagnoses(text)

        final_matches = [m for m in matches if m.diagnosis_type == "final"]
        assert len(final_matches) >= 1
        assert any("tuberculosis" in m.diagnosis.lower() for m in final_matches)

    def test_detect_confirmation_method(self):
        """Test detection of confirmation method."""
        text = "Histopathology confirmed the diagnosis of adenocarcinoma."
        matches = self.detector.detect_diagnoses(text)

        final_matches = [m for m in matches if m.diagnosis_type == "final"]
        assert len(final_matches) >= 1
        # Should have confirmation method
        method_matches = [m for m in final_matches if m.method]
        assert len(method_matches) >= 1

    def test_detect_verb_pattern_interim(self):
        """Test detection via verb pattern for interim diagnosis."""
        text = "The patient was initially suspected to have meningitis."
        matches = self.detector.detect_diagnoses(text)

        interim_matches = [m for m in matches if m.diagnosis_type == "interim"]
        assert len(interim_matches) >= 1

    def test_detect_verb_pattern_final(self):
        """Test detection via verb pattern for final diagnosis."""
        text = "PCR confirmed the diagnosis of COVID-19."
        matches = self.detector.detect_diagnoses(text)

        final_matches = [m for m in matches if m.diagnosis_type == "final"]
        assert len(final_matches) >= 1

    def test_differential_diagnosis(self):
        """Test detection of differential diagnoses as interim."""
        text = "Differential diagnosis included lymphoma and sarcoidosis."
        matches = self.detector.detect_diagnoses(text)

        interim_matches = [m for m in matches if m.diagnosis_type == "interim"]
        assert len(interim_matches) >= 1

    def test_empty_input(self):
        """Test handling of empty input."""
        matches = self.detector.detect_diagnoses("")
        assert matches == []

    def test_no_diagnosis_text(self):
        """Test text without any diagnosis mentions."""
        text = "The weather was nice today."
        matches = self.detector.detect_diagnoses(text)
        assert len(matches) == 0


class TestDetectDiagnosesFunction:
    """Tests for convenience function."""

    def test_detect_diagnoses_function(self):
        """Test that convenience function works."""
        text = "Final diagnosis was sepsis."
        matches = detect_diagnoses(text)
        assert len(matches) >= 1

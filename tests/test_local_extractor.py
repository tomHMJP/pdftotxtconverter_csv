"""Regression tests for LocalExtractor heuristics."""

from src.local_extractor import LocalExtractor


def test_extract_title_from_top_multiline_block():
    extractor = LocalExtractor()
    text = """Intractable Hiccups and Nausea as a Principal Symptom
of Neuromyelitis Optica in a Patient with a Prior History
of Miller-Fisher Syndrome
Shuku Sato, MD,1 Aya Terane, MD,1
Case Report
A 69-year-old female presented with nausea and vomiting.
"""

    data = extractor.extract(text)
    assert data.title == (
        "Intractable Hiccups and Nausea as a Principal Symptom "
        "of Neuromyelitis Optica in a Patient with a Prior History "
        "of Miller-Fisher Syndrome"
    )
    assert "Intractable Hiccups" not in data.bibliographic_info.authors


def test_extract_split_title_fragment():
    extractor = LocalExtractor()
    text = """JHGM
2019:1-3
― Case report ―
A case of pseudo-pheochromocytoma possibly induced
1)Department of General Internal Medicine, Osaka University Hospital
Abstract
by a preceding respiratory infection
Hideharu Hagiya1,2)※
Case presentation
A 30-year-old Japanese man presented with headache and malaise.
"""

    data = extractor.extract(text)
    assert data.title == "A case of pseudo-pheochromocytoma possibly induced by a preceding respiratory infection"


def test_extract_bibliographic_year_and_journal():
    extractor = LocalExtractor()
    text = """Journal of General and Family Medicine
2016, vol. 17, no. 1, p. 99-104.
Case Report
A 69-year-old female presented with intractable nausea and vomiting.
"""

    bib = extractor._extract_bibliographic_info(text)
    assert bib.year == "2016"
    assert bib.journal == "Journal of General and Family Medicine"


def test_clean_case_content_removes_table_figure_noise():
    extractor = LocalExtractor()
    raw_case = """[Case] 18-year-old woman with fever and malaise.
Table 1 Hematology and biochemical data on admission WBC 11.16 x 10^3/uL CRP 0.64 mg/dL
The time course of WBC, serum creatinine value (CRE) and serum C-reactive protein (CRP).
The time course of serum creatine phosphokinase (CPK) value, serum aspartate aminotransferase (AST) value.
reported severe right-side abdominal pain after she was hospitalized.
had eaten barbecued chicken 4 days before she developed the fever.
"""

    cleaned = extractor._clean_case_content(raw_case)
    assert "Table 1" not in cleaned
    assert "time course of WBC" not in cleaned
    assert "time course of serum creatine phosphokinase" not in cleaned
    assert "had eaten barbecued chicken" in cleaned


def test_extract_title_ignores_affiliation_line():
    extractor = LocalExtractor()
    text = """Good Syndrome Occurred in a Patient
a Prolonged Time after Thymectomy:
A Case Report and Literature Review of Cases in Japan
1 Kyorin University School of Medicine, Department of Respiratory Medicine
Keywords: Good syndrome
"""

    data = extractor.extract(text)
    assert data.title == (
        "Good Syndrome Occurred in a Patient a Prolonged Time after Thymectomy: "
        "A Case Report and Literature Review of Cases in Japan"
    )


def test_extract_title_case_report_line_break():
    extractor = LocalExtractor()
    text = """Left Vocal Cord Paralysis in Idiopathic Pleuroparenchymal Fibroelastosis: A
Case Report
Abstract:
"""
    data = extractor.extract(text)
    assert data.title == "Left Vocal Cord Paralysis in Idiopathic Pleuroparenchymal Fibroelastosis: A Case Report"

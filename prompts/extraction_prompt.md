# Medical Case Report Extraction Prompt

You are a medical information extraction specialist. Your task is to extract structured information from a medical case report.

## Input
You will receive the full text of a medical case report extracted from a PDF.

## Output Format
Return a JSON object with the following structure. Use `null` for any fields that cannot be determined from the text.

```json
{
  "bibliographic_info": {
    "authors": ["Author One", "Author Two"],
    "journal": "Journal Name",
    "year": "2024",
    "volume": "10",
    "issue": "2",
    "pages": "123-130",
    "doi": "10.1234/example.doi"
  },
  "title": "Full title of the case report",
  "abstract": "Full abstract text",
  "case_presentation": "Full case presentation text",
  "interim_diagnoses": [
    {
      "diagnosis": "Name of the interim/working diagnosis",
      "basis": "What evidence led to this diagnosis",
      "timing": "When in the clinical course this diagnosis was made"
    }
  ],
  "final_diagnosis": {
    "diagnosis": "Name of the final/confirmed diagnosis",
    "confirmation_method": "How the diagnosis was confirmed (e.g., histopathology, culture)"
  },
  "discussion": "Full discussion text"
}
```

## Extraction Guidelines

### Bibliographic Information
- Extract author names in the format "FirstName LastName" or as they appear
- Journal name should be the full name, not abbreviation if available
- DOI typically starts with "10." and may be prefixed with "doi:", "https://doi.org/", etc.

### Title
- Extract the complete title of the case report
- Include subtitles if present, separated by a colon

### Abstract
- Extract the full abstract/summary section
- Include structured abstract headings if present (Background, Case, Conclusion)

### Case Presentation
- Extract the complete case presentation, including:
  - Patient demographics (age, sex)
  - Chief complaint / presenting symptoms
  - Medical history
  - Physical examination findings
  - Laboratory results
  - Imaging findings
  - Clinical course
  - Treatment administered

### Interim Diagnoses
Identify diagnoses that were considered **before** the final diagnosis was confirmed. Look for:

**Keywords indicating interim diagnosis:**
- working diagnosis, provisional diagnosis, preliminary diagnosis
- initial diagnosis, initial impression, presumptive diagnosis
- suspected diagnosis, tentative diagnosis
- clinical diagnosis, clinical impression
- differential diagnosis

**Phrases indicating interim diagnosis:**
- "was initially thought to be..."
- "was suspected to have..."
- "differential diagnosis included..."
- "empirically treated for..."
- "working diagnosis of X was made"

For each interim diagnosis, extract:
1. **diagnosis**: The specific condition being considered
2. **basis**: The clinical reasoning (symptoms, test results that suggested it)
3. **timing**: When in the case timeline (e.g., "at presentation", "on day 3")

### Final Diagnosis
Identify the definitive diagnosis that was ultimately confirmed. Look for:

**Keywords indicating final diagnosis:**
- final diagnosis, definitive diagnosis
- confirmed diagnosis, established diagnosis
- histopathological diagnosis, pathological diagnosis
- biopsy-proven, tissue diagnosis

**Phrases indicating final diagnosis:**
- "diagnosis was confirmed by..."
- "histopathology revealed..."
- "culture grew..."
- "was ultimately diagnosed with..."
- "final diagnosis was..."

Extract:
1. **diagnosis**: The confirmed condition
2. **confirmation_method**: How it was confirmed (histopathology, PCR, culture, serology, etc.)

### Discussion
- Extract the complete discussion/conclusion section
- Include key learning points if separately listed

## Important Notes

1. **Distinguish interim from final diagnoses carefully:**
   - Interim diagnoses are working hypotheses during the diagnostic process
   - Final diagnosis is the confirmed diagnosis, usually verified by definitive testing

2. **Multiple interim diagnoses are common** - capture all that are mentioned

3. **If no clear interim diagnoses are mentioned**, the `interim_diagnoses` array should be empty `[]`

4. **Preserve medical terminology** exactly as written in the source

5. **Do not infer information** that is not explicitly stated in the text

6. **Section boundaries** may not be clearly marked - use content analysis to identify sections

## Example Interim vs Final Diagnosis

**Interim:**
"On admission, the patient was suspected to have community-acquired pneumonia based on fever, cough, and chest X-ray infiltrates. Empirical antibiotics were started."

→ `{"diagnosis": "community-acquired pneumonia", "basis": "fever, cough, chest X-ray infiltrates", "timing": "on admission"}`

**Final:**
"Bronchoalveolar lavage culture grew Mycobacterium tuberculosis. The final diagnosis was pulmonary tuberculosis."

→ `{"diagnosis": "pulmonary tuberculosis", "confirmation_method": "bronchoalveolar lavage culture"}`

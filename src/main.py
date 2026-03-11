"""
CLI entry point for the Case Report PDF Pipeline.

Usage:
    python -m src.main input.pdf -o output.csv --local
    python -m src.main ./pdfs/ -o results.csv --grobid
    python -m src.main ./pdfs/ -o results.csv --verbose
"""

from pathlib import Path
from typing import Optional, Union

import click
from tqdm import tqdm

from .csv_exporter import CSVExporter, ExportConfig
from .extractor import CaseReportExtractor, ExtractedData, BibliographicInfo
from .local_extractor import LocalExtractor
from .pdf_parser import PDFParser
from .text_cleaner import TextCleaner


def process_pdf_with_text(
    pdf_path: Path,
    parser: PDFParser,
    cleaner: TextCleaner,
    extractor: Union[CaseReportExtractor, LocalExtractor],
    verbose: bool = False,
    mode_name: str = "local",
) -> ExtractedData:
    """
    Process a single PDF file using text extraction (local or API mode).

    Args:
        pdf_path: Path to the PDF file
        parser: PDF parser instance
        cleaner: Text cleaner instance
        extractor: Extractor instance (API or local)
        verbose: Whether to print verbose output
        mode_name: Mode name for logging

    Returns:
        ExtractedData with results or error
    """
    try:
        # Step 1: Parse PDF
        if verbose:
            click.echo(f"  Parsing PDF...")
        raw_text = parser.parse(pdf_path)

        # Step 2: Clean text
        if verbose:
            click.echo(f"  Cleaning text ({len(raw_text)} chars)...")
        cleaned_text = cleaner.clean(raw_text)

        if verbose:
            click.echo(f"  Cleaned text: {len(cleaned_text)} chars")

        # Step 3: Extract information
        if verbose:
            click.echo(f"  Extracting information via {mode_name}...")
        data = extractor.extract(cleaned_text)

        if verbose:
            if data.error:
                click.echo(f"  Error: {data.error}")
            else:
                title_preview = data.title[:50] if data.title else 'N/A'
                click.echo(f"  Extracted: title='{title_preview}...'")
                click.echo(f"  Interim diagnoses: {len(data.interim_diagnoses)}")
                if data.final_diagnosis:
                    click.echo(f"  Final diagnosis: {data.final_diagnosis.diagnosis}")

        return data

    except Exception as e:
        if verbose:
            click.echo(f"  Error processing: {e}", err=True)
        return ExtractedData(
            bibliographic_info=BibliographicInfo(),
            error=str(e)
        )


def process_pdf_with_grobid(
    pdf_path: Path,
    grobid_extractor,
    verbose: bool = False,
) -> ExtractedData:
    """
    Process a single PDF file using GROBID.

    Args:
        pdf_path: Path to the PDF file
        grobid_extractor: GROBID extractor instance
        verbose: Whether to print verbose output

    Returns:
        ExtractedData with results or error
    """
    try:
        if verbose:
            click.echo(f"  Sending to GROBID server...")

        data = grobid_extractor.extract(pdf_path)

        if verbose:
            if data.error:
                click.echo(f"  Error: {data.error}")
            else:
                title_preview = data.title[:50] if data.title else 'N/A'
                click.echo(f"  Extracted: title='{title_preview}...'")
                click.echo(f"  Interim diagnoses: {len(data.interim_diagnoses)}")
                if data.final_diagnosis:
                    click.echo(f"  Final diagnosis: {data.final_diagnosis.diagnosis}")

        return data

    except Exception as e:
        if verbose:
            click.echo(f"  Error processing: {e}", err=True)
        return ExtractedData(
            bibliographic_info=BibliographicInfo(),
            error=str(e)
        )


def find_pdfs(input_path: Path) -> list[Path]:
    """Find all PDF files in the input path."""
    if input_path.is_file():
        if input_path.suffix.lower() == ".pdf":
            return [input_path]
        else:
            raise click.ClickException(f"Not a PDF file: {input_path}")

    if input_path.is_dir():
        pdfs = list(input_path.glob("**/*.pdf"))
        if not pdfs:
            raise click.ClickException(f"No PDF files found in: {input_path}")
        return sorted(pdfs)

    raise click.ClickException(f"Path not found: {input_path}")


@click.command()
@click.argument("input_path", type=click.Path(exists=True, path_type=Path))
@click.option(
    "-o", "--output",
    type=click.Path(path_type=Path),
    default=Path("output/results.csv"),
    help="Output CSV file path",
)
@click.option(
    "--config",
    type=click.Path(exists=True, path_type=Path),
    default=None,
    help="Path to diagnosis terms YAML config",
)
@click.option(
    "--local", "-l",
    is_flag=True,
    default=False,
    help="Use local pattern matching (no API required)",
)
@click.option(
    "--grobid", "-g",
    is_flag=True,
    default=False,
    help="Use GROBID for PDF parsing (recommended for best accuracy)",
)
@click.option(
    "--grobid-url",
    type=str,
    default="http://localhost:8070",
    help="GROBID server URL (default: http://localhost:8070)",
)
@click.option(
    "--ocr",
    is_flag=True,
    default=False,
    help="Enable OCR for scanned PDFs (requires OCRmyPDF)",
)
@click.option(
    "--api-key",
    type=str,
    default=None,
    envvar="ANTHROPIC_API_KEY",
    help="Anthropic API key (or set ANTHROPIC_API_KEY env var)",
)
@click.option(
    "--model",
    type=str,
    default="claude-sonnet-4-20250514",
    help="Claude model to use (default: claude-sonnet-4-20250514)",
)
@click.option(
    "-v", "--verbose",
    is_flag=True,
    default=False,
    help="Enable verbose output",
)
@click.option(
    "--no-full-text",
    is_flag=True,
    default=False,
    help="Exclude full text columns from CSV output",
)
@click.option(
    "--summary-length",
    type=int,
    default=500,
    help="Maximum length for summary columns (default: 500)",
)
def main(
    input_path: Path,
    output: Path,
    config: Optional[Path],
    local: bool,
    grobid: bool,
    grobid_url: str,
    ocr: bool,
    api_key: Optional[str],
    model: str,
    verbose: bool,
    no_full_text: bool,
    summary_length: int,
) -> None:
    """
    Extract structured information from medical case report PDFs.

    INPUT_PATH can be a single PDF file or a directory containing PDF files.

    Extraction modes (choose one):

    \b
    --local     Pattern-based extraction (no external dependencies)
    --grobid    GROBID-based extraction (requires GROBID server)
    (default)   Claude API extraction (requires API key)

    For best results, use --grobid with a running GROBID server:

    \b
    docker run --rm -p 8070:8070 grobid/grobid:0.8.2
    """
    # Determine extraction mode
    use_grobid = grobid
    use_local = local and not grobid
    use_api = not local and not grobid

    # Find PDF files
    pdf_files = find_pdfs(input_path)
    click.echo(f"Found {len(pdf_files)} PDF file(s)")

    # Initialize based on mode
    results: list[tuple[str, ExtractedData]] = []

    if use_grobid:
        # GROBID mode
        from .grobid_extractor import GROBIDExtractor, GROBIDConfig, check_grobid_available

        # Check if GROBID is available
        if not check_grobid_available(grobid_url):
            raise click.ClickException(
                f"GROBID server not available at {grobid_url}.\n"
                "Start GROBID with: docker run --rm -p 8070:8070 grobid/grobid:0.8.2\n"
                "Or use --local for pattern-based extraction."
            )

        click.echo(f"Using GROBID ({grobid_url})")
        if ocr:
            click.echo("  OCR enabled for scanned PDFs")

        grobid_config = GROBIDConfig(
            grobid_url=grobid_url,
            enable_ocr=ocr,
        )
        grobid_extractor = GROBIDExtractor(
            config=grobid_config,
            diagnosis_config_path=config,
        )

        # Process each PDF with GROBID
        with tqdm(pdf_files, desc="Processing PDFs", disable=verbose) as pbar:
            for pdf_path in pbar:
                if verbose:
                    click.echo(f"\nProcessing: {pdf_path.name}")
                else:
                    pbar.set_postfix(file=pdf_path.name[:30])

                data = process_pdf_with_grobid(pdf_path, grobid_extractor, verbose)
                results.append((pdf_path.name, data))

    elif use_local:
        # Local pattern matching mode
        click.echo("Using local pattern matching (no API)")
        extractor: Union[CaseReportExtractor, LocalExtractor] = LocalExtractor(config)

        parser = PDFParser()
        cleaner = TextCleaner()

        with tqdm(pdf_files, desc="Processing PDFs", disable=verbose) as pbar:
            for pdf_path in pbar:
                if verbose:
                    click.echo(f"\nProcessing: {pdf_path.name}")
                else:
                    pbar.set_postfix(file=pdf_path.name[:30])

                data = process_pdf_with_text(
                    pdf_path, parser, cleaner, extractor, verbose, "local pattern matching"
                )
                results.append((pdf_path.name, data))

    else:
        # Claude API mode
        if not api_key:
            raise click.ClickException(
                "Anthropic API key required for API mode.\n"
                "Set ANTHROPIC_API_KEY environment variable, use --api-key option,\n"
                "or use --local (pattern matching) or --grobid (GROBID server)."
            )

        click.echo(f"Using Claude API ({model})")
        extractor = CaseReportExtractor(api_key=api_key, model=model)

        parser = PDFParser()
        cleaner = TextCleaner()

        with tqdm(pdf_files, desc="Processing PDFs", disable=verbose) as pbar:
            for pdf_path in pbar:
                if verbose:
                    click.echo(f"\nProcessing: {pdf_path.name}")
                else:
                    pbar.set_postfix(file=pdf_path.name[:30])

                data = process_pdf_with_text(
                    pdf_path, parser, cleaner, extractor, verbose, f"Claude API ({model})"
                )
                results.append((pdf_path.name, data))

    # Export to CSV
    click.echo(f"\nExporting to: {output}")

    export_config = ExportConfig(
        summary_max_length=summary_length,
        include_full_text=not no_full_text,
    )
    csv_exporter = CSVExporter(export_config)
    csv_exporter.export(results, output)

    # Summary
    success_count = sum(1 for _, data in results if not data.error)
    error_count = len(results) - success_count

    click.echo(f"\nComplete!")
    click.echo(f"  Processed: {len(results)} files")
    click.echo(f"  Success: {success_count}")
    click.echo(f"  Errors: {error_count}")
    click.echo(f"  Output: {output}")

    # Show extraction summary
    if verbose or success_count > 0:
        click.echo("\nExtraction Summary:")
        for filename, data in results:
            if not data.error:
                interim_count = len(data.interim_diagnoses)
                final = data.final_diagnosis.diagnosis if data.final_diagnosis else "N/A"
                click.echo(f"  - {filename}:")
                click.echo(f"      Title: {data.title[:60] if data.title else 'N/A'}...")
                click.echo(f"      Interim diagnoses: {interim_count}")
                click.echo(f"      Final diagnosis: {final}")

    if error_count > 0:
        click.echo("\nFiles with errors:")
        for filename, data in results:
            if data.error:
                click.echo(f"  - {filename}: {data.error[:100]}")


if __name__ == "__main__":
    main()

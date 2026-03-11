# Case Report PDF Pipeline

医学症例報告PDFから構造化情報を抽出するツール。

## 特徴

- **段組レイアウト対応**: 2カラムPDFを正しい読み順で処理
- **ヘッダー/フッター除去**: 繰り返し要素を自動検出・除去
- **診断分類**: 暫定診断と最終診断を自動区別
- **3つの抽出モード**:
  - **GROBID**: 学術PDF専用の高精度構造化（推奨）
  - **Claude API**: AIによる高精度な医学情報抽出
  - **ローカル**: パターンマッチングによるAPI不要の抽出
- **CSV出力**: 人間工学的に整理されたフォーマット

## インストール

```bash
cd case-report-pdf-pipeline
pip install -e .
```

## 必要条件

- Python 3.10+
- 抽出モードに応じて:
  - **GROBID**: Docker
  - **Claude API**: Anthropic API Key
  - **ローカル**: 追加依存なし

## 使用方法

### 1. GROBIDモード（推奨）

GROBIDは学術PDFの構造化に特化したツールで、最も正確な抽出が期待できます。

```bash
# GROBIDサーバーを起動（初回はイメージダウンロードに時間がかかります）
docker run --rm -p 8070:8070 grobid/grobid:0.8.2

# GROBIDモードで処理
python -m src.main "/Users/suzukitomoharu/Desktop/テンポラリ/" -o output/results.csv --grobid

# スキャンPDFにOCRを適用する場合
python -m src.main ./pdfs/ -o results.csv --grobid --ocr
```

### 2. ローカルモード（API不要）

```bash
# パターンマッチングで処理（API不要）
python -m src.main "/Users/suzukitomoharu/Desktop/テンポラリ/" -o output/results.csv --local
```

### 3. Claude APIモード

```bash
# 環境変数を設定
export ANTHROPIC_API_KEY="your-api-key"

# APIモードで処理
python -m src.main "/Users/suzukitomoharu/Desktop/テンポラリ/" -o output/results.csv
```

### オプション一覧

| オプション | 説明 |
|-----------|------|
| `-o, --output` | 出力CSVファイルパス (デフォルト: output/results.csv) |
| `-l, --local` | ローカルパターンマッチングモード |
| `-g, --grobid` | GROBIDモード（推奨） |
| `--grobid-url` | GROBIDサーバーURL (デフォルト: http://localhost:8070) |
| `--ocr` | スキャンPDFにOCR適用 (OCRmyPDF必要) |
| `--config` | 診断用語YAML設定ファイル |
| `--api-key` | Anthropic API Key |
| `--model` | Claudeモデル (デフォルト: claude-sonnet-4-20250514) |
| `-v, --verbose` | 詳細ログ出力 |
| `--no-full-text` | 全文カラムを除外 |
| `--summary-length` | サマリーの最大文字数 (デフォルト: 500) |

## 抽出モードの比較

| モード | 精度 | コスト | セットアップ |
|--------|------|--------|-------------|
| GROBID | ★★★★★ | 無料 | Dockerが必要 |
| Claude API | ★★★★☆ | 〜$0.05/PDF | API Key必要 |
| ローカル | ★★★☆☆ | 無料 | 追加依存なし |

## 出力CSVフォーマット

| カラム | 説明 |
|--------|------|
| file_name | 元PDFファイル名 |
| title | 論文タイトル |
| authors | 著者 (セミコロン区切り) |
| journal | ジャーナル名 |
| year | 出版年 |
| volume | 巻 |
| issue | 号 |
| pages | ページ |
| doi | DOI |
| pmid | PubMed ID |
| abstract_summary | アブストラクト (最初500字) |
| case_summary | 症例提示 (最初500字) |
| interim_diagnoses | 暫定診断 (JSON配列) |
| final_diagnosis | 最終診断 |
| confirmation_method | 診断確定方法 |
| discussion_summary | 考察 (最初500字) |

## 診断用語カスタマイズ

`config/diagnosis_terms.yaml` を編集して、検出する診断用語をカスタマイズできます。

### 暫定診断キーワード例

- working diagnosis
- provisional diagnosis
- initial impression
- differential diagnosis
- suspected diagnosis

### 最終診断キーワード例

- final diagnosis
- confirmed diagnosis
- histopathological diagnosis
- biopsy-proven

## プロジェクト構造

```
case-report-pdf-pipeline/
├── pyproject.toml
├── src/
│   ├── __init__.py
│   ├── pdf_parser.py        # PDF解析（段組・ヘッダー/フッター処理）
│   ├── text_cleaner.py      # テキスト前処理
│   ├── diagnosis_patterns.py # 診断パターンマッチング
│   ├── extractor.py         # Claude API連携
│   ├── local_extractor.py   # ローカルパターンマッチング
│   ├── grobid_extractor.py  # GROBID連携
│   ├── csv_exporter.py      # CSV出力
│   └── main.py              # CLIエントリーポイント
├── config/
│   └── diagnosis_terms.yaml # 診断用語辞書
├── prompts/
│   └── extraction_prompt.md # Claude用プロンプト
└── output/
    └── results.csv
```

## GROBIDについて

GROBID (GeneRation Of BIbliographic Data) は、学術文献PDFを構造化されたTEI XMLに変換する機械学習ライブラリです。

- 書誌情報（タイトル、著者、ジャーナル等）の高精度抽出
- セクション（Abstract、Introduction、Case等）の自動分類
- 段組レイアウトの正確な処理
- ヘッダー/フッターの除去

詳細: https://github.com/kermitt2/grobid

## ライセンス

MIT License

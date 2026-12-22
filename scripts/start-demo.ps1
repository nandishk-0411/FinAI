# Starts KYCBOT locally: API (8000), document worker, and web (5173), each in its own window.
# Synthetic documents only: the free Gemini tier may be read by Google.
# The Gemini key is read from .env in the repository root and is never printed.
param([switch]$NoWeb)

$root = Split-Path $PSScriptRoot -Parent
$py = if ($env:FINAI_PY) { $env:FINAI_PY } else { "$root\.venv\Scripts\python.exe" }
if (-not (Test-Path $py)) { throw "Python environment not found: $py" }

$env:PYTHONPATH = "$root\src"
$env:FINAI_DEMO_MODE = "1"
$env:FINAI_SEED_DEMO = "1"          # manager@ / officer@ / owner@kycbot.test accounts
$env:FINAI_SEED_DEMO_CASES = "0"    # no pre-made cases: everything on screen is created by you
$env:FINAI_SEED_SYNTHETIC = "0"
$env:FINAI_AI_PIPELINE = "1"
$env:FINAI_AGENTIC = "1"
$env:FINAI_AI_EXTERNAL = "1"
$env:FINAI_LLM_PROVIDER = "gemini"
$env:FINAI_PARSER = "docling"
$env:FINAI_OCR_LANGS = "en"
$env:DOCLING_ARTIFACTS_PATH = "$HOME\.cache\finai\docling"
$env:FINAI_TESSDATA_DIR = "$HOME\.cache\finai\tessdata"
$env:TESSDATA_PREFIX = $env:FINAI_TESSDATA_DIR
$env:PATH = "$env:PATH;C:\Program Files\Tesseract-OCR"

Start-Process powershell -WorkingDirectory $root -ArgumentList "-NoExit", "-Command",
    "& '$py' -m uvicorn finai.api.app:default_app --factory --port 8000"
Start-Sleep -Seconds 8              # let the API create the database before the worker opens it
Start-Process powershell -WorkingDirectory $root -ArgumentList "-NoExit", "-Command",
    "& '$py' -m finai.ai.worker"
if (-not $NoWeb) {
    Start-Process powershell -WorkingDirectory "$root\web" -ArgumentList "-NoExit", "-Command",
        "if (-not (Test-Path node_modules)) { npm install }; npm run dev"
    Write-Host "Web: http://127.0.0.1:5173"
}
Write-Host "The API window prints the demo account password once, on first start."

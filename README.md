# MediAssist AI — Phase 1

A Streamlit prototype for prescription document text extraction, manual review, and general prescription terminology questions.

## Scope and safety

This prototype does not diagnose, prescribe, assess drug interactions or their severity, or recommend generic substitutions. Requests requiring individualized clinical judgment are redirected to a qualified doctor or pharmacist.

OCR may misread medicine names, numbers, and instructions. Always verify extracted text against the original document.

## Windows setup (VS Code)

1. Install Python 3.11 or newer.
2. Open this folder in VS Code.
3. Open Terminal → New Terminal.
4. Create a virtual environment:

   ```powershell
   py -m venv .venv
   ```

5. Activate it:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

   If PowerShell blocks activation, use Command Prompt and run:

   ```cmd
   .venv\Scripts\activate.bat
   ```

6. Install dependencies:

   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

7. Start the app:

   ```powershell
   streamlit run app.py
   ```

8. Open the local URL printed in the terminal, usually http://localhost:8501.

## Optional image OCR setup

Image OCR requires the Tesseract OCR application in addition to the Python package. Install Tesseract for Windows and ensure `tesseract.exe` is on your PATH. Restart VS Code after changing PATH.

PDF support in Phase 1 extracts selectable text only. OCR for scanned PDFs is not included yet.

## Run tests

```powershell
python -m pytest
```

## Ziro Agent Studio

The `agent/agent.py` module is a temporary local placeholder. Connect it to the actual Ziro Agent Studio workflow only after confirming the platform's API, webhook, or embed instructions. Do not invent endpoint URLs or put credentials in source code.

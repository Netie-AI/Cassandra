CASSANDRA DEMO â€” ONE COMMAND
============================

From this folder (SSD or laptop):

  powershell -ExecutionPolicy Bypass -File .\demo.ps1

That will:
  1. Create .venv (if needed)
  2. pip install -r requirements.txt
  3. Start API on http://localhost:8080
  4. Open the dashboard in your browser

Install only (no server):

  powershell -ExecutionPolicy Bypass -File .\demo.ps1 -InstallOnly

Manual start after install:

  .\scripts\start.ps1

Demo pages:
  http://localhost:8080/
  http://localhost:8080/newspaper-report.html
  http://localhost:8080/stocks/MU/
  http://localhost:8080/pricing.html
  http://localhost:8080/ops  (localhost only)

Requirements: Python 3.11+ on PATH, internet for pip on first run.
.env is included in this copy for live API keys.

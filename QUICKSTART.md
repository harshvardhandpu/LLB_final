# ⚡ Quick Start Guide

Install Python, Java 17 or later, Maven, Node.js 22.12 or later, and MongoDB
before starting. Keep a local MongoDB service running, or let the launcher start
`mongod` if it is on your PATH.

| Platform | Start | Stop | Test |
|---|---|---|---|
| Linux / macOS | `./run-all.sh` | `./stop-all.sh` | `./run-tests.sh` |
| Windows | `.\run-all.ps1` or `run-all.bat` | `.\stop-all.ps1` or `stop-all.bat` | `.\run-tests.ps1` |

1. Open the URL printed after startup, usually http://127.0.0.1:3000.
2. Register, sign in, and choose `sample-documents/rental-agreement.txt` from the file picker.
3. Check the summary, key clauses, and risks after the upload completes.

The first model load downloads about 3.2 GB. For a quick rule-based run, use
`SKIP_MODEL_LOAD=1 ./run-all.sh` or, in PowerShell, set
`$env:SKIP_MODEL_LOAD = '1'` before starting. The launcher prints the analysis mode
and writes service logs under `.run/logs`.

For standalone service setup and authenticated API examples, see [README.md](README.md)
and [API_DOCUMENTATION.md](API_DOCUMENTATION.md).

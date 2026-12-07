# 🏛️ Legal Document Analyzer for Indian Contracts

An AI-powered system for analyzing legal documents with a focus on Indian legal context (Bharatiya Nyaya Sanhita, Indian Contract Act, etc.).

## 🚀 Quick start (read this first)

**You need:** Python 3.10+, Java 17+, Maven 3.8+, Node.js 22.12+, MongoDB (local `mongod`, or `docker run -d -p 27017:27017 mongo:7`).

| OS | Start everything | Stop everything |
|----|------------------|-----------------|
| Linux / macOS | `./run-all.sh` | `./stop-all.sh` |
| Windows | `.\run-all.ps1` or `run-all.bat` | `.\stop-all.ps1` or `stop-all.bat` |

Then open http://127.0.0.1:3000, register an account, and upload a PDF, DOCX or TXT file
(try `sample-documents/rental-agreement.txt`).

The first start downloads two BART-Large models (~3.2 GB total) and needs internet access to `huggingface.co`.
If the models cannot be loaded, the AI service still starts in a **rule-based fallback mode**:
`GET http://localhost:5000/health` shows `"analysis_mode": "rule_based_fallback"`, the summary is
labelled *"Extractive summary - AI summarizer not loaded"*, and the UI shows the mode.
Set `SKIP_MODEL_LOAD=1` before starting to use rule-based mode. In PowerShell, use
`$env:SKIP_MODEL_LOAD = '1'; .\run-all.ps1`.

The launchers share a generated JWT signing key stored in the local, Git-ignored
`.run/jwt-secret`. For manual service launches, set the same `JWT_SECRET_KEY` on both auth
and Spring. Use a random key of at least 32 bytes.

To run a second checkout on this machine, set distinct `AI_PORT`, `AUTH_PORT`, `BACKEND_PORT`
and `FRONTEND_PORT` values. Set `MONGO_PORT` and `MONGO_DATABASE` if using a separate
MongoDB instance or database. The launchers print the frontend URL and analysis mode
after the services respond to readiness checks. Scanned PDFs require a text layer.

| Service | Port | Health check |
|---------|------|--------------|
| Frontend (React/Vite) | 3000 | http://localhost:3000 |
| Spring Boot API | 8080 | http://localhost:8080/api/documents/health |
| AI service (Flask) | 5000 | http://localhost:5000/health |
| Auth service (Flask) | 5001 | http://localhost:5001/api/auth/health |
| MongoDB | 27017 | – |

## Optional Codex review

The upload uses the local analysis pipeline. After the results load, choose your
perspective under **Review before signing** and click **Review with Codex**.
The button sends the extracted contract text to OpenAI. Each returned finding
must quote text found in the contract to be shown and supports **Show in contract**.

For a private local demo, install and sign in to the Codex CLI on the machine
running the app, then start the services with `LLB_CODEX_REVIEW=1 ./run-all.sh`.
On Windows, set `$env:LLB_CODEX_REVIEW = '1'` before running `.\run-all.ps1`.
Restart any running auth service after changing this setting. The button is
disabled by default. `LLB_CODEX_BIN` can point to a specific Codex installation.
Use this mode on a trusted local server since requests use the host's Codex account.

## 🧪 Running the tests

```bash
./run-tests.sh            # Linux/macOS: all suites
./run-tests.sh python     # AI + auth service tests only (~5 s, no MongoDB or models needed)
./run-tests.sh backend    # Spring Boot JUnit tests (needs Maven)
./run-tests.sh frontend   # source matching tests, ESLint and production build
```
On Windows: `.\run-tests.ps1` (or `.\run-tests.ps1 -Only python`).

What the tests cover: section splitting, entity extraction, clause and risk rules, every AI-service
endpoint and its input validation (`ai-service-python/tests`), the full register/login/JWT/analysis-history
flow against an in-memory MongoDB (`auth-service-python/tests`), and the upload → parse → AI response
mapping in the backend with the AI service mocked (`backend-springboot/src/test`).
They do **not** test the quality of the AI model output (summaries / zero-shot labels).

## 🎯 Features

- **Document Upload**: Support for PDF, DOCX and TXT files (up to 50MB)
- **Information Extraction**: Automatically extract parties, dates, amounts, locations
- **Clause Classification**: Identify liability, termination, penalties, indemnification, etc.
- **Document Summarization**: Generate concise TL;DR summaries
- **Legal Simplification**: Convert complex legal jargon to plain English
- **Risk Analysis**: Detect high penalties, one-sided clauses, missing termination clauses
- **Show in contract**: Open a risk, clause or obligation to see its highlighted wording in the extracted document. Repeated wording is shown as separate matches.
- **Pros & Cons Analysis**: Highlight favorable and unfavorable terms
- **Indian Legal Context**: Optimized for Indian legal documents and terminology

## 🏗️ Architecture

```
Legal Document Analyzer
├── Frontend (HTML, CSS, JavaScript)
│   ├── File upload interface
│   ├── Results dashboard
│   └── Real-time API communication
├── Backend (Spring Boot - Java)
│   ├── REST APIs
│   ├── File handling (PDF/DOCX parsing)
│   └── AI Service orchestration
└── AI Service (Python - Flask)
    ├── NLP Pipeline
    ├── Entity extraction
    ├── Clause classification
    ├── Summarization
    ├── Text simplification
    └── Risk analysis
```

## 📋 Project Structure

```
legal-document-analyzer/
├── frontend/
│   ├── index.html
│   ├── css/
│   │   └── styles.css
│   └── js/
│       └── app.js
├── backend-springboot/
│   ├── pom.xml
│   ├── src/
│   │   └── main/
│   │       ├── java/
│   │       │   └── com/legalanalyzer/
│   │       │       ├── LegalDocumentAnalyzerApplication.java
│   │       │       ├── controller/
│   │       │       │   └── DocumentController.java
│   │       │       ├── service/
│   │       │       │   └── DocumentAnalysisService.java
│   │       │       ├── model/
│   │       │       │   ├── AnalysisResponse.java
│   │       │       │   ├── KeyClause.java
│   │       │       │   ├── Risk.java
│   │       │       │   └── DocumentUpload.java
│   │       │       └── util/
│   │       │           ├── DocumentParser.java
│   │       │           └── AIServiceClient.java
│   │       └── resources/
│   │           └── application.properties
├── ai-service-python/
│   ├── requirements.txt
│   ├── app/
│   │   └── main.py
├── sample-documents/
│   ├── rental-agreement.txt
│   └── employment-agreement.txt
└── README.md
```

## 🛠️ Prerequisites

- **Java**: JDK 17 or higher
- **Python**: Python 3.10 or higher (with pip)
- **Maven**: 3.8.0 or higher
- **RAM**: 8GB minimum (for deep learning models)
- **Disk Space**: 10GB minimum

## 📦 Installation & Setup

```bash
git clone https://github.com/harshvardhandpu/LLB_final.git
cd LLB_final
./run-all.sh
```

Run `run-all.bat` on Windows. If you start services manually, first start MongoDB,
then run the AI and auth services from their Python environments after installing
their respective `requirements.txt`. Set the same `JWT_SECRET_KEY` for the auth
service and Spring. Launch Spring with `mvn spring-boot:run` from
`backend-springboot`. Install the frontend with `npm ci` and launch it with
`npm run dev -- --host 127.0.0.1` from `frontend` to enable the API proxy.

## ✅ Verification

### 1. Test AI Service Health

Open browser to: `http://localhost:5000/health`

Expected response:
```json
{
  "status": "healthy",
  "service": "Legal Document Analyzer AI Service",
  "version": "1.0.0"
}
```

### 2. Test AI Service with Sample

Open browser to: `http://localhost:5000/test`

This will process a sample document and show analysis results.

### 3. Test Backend Health

Open browser to: `http://localhost:8080/api/documents/health`

Expected response:
```json
{
  "status": "healthy",
  "service": "Legal Document Analyzer API",
  "version": "1.0.0"
}
```

### 4. Test Frontend

Open browser to: `http://localhost:3000`

Upload a test document to verify all components work together.

## 🚀 Usage

### Via Web Interface

1. Open `http://localhost:3000` in your browser
2. Click "Choose File" or drag & drop a PDF/DOCX document
3. Wait for analysis (takes 30-60 seconds for first run as models load)
4. Review results including:
   - Summary (TL;DR)
   - Extracted information (parties, dates, amounts)
   - Key clauses (liability, termination, etc.)
   - Identified risks with severity levels
   - Pros and cons
   - Simplified plain English version
5. Download report as JSON

### Via API (cURL Examples)

#### Upload and Analyze Document

Set `TOKEN` to the access token returned by `/api/auth/login` first.

```bash
curl -X POST http://localhost:8080/api/documents/analyze \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@sample-documents/rental-agreement.txt" \
  -H "Accept: application/json"
```

Response includes:
```json
{
  "fileName": "rental-agreement.txt",
  "summary": "This is a residential lease agreement between Rajesh Kumar (Landlord) and Amit Patel (Tenant)...",
  "simplified_text": "The landlord agrees to rent out the apartment...",
  "key_clauses": [...],
  "risks": [...],  
  "pros": [...],
  "cons": [...],
  "extracted_entities": {
    "parties": ["Rajesh Kumar", "Amit Patel"],
    "dates": ["15th day of January, 2024"],
    "amounts": ["Rs. 45,000/-", "Rs. 1,35,000/-"],
    "sections_found": 10
  },
  "status": "completed"
}
```

#### Direct AI Service Endpoints

```bash
# Summarize
curl -X POST http://localhost:5000/summarize \
  -H "Content-Type: application/json" \
  -d '{"text": "Your legal text here..."}'

# Extract Entities
curl -X POST http://localhost:5000/extract-entities \
  -H "Content-Type: application/json" \
  -d '{"text": "Your legal text here..."}'

# Classify Clauses
curl -X POST http://localhost:5000/classify-clauses \
  -H "Content-Type: application/json" \
  -d '{"text": "Your legal text here..."}'

# Analyze Risks
curl -X POST http://localhost:5000/risk-analysis \
  -H "Content-Type: application/json" \
  -d '{"text": "Your legal text here..."}'
```

## 📊 Sample Documents

### Included Test Documents

1. **rental-agreement.txt** - Sample residential lease agreement
   - Demonstrates extraction of rental amount, security deposit, termination clauses
   - Shows detection of liability and indemnification clauses

2. **employment-agreement.txt** - Sample employment contract
   - Demonstrates salary, benefits, and confidentiality extraction
   - Shows detection of non-compete and termination clauses

### To Test With Sample Documents

1. Use the sample documents in `sample-documents/` folder
2. Convert them to PDF using any PDF converter if needed
3. Upload through the web interface

## 🔍 API Endpoints

### Backend (Spring Boot) - `http://localhost:8080/api`

| Endpoint | Method | Description | Input | Output |
|----------|--------|-------------|-------|--------|
| `/documents/analyze` | POST | Upload and analyze document | File (PDF/DOCX) | AnalysisResponse JSON |
| `/documents/health` | GET | Health check | - | Status JSON |
| `/documents/docs` | GET | API documentation | - | Docs JSON |

### AI Service (Python Flask) - `http://localhost:5000`

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/health` | GET | Service health check |
| `/analyze` | POST | Complete document analysis |
| `/extract-entities` | POST | Extract parties, dates, amounts |
| `/classify-clauses` | POST | Classify clause types |
| `/summarize` | POST | Generate summary |
| `/simplify` | POST | Simplify legal text |
| `/risk-analysis` | POST | Analyze risks and issues |
| `/test` | GET | Test with sample document |

## ⚙️ Configuration

### Backend Configuration (application.properties)

```properties
# Server
server.port=8080
server.servlet.context-path=/api

# File Upload
spring.servlet.multipart.max-file-size=50MB
spring.servlet.multipart.max-request-size=50MB

# AI Service
ai.service.url=http://localhost:5000
ai.service.analyze-endpoint=/analyze
```

### Python Configuration

Edit `app/main.py` to:
- Change port (default: 5000)
- Modify model selection
- Adjust risk analysis thresholds
- Add more clause types

## 🐛 Troubleshooting

### Issue: "Connection refused" when accessing frontend

**Solution**: 
- Ensure frontend server is running on correct port
- Check firewall settings
- Try accessing from same machine first

### Issue: AI service takes long to start

**Solution**:
- First run downloads models (~4GB) - this is normal
- Subsequent runs will be faster
- Ensure you have stable internet connection
- Check available disk space (10GB+ recommended)

### Issue: "Out of memory" error

**Solution**:
- Increase JVM heap size for Spring Boot:
  ```bash
  export MAVEN_OPTS="-Xmx4g"
  mvn spring-boot:run
  ```
- Close other applications to free up RAM
- Reduce document size

### Issue: PDF/DOCX file not parsing

**Solution**:
- Ensure file is not corrupted
- Try converting to PDF if DOCX
- Check file size (max 50MB)
- Verify file format is actually PDF/DOCX

### Issue: Analysis returns only "No risks" or empty results

**Solution**:
- This is normal for some documents
- Try with sample documents first
- Check document is in English
- Ensure document has sufficient content

### Issue: CORS errors in browser console

**Solution**:
- CORS is enabled by default
- Check that backend is running on http://localhost:8080
- Check that frontend is accessing correct backend URL
- Verify no firewall blocking requests

## 📈 Performance & Optimization

### Processing Time

- First run: 2-5 minutes (models loading)
- Subsequent runs: 30-60 seconds per document
- Depends on:
  - Document length (max 65k characters processed)
  - System RAM and CPU
  - GPU availability (if CUDA enabled)

### Optimization Tips

1. **GPU Support** (if available):
   - Install CUDA and cuDNN
   - Install `torch` with CUDA: `pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu118`
   - Models will auto-use GPU if available

2. **Memory Optimization**:
   - Use SSD for faster model loading
   - Allocate sufficient RAM (8GB+ recommended)
   - Close unnecessary applications

3. **Chunking Large Documents**:
   - Documents > 65k characters are auto-chunked
   - Optimal: 10k-50k character documents

## 🔐 Security Considerations

1. **Confidentiality**: Use HTTPS for production
2. **Data privacy**. Saved analysis history can include excerpts and is scoped to the signed-in account.
3. **Authentication**. Document analysis and history require a valid JWT.
4. **Input Validation**: File type and size validated
5. **Non-Compete Clauses**: Honored as per deployment rules

## 🚀 Future Enhancements

### Planned Features

1. **Multilingual Support**
   - Hindi language models
   - Regional language support

2. **Advanced NLP**
   - Legal Question Answering ("What happens if I break this?")
   - Outcome Prediction
   - Smart Contract analysis

3. **Integration**
   - Contract Lifecycle Management (CLM) system integration
   - Cloud deployment (AWS/Azure)
   - Database storage of analyses

4. **UI Enhancements**
   - Clause highlighting in original document
   - Side-by-side comparison
   - Batch upload functionality

5. **Legal Features**
   - Legal template suggestions
   - Compliance checking
   - Jurisdiction-specific analysis

## 📚 Research & Datasets

This project uses concepts from:

- **CUAD Dataset**: Contract Understanding Atticus Dataset
- **LexGLUE**: Legal Language Understanding Evaluation benchmark
- **ContractNLI**: For contract inference tasks
- **LegalBERT**: Legal domain understanding models
- **Longformer**: For long document processing (16k+ tokens)

## 📝 License & Disclaimer

This tool is provided for **information purposes only**. It is NOT a substitute for professional legal advice. Always consult with a qualified legal professional before making decisions based on this analysis.

## 👥 Contributing

Contributions are welcome! Please feel free to submit pull requests for:
- Bug fixes
- New features
- Documentation improvements
- Performance optimizations

## 📞 Support

For issues and questions:
1. Check troubleshooting section
2. Review API documentation in `/api/documents/docs`
3. Test with sample documents first
4. Check console logs for detailed error messages

---

**Last Updated**: March 2024
**Version**: 1.0.0
**Status**: Production Ready

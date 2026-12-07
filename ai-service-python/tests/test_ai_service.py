"""Tests for the AI service.

These run WITHOUT downloading the Hugging Face models: the models are not
loaded, so the service runs in its rule-based fallback mode. That covers the
section splitting, entity extraction, risk rules and the HTTP API. The quality
of the AI summaries / zero-shot labels is NOT tested here.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = os.path.join(os.path.dirname(ROOT), "sample-documents")
sys.path.insert(0, os.path.join(ROOT, "app"))

import main  # noqa: E402


def read_sample(name):
    with open(os.path.join(SAMPLES, name), encoding="utf-8") as fh:
        return fh.read()


@pytest.fixture(autouse=True)
def no_models():
    main.nlp_models.clear()
    yield
    main.nlp_models.clear()


@pytest.fixture
def client():
    main.app.config["TESTING"] = True
    return main.app.test_client()


@pytest.fixture
def rental():
    return read_sample("rental-agreement.txt")


@pytest.fixture
def employment():
    return read_sample("employment-agreement.txt")


# ---------- section splitting ----------

def test_numbered_titles_are_headings_but_numbered_sentences_are_not():
    assert main.is_numbered_title("6. TERMINATION")
    assert main.is_numbered_title("2. Rent and Deposits")
    assert not main.is_numbered_title("6.1 This Agreement may be terminated by either party by giving notice.")
    assert not main.is_numbered_title("The Tenant shall pay rent")


def test_rental_sections_keep_subclauses_inside_parent(rental):
    sections = main.split_into_legal_sections(rental)
    headings = [s["heading"] for s in sections]
    assert "6. TERMINATION" in headings
    termination = next(s for s in sections if s["heading"] == "6. TERMINATION")
    assert "6.1" in termination["text"] and "6.4" in termination["text"]
    # 10 numbered sections + the preamble
    assert len(sections) == 11


# ---------- entities ----------

def test_rental_entities(rental):
    ents = main.extract_entities(rental)
    assert "Rs. 45,000" in ents["amounts"]
    assert "Rs. 1,35,000" in ents["amounts"]
    assert "15th day of January, 2024" in ents["dates"]
    assert any("Rajesh Kumar" in p for p in ents["parties"])
    assert any("Amit Patel" in p for p in ents["parties"])
    # no near-duplicate party strings
    assert not any(a != b and b.lower().startswith(a.lower()) for a in ents["parties"] for b in ents["parties"])


# ---------- clauses ----------

def test_rental_clauses_found_from_headings(rental):
    types = {c["type"] for c in main.classify_clauses(rental)}
    assert {"payment terms", "liability", "termination", "dispute resolution", "governing law"} <= types


def test_rental_period_heading_is_not_payment_terms():
    # 'rent' must not match inside 'rental'
    assert main.infer_clause_type_from_heading("1. PREMISES AND RENTAL PERIOD") is None
    assert main.infer_clause_type_from_heading("2. RENT AND DEPOSITS") == "payment terms"


# ---------- risks ----------

def test_rental_risks_are_specific_and_not_duplicated(rental):
    risks = main.analyze_risks(rental)
    titles = [r["risk_title"] for r in risks]
    assert "Penalty or damages clause may become costly for the signer" in titles
    assert sum("Deposit" in t for t in titles) == 1
    assert len(risks) <= 10
    # termination + dispute clauses exist, so these must NOT be flagged as missing
    assert not any(r["risk_category"] == "missing_protection" for r in risks)
    for r in risks:
        assert r["severity_level"] in {"critical", "high", "medium", "low"}


def test_payable_in_advance_is_not_a_deposit():
    text = "2. RENT\nThe Tenant shall pay a monthly rent of Rs. 10,000 payable in advance on the 5th of each month."
    risks = main.analyze_risks(text)
    assert not any(r["risk_category"] == "financial_lock_in_risk" for r in risks)


def test_missing_termination_and_dispute_are_flagged():
    text = ("SERVICE AGREEMENT\nThe Provider shall deliver the services described in Schedule A "
            "and the Client shall pay Rs. 20,000 for each deliverable on completion.")
    categories = [r["risk_category"] for r in main.analyze_risks(text)]
    assert categories.count("missing_protection") == 2


def test_employment_confidentiality_and_indemnity(employment):
    risks = main.analyze_risks(employment)
    cats = {r["risk_category"] for r in risks}
    assert "restriction_risk" in cats
    assert "legal_risk" in cats


# ---------- summary fallback ----------

def test_summary_fallback_is_labelled_when_model_missing(rental):
    summary = main.summarize_text(rental)
    assert summary.startswith("[Extractive summary - AI summarizer not loaded]")
    assert "failed" not in summary.lower()


# ---------- HTTP API ----------

def test_health_reports_model_state(client):
    data = client.get("/health").get_json()
    assert data["status"] == "healthy"
    assert data["analysis_mode"] == "rule_based_fallback"
    assert data["models_loaded"] == []


def test_analyze_endpoint_full_response(client, rental):
    resp = client.post("/analyze", json={"text": rental})
    assert resp.status_code == 200
    data = resp.get_json()
    for key in ["summary", "simplified_text", "key_clauses", "risks", "extracted_entities",
                "analysis_overview", "plain_language_guide", "obligations", "glossary",
                "questions_to_ask", "pros", "cons", "analysis_mode"]:
        assert key in data, key
    assert data["analysis_overview"]["document_type"] == "Rental / Lease Agreement"
    assert data["analysis_overview"]["signer_context"] == "tenant"
    assert data["analysis_mode"] == "rule_based_fallback"


@pytest.mark.parametrize("kwargs", [
    {"json": {"text": "too short"}},
    {"json": {}},
    {"data": "not json", "content_type": "text/plain"},
    {"json": {"text": 123}},
])
def test_analyze_rejects_bad_input_with_400(client, kwargs):
    assert client.post("/analyze", **kwargs).status_code == 400


@pytest.mark.parametrize("path,key", [
    ("/extract-entities", "amounts"),
    ("/classify-clauses", "key_clauses"),
    ("/summarize", "summary"),
    ("/simplify", "simplified_text"),
    ("/risk-analysis", "risks"),
])
def test_individual_endpoints(client, rental, path, key):
    resp = client.post(path, json={"text": rental})
    assert resp.status_code == 200
    assert key in resp.get_json()
    assert client.post(path, json={}).status_code == 400

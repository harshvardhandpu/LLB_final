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
    main.model_load_errors.clear()
    yield
    main.nlp_models.clear()
    main.model_load_errors.clear()


@pytest.fixture
def client():
    main.app.config["TESTING"] = True
    return main.app.test_client()


def test_model_runtime_import_failure_keeps_health_available(client, monkeypatch):
    monkeypatch.setitem(sys.modules, "transformers", None)
    assert main.initialize_models() is False
    assert set(main.model_load_errors) == set(main.MODEL_SPECS)
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json["analysis_mode"] == "rule_based_fallback"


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
    assert not main.is_numbered_title("9.2 After Probation:")
    assert not main.is_numbered_title("3.2 The salary structure is as follows:")


def test_employment_termination_section_is_not_split(employment):
    sections = main.split_into_legal_sections(employment)
    headings = [s["heading"] for s in sections]
    assert not any(h.startswith(("3.2", "9.2", "9.3")) for h in headings)
    termination = next(s for s in sections if s["heading"] == "9. TERMINATION")
    assert "9.2" in termination["text"] and "9.4" in termination["text"]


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


def test_rental_period_only_describes_the_lease_term(rental):
    clauses = {clause["section"]: clause["type"] for clause in main.classify_clauses(rental)}
    assert "1. PREMISES AND RENTAL PERIOD" not in clauses
    assert clauses["2. RENT AND DEPOSITS"] == "payment terms"
    assert clauses["6. TERMINATION"] == "termination"


@pytest.mark.parametrize("label", ["payment terms", "termination"])
def test_classifier_requires_evidence_for_payment_or_termination(client, rental, label, monkeypatch):
    main.nlp_models["zero_shot_classifier"] = object()
    monkeypatch.setattr(main, "zero_shot", lambda _: {"labels": [label, "liability"], "scores": [0.98, 0.02]})

    response = client.post("/classify-clauses", json={"text": rental})
    clauses = {clause["section"]: clause["type"] for clause in response.get_json()["key_clauses"]}
    assert response.status_code == 200
    assert "1. PREMISES AND RENTAL PERIOD" not in clauses
    assert clauses["2. RENT AND DEPOSITS"] == "payment terms"


def test_classifier_keeps_a_payment_obligation_under_a_generic_heading(monkeypatch):
    main.nlp_models["zero_shot_classifier"] = object()
    monkeypatch.setattr(
        main, "zero_shot", lambda _: {"labels": ["payment terms", "liability"], "scores": [0.81, 0.19]}
    )
    text = "4. OTHER CONDITIONS\nThe client will pay the service fee before the last day of every month."
    clause = main.classify_clauses(text)[0]
    assert clause["type"] == "payment terms"
    assert "pay the service fee" in clause["text"]


def test_termination_excerpt_quotes_the_right_instead_of_the_cross_reference(employment):
    clause = next(c for c in main.classify_clauses(employment) if c["section"] == "2. COMMENCEMENT DATE")
    risk = next(r for r in main.analyze_risks(employment) if r["affected_clause"] == clause["section"])
    assert clause["type"] == "termination"
    for excerpt in [clause["text"], risk["clause"]]:
        assert excerpt.startswith("2.2 ")
        assert "14 days written notice" in excerpt


def test_payment_excerpt_keeps_decimals_inside_the_numbered_clause():
    section = (
        "2. RENT\n"
        "2.1 The premises described in Schedule A are available on the commencement date.\n"
        "2.2 The Tenant shall pay $20.50 as daily rent during the first week of occupancy."
    )
    clause = main.classify_clauses(section)[0]
    assert clause["text"] == section.splitlines()[2]


# ---------- risks ----------

def test_rental_risks_are_specific_and_not_duplicated(rental):
    risks = main.analyze_risks(rental)
    titles = [r["risk_title"] for r in risks]
    penalty = next(r for r in risks if r["risk_title"] == "Penalty or damages clause may become costly for the signer")
    assert penalty["clause"].startswith("2.4 Late payment")
    deposit = next(r for r in risks if r["risk_category"] == "financial_lock_in_risk")
    assert deposit["clause"].startswith("2.2 The Tenant shall deposit")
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
    assert "Rs. 45,000" in summary  # not cut at the abbreviation 'Rs.'


def test_summary_input_covers_key_clauses(rental, employment):
    rental_input = " ".join(main.select_summary_input(rental))
    assert "Rs. 45,000" in rental_input and "60 days written notice" in rental_input
    assert "Rajesh Kumar" in rental_input
    employment_input = " ".join(main.select_summary_input(employment))
    assert "Rs. 12,00,000" in employment_input and "terminate" in employment_input
    assert len(rental_input) < 3600 and len(employment_input) < 3600  # fits BART's 1024-token window


def test_summarizer_called_once_with_key_content(rental):
    calls = []

    def fake_summarizer(text, **kwargs):
        calls.append((text, kwargs))
        return [{"summary_text": "This is a residential lease agreement."}]

    main.nlp_models["summarizer"] = fake_summarizer
    summary = main.summarize_text(rental)
    assert "This is a residential lease agreement." in summary
    assert "Rs. 45,000" in summary and "Rs. 1,35,000" in summary
    assert "60 days written notice" in summary
    assert len(calls) == 1
    assert "Rs. 45,000" in calls[0][0] and calls[0][1].get("truncation") is True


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


# ---------- model call efficiency ----------

def test_zero_shot_runs_once_per_unique_section(client, employment):
    calls = []

    def fake_classifier(text, labels, multi_label=False):
        calls.append(text)
        return {"labels": list(labels), "scores": [0.3] + [0.1] * (len(labels) - 1)}

    main._zero_shot_cached.cache_clear()
    main.nlp_models["zero_shot_classifier"] = fake_classifier
    resp = client.post("/analyze", json={"text": employment})
    assert resp.status_code == 200
    assert len(calls) > 0
    assert len(calls) == len(set(calls)), "the same section was classified more than once"
    main._zero_shot_cached.cache_clear()


def test_summary_drops_hallucinated_amounts(employment):
    def fake_summarizer(text, **kwargs):
        return [{"summary_text": "The Employee shall be paid an annual gross salary of Rs. 12,00,000/-. "
                                 "It is payable in monthly installments of \u00a31,000,000. "
                                 "Either party may terminate with 14 days written notice."}]

    main.nlp_models["summarizer"] = fake_summarizer
    summary = main.summarize_text(employment)
    assert summary.count("Rs. 12,00,000") == 1
    assert "monthly installments of Rs. 1,00,000/-, subject to necessary deductions" in summary
    assert "probation period, during which either party may terminate the employment with 14 days" in summary
    assert "\u00a3" not in summary and "1,000,000" not in summary


def test_summary_rejects_source_amounts_used_for_the_wrong_payment(rental):
    main.nlp_models["summarizer"] = lambda text, **kw: [{
        "summary_text": "The monthly rent is Rs. 1,35,000. The deposit is Rs. 45,000. "
                        "This is a residential lease agreement."
    }]

    summary = main.summarize_text(rental)
    assert "monthly rent of Rs. 45,000" in summary
    assert "security deposit of Rs. 1,35,000" in summary
    assert "The monthly rent is Rs. 1,35,000." not in summary
    assert "The deposit is Rs. 45,000." not in summary


def test_summary_keeps_decimal_and_due_date_from_source():
    text = ("1. PAYMENT TERMS\n"
            "1.1 The Client must pay a fee of $\n25.50 for each shipment within 5 days.\n"
            "1.2 This agreement expires after 99 days.")
    main.nlp_models["summarizer"] = lambda text, **kw: [{
        "summary_text": "The Client must pay a fee of $25.99 for each shipment within 99 days."
    }]

    summary = main.summarize_text(text)
    assert "The Client must pay a fee of $ 25.50 for each shipment within 5 days." in summary
    assert "25.50 for each shipment within 5 days." in " ".join(main.select_summary_input(text))
    assert "$25.99" not in summary


def test_summary_uses_complete_source_sentences_when_model_errors(employment):
    def unavailable_model(text, **kwargs):
        raise RuntimeError("model failed")

    main.nlp_models["summarizer"] = unavailable_model
    summary = main.summarize_text(employment)
    assert summary.startswith("[Extractive summary - AI summarizer failed]")
    assert summary.count("Rs. 12,00,000") == 1
    assert "subject to necessary deductions for taxes and statutory contributions." in summary
    assert "14 days written notice." in summary


def test_summary_falls_back_when_every_sentence_is_wrong(rental):
    main.nlp_models["summarizer"] = lambda text, **kw: [{"summary_text": "Rent is $99,999 per month."}]
    summary = main.summarize_text(rental)
    assert summary.startswith("[Extractive summary")
    assert "99,999" not in summary



def test_signer_role_uses_whole_words(employment, rental):
    # 'current', 'different', 'release' must not make an employment contract a lease
    assert main.detect_document_context(employment) == "employee"
    assert main.detect_document_context(rental) == "tenant"
    assert main.detect_document_context("The employee may release the current and different files.") == "employee"


def test_employment_salary_risk_is_from_employee_side(employment):
    risks = main.analyze_risks(employment)
    salary = [r for r in risks if r["risk_title"] == "Salary and deduction terms need checking"]
    assert salary and "employee is paid" in salary[0]["why_this_is_risky"]
    assert not any("tenant" in (r["why_this_is_risky"] + r["impact_on_user"]).lower() for r in risks)


def test_overview_grammar(employment):
    resp = main.app.test_client().post("/analyze", json={"text": employment}).get_json()
    assert resp["analysis_overview"]["signer_context"] == "employee"
    assert resp["plain_language_guide"]["what_this_is"].startswith("This appears to be an employment agreement")


@pytest.mark.parametrize(
    ('section', 'body', 'warning'),
    [
        ('PENALTIES', 'No handling penalty of Rs. 400 will apply.', 'Penalty or damages clause may become costly for the signer'),
        ('PENALTIES', 'The venue waives the cancellation penalty of rs. 1,500 for agreed rescheduling.', 'Penalty or damages clause may become costly for the signer'),
        ('PAYMENT TERMS', 'The customer shall pay INR 3,600 for setup.\n1.2 No security deposit is required.', 'Deposit or advance payment may be hard to recover'),
        ('LIABILITY', "Unlimited liability is excluded. Each party's total liability is capped at INR 20,000.", 'Liability or indemnity exposure may be broad'),
        ('FACILITY RULES', 'The Landlord does not have the exclusive right to set access rules. The Tenant must also approve changes.', 'The other party may have stronger contractual control'),
        ('CONFIDENTIALITY', 'The obligation is not perpetual. It ends two years after signing.', 'The signer may be locked into a long-running obligation'),
        ('INDEMNIFICATION', 'The Employer shall indemnify the Employee against authorized-work claims.', 'Liability or indemnity exposure may be broad'),
    ],
)
def test_express_exceptions_do_not_trigger_risk_warning(section, body, warning):
    agreement = f'SYNTHETIC AGREEMENT\n\n1. {section}\n1.1 {body}'
    titles = {risk['risk_title'] for risk in main.analyze_risks(agreement)}
    assert warning not in titles
    if section == 'PAYMENT TERMS':
        assert 'Deposit recovery may be uncertain' not in titles
    if section == 'LIABILITY':
        assert 'Liability may be unlimited or too broad' not in titles
    if section == 'INDEMNIFICATION':
        assert 'Indemnity may shift legal and financial burden to the signer' not in titles


def test_waiving_one_penalty_does_not_hide_the_other():
    text = (
        'SERVICE AGREEMENT\n\n1. PENALTIES\n'
        '1.1 There is no setup penalty of INR 300; however, the contractor shall pay a penalty of INR 950 for late delivery.'
    )
    risk = next(risk for risk in main.analyze_risks(text) if risk['risk_title'] == 'Penalty or damages clause may become costly for the signer')
    assert 'INR 950' in risk['clause']
    assert 'INR 300' not in risk['clause']


def test_office_notice_is_not_termination_notice():
    text = (
        'SERVICE AGREEMENT\n\n1. TERMINATION\n'
        '1.1 Either party may terminate the agreement on review.\n'
        '1.2 An office notice describes opening times.'
    )
    assert 'Notice procedure is unclear or missing' in {risk['risk_title'] for risk in main.analyze_risks(text)}


def test_monetary_entities_recognize_inr_and_reject_identifier_suffixes():
    entities = main.extract_entities('The ledger ID is PRs1000. The fee is INR 1,250.75 and the deposit is Rs. 800.')
    assert entities['amounts'] == ['INR 1,250.75', 'Rs. 800']


def test_obligation_evidence_preserves_amount_and_due_date_across_pdf_line_break():
    text = (
        'WORKSHOP HIRE AGREEMENT\n\n2. PAYMENT TERMS\n'
        '2.1 The Studio shall pay a venue hire fee of Rs.\n'
        '18,000 seven days before the workshop begins.'
    )
    obligation, = main.extract_obligations(text)
    assert obligation['action'].startswith('2.1 The Studio')
    assert 'Rs. 18,000 seven days' in obligation['source_excerpt']
    assert obligation['due_or_trigger'] == 'seven days before the workshop begins'


@pytest.mark.parametrize(('access_text', 'expected'), [
    ('The Landlord may enter the home at any time without advance notice or the Tenant\'s permission.', True),
    ('The Landlord may enter only in an emergency, at any time without notice to the Tenant.', False),
    ('The Landlord may not enter the home at any time without advance notice to the Tenant.', False),
])
def test_tenant_privacy_warning_requires_broad_affirmative_access(access_text, expected):
    text = f'RENTAL AGREEMENT\n\n1. PROPERTY ACCESS\n1.1 {access_text}'
    risks = [
        risk for risk in main.analyze_risks(text)
        if risk['risk_title'] == 'Landlord entry without notice affects tenant privacy'
    ]
    assert bool(risks) == expected
    if expected:
        assert risks[0]['clause'] == f'1.1 {access_text}'


def test_mutual_optional_mediation_does_not_raise_dispute_risk():
    text = (
        'RENTAL AGREEMENT\n\n7. DISPUTE RESOLUTION\n'
        '7.1 Either party may propose mediation in Pune. '
        'A settlement requires written consent from both parties.'
    )
    titles = {risk['risk_title'] for risk in main.analyze_risks(text)}
    assert 'Dispute handling terms may be difficult for the signer' not in titles
    assert 'No clear dispute resolution safeguard was found' not in titles

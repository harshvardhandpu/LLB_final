"""
Legal Document Analyzer - AI Service
Python Flask microservice for NLP-based legal document analysis
"""

import functools
import json
import logging
import os
from flask import Flask, request, jsonify
from flask_cors import CORS
import re
from datetime import datetime

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)
CORS(app)

# Global NLP pipelines (loaded on startup)
nlp_models = {}

CLAUSE_TYPES = [
    'liability',
    'termination',
    'penalty',
    'indemnification',
    'confidentiality',
    'dispute resolution',
    'payment terms',
    'governing law'
]

CLAUSE_KEYWORDS = {
    'liability': ['liable', 'liability', 'damages', 'loss', 'consequential', 'indirect'],
    'penalty': ['penalty', 'fine', 'damages', 'late payment', 'forfeit', 'liquidated'],
    'indemnification': ['indemnify', 'indemnification', 'hold harmless'],
    'confidentiality': ['confidential', 'confidentiality', 'non-disclosure', 'secret', 'proprietary information', 'disclose'],
    'dispute resolution': ['arbitration', 'dispute', 'conciliation', 'settled amicably', 'courts'],
    'governing law': ['governing law', 'jurisdiction', 'indian contract act', 'bns', 'laws of india']
}

PAYMENT_KEYWORD_PATTERNS = (
    r'pay(?:s|ing|able|ments?)?|paid',
    r'rents?',
    r'salar(?:y|ies)|wages?|remuneration|compensation',
    r'deposits?',
    r'fees?|charges?',
    r'instal{1,2}ments?',
    r'purchase price|amounts? due|reimburse(?:d|ments?)?',
)
PAYMENT_TERMS_PATTERN = r'\b(?:' + '|'.join(PAYMENT_KEYWORD_PATTERNS) + r')\b'
TERMINATION_RIGHTS_PATTERN = (
    r'\b(?:(?:may|can|shall|must|will)(?: not)?|cannot) (?:be )?terminate(?:d)?\b'
    r'|\b(?:right|option|entitled) to terminate\b'
    r'|\bterminates? (?:automatically|if|on|upon)\b'
    r'|\bsubject to termination (?:if|for|on|upon)\b'
    r'|\b(?:may|can|shall|will) (?:end|cancel) (?:the|this) (?:agreement|contract|employment|lease)\b'
)

SECTION_HEADING_HINTS = {
    'termination': ['termination', 'expiry', 'end of term'],
    'payment terms': ['rent', 'payment', 'remuneration', 'salary', 'deposit', 'consideration'],
    'liability': ['liability'],
    'indemnification': ['indemnification', 'indemnity'],
    'confidentiality': ['confidentiality', 'non-disclosure'],
    'dispute resolution': ['dispute', 'arbitration'],
    'governing law': ['governing law', 'jurisdiction'],
    'penalty': ['penalty', 'liquidated damages']
}

CLAUSE_THRESHOLDS = {
    'default': 0.56,
    'confidentiality': 0.62,
    'indemnification': 0.60
}

RESTRICTIVE_CONFIDENTIALITY_PATTERNS = [
    r'\bshall not disclose\b',
    r'\bmust not disclose\b',
    r'\bshall keep .* confidential\b',
    r'\bsole(?:ly)? for (?:the )?(?:purpose|benefit)\b',
    r'\bsole and exclusive benefit\b',
    r'\bexclusive benefit\b',
    r'\breturn (?:all )?(?:documents|materials|information)\b',
    r'\bdestroy (?:all )?(?:documents|materials|information)\b',
    r'\bnot (?:copy|duplicate|use|share)\b'
]

USER_RISK_TITLES = {
    'financial_risk': 'Financial exposure for the signer',
    'legal_risk': 'Legal exposure for the signer',
    'one_sided_risk': 'The clause favors the other party',
    'restriction_risk': 'The clause limits what the signer can do',
    'ambiguity_risk': 'The clause is unclear or open-ended',
    'missing_protection': 'The contract is missing a key protection',
    'exit_risk': 'The signer may face difficulty exiting the contract',
    'financial_lock_in_risk': 'The signer may have money tied up or delayed'
}

CLAUSE_TO_USER_RISK = {
    'payment terms': 'financial_risk',
    'penalty': 'financial_risk',
    'termination': 'exit_risk',
    'liability': 'legal_risk',
    'indemnification': 'legal_risk',
    'confidentiality': 'restriction_risk',
    'dispute resolution': 'legal_risk',
    'governing law': 'legal_risk'
}

# Legal keywords mapping for Indian context
INDIAN_LEGAL_KEYWORDS = {
    'liability': ['liability', 'liable', 'responsible', 'dayitva', 'zimmedari'],
    'termination': ['termination', 'terminate', 'samaapt', 'khatam', 'notics period'],
    'penalty': ['penalty', 'fine', 'dand', 'punitive damages', 'fine amount'],
    'indemnification': ['indemnify', 'hold harmless', 'raksha', 'pratiksha'],
    'confidentiality': ['confidential', 'secret', 'proprietary', 'rahasy'],
    'dispute': ['dispute', 'arbitration', 'litigation', 'rift', 'vivaad'],
    'payment': ['payment', 'fee', 'consideration', 'bhugtan', 'remunaration'],
    'governing_law': ['Indian Contract Act', 'BNS', 'Bharatiya Nyaya Sanhita', 'jurisdiction'],
    'default': ['default', 'breach', 'violation', 'utlanghan', 'ulhanghan']
}

LEGAL_TERM_GLOSSARY = {
    'indemnity': 'A promise to cover someone else for certain losses or claims.',
    'indemnify': 'To protect another party from certain losses, claims, or legal costs.',
    'liability': 'Legal responsibility for damage, loss, or breach.',
    'termination': 'How and when the contract can end.',
    'breach': 'A failure to do what the contract requires.',
    'jurisdiction': 'The court or legal place that can hear disputes.',
    'arbitration': 'A private dispute process instead of a normal court case.',
    'governing law': 'The law used to interpret the contract.',
    'confidentiality': 'A duty to keep certain information private.',
    'notice period': 'The amount of advance warning required before taking an action.',
    'liquidated damages': 'A fixed amount payable if a specific breach happens.',
    'security deposit': 'Money held as protection against damage, default, or dues.',
    'force majeure': 'Events outside a party’s control that may excuse delays or non-performance.',
    'warranty': 'A promise that something will meet a stated standard.',
    'specific performance': 'A court order forcing a party to do what it agreed to do.'
}

OBLIGATION_PATTERNS = [
    r'\bshall\b',
    r'\bmust\b',
    r'\bagrees? to\b',
    r'\bis required to\b',
    r'\bwill pay\b',
    r'\bmay terminate\b',
    r'\bshall pay\b'
]

MODEL_SPECS = {
    # Defaults are the models named in the project synopsis (better quality for legal text).
    # On a slow / low-RAM machine you can switch to the smaller distilled models:
    #   SUMMARIZER_MODEL=sshleifer/distilbart-cnn-12-6 CLASSIFIER_MODEL=valhalla/distilbart-mnli-12-3
    'summarizer': ('summarization', os.environ.get('SUMMARIZER_MODEL', 'facebook/bart-large-cnn')),
    'zero_shot_classifier': ('zero-shot-classification', os.environ.get('CLASSIFIER_MODEL', 'facebook/bart-large-mnli')),
}
model_load_errors = {}

def initialize_models():
    """Load each NLP model independently. A model that fails to load is recorded
    in model_load_errors and the service falls back to rule-based logic for it."""
    try:
        from transformers import pipeline
        import torch
    except Exception as error:
        model_load_errors.update(dict.fromkeys(MODEL_SPECS, str(error)[:300]))
        logger.error("Could not import the AI runtime. Using rule-based analysis: %s", error)
        return False

    device = 0 if torch.cuda.is_available() else -1
    for key, (task, model_name) in MODEL_SPECS.items():
        try:
            logger.info(f"Loading {model_name} ...")
            model_pipeline = pipeline(task, model=model_name, device=device)
            max_positions = getattr(model_pipeline.model.config, "max_position_embeddings", None)
            if max_positions and model_pipeline.tokenizer.model_max_length > max_positions:
                model_pipeline.tokenizer.model_max_length = max_positions
            nlp_models[key] = model_pipeline
            model_load_errors.pop(key, None)
        except Exception as e:
            model_load_errors[key] = str(e)[:300]
            logger.error(f"Could not load {model_name}: {e}. Falling back to rule-based {key}.")
    logger.info(f"Models loaded: {sorted(nlp_models)}; missing: {sorted(model_load_errors)}")
    return not model_load_errors

def analysis_mode():
    if all(key in nlp_models for key in MODEL_SPECS):
        return 'ai_models'
    if nlp_models:
        return 'partial_ai_models'
    return 'rule_based_fallback'

def chunk_text(text, max_chunk_length=1024):
    """Split text into chunks for processing"""
    sentences = re.split(r'(?<=[.!?])\s+', text)
    chunks = []
    current_chunk = ""
    
    for sentence in sentences:
        if len(current_chunk) + len(sentence) < max_chunk_length:
            current_chunk += " " + sentence
        else:
            if current_chunk:
                chunks.append(current_chunk.strip())
            current_chunk = sentence
    
    if current_chunk:
        chunks.append(current_chunk.strip())
    
    return chunks

def normalize_whitespace(text):
    return re.sub(r'\s+', ' ', text or '').strip()

def is_numbered_title(line):
    """True for short numbered titles like '6. TERMINATION' or '2) Rent and Deposits'.

    Numbered sentences such as '6.1 This Agreement may be terminated by ...' are
    clause *bodies*, not headings, and must stay inside their parent section.
    """
    match = re.match(r'^(\d+(?:\.\d+)*)[\).\s-]+([A-Za-z].*)$', line)
    if not match:
        return False
    number, title = match.group(1), match.group(2).strip()
    if title.endswith(':'):
        return False  # lead-in to a list, e.g. '9.2 After Probation:'
    if '.' in number and not title.isupper():
        return False  # sub-clauses like '3.2 ...' stay inside their parent section
    words = title.split()
    if len(words) > 8 or len(title) > 80:
        return False
    if title.isupper():
        return True
    # Title-case style heading without sentence punctuation
    return not title.endswith(('.', ';', ',')) and not re.search(r'\b(shall|will|must|may)\b', title, re.IGNORECASE)

def is_section_heading(line):
    return is_numbered_title(line) or (line.isupper() and 3 <= len(line.split()) <= 8)

def split_into_legal_sections(text):
    """Split legal text into section-like blocks using headings and numbering."""
    lines = [line.strip() for line in text.splitlines()]
    sections = []
    current_lines = []
    current_heading = "Preamble"

    def flush():
        nonlocal current_lines, current_heading
        content = '\n'.join(line for line in current_lines if line).strip()
        if content:
            sections.append({
                'heading': current_heading,
                'text': content
            })
        current_lines = []

    for raw_line in lines:
        if not raw_line:
            if current_lines and current_lines[-1] != '':
                current_lines.append('')
            continue

        if is_section_heading(raw_line):
            flush()
            current_heading = raw_line
            current_lines = [raw_line]
        else:
            current_lines.append(raw_line)

    flush()

    if not sections:
        return [{'heading': 'Document', 'text': text.strip()}]

    return sections

def infer_clause_type_from_heading(heading):
    heading_lower = heading.lower()
    for clause_type, hints in SECTION_HEADING_HINTS.items():
        if any(re.search(r'\b' + re.escape(hint) + r'\b', heading_lower) for hint in hints):
            return clause_type
    return None

def has_word(text_lower, keyword):
    """Keyword must start at a word boundary: 'rent' matches 'rent'/'rental' but
    not 'current'; 'fee' matches 'fees' but not 'coffee'."""
    return re.search(r'\b' + re.escape(keyword), text_lower) is not None

def keyword_score(text, clause_type):
    text_lower = text.lower()
    if clause_type == 'payment terms':
        return sum(
            1 for pattern in PAYMENT_KEYWORD_PATTERNS
            if re.search(r'\b(?:' + pattern + r')\b', text_lower)
        )
    if clause_type == 'termination':
        # An explicit exit right or restriction is stronger than an isolated term.
        return 2 if has_termination_language(text) else 0
    return sum(1 for keyword in CLAUSE_KEYWORDS.get(clause_type, []) if has_word(text_lower, keyword))

def section_definition_density(text):
    lower_text = text.lower()
    definition_markers = [
        '" means',
        "' means",
        'shall mean',
        'means ',
        'includes',
        'include '
    ]
    hits = sum(lower_text.count(marker) for marker in definition_markers)
    return hits / max(1, len(text.split()) / 40)

def is_definition_heavy(text, heading=''):
    heading_lower = heading.lower()
    if any(token in heading_lower for token in ['definition', 'interpretation']):
        return True
    return section_definition_density(text) > 1.5

def score_clause_candidates(text):
    return {
        clause_type: keyword_score(text, clause_type)
        for clause_type in CLAUSE_TYPES
    }

@functools.lru_cache(maxsize=1024)
def _zero_shot_cached(snippet):
    result = nlp_models['zero_shot_classifier'](snippet, CLAUSE_TYPES, multi_label=False)
    return tuple(result['labels']), tuple(float(x) for x in result['scores'])

def zero_shot(snippet):
    """Zero-shot classification with a cache: the same section is classified by
    clause detection, simplification and risk analysis, so without the cache the
    (slow) model ran up to three times on identical text."""
    labels, scores = _zero_shot_cached(snippet)
    return {'labels': list(labels), 'scores': list(scores)}

def keyword_clause_fallback(section_text):
    """Used only when the zero-shot model is not available."""
    scores = score_clause_candidates(section_text)
    best_type, best_hits = max(scores.items(), key=lambda item: item[1])
    if best_hits < 2:
        return None
    return {
        'type': best_type,
        'confidence': min(0.5 + 0.05 * best_hits, 0.7),
        'severity_level': 'medium',
        'explanation': f"Detected {best_type} clause from contract wording (AI classifier not loaded)",
        'is_risky': best_type in ['liability', 'penalty', 'termination']
    }

def detect_clause_type(section_text, heading):
    """Use heading hints first, then zero-shot classification with a rejection threshold."""
    heading_label = infer_clause_type_from_heading(heading)
    if heading_label:
        return {
            'type': heading_label,
            'confidence': 0.95,
            'severity_level': 'high',
            'explanation': f"Detected from section heading '{heading}'",
            'is_risky': heading_label in ['liability', 'penalty', 'termination']
        }

    if 'zero_shot_classifier' not in nlp_models:
        return keyword_clause_fallback(section_text)

    try:
        result = zero_shot(section_text[:700])

        top_label = result['labels'][0]
        top_score = float(result['scores'][0])
        second_score = float(result['scores'][1]) if len(result['scores']) > 1 else 0.0
        margin = top_score - second_score
        candidate_scores = score_clause_candidates(section_text)
        keyword_hits = candidate_scores.get(top_label, 0)
        boosted_score = top_score + (0.04 * min(keyword_hits, 2))
        min_threshold = CLAUSE_THRESHOLDS.get(top_label, CLAUSE_THRESHOLDS['default'])

        if top_label in {'payment terms', 'termination'} and keyword_hits == 0:
            return None

        if keyword_hits == 0 and boosted_score < (min_threshold + 0.04):
            return None

        if top_label == 'confidentiality' and keyword_hits < 2 and 'confidential' not in section_text.lower():
            return None

        if top_label == 'indemnification' and not re.search(r'\b(indemn\w+|hold harmless)\b', section_text, re.IGNORECASE):
            return None

        if boosted_score < min_threshold or margin < 0.10:
            return None

        severity = 'high' if boosted_score > 0.72 else ('medium' if boosted_score > 0.58 else 'low')
        return {
            'type': top_label,
            'confidence': min(boosted_score, 0.99),
            'severity_level': severity,
            'explanation': f"Detected {top_label} clause with {top_score:.1%} confidence",
            'is_risky': boosted_score > 0.6 and top_label in ['liability', 'penalty', 'termination']
        }
    except Exception as e:
        logger.warning(f"Classification error for section '{heading}': {str(e)}")
        return None

def has_termination_language(text):
    return re.search(TERMINATION_RIGHTS_PATTERN, normalize_whitespace(text), re.IGNORECASE) is not None

def extract_locations(text):
    locations = []
    location_patterns = [
        r'(?:residing at|resident of|registered office at|situated at|place of arbitration shall be|courts of)\s+([^.;\n]+)',
        r'\b(?:New Delhi|Delhi|Mumbai|Navi Mumbai|Bangalore|Bengaluru|Chennai|Hyderabad|Pune|Kolkata)\b'
    ]

    for pattern in location_patterns:
        matches = re.findall(pattern, text, re.IGNORECASE)
        for match in matches:
            value = normalize_whitespace(match if isinstance(match, str) else ' '.join(match))
            if value and value not in locations:
                locations.append(value[:120])

    return locations

def deduplicate_preserve_order(items):
    seen = set()
    result = []
    for item in items:
        normalized = normalize_whitespace(item)
        if normalized and normalized.lower() not in seen:
            seen.add(normalized.lower())
            result.append(normalized)
    return result

CONTEXT_SIGNALS = {
    'tenant': ['tenant', 'landlord', 'lessee', 'lessor', 'lease', 'rent', 'premises'],
    'employee': ['employee', 'employer', 'employment', 'salary', 'probation'],
    'buyer': ['buyer', 'seller', 'purchaser', 'purchase price'],
}

def detect_document_context(text):
    """Whole-word counts, so 'rent' does not match 'current'/'different'
    and 'lease' does not match 'release'."""
    lower_text = (text or '').lower()
    scores = {
        context: sum(len(re.findall(r'\b' + re.escape(word) + r's?\b', lower_text)) for word in words)
        for context, words in CONTEXT_SIGNALS.items()
    }
    best, best_score = max(scores.items(), key=lambda item: item[1])
    return best if best_score > 0 else 'signer'

def user_label_for_context(context):
    return {
        'tenant': 'tenant',
        'employee': 'employee',
        'buyer': 'buyer',
        'signer': 'signer'
    }.get(context, 'signer')

def other_party_label_for_context(context):
    return {
        'tenant': 'landlord',
        'employee': 'employer',
        'buyer': 'seller',
        'signer': 'other party'
    }.get(context, 'other party')

def detect_document_type(text):
    lower_text = (text or '').lower()
    document_signals = {
        'Rental / Lease Agreement': ['tenant', 'landlord', 'lease', 'rent', 'security deposit'],
        'Employment Agreement': ['employee', 'employer', 'salary', 'employment', 'termination of employment'],
        'Non-Disclosure Agreement': ['confidentiality', 'confidential information', 'non-disclosure'],
        'Service Agreement': ['services', 'service provider', 'scope of work', 'deliverables'],
        'Sale / Purchase Agreement': ['buyer', 'seller', 'purchase price', 'agreement of sale']
    }

    scored = []
    for label, keywords in document_signals.items():
        score = sum(1 for keyword in keywords if has_word(lower_text, keyword))
        scored.append((score, label))

    scored.sort(reverse=True)
    return scored[0][1] if scored and scored[0][0] > 0 else 'General Legal Agreement'

def compute_readability_band(text):
    sentences = [segment.strip() for segment in re.split(r'[.!?]+', text or '') if segment.strip()]
    words = re.findall(r'\b\w+\b', text or '')
    average_sentence_length = len(words) / max(1, len(sentences))

    if average_sentence_length >= 28:
        return 'complex'
    if average_sentence_length >= 20:
        return 'moderate'
    return 'accessible'

def compute_analysis_confidence(text, clauses, risks, entities):
    section_count = len(split_into_legal_sections(text))
    entity_score = min(3, len(entities.get('parties', [])) + len(entities.get('dates', [])) + len(entities.get('amounts', [])))
    clause_score = min(4, len(clauses))
    risk_score = min(3, len(risks))
    structure_bonus = 2 if section_count >= 4 else 1 if section_count >= 2 else 0
    total_score = entity_score + clause_score + risk_score + structure_bonus

    if total_score >= 9:
        return {'label': 'high', 'score': 0.89}
    if total_score >= 6:
        return {'label': 'medium', 'score': 0.74}
    return {'label': 'low', 'score': 0.58}

def trim_words(text, limit):
    """Shorten text to at most `limit` characters without cutting a word in half."""
    text = normalize_whitespace(text)
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(' ', 1)[0].rstrip(' ,.;:-')
    return cut + '…'

def clause_units(section_text):
    text = section_text.strip()
    first_line, separator, body = text.partition('\n')
    if separator and is_section_heading(first_line.strip()):
        text = body

    # Start a unit only at a line's subsection number. Decimals are part of the text.
    return [
        normalize_whitespace(unit)
        for unit in re.split(r'(?m)(?=^[ \t]*\d+(?:\.\d+)+[.)]?[ \t]+)', text)
        if unit.strip()
    ]


def focus_excerpt(section_text, pattern=None, limit=220):
    """Quote the numbered sub-clause containing the evidence when available."""
    units = clause_units(section_text)
    if pattern:
        for unit in units:
            if re.search(pattern, unit, re.IGNORECASE):
                return trim_words(unit, limit)
    return trim_words(units[0] if units else section_text, limit)

def build_risk(
    risk_type,
    severity_level,
    affected_clause,
    recommendation,
    clause,
    why_this_is_risky,
    impact_on_user,
    what_user_should_check,
    risk_title=None
):
    return {
        'type': risk_type,
        'risk_category': risk_type,
        'risk_title': risk_title or USER_RISK_TITLES.get(risk_type, 'Contract risk for the signer'),
        'description': why_this_is_risky,
        'severity_level': severity_level,
        'affected_clause': affected_clause,
        'recommendation': recommendation,
        'clause': clause,
        'why_this_is_risky': why_this_is_risky,
        'impact_on_user': impact_on_user,
        'what_user_should_check': what_user_should_check
    }

MONEY_REFERENCE = r'(?:\b(?:Rs\.?|INR)|₹|\$)\s*\d[\d,]*(?:\.\d+)?'
PENALTY_TERM = r'(?:penalt(?:y|ies)|fines?|damages)'
DEPOSIT_TERM = r'(?:deposit|advance (?:payment|amount|sum|money))'
UNCAPPED_LIABILITY = r'\b(?:unlimited liability|all losses whatsoever|liab(?:le|ility).{0,60}?without limitation)\b'
CONTROL_TERM = r'(?:sole discretion|exclusive rights?|(?:sole and exclusive|sole|exclusive) benefit|sole remedy)'
LONG_DURATION = r'(?:indefinite(?:ly)?|perpetual(?:ly)?|forever)'
PENALTY_EXCLUDED = (
    rf'\b(?:no|without)\b.{{0,26}}\b{PENALTY_TERM}\b'
    rf'|\bwaiv(?:e|es)\b.{{0,34}}\b{PENALTY_TERM}\b'
    rf'|\b{PENALTY_TERM}\b.{{0,65}}\b(?:waived|cancelled|canceled|does not apply|is not payable|will not apply)\b'
)
DEPOSIT_EXCLUDED = (
    rf'\b(?:no|without)\b.{{0,18}}\b{DEPOSIT_TERM}\b'
    rf'|\b{DEPOSIT_TERM}\b.{{0,50}}\b(?:waived|not required|not payable|need not be paid)\b'
)
UNCAPPED_EXCLUDED = (
    r'\b(?:no|excludes?)\b.{0,28}\bunlimited liability\b'
    r'|\bunlimited liability\b.{0,34}\b(?:excluded|disclaimed|does not apply|is not permitted)\b'
)
CONTROL_EXCLUDED = (
    rf'\b(?:no|neither party has|does not have|shall not have)\b.{{0,25}}\b{CONTROL_TERM}\b'
    rf'|\b{CONTROL_TERM}\b.{{0,32}}\b(?:is denied|is excluded|is not granted)\b'
)
DURATION_EXCLUDED = rf'\b(?:not|never)\s+{LONG_DURATION}\b|\bno\b.{{0,12}}\b{LONG_DURATION}\b'


def contains_money_reference(text):
    return bool(re.search(MONEY_REFERENCE, text or '', re.IGNORECASE))


def risk_source_spans(section_text):
    # Keep negation and the term it qualifies together, without joining terms
    # across numbered subclauses or unrelated sentences.
    return [
        span.strip()
        for unit in clause_units(section_text)
        for sentence in SENTENCE_SPLIT.split(unit)
        for span in re.split(r';\s*|(?:,\s*|\s+)\b(?:but|however)\b\s*', sentence, flags=re.IGNORECASE)
        if span.strip()
    ]


def risk_evidence(spans, pattern, exclusion=None):
    return next((
        span for span in spans
        if re.search(pattern, span, re.IGNORECASE)
        and (exclusion is None or not re.search(exclusion, span, re.IGNORECASE))
    ), None)


def deposit_evidence(spans):
    return risk_evidence(spans, rf'(?=.*\b{DEPOSIT_TERM}\b)(?=.*{MONEY_REFERENCE})', DEPOSIT_EXCLUDED)


def indemnity_evidence(spans, context):
    # A promise made by the counterparty to protect the signer is not exposure
    # for the signer. Use this exclusion only when both roles are explicit.
    exclusion = None
    if context != 'signer':
        other_party = other_party_label_for_context(context)
        signer = user_label_for_context(context)
        exclusion = rf'\b{other_party}\s+(?:shall|must|will|agrees to)\s+(?:indemnify|hold harmless)\s+(?:the\s+)?{signer}\b'
    return risk_evidence(spans, r'\b(?:indemnif\w+|hold harmless)\b', exclusion)

CLAUSE_EXCERPT_PATTERNS = {
    'payment terms': PAYMENT_TERMS_PATTERN,
    'termination': TERMINATION_RIGHTS_PATTERN,
    'liability': r'\bliab',
    'indemnification': r'\bindemn',
    'confidentiality': r'\bconfidential',
    'dispute resolution': r'\b(dispute|arbitrat)',
    'governing law': r'\b(governed|jurisdiction|laws? of)',
    'penalty': r'\b(penalty|fine|liquidated)',
}

def generate_clause_risk(section_text, heading, clause_type, context, spans):
    user_label = user_label_for_context(context)
    other_party_label = other_party_label_for_context(context)
    combined = normalize_whitespace(f"{heading} {section_text}").lower()
    affected_clause = heading[:100] if heading else clause_type
    clause_excerpt = focus_excerpt(section_text, CLAUSE_EXCERPT_PATTERNS.get(clause_type), 220)

    if clause_type == 'payment terms':
        deposit = deposit_evidence(spans)
        if deposit:
            return build_risk(
                'financial_lock_in_risk',
                'medium',
                affected_clause,
                'Check when the deposit must be returned, what deductions are allowed, and whether the refund timeline is clearly written.',
                trim_words(deposit, 220),
                f"This clause may require the {user_label} to pay money upfront and wait for the other party to return it later.",
                f"The {user_label} may face cash flow pressure or have difficulty recovering the deposit if deductions are broad or unclear.",
                'Look for refund conditions, deduction rights, timelines, and proof required for recovery.',
                'Deposit or advance payment may be hard to recover'
            )
        if context == 'employee' and re.search(r'\b(salary|remuneration|wages?|ctc|be paid)\b', combined):
            return build_risk(
                'financial_risk',
                'medium',
                affected_clause,
                'Check the gross vs. take-home amount, which deductions are allowed, when salary is paid, and whether bonuses or benefits are guaranteed or discretionary.',
                focus_excerpt(section_text, r'\b(salary|remuneration|paid)\b', 220),
                f"This clause fixes how much the {user_label} is paid and what can be deducted or withheld.",
                f"Vague deductions, discretionary bonuses or unclear pay dates can reduce what the {user_label} actually receives.",
                'Confirm the salary breakup, deduction rules, pay date, and which benefits are guaranteed in writing.',
                'Salary and deduction terms need checking'
            )
        if contains_money_reference(combined):
            return build_risk(
                'financial_risk',
                'medium',
                affected_clause,
                'Check the due dates, extra charges, interest, taxes, and whether the payment terms can change later.',
                clause_excerpt,
                f"This clause imposes a payment obligation on the {user_label}.",
                f"If the amount, timing, or extra charges are strict, the {user_label} may face payment pressure or default risk.",
                'Confirm the total payable amount, due date, penalties, and whether any charges are hidden.',
                'Payment obligation may increase the signer\'s financial burden'
            )

    if clause_type == 'termination':
        return build_risk(
            'exit_risk',
            'medium',
            affected_clause,
            'Check who can terminate, how much notice is required, and whether refunds, dues, or return obligations are clearly addressed.',
            clause_excerpt,
            f"This clause controls how the {user_label} can exit the contract or be removed from it.",
            f"If the {other_party_label} has stronger termination rights, the {user_label} may lose money, access, possession, or continuity on short notice.",
            'Check for equal termination rights, notice periods, cure opportunities, and post-termination obligations.',
            'Termination terms may put the signer at a disadvantage'
        )

    if clause_type in ['liability', 'indemnification']:
        if clause_type == 'indemnification' and not indemnity_evidence(spans, context):
            return None
        if (
            clause_type == 'liability'
            and not risk_evidence(spans, UNCAPPED_LIABILITY, UNCAPPED_EXCLUDED)
            and risk_evidence(spans, rf"\b(?:each|either) party['’]s (?:total |aggregate )?liability\s+is capped at\s+{MONEY_REFERENCE}")
        ):
            return None
        return build_risk(
            'legal_risk',
            'high',
            affected_clause,
            'Check whether liability is capped, whether the indemnity is one-sided, and what events trigger payment or legal responsibility.',
            clause_excerpt,
            f"This clause can make the {user_label} legally or financially responsible if something goes wrong.",
            f"The {user_label} may have to bear losses, damages, claims, or legal costs, sometimes even beyond the contract value.",
            'Look for liability caps, exclusions, one-sided indemnity language, and whether indirect losses are covered.',
            'Liability or indemnity exposure may be broad'
        )

    if clause_type == 'confidentiality':
        return build_risk(
            'restriction_risk',
            'medium',
            affected_clause,
            'Check what information is covered, how long the obligation lasts, and whether ordinary use or disclosure is unreasonably restricted.',
            clause_excerpt,
            f"This clause limits what the {user_label} can share, use, or keep after signing.",
            f"If the restriction is broad, the {user_label} could face breach claims for ordinary business or personal conduct.",
            'Look for the scope of confidential information, duration, return obligations, and exceptions for legal disclosure.',
            'Confidentiality duties may be too restrictive'
        )

    if clause_type in ['dispute resolution', 'governing law']:
        if (
            clause_type == 'dispute resolution'
            and re.search(r'\beither party may propose mediation\b', combined)
            and re.search(r'\b(?:written )?consent (?:from|of) both parties\b', combined)
            and not re.search(r'\b(?:arbitration|exclusive|courts?)\b', combined)
        ):
            return None
        return build_risk(
            'legal_risk',
            'medium',
            affected_clause,
            'Check where disputes must be resolved, whether arbitration and court clauses are consistent, and whether the venue is practical for you.',
            clause_excerpt,
            f"This clause decides how the {user_label} must enforce rights or defend a dispute.",
            f"If the chosen process or location favors the {other_party_label}, the {user_label} may face higher cost and inconvenience.",
            'Look for exclusive jurisdiction, arbitration seat, governing law, and any mismatch between arbitration and court clauses.',
            'Dispute handling terms may be difficult for the signer'
        )

    return None

def extract_sections(text):
    """Extract document sections based on common legal structure"""
    sections = split_into_legal_sections(text)
    return {section['heading']: 1 for section in sections}

def remove_party_variants(parties):
    """Drop a party string that just extends another one (e.g. the same name with a trailing '(Hereinafter...')."""
    result = []
    for party in parties:
        lower = party.lower()
        if any(lower.startswith(kept.lower()) for kept in result):
            continue
        result = [kept for kept in result if not kept.lower().startswith(lower)]
        result.append(party)
    return result

def extract_entities(text):
    """Extract key entities from legal document"""
    entities = {
        'parties': [],
        'dates': [],
        'amounts': [],
        'locations': [],
        'sections_found': 0
    }
    
    # Extract dates (basic pattern)
    date_patterns = [
        r'\d{1,2}[-/]\d{1,2}[-/]\d{4}',  # DD/MM/YYYY
        r'\d{4}[-/]\d{1,2}[-/]\d{1,2}',  # YYYY/MM/DD
        r'(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}',
        r'\d{1,2}(?:st|nd|rd|th)\s+day of\s+(?:January|February|March|April|May|June|July|August|September|October|November|December),?\s+\d{4}'
    ]
    
    for pattern in date_patterns:
        dates = re.findall(pattern, text, re.IGNORECASE)
        entities['dates'].extend(dates)
    
    # Extract amounts (basic pattern)
    entities['amounts'] = [normalize_whitespace(amount) for amount in re.findall(MONEY_REFERENCE, text, re.IGNORECASE)]
    
    # Extract parties using multiple common legal formats
    party_patterns = [
        r'BETWEEN\s+(.*?)\s+\(Hereinafter.*?\)\s+AND\s+(.*?)\s+\(Hereinafter',
        r'Between\s+(.*?)\s+(?:and|&)\s+(.*?)(?:Whereas|dated|WHEREAS)',
        r'FOR THE COMPANY:\s+[_\s]*([A-Za-z .]+).*?FOR THE EMPLOYEE:\s+[_\s]*([A-Za-z .]+)',
        r'LANDLORD:\s+[_\s]*([A-Za-z .]+).*?TENANT:\s+[_\s]*([A-Za-z .]+)'
    ]

    for pattern in party_patterns:
        match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
        if match:
            groups = [normalize_whitespace(group)[:120] for group in match.groups()]
            entities['parties'].extend(groups)

    entities['dates'] = deduplicate_preserve_order(entities['dates'])
    entities['amounts'] = deduplicate_preserve_order(entities['amounts'])
    entities['parties'] = remove_party_variants(deduplicate_preserve_order(entities['parties']))
    entities['locations'] = extract_locations(text)
    entities['sections_found'] = len(split_into_legal_sections(text))
    
    return entities

def classify_clauses(text):
    """Classify clauses in the document"""
    clauses = []

    sections = split_into_legal_sections(text)

    for index, section in enumerate(sections[:25], start=1):
        section_text = normalize_whitespace(section['text'])
        if len(section_text) < 60:
            continue

        detected = detect_clause_type(section_text, section['heading'])
        if detected:
            clause_type = detected['type']
            clauses.append({
                'type': clause_type,
                'text': focus_excerpt(section['text'], CLAUSE_EXCERPT_PATTERNS.get(clause_type), 240),
                'section': section['heading'] if section['heading'] else f"Section {index}",
                'severity_level': detected['severity_level'],
                'confidence': float(detected['confidence']),
                'explanation': detected['explanation'],
                'is_risky': detected['is_risky']
            })
    
    return clauses

# split on sentence ends, but not after abbreviations common in Indian contracts
SENTENCE_SPLIT = re.compile(r'(?<!\bMr\.)(?<!\bMs\.)(?<!\bDr\.)(?<!\bRs\.)(?<!\bNo\.)(?<!\bSt\.)(?<!Mrs\.)(?<!Ltd\.)(?<=[.!?])\s+', re.IGNORECASE)

SUMMARY_SUBCLAUSE = re.compile(r'^\d+(?:\.\d+)+[.)]?[ \t]+(?=[A-Z])', re.MULTILINE)
SUMMARY_CURRENCY = r'(?:[₹$£€¥]|\b(?:rs|inr|usd|eur|gbp|jpy|rupees?|dollars?|pounds?|euros?)\b\.?)'
SUMMARY_AMOUNT = re.compile(rf'{SUMMARY_CURRENCY}\s*\d|\d[\d,.]*\s*(?:{SUMMARY_CURRENCY}|lakhs?\b|crores?\b)', re.IGNORECASE)
SUMMARY_PAYMENT = re.compile(r'\b(?:salary|rent|remuneration|compensation|fees?|price|payment|installments?)\b', re.IGNORECASE)
SUMMARY_DEPOSIT = re.compile(r'\b(?:security deposit|deposit|advance payment)\b', re.IGNORECASE)
SUMMARY_NOTICE_ACTION = re.compile(r'\b(?:terminat\w*|resign\w*|end (?:the|this) agreement)\b', re.IGNORECASE)
SUMMARY_QUANTITY = re.compile(
    rf'\d|%|{SUMMARY_CURRENCY}|\b(?:lakhs?|crores?|percent|millions?|billions?|thousand|hundred)\b',
    re.IGNORECASE
)


def summary_section_body(section):
    body = section['text']
    heading = section['heading']
    if body.startswith(heading + '\n'):
        return body[len(heading) + 1:]
    return '' if body == heading else body


def summary_source_sentences(text):
    """Keep complete source sentences and the wording within numbered subclauses."""
    for section in split_into_legal_sections(text):
        for clause in SUMMARY_SUBCLAUSE.split(summary_section_body(section)):
            yield from (sentence for sentence in SENTENCE_SPLIT.split(normalize_whitespace(clause)) if sentence)


def key_summary_facts(source_sentences):
    """Select source wording for payment, deposit and exit notice."""
    amounts = [sentence for sentence in source_sentences if SUMMARY_AMOUNT.search(sentence)]
    payment = next((
        sentence for sentence in amounts
        if SUMMARY_PAYMENT.search(sentence) and not SUMMARY_DEPOSIT.search(sentence)
    ), amounts[0] if amounts else None)
    deposit = next((sentence for sentence in amounts if SUMMARY_DEPOSIT.search(sentence)), None)
    notice = next((
        sentence for sentence in source_sentences
        if SUMMARY_NOTICE_ACTION.search(sentence) and has_word(sentence.lower(), 'notice')
    ), None)
    return list(dict.fromkeys(sentence for sentence in (payment, deposit, notice) if sentence))


def extractive_summary(source_sentences, key_facts, reason, max_sentences=4):
    picked = list(key_facts)
    for sentence in source_sentences:
        if len(picked) >= max_sentences:
            break
        if 40 <= len(sentence) <= 300 and sentence.endswith(('.', '!', '?')) and sentence not in picked:
            picked.append(sentence)
    if not source_sentences:
        return "No summary available"
    if not picked:
        picked.append(trim_words(source_sentences[0], 300))
    return f"[Extractive summary - {reason}] " + " ".join(picked)

SUMMARY_PRIORITY = [
    'payment terms', 'termination', 'penalty', 'liability', 'indemnification',
    'confidentiality', 'dispute resolution', 'governing law',
]

def select_summary_input(text, max_chars=3400):
    """Build one input for the summarizer from the parts of the contract a reader
    most needs: the opening (parties/date), then payment, termination, liability,
    confidentiality and dispute sections. BART-Large-CNN reads ~1024 tokens, so
    this fits in a single pass."""
    sections = split_into_legal_sections(text)
    if not sections:
        return []

    def clean(section, limit):
        body = normalize_whitespace(SUMMARY_SUBCLAUSE.sub('', summary_section_body(section)))
        # boilerplate that only costs summarizer tokens
        body = re.sub(r'\((?:Hereinafter|hereinafter)[^)]*\)', '', body)
        body = re.sub(r'\(\s*Rupees[^)]*\)', '', body)
        body = re.sub(r',?\s*aged \d+ years', '', body)
        body = re.sub(r',?\s*(?:permanent )?resident of [^,()]+(?:,\s*[^,()]+){0,3}?(?=\s+(?:AND|and)\b|\s*$)', '', body)
        body = normalize_whitespace(body)
        trimmed = trim_words(body, limit)
        if trimmed.endswith('…'):
            # end on a complete sentence so no '…' leaks into the model's input
            sentences = SENTENCE_SPLIT.split(trimmed[:-1])
            complete = ' '.join(sentences[:-1]) if len(sentences) > 1 else ''
            trimmed = complete if len(complete) > limit // 3 else trimmed[:-1].rstrip(' ,;:') + '.'
        return trimmed

    picked, used = [], set()
    first = sections[0]
    if len(normalize_whitespace(first['text'])) > 60:
        picked.append(clean(first, 260))
        used.add(0)

    by_type = {}
    for index, section in enumerate(sections):
        clause_type = infer_clause_type_from_heading(section['heading'])
        if clause_type and clause_type not in by_type:
            by_type[clause_type] = index
    for clause_type in SUMMARY_PRIORITY:
        index = by_type.get(clause_type)
        if index is not None and index not in used:
            picked.append(clean(sections[index], 600))
            used.add(index)

    # documents without recognisable headings: fall back to the longest sections
    if len(picked) < 3:
        rest = sorted(
            (i for i in range(len(sections)) if i not in used and not is_definition_heavy(sections[i]['text'], sections[i]['heading'])),
            key=lambda i: -len(sections[i]['text'])
        )
        for index in rest[:4]:
            picked.append(clean(sections[index], 600))
            used.add(index)

    result, total = [], 0
    for part in picked:
        if part and total + len(part) <= max_chars:
            result.append(part)
            total += len(part)
    return result

def verify_summary_facts(summary, source_sentences):
    """Require source wording for generated sentences with amounts or digits.

    A number appearing elsewhere in the contract cannot support an altered payment,
    time period or obligation. Exact sentence matching also keeps qualifiers intact.
    """
    source = {sentence.casefold(): sentence for sentence in source_sentences}
    verified = []
    for sentence in SENTENCE_SPLIT.split(normalize_whitespace(summary)):
        original = source.get(sentence.casefold())
        if original:
            verified.append(original)
        elif not SUMMARY_QUANTITY.search(sentence):
            if re.match(r'^[“"\'(]*[A-Z]', sentence) and sentence.endswith(('.', '!', '?')):
                verified.append(sentence)
    return verified


def summarize_text(text):
    """Combine an abstractive summary with key facts taken from the document."""
    parts = select_summary_input(text)
    if not parts:
        return "Unable to summarize empty document"

    source_sentences = list(summary_source_sentences(text))
    key_facts = key_summary_facts(source_sentences)
    summarizer = nlp_models.get('summarizer')
    if summarizer is None:
        return extractive_summary(source_sentences, key_facts, "AI summarizer not loaded")

    try:
        result = summarizer(
            " ".join(parts),
            max_length=150,
            min_length=50,
            do_sample=False,
            truncation=True
        )
        summary = verify_summary_facts(result[0]['summary_text'], source_sentences) if result else []
    except Exception as e:
        logger.warning("AI summarization failed: %s", type(e).__name__)
        return extractive_summary(source_sentences, key_facts, "AI summarizer failed")

    if not summary:
        return extractive_summary(source_sentences, key_facts, "AI summary could not be verified")
    return ' '.join(dict.fromkeys(key_facts + summary))

def simplify_text(text):
    """Generate a more readable plain-English explanation."""
    simplification_map = {
        r'\bhereunto\b': 'to this',
        r'\bhereby\b': 'by this',
        r'\bwherefore\b': 'for this reason',
        r'\bheretofore\b': 'before now',
        r'\bahereafter\b': 'from now on',
        r'\bnotwithstanding\b': 'despite',
        r'\bpursuant to\b': 'according to',
        r'\bin accordance with\b': 'as per',
        r'\bindemnify\b': 'protect from harm',
        r'\bladministration\b': 'management',
        r'\bvendor\b': 'seller',
        r'\bcontractee\b': 'person hired',
        r'\bvizard\b': 'that is',
        r'\bstipulated\b': 'agreed',
        r'\bseverally\b': 'separately',
        r'\bjointly and severally\b': 'together and separately'
    }

    simplified = text
    for legal_term, plain_term in simplification_map.items():
        simplified = re.sub(legal_term, plain_term, simplified, flags=re.IGNORECASE)

    sections = split_into_legal_sections(simplified)
    original_sections = split_into_legal_sections(text)
    explanations = []
    seen_clause_types = set()

    for index, section in enumerate(sections[:8]):
        heading = normalize_whitespace(section['heading'])
        body = normalize_whitespace(section['text'])
        if len(body) < 40:
            continue

        # classify the original wording (same input as clause detection -> cache hit)
        original = original_sections[index] if index < len(original_sections) and len(original_sections) == len(sections) else section
        original_body = normalize_whitespace(original['text'])
        detected = detect_clause_type(original_body, normalize_whitespace(original['heading'])) if len(body) >= 60 else None
        if detected:
            clause_type = detected['type']
            if clause_type in seen_clause_types and len(explanations) >= 3:
                continue
            seen_clause_types.add(clause_type)
            short_body = trim_words(body, 150)
            if clause_type == 'confidentiality':
                explanation = f"{heading}: This clause explains what information must be kept private and how it may be used or shared."
            elif clause_type == 'termination':
                explanation = f"{heading}: This clause explains how the agreement can end and what notice or conditions must be met."
            elif clause_type == 'payment terms':
                explanation = f"{heading}: This clause describes what must be paid, when it is due, and any related financial conditions."
            elif clause_type == 'dispute resolution':
                explanation = f"{heading}: This clause explains how disagreements will be resolved and where disputes may be taken."
            elif clause_type == 'indemnification':
                explanation = f"{heading}: This clause says who must protect the other party from certain losses, claims, or legal costs."
            elif clause_type == 'liability':
                explanation = f"{heading}: This clause sets limits on who is responsible if something goes wrong."
            else:
                explanation = f"{heading}: In simple terms, this part says {short_body}."
            explanations.append(explanation)
        else:
            if heading in ('Preamble', 'Document') or (len(explanations) == 0 and re.search(r'\bbetween\b', body, re.IGNORECASE)):
                explanations.append(f"{heading}: Introduces the agreement - who the parties are, the date it was made, and what it is about.")
            else:
                body_wo_heading = body[len(heading):].strip() if body.startswith(heading) else body
                explanations.append(f"{heading}: In simple terms, this part says {trim_words(body_wo_heading, 140)}")

        if len(explanations) >= 5:
            break

    if explanations:
        return " ".join(explanations)[:2200]

    return simplified[:2000]

def analyze_risks(text):
    """Analyze and identify signer-focused risks in the document."""
    risks = []
    sections = split_into_legal_sections(text)
    section_map = [(section['heading'], section['text']) for section in sections]
    full_text = '\n'.join(section_text for _, section_text in section_map)
    context = detect_document_context(full_text)
    has_termination = any(
        infer_clause_type_from_heading(heading) == 'termination' or has_termination_language(section_text)
        for heading, section_text in section_map
    )
    has_dispute_resolution = any(
        infer_clause_type_from_heading(heading) == 'dispute resolution'
        or re.search(r'\b(arbitration|arbitrator|dispute|conciliation|courts?)\b', section_text, re.IGNORECASE)
        for heading, section_text in section_map
    )
    has_notice = any(
        re.search(r'\bnotice\b', span, re.IGNORECASE)
        and (
            has_termination_language(span)
            or re.search(r'\b(?:termination notice|notice of termination)\b', span, re.IGNORECASE)
            or (
                infer_clause_type_from_heading(heading) == 'termination'
                and re.search(r'\b(?:written notice|notice period)\b', span, re.IGNORECASE)
            )
        )
        for heading, section_text in section_map
        for span in risk_source_spans(section_text)
    )

    for heading, section_text in section_map:
        normalized_section = normalize_whitespace(section_text)
        combined = f"{heading} {normalized_section}".lower()
        spans = risk_source_spans(section_text)
        clause_type = infer_clause_type_from_heading(heading)
        if not clause_type:
            detected = detect_clause_type(normalized_section, heading)
            clause_type = detected['type'] if detected else None

        if clause_type:
            mapped_risk = generate_clause_risk(section_text, heading, clause_type, context, spans)
            if mapped_risk:
                risks.append(mapped_risk)

        penalty = risk_evidence(spans, rf'\b{PENALTY_TERM}\b.{{0,80}}?{MONEY_REFERENCE}', PENALTY_EXCLUDED)
        if penalty:
            risks.append(build_risk(
                'financial_risk',
                'high',
                heading[:100],
                'Check the penalty trigger, grace period, cap, and whether the amount could be challenged as excessive or unfair in practice.',
                trim_words(penalty, 220),
                'This clause can increase the signer\'s payment burden through a penalty, fine, or damages amount.',
                'Even a short delay or breach could become expensive for the signer, especially if the amount keeps increasing.',
                'Verify whether the penalty is proportional, whether it applies automatically, and whether Indian-law reasonableness concerns may arise.',
                'Penalty or damages clause may become costly for the signer'
            ))

        already_flagged_deposit = any(
            r['risk_category'] == 'financial_lock_in_risk' and r['affected_clause'] == heading[:100] for r in risks
        )
        deposit = deposit_evidence(spans)
        if deposit and not already_flagged_deposit:
            risks.append(build_risk(
                'financial_lock_in_risk',
                'medium',
                heading[:100],
                'Check refund conditions, deductions, supporting records, and whether there is a firm deadline for return of the money.',
                trim_words(deposit, 220),
                'This clause may lock up the signer\'s money as a deposit, security amount, or advance payment.',
                'The signer may struggle to recover the money if the other party has broad deduction rights or the refund process is vague.',
                'Look for refund timing, deduction grounds, inspection rights, and proof requirements.',
                'Deposit recovery may be uncertain'
            ))

        other_party = other_party_label_for_context(context)
        exclusive_control = risk_evidence(
            spans, rf'\b(?:{CONTROL_TERM}|only the {other_party})\b', CONTROL_EXCLUDED
        )
        if exclusive_control:
            risks.append(build_risk(
                'one_sided_risk',
                'medium',
                heading[:100],
                'Check whether the same rights, remedies, and decision-making powers are available to both sides.',
                trim_words(exclusive_control, 220),
                f'This clause appears to give the {other_party} more control than the signer.',
                'If a dispute or breach occurs, the signer may have fewer rights, remedies, or negotiation options.',
                'Look for exclusive rights, sole discretion, unilateral termination, or benefits reserved only for the other party.',
                'The other party may have stronger contractual control'
            ))

        if context == 'tenant':
            access = risk_evidence(
                spans,
                r"\blandlord\s+(?:may|can|has the right to)\s+(?:enter|access)\b.{0,80}"
                r"\bat any time\b.{0,65}\bwithout\s+(?:advance\s+|prior\s+|written\s+)*notice\b",
                r"\b(?:only|solely)\s+(?:in|during|for)\s+(?:an?\s+)?emergenc",
            )
            if access:
                risks.append(build_risk(
                    'restriction_risk', 'high', heading[:100],
                    'Ask for prior notice and tenant consent for routine visits, with a defined exception for emergencies.',
                    trim_words(access, 220),
                    'The landlord can enter the home at any time without advance notice.',
                    'The tenant could have routine visits without warning while at home or away.',
                    'Check who can enter, the reasons for entry, required notice, and emergency exceptions.',
                    'Landlord entry without notice affects tenant privacy'
                ))

        confidentiality_signal = (
            infer_clause_type_from_heading(heading) == 'confidentiality'
            or keyword_score(normalized_section, 'confidentiality') >= 2
        )
        restrictive_match = None
        if confidentiality_signal:
            for pattern in RESTRICTIVE_CONFIDENTIALITY_PATTERNS:
                restrictive_match = re.search(pattern, combined, re.IGNORECASE)
                if restrictive_match:
                    break

        if restrictive_match:
            risks.append(build_risk(
                'restriction_risk',
                'medium',
                restrictive_match.group(0)[:100],
                'Check whether the restrictions are necessary, limited in scope, and supported by practical exceptions.',
                focus_excerpt(section_text, pattern),
                'This clause restricts what the signer can disclose, use, keep, or return.',
                'The signer may face breach allegations if the restriction is too broad or continues for too long.',
                'Look for scope, duration, exceptions, and whether return or deletion duties are realistic.',
                'Strict confidentiality or use restrictions may limit the signer'
            ))

        duration = risk_evidence(spans, rf'\b{LONG_DURATION}\b', DURATION_EXCLUDED)
        if duration:
            risks.append(build_risk(
                'restriction_risk',
                'medium',
                heading[:100],
                'Check whether the obligation has a clear end date or review mechanism.',
                trim_words(duration, 220),
                'This clause creates an obligation that may continue indefinitely or for an unusually long time.',
                'The signer may remain bound long after the main commercial purpose has ended.',
                'Ask whether the duration can be limited, renewed expressly, or tied to a clear event.',
                'The signer may be locked into a long-running obligation'
            ))

        if re.search(r'\b(reasonable efforts|sole discretion|as deemed necessary|from time to time)\b', combined, re.IGNORECASE):
            risks.append(build_risk(
                'ambiguity_risk',
                'low',
                heading[:100],
                'Ask for objective standards, timelines, and defined triggers instead of open-ended wording.',
                focus_excerpt(section_text, r'\b(reasonable efforts|sole discretion|as deemed necessary|from time to time)\b'),
                'This clause uses vague or subjective language that can be interpreted in different ways.',
                'If the contract is enforced later, the signer may face uncertainty about what was actually required.',
                'Look for undefined standards, discretionary language, and terms that do not explain when or how they apply.',
                'Unclear wording may later be used against the signer'
            ))

        uncapped = risk_evidence(spans, UNCAPPED_LIABILITY, UNCAPPED_EXCLUDED)
        if uncapped:
            risks.append(build_risk(
                'legal_risk',
                'high',
                heading[:100],
                'Check whether liability is capped to a realistic amount and whether indirect or remote losses are excluded.',
                trim_words(uncapped, 220),
                'This clause may expose the signer to very broad liability.',
                'The signer could face claims larger than the contract value or beyond what was reasonably expected.',
                'Look for liability caps, exclusions, and whether the clause is one-sided.',
                'Liability may be unlimited or too broad'
            ))

        indemnity = indemnity_evidence(spans, context)
        if indemnity and not re.search(r'\bneither party\b|\bboth parties\b', combined, re.IGNORECASE):
            risks.append(build_risk(
                'legal_risk',
                'high',
                heading[:100],
                'Check whether the indemnity is mutual, limited to direct losses, and tied to clear trigger events.',
                trim_words(indemnity, 220),
                'This clause may require the signer to protect the other party against claims or losses.',
                'The signer may have to pay legal costs, damages, or third-party claims even where responsibility is disputed.',
                'Look for who indemnifies whom, what losses are covered, and whether there is a monetary cap.',
                'Indemnity may shift legal and financial burden to the signer'
            ))

        if re.search(r'\bcourts? of [a-z ]+\b', combined, re.IGNORECASE):
            risks.append(build_risk(
                'one_sided_risk',
                'medium',
                heading[:100],
                'Check whether the selected court city is workable for you and whether it matches the arbitration clause, if any.',
                focus_excerpt(section_text, r'\bcourts? of\b'),
                'This clause chooses a court location for disputes.',
                'If the location is inconvenient, the signer may spend more time and money enforcing rights or defending a case.',
                'Look for exclusive jurisdiction wording, venue mismatch, and whether the location was chosen mainly for the other party\'s convenience.',
                'Dispute venue may be inconvenient for the signer'
            ))

    # Check for missing critical clauses only after structural and phrase-based review
    if not has_termination:
        risks.insert(0, build_risk(
            'missing_protection',
            'critical',
            'N/A',
            'Add clear termination rights, notice periods, cure rights, and settlement steps before signing.',
            'Missing',
            'The contract does not clearly explain how the signer can exit or how the relationship can be ended.',
            'The signer may get stuck in the contract or face avoidable disputes when trying to leave.',
            'Check whether termination, notice, refund, and post-exit obligations are clearly written.',
            'No clear termination protection was found'
        ))

    if not has_dispute_resolution:
        risks.append(build_risk(
            'missing_protection',
            'high',
            'N/A',
            'Add a clear dispute mechanism covering negotiation, arbitration or courts, and venue.',
            'Missing',
            'The contract does not clearly explain how disputes will be handled.',
            'If conflict arises, the signer may face delay, uncertainty, and higher legal cost.',
            'Check whether dispute resolution, arbitration, jurisdiction, and governing law are clearly specified.',
            'No clear dispute resolution safeguard was found'
        ))

    if has_termination and not has_notice:
        risks.append(build_risk(
            'missing_protection',
            'medium',
            'N/A',
            'Ask for a written notice process with timelines, service method, and cure opportunity.',
            'Missing',
            'The contract refers to termination but does not clearly describe how notice should be given.',
            'The signer may lose protection if the other party claims notice was valid without a clear process.',
            'Check for notice period, delivery method, email or address details, and cure rights.',
            'Notice procedure is unclear or missing'
        ))

    # Deduplicate near-identical risks
    unique_risks = []
    seen = set()
    for risk in risks:
        key = (
            risk['risk_category'],
            risk['affected_clause'].lower(),
            risk['risk_title'].lower()
        )
        if key not in seen:
            seen.add(key)
            unique_risks.append(risk)

    return unique_risks

def analyze_pros_cons(text):
    """Extract pros and cons from document"""
    pros = []
    cons = []
    
    # Favorable terms patterns
    pro_patterns = [
        'warranty provided',
        'liability limited',
        'termination at will',
        'free termination',
        'competitive pricing',
        'performance guarantee',
        'renewal option'
    ]
    
    # Unfavorable terms patterns
    con_patterns = [
        'non-refundable',
        'exclusive rights',
        'indefinite term',
        'unlawful termination penalties',
        'binding arbitration',
        'limitation of liability',
        'automatic renewal',
        'high penalties'
    ]
    
    text_lower = text.lower()
    
    for pro in pro_patterns:
        if pro in text_lower:
            pros.append(f"✓ {pro.title()}")
    
    for con in con_patterns:
        if con in text_lower:
            cons.append(f"✗ {con.title()}")
    
    if not pros:
        pros.append("✓ Document structure follows standard legal format")
    if not cons:
        cons.append("✗ Review recommended for potential unfavorable terms")
    
    return pros, cons

def extract_due_or_trigger(sentence):
    match = re.search(
        r'\b((?:\d+|[a-z]+(?:-[a-z]+)?) (?:business |calendar )?days? (?:before|after) [^.,;]+'
        r'|within \d+ days?|after \d+ days?|before [^.,;]+|on or before [^.,;]+'
        r'|upon [^.,;]+|monthly|annually|immediately|at any time|with \d+ days? notice)\b',
        sentence,
        re.IGNORECASE
    )
    return normalize_whitespace(match.group(0)) if match else 'Not clearly stated'

def infer_responsible_party(sentence, context):
    lower_sentence = sentence.lower()
    label_map = {
        'tenant': ['tenant', 'lessee'],
        'landlord': ['landlord', 'lessor'],
        'employee': ['employee'],
        'employer': ['employer', 'company'],
        'buyer': ['buyer', 'purchaser'],
        'seller': ['seller', 'vendor']
    }

    for party, terms in label_map.items():
        if any(term in lower_sentence for term in terms):
            return party.title()

    context_map = {
        'tenant': 'Tenant / Signer',
        'employee': 'Employee / Signer',
        'buyer': 'Buyer / Signer',
        'signer': 'Signer'
    }
    return context_map.get(context, 'Signer')

def extract_obligations(text):
    obligations = []
    context = detect_document_context(text)
    sections = split_into_legal_sections(text)

    for section in sections[:18]:
        sentences = (
            sentence for unit in clause_units(section['text']) for sentence in SENTENCE_SPLIT.split(unit)
        )
        for sentence in sentences:
            if len(sentence) < 35:
                continue
            if not any(re.search(pattern, sentence, re.IGNORECASE) for pattern in OBLIGATION_PATTERNS):
                continue

            importance = 'medium'
            if re.search(r'\b(pay|penalty|liable|indemnif|terminate|notice)\b', sentence, re.IGNORECASE):
                importance = 'high'
            elif re.search(r'\bmay\b', sentence, re.IGNORECASE):
                importance = 'low'

            obligations.append({
                'responsible_party': infer_responsible_party(sentence, context),
                'action': trim_words(sentence, 180),
                'due_or_trigger': extract_due_or_trigger(sentence),
                'importance': importance,
                'section': section['heading'][:100],
                'source_excerpt': trim_words(sentence, 220)
            })

    unique = []
    seen = set()
    for obligation in obligations:
        key = (obligation['responsible_party'].lower(), obligation['action'].lower())
        if key not in seen:
            seen.add(key)
            unique.append(obligation)

    return unique[:8]

def generate_glossary(text):
    lower_text = (text or '').lower()
    glossary = []

    for term, meaning in LEGAL_TERM_GLOSSARY.items():
        if term in lower_text:
            glossary.append({
                'term': term.title(),
                'meaning': meaning
            })

    return glossary[:10]

def build_analysis_overview(text, entities, clauses, risks):
    context = detect_document_context(text)
    confidence = compute_analysis_confidence(text, clauses, risks, entities)
    critical_or_high = sum(1 for risk in risks if risk.get('severity_level') in ['critical', 'high'])
    total_sections = len(split_into_legal_sections(text))
    document_type = detect_document_type(text)
    readability = compute_readability_band(text)

    if critical_or_high >= 3:
        overall_risk = 'high'
        risk_score = 82
    elif critical_or_high >= 1 or len(risks) >= 4:
        overall_risk = 'medium'
        risk_score = 61
    else:
        overall_risk = 'low'
        risk_score = 34

    return {
        'document_type': document_type,
        'signer_context': user_label_for_context(context),
        'overall_risk_level': overall_risk,
        'risk_score': risk_score,
        'analysis_confidence': confidence,
        'readability_band': readability,
        'section_count': total_sections,
        'key_clause_count': len(clauses),
        'top_risk_count': critical_or_high
    }

def build_plain_language_guide(summary, risks, obligations, overview):
    first_risk = risks[0] if risks else None
    first_obligation = obligations[0] if obligations else None
    role = overview.get('signer_context', 'signer')
    document_type = overview.get('document_type', 'legal agreement')

    article = 'an' if document_type.lower()[:1] in 'aeiou' else 'a'
    what_this_is = f"This appears to be {article} {document_type.lower()} affecting the {role}. It sets out responsibilities, payment or conduct terms, and the conditions for continuing or ending the relationship."
    why_it_matters = summary if summary else "The document creates legal and financial obligations that can affect the signer if something goes wrong."
    biggest_watchout = first_risk.get('risk_title') if first_risk else 'No major red flag was automatically detected, but the contract still needs careful review.'
    practical_step = first_obligation.get('action') if first_obligation else 'Review payment, termination, liability, and dispute-related clauses carefully before signing.'

    return {
        'what_this_is': what_this_is,
        'why_it_matters': why_it_matters,
        'biggest_watchout': biggest_watchout,
        'practical_next_step': practical_step
    }

def build_questions_to_ask(risks, obligations, overview):
    questions = []
    if risks:
        for risk in risks[:4]:
            questions.append(risk.get('what_user_should_check') or risk.get('recommendation'))

    for obligation in obligations[:3]:
        if obligation.get('due_or_trigger') != 'Not clearly stated':
            questions.append(
                f"Can the timing for '{obligation.get('action', '')[:70]}' be made clearer than '{obligation.get('due_or_trigger')}'?"
            )

    if overview.get('overall_risk_level') in ['medium', 'high']:
        questions.append('Can the liability, penalty, or indemnity exposure be capped to a fixed and reasonable amount?')

    unique = []
    seen = set()
    for question in questions:
        normalized = normalize_whitespace(question)
        if normalized and normalized.lower() not in seen:
            seen.add(normalized.lower())
            unique.append(normalized)

    return unique[:6]

# ==================== API Endpoints ====================

def get_request_text():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return ''
    text = data.get('text', '')
    return text if isinstance(text, str) else ''

@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({
        'status': 'healthy',
        'service': 'Legal Document Analyzer AI Service',
        'version': '1.0.0',
        'analysis_mode': analysis_mode(),
        'models_loaded': sorted(nlp_models),
        'model_errors': model_load_errors,
        'timestamp': datetime.now().isoformat()
    })

@app.route('/analyze', methods=['POST'])
def analyze():
    """Main analysis endpoint"""
    try:
        text = get_request_text()
        
        if not text or len(text) < 50:
            return jsonify({'error': 'Invalid or empty text'}), 400
        
        logger.info(f"Processing document: {len(text)} characters")
        
        summary = summarize_text(text)
        simplified_text = simplify_text(text)
        key_clauses = classify_clauses(text)
        risks = analyze_risks(text)
        extracted_entities = extract_entities(text)
        obligations = extract_obligations(text)
        analysis_overview = build_analysis_overview(text, extracted_entities, key_clauses, risks)
        plain_language_guide = build_plain_language_guide(summary, risks, obligations, analysis_overview)
        glossary = generate_glossary(text)
        questions_to_ask = build_questions_to_ask(risks, obligations, analysis_overview)

        result = {
            'summary': summary,
            'simplified_text': simplified_text,
            'key_clauses': key_clauses,
            'risks': risks,
            'extracted_entities': extracted_entities,
            'analysis_overview': analysis_overview,
            'plain_language_guide': plain_language_guide,
            'obligations': obligations,
            'glossary': glossary,
            'questions_to_ask': questions_to_ask,
            'analysis_mode': analysis_mode(),
        }
        
        pros, cons = analyze_pros_cons(text)
        result['pros'] = pros
        result['cons'] = cons
        
        return jsonify(result)
    
    except Exception as e:
        logger.error(f"Analysis error: {str(e)}")
        return jsonify({'error': f'Analysis failed: {str(e)}'}), 500

@app.route('/extract-entities', methods=['POST'])
def extract_entities_endpoint():
    """Entity extraction endpoint"""
    try:
        text = get_request_text()
        
        if not text:
            return jsonify({'error': 'Empty text'}), 400
        
        entities = extract_entities(text)
        return jsonify(entities)
    
    except Exception as e:
        logger.error(f"Entity extraction error: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/classify-clauses', methods=['POST'])
def classify_clauses_endpoint():
    """Clause classification endpoint"""
    try:
        text = get_request_text()
        
        if not text:
            return jsonify({'error': 'Empty text'}), 400
        
        clauses = classify_clauses(text)
        return jsonify({'key_clauses': clauses})
    
    except Exception as e:
        logger.error(f"Classification error: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/summarize', methods=['POST'])
def summarize_endpoint():
    """Summarization endpoint"""
    try:
        text = get_request_text()
        
        if not text:
            return jsonify({'error': 'Empty text'}), 400
        
        summary = summarize_text(text)
        return jsonify({'summary': summary})
    
    except Exception as e:
        logger.error(f"Summarization error: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/simplify', methods=['POST'])
def simplify_endpoint():
    """Text simplification endpoint"""
    try:
        text = get_request_text()
        
        if not text:
            return jsonify({'error': 'Empty text'}), 400
        
        simplified = simplify_text(text)
        return jsonify({'simplified_text': simplified})
    
    except Exception as e:
        logger.error(f"Simplification error: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/risk-analysis', methods=['POST'])
def risk_analysis_endpoint():
    """Risk analysis endpoint"""
    try:
        text = get_request_text()
        
        if not text:
            return jsonify({'error': 'Empty text'}), 400
        
        risks = analyze_risks(text)
        pros, cons = analyze_pros_cons(text)
        
        return jsonify({
            'risks': risks,
            'pros': pros,
            'cons': cons
        })
    
    except Exception as e:
        logger.error(f"Risk analysis error: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/test', methods=['GET'])
def test():
    """Test endpoint with sample analysis"""
    sample_text = """
    AGREEMENT OF SALE
    
    This Agreement made this 15th day of January, 2024
    
    BETWEEN
    
    Mr. Rajesh Kumar, aged 45 years, residing at 42, Delhi Road, New Delhi (Hereinafter called the "Seller")
    
    AND
    
    Ms. Priya Sharma, aged 38 years, residing at 15, Mumbai Street, Mumbai (Hereinafter called the "Buyer")
    
    Whereas, the Seller agrees to sell and the Buyer agrees to purchase the property as hereinafter mentioned.
    
    NOW THEREFORE, in consideration of mutual covenants and agreements:
    
    1. PROPERTY: The Seller hereby agrees to sell to the Buyer the property located at New Delhi.
    
    2. CONSIDERATION: The total consideration for the property shall be Rs. 50,00,000 (Fifty Lakhs only).
    
    3. PAYMENT TERMS: Payment shall be made in three installments as per the schedule attached.
    
    4. TERMINATION: This agreement may be terminated by either party with 30 days written notice.
    
    5. LIABILITY: Neither party shall be liable for any indirect damages or losses.
    
    6. GOVERNING LAW: This agreement shall be governed by the Indian Contract Act, 1872.
    """
    
    result = {
        'summary': summarize_text(sample_text),
        'simplified_text': simplify_text(sample_text),
        'key_clauses': classify_clauses(sample_text),
        'risks': analyze_risks(sample_text),
        'extracted_entities': extract_entities(sample_text),
    }
    
    pros, cons = analyze_pros_cons(sample_text)
    result['pros'] = pros
    result['cons'] = cons
    
    return jsonify(result)

if __name__ == '__main__':
    if os.environ.get('SKIP_MODEL_LOAD') == '1':
        logger.warning("SKIP_MODEL_LOAD=1: running in rule-based fallback mode without AI models")
    else:
        initialize_models()
    port = int(os.environ.get("AI_PORT", "5000"))
    logger.info("Starting Legal Document Analyzer AI Service on port %s", port)
    app.run(
        debug=os.environ.get("FLASK_DEBUG") == "1",
        host=os.environ.get("AI_HOST", "127.0.0.1"),
        port=port,
    )

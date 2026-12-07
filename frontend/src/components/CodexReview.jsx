import { useEffect, useRef, useState } from 'react';
import { SourceButton } from './SourceEvidence.jsx';
import './CodexReview.css';

const REVIEW_URL = '/api/auth/codex-review';

const ROLES = [
  ['signer', 'Signer'],
  ['tenant', 'Tenant'],
  ['landlord', 'Landlord'],
  ['employee', 'Employee'],
  ['buyer', 'Buyer'],
];

export default function CodexReview({ source, token, signerRole, onOpenEvidence }) {
  const [available, setAvailable] = useState(null);
  const [role, setRole] = useState(() => ROLES.some(([value]) => value === signerRole) ? signerRole : 'signer');
  const [loading, setLoading] = useState(false);
  const [findings, setFindings] = useState(null);
  const [error, setError] = useState('');
  const pendingReview = useRef(null);

  useEffect(() => {
    const status = new AbortController();
    fetch(`${REVIEW_URL}/status`, {
      signal: status.signal,
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(async response => {
        if (!response.ok) throw new Error('Codex status was unavailable.');
        setAvailable((await response.json()).available);
      })
      .catch(error => {
        if (error.name !== 'AbortError') setAvailable(false);
      });

    return () => status.abort();
  }, [token]);

  useEffect(() => () => pendingReview.current?.abort(), []);

  async function startReview() {
    if (pendingReview.current) return;
    const request = new AbortController();
    pendingReview.current = request;
    setFindings(null);
    setError('');
    setLoading(true);
    try {
      const response = await fetch(REVIEW_URL, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: source, role, consent: true }),
        signal: request.signal,
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Codex review could not finish.');
      setFindings(result.findings);
    } catch (error) {
      if (error.name !== 'AbortError') setError(error.message);
    } finally {
      pendingReview.current = null;
      if (!request.signal.aborted) setLoading(false);
    }
  }

  return (
    <section className="card codex-review" aria-busy={loading}>
      <h2>Review before signing</h2>
      <p className="codex-review-description">
        Get a second look at risky clauses, what they could mean for you, and what to ask before signing.
      </p>
      <p className="codex-review-privacy" id="codex-review-privacy">
        Clicking Review with Codex sends the extracted contract text to OpenAI. The regular analysis runs locally.
      </p>
      <div className="codex-review-actions">
        <label>
          Review as
          <select
            value={role}
            disabled={loading}
            onChange={event => {
              setRole(event.target.value);
              setFindings(null);
              setError('');
            }}
          >
            {ROLES.map(([value, label]) => <option value={value} key={value}>{label}</option>)}
          </select>
        </label>
        <button
          type="button"
          className="btn btn-secondary"
          disabled={!available || loading || !source || source.length > 65000}
          aria-describedby="codex-review-privacy"
          onClick={startReview}
        >
          {loading ? 'Reviewing with Codex…' : 'Review with Codex'}
        </button>
      </div>

      {available === false && <p className="codex-review-privacy">Codex is unavailable on this server.</p>}
      {source?.length > 65000 && <p className="codex-review-privacy">Codex review supports up to 65,000 extracted characters.</p>}
      {loading && <p role="status">Reading the contract from your selected perspective…</p>}
      {error && <p className="codex-review-error" role="alert">{error}</p>}
      {findings?.length === 0 && (
        <p role="status">Codex returned no quoted findings. Read the contract before signing.</p>
      )}
      {findings?.length > 0 && (
        <ul className="codex-review-findings" aria-label="Codex findings">
          {findings.map(finding => (
            <li className="clause-item" key={finding.excerpt}>
              <div>
                <h3>{finding.title}</h3>
                <span className={`risk-severity risk-severity-${finding.priority}`}>{finding.priority} priority</span>
              </div>
              <p>{finding.why_it_matters}</p>
              <p><strong>Ask before signing</strong> {finding.ask_before_signing}</p>
              <blockquote className="source-quote">“{finding.excerpt}”</blockquote>
              <SourceButton label={finding.title} excerpt={finding.excerpt} source={source} onOpen={onOpenEvidence} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

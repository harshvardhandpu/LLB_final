import { useState, useRef } from 'react';
import CodexReview from './CodexReview.jsx';
import SourceEvidence, { SourceButton } from './SourceEvidence.jsx';
import { findSourceMatches } from '../sourceEvidence.js';

const API_URL = '/api';

function Analyzer({ user, token, onLogout }) {
  const [file, setFile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [results, setResults] = useState(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(null);
  const [evidence, setEvidence] = useState(null);
  const fileInputRef = useRef(null);
  const source = results?.originalText;

  const openEvidence = ({ label, excerpt }) => {
    setEvidence({ label, matches: findSourceMatches(source, excerpt) });
  };

  const formatFileSize = (bytes) => {
    if (!Number.isFinite(bytes) || bytes <= 0) return '0 KB';
    if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
    return `${(bytes / 1024).toFixed(2)} KB`;
  };

  const formatLabel = (text) => {
    if (!text) return '';
    return text.split('_').map(word => word.charAt(0).toUpperCase() + word.slice(1)).join(' ');
  };

  const handleFileSelect = (e) => {
    handleFiles(e.target.files);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    e.currentTarget.classList.remove('dragover');
    handleFiles(e.dataTransfer.files);
  };

  const handleFiles = async (files) => {
    if (files.length === 0) return;
    const selected = files[0];
    setFile(selected);

    const lowerName = selected.name.toLowerCase();
    if (!['.pdf', '.docx', '.txt'].some(ext => lowerName.endsWith(ext))) {
      setError('Only PDF, DOCX and TXT files are supported');
      return;
    }
    if (selected.size > 50 * 1024 * 1024) {
      setError('File size exceeds 50MB limit');
      return;
    }

    const authHeaders = { Authorization: `Bearer ${token}` };
    setLoading(true);
    setError('');
    setResults(null);
    setEvidence(null);
    setElapsedSeconds(null);
    const startedAt = Date.now();

    try {
      const formData = new FormData();
      formData.append('file', selected);
      
      const response = await fetch(`${API_URL}/documents/analyze`, {
        method: 'POST',
        headers: authHeaders,
        body: formData
      });

      if (response.status === 401) {
        onLogout();
        return;
      }
      
      if (!response.ok) {
        const err = await response.json().catch(() => ({}));
        throw new Error(err.error || 'Analysis failed');
      }
      
      const data = await response.json();
      if (data.status === 'failed') {
        throw new Error(data.error || 'Analysis failed');
      }
      
      data.fileName = selected.name;
      setElapsedSeconds((Date.now() - startedAt) / 1000);
      setResults(data);

      try {
        const saved = await fetch(`${API_URL}/analyses`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            ...authHeaders
          },
          body: JSON.stringify(data)
        });
        if (!saved.ok) setError('Analysis completed, but could not be saved to history.');
      } catch {
        setError('Analysis completed, but could not be saved to history.');
      }

    } catch (err) {
      setError(err.message || 'Failed to analyze document');
    } finally {
      setLoading(false);
    }
  };

  const resetUI = () => {
    setFile(null);
    setResults(null);
    setEvidence(null);
    setError('');
    if (fileInputRef.current) fileInputRef.current.value = '';
  };

  const goToUpload = () => {
    if (results || error) resetUI();
    document.getElementById('document-workspace')?.scrollIntoView({ behavior: 'smooth' });
  };

  const downloadReport = () => {
    if (!results) return;
    const dataStr = JSON.stringify(results, null, 2);
    const dataBlob = new Blob([dataStr], { type: 'application/json' });
    const url = URL.createObjectURL(dataBlob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `legal-analysis-${new Date().toISOString().split('T')[0]}.json`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  return (
    <div className="page-shell">
      <div className="ambient ambient-left" aria-hidden="true"></div>
      <div className="ambient ambient-right" aria-hidden="true"></div>

      <div className="container">
        <header className="hero">
          <div className="hero-copy">
            <p className="eyebrow">LexiCore AI: Premium Legal Intelligence</p>
            <h1>Review complex legal documents with a sharper, modern lens.</h1>
            <p className="subtitle">Welcome back, <strong>{user?.username}</strong>. LexiCore is ready to transform your complex contracts into structured, actionable insights.</p>

            <div className="hero-actions">
              <button className="btn btn-primary" onClick={goToUpload} disabled={loading}>Analyze Document</button>
              <div className="hero-trust">
                <span className="trust-dot"></span>
                Enterprise-grade document intelligence suite
              </div>
            </div>

            <div className="hero-highlights">
              <div className="highlight-card">
                <span className="highlight-label">Engine</span>
                <strong>Lexi-Vision v2.4</strong>
              </div>
              <div className="highlight-card">
                <span className="highlight-label">Output</span>
                <strong>Plain English guidance</strong>
              </div>
              <div className="highlight-card">
                <span className="highlight-label">Context</span>
                <strong>Indian legal workflows</strong>
              </div>
            </div>
          </div>

          <aside className="hero-panel" aria-label="Product overview">
            <div className="panel-badge">Analysis Console</div>
            <div className="hero-panel-card hero-panel-primary">
              <p className="panel-kicker">What you get</p>
              <ul className="panel-list">
                <li>Risk severity breakdown</li>
                <li>Key clause extraction</li>
                <li>Entity and obligation spotting</li>
                <li>Readable contract explanation</li>
              </ul>
            </div>
            <div className="hero-panel-grid">
              <div className="hero-metric">
                <span className="metric-value">50MB</span>
                <span className="metric-label">PDF or DOCX support</span>
              </div>
              <div className="hero-metric">
                <span className="metric-value">TL;DR</span>
                <span className="metric-label">Fast first-pass summary</span>
              </div>
            </div>
            <div style={{ marginTop: 'auto', paddingTop: '40px', borderTop: '1px solid rgba(255, 255, 255, 0.08)' }}>
              <button className="btn btn-secondary" onClick={onLogout} style={{ width: '100%', minHeight: '44px' }}>Logout</button>
            </div>
          </aside>
        </header>

        <main className="main-content" id="document-workspace">
          <section className="process-strip" aria-label="How it works">
            <div className="process-step">
              <span className="step-index">01</span>
              <div>
                <h2>Upload</h2>
                <p>Drop a contract, lease, employment agreement, or vendor document.</p>
              </div>
            </div>
            <div className="process-step">
              <span className="step-index">02</span>
              <div>
                <h2>Analyze</h2>
                <p>The app extracts clauses, entities, obligations, and risky language.</p>
              </div>
            </div>
            <div className="process-step">
              <span className="step-index">03</span>
              <div>
                <h2>Review</h2>
                <p>Use the summary and flagged issues as a faster review starting point.</p>
              </div>
            </div>
          </section>

          {!loading && !results && !error && (
            <section className="upload-section" id="uploadSection">
              <div className="upload-container">
                <div 
                  className="upload-box" 
                  role="button" 
                  tabIndex="0" 
                  aria-label="Upload a legal document"
                  onClick={() => fileInputRef.current?.click()}
                  onDragOver={(e) => { e.preventDefault(); e.currentTarget.classList.add('dragover'); }}
                  onDragLeave={(e) => e.currentTarget.classList.remove('dragover')}
                  onDrop={handleDrop}
                >
                  <div className="upload-box-glow" aria-hidden="true"></div>
                  <div className="upload-box-content">
                    <div className="upload-icon">
                      <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"><path d="M12 2v8"/><path d="m16 6-4-4-4 4"/><rect width="20" height="8" x="2" y="14" rx="2"/><path d="M6 18h.01"/><path d="M10 18h.01"/></svg>
                    </div>
                    <p className="section-kicker">Secure review workspace</p>
                    <h2>Upload your document for AI-assisted legal analysis</h2>
                    <p className="upload-description">Drag and drop your legal document or click anywhere in this panel to select a file for analysis.</p>

                    <div className="upload-meta">
                      <span className="meta-chip">PDF / DOCX / TXT</span>
                      <span className="meta-chip">Up to 50MB</span>
                      <span className="meta-chip">Summary + risk review</span>
                    </div>

                    <input type="file" ref={fileInputRef} onChange={handleFileSelect} accept=".pdf,.docx,.txt" hidden />
                    <button className="btn btn-primary" onClick={(e) => { e.stopPropagation(); fileInputRef.current?.click(); }}>Choose Document</button>

                    {file && (
                      <div className="selected-file" aria-live="polite">
                        <span className="selected-file-label">Selected file</span>
                        <strong>{file.name} • {formatFileSize(file.size)}</strong>
                      </div>
                    )}

                    <p className="upload-note">Works especially well for rental agreements, employment contracts, NDAs, vendor terms, and other formal legal documents.</p>
                  </div>
                </div>
              </div>
            </section>
          )}

          {loading && (
            <section className="loading-section" role="status" aria-live="polite">
              <div className="loading-orb">
                <div className="spinner"></div>
              </div>
              <p>Analyzing your document...</p>
              <p className="loading-subtext">Extracting entities, classifying clauses, and reviewing risk patterns in the uploaded contract.</p>
            </section>
          )}

          {error && (
            <section className="error-section" role="alert">
              <div className="error-message">
                <p className="section-kicker">Something went wrong</p>
                <h2>{results ? 'History could not be updated' : 'We could not analyze that document'}</h2>
                <p>{error}</p>
                {!results && <button className="btn btn-secondary" onClick={resetUI}>Try Again</button>}
              </div>
            </section>
          )}

          {results && (
            <section className="results-section">
              <div className="results-topbar">
                <p className="section-kicker">Analysis report</p>
                <h2>Your legal review dashboard</h2>
                <p>Use this as a structured first pass before taking formal legal action or obtaining professional advice.</p>
              </div>

              <div className="card overview-card">
                <h2>Contract Snapshot</h2>
                <div className="overview-grid">
                  {results.analysis_overview ? (
                    <>
                      <div className="overview-item"><strong>Document type</strong><span>{results.analysis_overview.document_type || 'Unknown'}</span></div>
                      <div className="overview-item"><strong>Signer role</strong><span>{formatLabel(results.analysis_overview.signer_context || 'signer')}</span></div>
                      <div className="overview-item"><strong>Overall risk</strong><span>{formatLabel(results.analysis_overview.overall_risk_level || 'unknown')}</span></div>
                      <div className="overview-item"><strong>Risk score</strong><span>{results.analysis_overview.risk_score != null ? `${results.analysis_overview.risk_score}/100` : 'N/A'}</span></div>
                      <div className="overview-item"><strong>Readability</strong><span>{formatLabel(results.analysis_overview.readability_band || 'unknown')}</span></div>
                      <div className="overview-item"><strong>Analysis confidence</strong><span>{results.analysis_overview.analysis_confidence?.label ? `${formatLabel(results.analysis_overview.analysis_confidence.label)} (${Math.round((Number(results.analysis_overview.analysis_confidence.score) || 0) * 100)}%)` : 'N/A'}</span></div>
                    </>
                  ) : (
                    <div className="empty-state">No contract snapshot available</div>
                  )}
                </div>
              </div>

              <div className="card summary-card">
                <h2>Document Summary</h2>
                <div className="summary-content">{results.summary || 'No summary generated'}</div>
              </div>

              {source && (
                <CodexReview
                  source={source}
                  token={token}
                  signerRole={results.analysis_overview?.signer_context}
                  onOpenEvidence={openEvidence}
                />
              )}

              {results.plain_language_guide && Object.keys(results.plain_language_guide).length > 0 && (
                <div className="card">
                  <h2>Plain-Language Guide</h2>
                  <div className="info-grid">
                    {results.plain_language_guide.what_this_is && <div className="info-item"><strong>What this is</strong><span>{results.plain_language_guide.what_this_is}</span></div>}
                    {results.plain_language_guide.biggest_watchout && <div className="info-item"><strong>Biggest watch-out</strong><span>{results.plain_language_guide.biggest_watchout}</span></div>}
                    {results.plain_language_guide.practical_next_step && <div className="info-item"><strong>Practical next step</strong><span>{results.plain_language_guide.practical_next_step}</span></div>}
                  </div>
                </div>
              )}

              <div className="card">
                <h2>Simplified Explanation</h2>
                <div className="summary-content">{results.simplified_text || 'No simplified text generated'}</div>
              </div>

              <div className="card">
                <h2>Extracted Entities</h2>
                <div className="info-grid">
                  {[
                    ['Parties', results.extracted_entities?.parties],
                    ['Dates', results.extracted_entities?.dates],
                    ['Amounts', results.extracted_entities?.amounts],
                    ['Locations', results.extracted_entities?.locations],
                  ].map(([label, values]) => (
                    <div className="info-item" key={label}>
                      <strong>{label}</strong>
                      <span>{Array.isArray(values) && values.length > 0 ? values.join(' • ') : 'None found'}</span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="card info-card">
                <h2>Key Information</h2>
                <div className="info-grid">
                  <div className="info-item"><strong>File Size</strong><span>{formatFileSize(file?.size)}</span></div>
                  <div className="info-item"><strong>Extracted Text</strong><span>{(results.document_length || 0).toLocaleString()} characters</span></div>
                  <div className="info-item"><strong>Analysis Time</strong><span>{elapsedSeconds != null ? `${elapsedSeconds.toFixed(2)}s` : 'N/A'}</span></div>
                  {results.analysis_mode && results.analysis_mode !== 'ai_models' && (
                    <div className="info-item"><strong>Analysis Mode</strong><span>Rule-based fallback (AI models not loaded)</span></div>
                  )}
                  <div className="info-item"><strong>File Name</strong><span>{results.fileName || file?.name || 'Unknown'}</span></div>
                </div>
              </div>

              {results.risks && results.risks.length > 0 && (
                <div className="card risk-card">
                  <h2>Risk Analysis</h2>
                  <div className="risks-content">
                    {results.risks.map((risk, index) => (
                      <div className="risk-item" key={`risk-${index}`}>
                        <div>
                          <span className="risk-type">{formatLabel(risk.type)}</span>
                          <span className={`risk-severity risk-severity-${risk.severity_level || 'medium'}`}>
                            {formatLabel(risk.severity_level || 'medium')} Severity
                          </span>
                        </div>
                        <h3>{risk.risk_title}</h3>
                        <p><strong>Why it's risky:</strong> {risk.why_this_is_risky}</p>
                        <p><strong>Recommendation:</strong> {risk.recommendation}</p>
                        {risk.clause && risk.clause !== 'Missing' && (
                          <div className="source-quote source-quote-risk">“{risk.clause}”</div>
                        )}
                        <SourceButton label={risk.risk_title} excerpt={risk.clause} source={source} onOpen={openEvidence} />
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {results.key_clauses && results.key_clauses.length > 0 && (
                <div className="card clause-card">
                  <h2>Key Clauses Detected</h2>
                  <div className="clauses-content">
                    {results.key_clauses.map((clause, index) => (
                      <div className={`clause-item ${clause.is_risky ? 'risky-clause' : ''}`} key={`clause-${index}`}>
                        <div>
                          <span className="clause-type">{formatLabel(clause.type)}</span>
                          {clause.is_risky && (
                            <span className="risk-severity risk-severity-medium" style={{ marginLeft: '10px' }}>Review</span>
                          )}
                        </div>
                        <p><strong>Section:</strong> {clause.section}</p>
                        <p style={{ color: 'var(--text-muted)' }}>{clause.explanation}</p>
                        <div className="source-quote">“{clause.text}”</div>
                        <SourceButton label={clause.section} excerpt={clause.text} source={source} onOpen={openEvidence} />
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {results.obligations && results.obligations.length > 0 && (
                <div className="card">
                  <h2>Key Obligations</h2>
                  <div className="clauses-content">
                    {results.obligations.map((ob, index) => (
                      <div className="clause-item" key={`ob-${index}`}>
                        <div>
                          <span className="clause-type">{ob.responsible_party}</span>
                          <span className={`risk-severity risk-severity-${ob.importance === 'high' ? 'high' : ob.importance === 'low' ? 'low' : 'medium'}`} style={{ marginLeft: '10px' }}>{formatLabel(ob.importance)} importance</span>
                        </div>
                        <p>{ob.action}</p>
                        <p style={{ color: 'var(--text-muted)' }}><strong>When:</strong> {ob.due_or_trigger} · <strong>Section:</strong> {ob.section}</p>
                        <SourceButton label={ob.section} excerpt={ob.source_excerpt} source={source} onOpen={openEvidence} />
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {((results.pros && results.pros.length > 0) || (results.cons && results.cons.length > 0)) && (
                <div className="card">
                  <h2>Pros &amp; Cons</h2>
                  <div className="info-grid">
                    <div className="info-item"><strong>Favourable</strong><span>{(results.pros || []).join(' ')}</span></div>
                    <div className="info-item"><strong>Unfavourable</strong><span>{(results.cons || []).join(' ')}</span></div>
                  </div>
                </div>
              )}

              {results.glossary && results.glossary.length > 0 && (
                <div className="card">
                  <h2>Legal Terms Explained</h2>
                  <div className="info-grid">
                    {results.glossary.map((g, index) => (
                      <div className="info-item" key={`g-${index}`}><strong>{g.term}</strong><span>{g.meaning}</span></div>
                    ))}
                  </div>
                </div>
              )}

              {results.questions_to_ask && results.questions_to_ask.length > 0 && (
                <div className="card">
                  <h2>Questions to Ask Before Signing</h2>
                  <ul style={{ paddingLeft: '20px', lineHeight: 1.7 }}>
                    {results.questions_to_ask.map((q, index) => <li key={`q-${index}`}>{q}</li>)}
                  </ul>
                </div>
              )}

              <div className="action-buttons">
                <button className="btn btn-primary" onClick={downloadReport}>Download Report</button>
                <button className="btn btn-secondary" onClick={resetUI}>Analyze Another</button>
              </div>
              {evidence && (
                <SourceEvidence
                  source={source}
                  fileName={results.fileName}
                  label={evidence.label}
                  matches={evidence.matches}
                  onClose={() => setEvidence(null)}
                />
              )}
            </section>
          )}
        </main>

        <footer className="footer" style={{ textAlign: 'center', marginTop: '64px', opacity: 0.6 }}>
          <p>&copy; 2024 LexiCore AI. Premium Document Intelligence.</p>
          <p style={{ fontSize: '0.85rem', marginTop: '8px' }}>This tool is for information extraction only and does not constitute professional legal advice.</p>
        </footer>
      </div>
    </div>
  );
}

export default Analyzer;

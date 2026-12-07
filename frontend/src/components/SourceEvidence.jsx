import { useLayoutEffect, useRef, useState } from 'react';
import './SourceEvidence.css';

const CONTEXT_LENGTH = 420;

export function SourceButton({ label, excerpt, source, onOpen }) {
  if (!source || !excerpt?.trim() || excerpt.trim().toLowerCase() === 'missing') return null;

  return (
    <button
      type="button"
      className="source-button"
      aria-label={`Show in contract — ${label}`}
      aria-haspopup="dialog"
      onClick={() => onOpen({ label, excerpt })}
    >
      Show in contract <span aria-hidden="true">↗</span>
    </button>
  );
}

export default function SourceEvidence({ source, fileName, label, matches, onClose }) {
  const dialogRef = useRef(null);
  const readerRef = useRef(null);
  const highlightRef = useRef(null);
  const [selected, setSelected] = useState(0);
  const match = matches[selected];

  useLayoutEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog.open) dialog.showModal();
  }, []);

  useLayoutEffect(() => {
    if (!highlightRef.current || !readerRef.current) return;
    const reader = readerRef.current;
    const highlight = highlightRef.current.getBoundingClientRect();
    reader.scrollTop += highlight.top - reader.getBoundingClientRect().top - reader.clientHeight / 3;
  }, [selected]);

  const start = match ? Math.max(0, match.start - CONTEXT_LENGTH) : 0;
  const end = match ? Math.min(source.length, match.end + CONTEXT_LENGTH) : 0;

  return (
    <dialog
      ref={dialogRef}
      className="source-dialog"
      aria-labelledby="source-heading"
      aria-describedby="source-finding"
      onClose={onClose}
    >
      <header className="source-header">
        <div>
          <h2 id="source-heading">Contract evidence</h2>
          <p className="source-filename">{fileName}</p>
        </div>
        <button type="button" className="source-control" onClick={() => dialogRef.current.close()}>
          Close
        </button>
      </header>

      <div className="source-detail">
        <p id="source-finding">{label}</p>
        {match ? (
          <>
            <div className="source-toolbar">
              <span aria-live="polite">
                {matches.length === 1 ? 'Passage in extracted text' : `Match ${selected + 1} of ${matches.length}`}
              </span>
              {matches.length > 1 && (
                <div className="source-navigation">
                  <button
                    type="button"
                    className="source-control"
                    disabled={selected === 0}
                    onClick={() => setSelected(selected - 1)}
                  >
                    Previous
                  </button>
                  <button
                    type="button"
                    className="source-control"
                    disabled={selected === matches.length - 1}
                    onClick={() => setSelected(selected + 1)}
                  >
                    Next
                  </button>
                </div>
              )}
            </div>
            <div className="source-reader" ref={readerRef} tabIndex={0} role="region" aria-label="Extracted contract passage">
              {start > 0 && '…'}{source.slice(start, match.start)}
              <mark ref={highlightRef}>{source.slice(match.start, match.end)}</mark>
              {source.slice(match.end, end)}{end < source.length && '…'}
            </div>
          </>
        ) : (
          <p className="source-unmatched">This excerpt could not be located in the extracted contract text.</p>
        )}
      </div>
    </dialog>
  );
}

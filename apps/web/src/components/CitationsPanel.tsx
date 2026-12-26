import type { CitationView } from '../api/types';

interface CitationsPanelProps {
  citations: CitationView[];
  idPrefix: string;
  heading?: string;
}

export function CitationsPanel({ citations, idPrefix, heading = 'Policy citations' }: CitationsPanelProps) {
  if (citations.length === 0) {
    return null;
  }
  return (
    <section aria-labelledby={`${idPrefix}-citations-title`} className="citations-panel">
      <h3 id={`${idPrefix}-citations-title`}>{heading}</h3>
      <ul className="citation-list">
        {citations.map((citation) => (
          <li key={citation.citation_reference} className="citation-card">
            <p className="citation-ref">
              <strong>{citation.document_id}</strong> § {citation.section}
            </p>
            {citation.title && <p className="citation-title">{citation.title}</p>}
            {citation.section_title && <p className="citation-section">{citation.section_title}</p>}
            <p className="citation-meta">
              Effective {citation.effective_date || 'unknown'} · status current · reference <code>{citation.citation_reference}</code>
            </p>
          </li>
        ))}
      </ul>
    </section>
  );
}

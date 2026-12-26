import { useEffect, useRef, useState } from 'react';
import { ApiProblem, fetchMeta } from './api/client';
import type { DemoRole, MetaResponse } from './api/types';
import { ApprovalQueue } from './components/ApprovalQueue';
import { CaseConsole } from './components/CaseConsole';

export default function App() {
  const [role, setRole] = useState<DemoRole>('staff');
  const [meta, setMeta] = useState<MetaResponse | null>(null);
  const [metaError, setMetaError] = useState<string | null>(null);
  const [queueRefresh, setQueueRefresh] = useState(0);
  const queueHeadingRef = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    let cancelled = false;
    fetchMeta()
      .then((loaded) => {
        if (!cancelled) {
          setMeta(loaded);
        }
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setMetaError(caught instanceof ApiProblem ? caught.detail : 'Could not load runtime configuration from the BFF.');
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  function handleApprovalRequired() {
    setQueueRefresh((value) => value + 1);
    queueHeadingRef.current?.focus();
    queueHeadingRef.current?.scrollIntoView?.({ block: 'start', behavior: 'smooth' });
  }

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <h1>Library Operations Agent</h1>
          <p className="subtitle">Solo proof-of-concept · synthetic library data only · not production software</p>
        </div>
        <div className="meta-badges" aria-label="Runtime configuration">
          <span className="meta-badge">Mode: {meta ? meta.mode : metaError ? 'unknown' : 'loading…'}</span>
          <span className="meta-badge">Model: {meta ? meta.model_label : 'loading…'}</span>
          <span className="meta-badge">Safety: {meta ? meta.safety_provider : 'loading…'}</span>
          <span className="meta-badge">Policy answers: {meta ? meta.policy_answer_source : 'loading…'}</span>
          <span className="meta-badge">Policy as of: {meta ? meta.as_of_date : 'loading…'}</span>
        </div>
      </header>

      <main className="app-main">
        <div className="demo-banner" role="note">
          <strong>Demo identity:</strong> role selection is simulated for this proof-of-concept and is not authentication. No real
          library, member, student, or client data is used.
        </div>

        <fieldset className="role-switch">
          <legend>Demo role</legend>
          <label>
            <input
              type="radio"
              name="demo-role"
              value="staff"
              checked={role === 'staff'}
              onChange={() => setRole('staff')}
            />
            Staff
          </label>
          <label>
            <input
              type="radio"
              name="demo-role"
              value="supervisor"
              checked={role === 'supervisor'}
              onChange={() => setRole('supervisor')}
            />
            Supervisor
          </label>
          <p className="hint">Only the Supervisor demo role can approve or reject waivers. The operations service enforces this too.</p>
        </fieldset>

        {metaError && (
          <div role="alert" className="alert">
            {metaError}
          </div>
        )}

        <div className="layout">
          <CaseConsole role={role} onApprovalRequired={handleApprovalRequired} />
          <ApprovalQueue role={role} refreshToken={queueRefresh} headingRef={queueHeadingRef} />
        </div>
      </main>

      <footer className="app-footer">
        <p>
          Policy answers and recommendations are decision support. Supervisor approval and approval-gated execution are enforced by
          the .NET operations service and database constraints, not by prompt wording.
        </p>
      </footer>
    </div>
  );
}

import type { WorkflowEvent } from '../api/types';
import { eventLabel, summarizeEventData } from '../format';

interface EventTimelineProps {
  events: WorkflowEvent[];
  idPrefix: string;
  heading?: string;
  emptyText?: string;
}

export function EventTimeline({ events, idPrefix, heading = 'Workflow trace', emptyText = 'No workflow steps yet.' }: EventTimelineProps) {
  return (
    <section aria-labelledby={`${idPrefix}-trace-title`} className="timeline-panel">
      <h3 id={`${idPrefix}-trace-title`}>{heading}</h3>
      {events.length === 0 ? (
        <p className="hint">{emptyText}</p>
      ) : (
        <ol className="timeline">
          {events.map((event) => {
            const summary = summarizeEventData(event);
            return (
              <li key={`${event.run_id}-${event.sequence}`} className={`timeline-item timeline-${event.event.replace(/\./g, '-')}`}>
                <div className="timeline-header">
                  <span className="badge">{eventLabel(event.event)}</span>
                  <span className="meta-line">
                    step {event.sequence} · {event.event}
                  </span>
                </div>
                {summary.length > 0 && (
                  <dl className="event-data">
                    {summary.map(([key, value]) => (
                      <div key={key} className="event-data-row">
                        <dt>{key}</dt>
                        <dd>{value}</dd>
                      </div>
                    ))}
                  </dl>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}

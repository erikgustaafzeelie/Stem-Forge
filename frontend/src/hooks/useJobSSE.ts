import { useEffect, useRef, useState } from "react";
import { apiUrl, type JobStatus } from "../api/client";

export interface JobProgressSnapshot {
  status: JobStatus;
  progress: number;
  stage: string;
  queue_position: number | null;
  error_message?: string | null;
}

const TERMINAL_STATUSES = new Set<JobStatus>(["complete", "error", "cancelled", "expired"]);

export function useJobSSE(
  jobId: string | null,
  enabled: boolean,
  onTerminal?: (status: JobStatus) => void
) {
  const [snapshot, setSnapshot] = useState<JobProgressSnapshot | null>(null);
  const [connected, setConnected] = useState(false);
  const lastEventIdRef = useRef<string | null>(null);
  const onTerminalRef = useRef(onTerminal);
  onTerminalRef.current = onTerminal;

  useEffect(() => {
    if (!jobId || !enabled) {
      setConnected(false);
      return;
    }

    let closed = false;
    let source: EventSource | null = null;
    let retryTimer: number | null = null;
    let retryAttempt = 0;

    const connect = () => {
      if (closed) return;
      const query = lastEventIdRef.current
        ? `?last_event_id=${encodeURIComponent(lastEventIdRef.current)}`
        : "";
      const url = apiUrl(`/api/v1/jobs/${jobId}/events${query}`);
      source = new EventSource(url);

      source.onopen = () => {
        retryAttempt = 0;
        setConnected(true);
      };

      const handleEvent = (evt: MessageEvent) => {
        if (evt.lastEventId) {
          lastEventIdRef.current = evt.lastEventId;
        }
        try {
          const parsed = JSON.parse(evt.data) as JobProgressSnapshot;
          setSnapshot((prev) => ({
            ...parsed,
            // Enforce monotonic progress in UI as well
            progress: prev ? Math.max(prev.progress, parsed.progress) : parsed.progress,
          }));
          if (TERMINAL_STATUSES.has(parsed.status)) {
            closed = true;
            source?.close();
            setConnected(false);
            onTerminalRef.current?.(parsed.status);
          }
        } catch {
          // ignore malformed payload
        }
      };

      source.addEventListener("snapshot", handleEvent);
      source.addEventListener("progress", handleEvent);
      source.addEventListener("complete", handleEvent);
      source.addEventListener("error", (evt) => {
        if (evt instanceof MessageEvent && evt.data) {
          handleEvent(evt);
          return;
        }
        setConnected(false);
        source?.close();
        if (!closed) {
          const delay = Math.min(8000, 500 * Math.pow(2, retryAttempt));
          retryAttempt += 1;
          retryTimer = window.setTimeout(connect, delay);
        }
      });
      source.addEventListener("cancelled", handleEvent);
    };

    connect();

    return () => {
      closed = true;
      if (retryTimer !== null) window.clearTimeout(retryTimer);
      source?.close();
      setConnected(false);
    };
  }, [jobId, enabled]);

  return { snapshot, connected };
}

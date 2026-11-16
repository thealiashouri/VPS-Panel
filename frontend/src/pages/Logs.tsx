import { useCallback, useEffect, useState } from "react";
import { RefreshCw, ScrollText, Search } from "lucide-react";
import PageHeader from "../components/PageHeader";
import { Alert, Badge, Button, Input, Spinner, Table, Tabs } from "../components/ui";
import { api, AuditEntry, Me, SystemEvent } from "../lib/api";
import { dateTime, errorMessage, relative } from "../lib/format";

export default function Logs({ me }: { me: Me }) {
  const [tab, setTab] = useState<"audit" | "events">("audit");
  const [entries, setEntries] = useState<AuditEntry[]>([]);
  const [events, setEvents] = useState<SystemEvent[]>([]);
  const [query, setQuery] = useState("");
  const [action, setAction] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams({ limit: "200" });
      if (query.trim()) params.set("q", query.trim());
      if (action.trim()) params.set("action", action.trim());
      const [audit, eventData] = await Promise.all([
        api.get<AuditEntry[]>(`/logs/audit?${params.toString()}`),
        api.get<SystemEvent[]>("/logs/events?limit=100"),
      ]);
      setEntries(audit);
      setEvents(eventData);
      setError("");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [query, action]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-4">
      <PageHeader
        title="System Logs"
        subtitle={me.user.role === "admin" || me.user.role === "operator" ? "Full audit trail of administrative actions and system events." : "Your account activity and system events."}
        actions={<Button variant="secondary" onClick={() => void load()}><RefreshCw size={14} /> Refresh</Button>}
      />
      {error ? <Alert tone="red">{error}</Alert> : null}

      <div className="panel">
        <div className="panel-header flex-wrap gap-2">
          <Tabs value={tab} onChange={setTab} tabs={[{ id: "audit", label: "Audit trail" }, { id: "events", label: "System events" }]} />
          {tab === "audit" ? (
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search size={14} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
                <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search target, user, detail…" className="w-56 py-1.5 pl-8 text-xs" />
              </div>
              <Input value={action} onChange={(event) => setAction(event.target.value)} placeholder="action prefix" className="w-36 py-1.5 text-xs" />
            </div>
          ) : null}
        </div>

        {loading ? (
          <Spinner />
        ) : tab === "audit" ? (
          entries.length === 0 ? (
            <div className="px-6 py-12 text-center">
              <ScrollText className="mx-auto mb-2 text-slate-300 dark:text-slate-600" size={24} />
              <p className="text-sm text-slate-500 dark:text-slate-400">No audit entries match this filter.</p>
            </div>
          ) : (
            <Table
              head={
                <tr>
                  <th className="px-5 py-2.5 font-medium">Time</th>
                  <th className="px-3 py-2.5 font-medium">Actor</th>
                  <th className="px-3 py-2.5 font-medium">Action</th>
                  <th className="px-3 py-2.5 font-medium">Target</th>
                  <th className="px-3 py-2.5 font-medium">Detail</th>
                  <th className="px-3 py-2.5 font-medium">Result</th>
                </tr>
              }
            >
              {entries.map((entry) => (
                <tr key={entry.id}>
                  <td className="whitespace-nowrap px-5 py-2.5 text-[11px] text-slate-500 dark:text-slate-400">{dateTime(entry.created_at)}</td>
                  <td className="px-3 py-2.5 text-xs text-slate-700 dark:text-slate-300">{entry.username}</td>
                  <td className="px-3 py-2.5"><span className="mono text-[11px] text-slate-700 dark:text-slate-300">{entry.action}</span></td>
                  <td className="px-3 py-2.5 text-xs text-slate-600 dark:text-slate-300">{entry.target || "—"}</td>
                  <td className="max-w-[320px] px-3 py-2.5 text-[11px] text-slate-500 dark:text-slate-400">{entry.detail || "—"}</td>
                  <td className="px-3 py-2.5"><Badge tone={entry.success ? "green" : "red"}>{entry.success ? "ok" : "failed"}</Badge></td>
                </tr>
              ))}
            </Table>
          )
        ) : events.length === 0 ? (
          <div className="px-6 py-12 text-center">
            <ScrollText className="mx-auto mb-2 text-slate-300 dark:text-slate-600" size={24} />
            <p className="text-sm text-slate-500 dark:text-slate-400">No system events recorded.</p>
          </div>
        ) : (
          <div className="divide-y divide-slate-100 dark:divide-white/[0.05]">
            {events.map((event) => (
              <div key={event.id} className="flex items-start gap-3 px-5 py-3">
                <Badge tone={event.level === "error" ? "red" : event.level === "warning" ? "amber" : "blue"}>{event.level}</Badge>
                <div className="min-w-0 flex-1">
                  <p className="text-xs text-slate-700 dark:text-slate-300">{event.message}</p>
                  <p className="mt-0.5 text-[10px] uppercase tracking-wide text-slate-400">{event.source} · {relative(event.created_at)}</p>
                </div>
                <span className="whitespace-nowrap text-[10px] text-slate-400">{dateTime(event.created_at)}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

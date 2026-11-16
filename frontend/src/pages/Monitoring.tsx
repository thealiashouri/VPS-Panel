import { FormEvent, useCallback, useEffect, useState } from "react";
import { Activity, Plus, RefreshCw, Trash2 } from "lucide-react";
import PageHeader from "../components/PageHeader";
import { AreaChart, Gauge } from "../components/charts";
import { Alert, Badge, Button, CodeBlock, Field, Input, Modal, Select, Spinner, StatusDot, Table } from "../components/ui";
import { useConfirm, useToast } from "../components/feedback";
import { api, MetricSample, Overview, ServiceState, Website } from "../lib/api";
import { bytes, dateTime, duration, errorMessage, percent, rate } from "../lib/format";

type ProcessRow = { pid: number; name: string; user: string; cpu_percent: number; memory_percent: number };
type CronRow = { id: number; name: string; schedule: string; command: string; enabled: boolean; website_id: number | null; created_at: string | null };
type UpdateInfo = { available: boolean; manager?: string; count?: number; security_count?: number; summary?: string; reason?: string };

export default function Monitoring() {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [history, setHistory] = useState<MetricSample[]>([]);
  const [processes, setProcesses] = useState<ProcessRow[] | null>(null);
  const [services, setServices] = useState<ServiceState[]>([]);
  const [logs, setLogs] = useState<{ source: string; lines: string[]; error?: string } | null>(null);
  const [updates, setUpdates] = useState<UpdateInfo | null>(null);
  const [cron, setCron] = useState<CronRow[]>([]);
  const [sites, setSites] = useState<Website[]>([]);
  const [error, setError] = useState("");
  const [busyUnit, setBusyUnit] = useState("");
  const [cronOpen, setCronOpen] = useState(false);
  const toast = useToast();
  const confirm = useConfirm();

  const loadCore = useCallback(async () => {
    try {
      const [data, samples, serviceData, cronData] = await Promise.all([
        api.get<Overview>("/monitoring/overview"),
        api.get<MetricSample[]>("/monitoring/history?limit=120"),
        api.get<ServiceState[]>("/monitoring/services"),
        api.get<CronRow[]>("/monitoring/cron"),
        api.get<Website[]>("/websites").then(setSites),
      ]);
      setOverview(data);
      setHistory(samples);
      setServices(serviceData);
      setCron(cronData);
      setError("");
    } catch (err) {
      setError(errorMessage(err));
    }
  }, []);

  const loadOptional = useCallback(async () => {
    const [processResult, logResult, updateResult] = await Promise.allSettled([
      api.get<ProcessRow[]>("/monitoring/processes"),
      api.get<{ source: string; lines: string[]; error?: string }>("/monitoring/logs?lines=200"),
      api.get<UpdateInfo>("/monitoring/updates"),
    ]);
    if (processResult.status === "fulfilled") setProcesses(processResult.value);
    if (logResult.status === "fulfilled") setLogs(logResult.value);
    if (updateResult.status === "fulfilled") setUpdates(updateResult.value);
  }, []);

  useEffect(() => {
    void loadCore();
    void loadOptional();
    const timer = window.setInterval(loadCore, 15000);
    return () => window.clearInterval(timer);
  }, [loadCore, loadOptional]);

  async function serviceAction(service: ServiceState, action: "start" | "stop" | "restart" | "reload") {
    if (!(await confirm({ title: `${action} ${service.unit}?`, message: "The panel validates the unit allowlist and logs this action. Misconfiguration can interrupt hosted sites.", confirmLabel: `${action} service`, tone: action === "stop" ? "danger" : "primary" }))) return;
    setBusyUnit(service.unit);
    try {
      await api.post(`/monitoring/services/${service.unit}/${action}`, { action });
      toast(`${service.unit}: ${action} complete`);
      await loadCore();
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setBusyUnit("");
    }
  }

  async function applyCron() {
    if (!(await confirm({ title: "Install cron schedule?", message: "Writes the enabled entries to /etc/cron.d/vpspanel-cron after validation. Commands run as the site user or root.", confirmLabel: "Apply schedule" }))) return;
    try {
      const result = await api.post<{ entries: number; path: string }>("/monitoring/cron/apply");
      toast(`Installed ${result.entries} cron entries`);
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  async function deleteCron(entry: CronRow) {
    if (!(await confirm({ title: `Delete ${entry.name}?`, message: "The entry is removed from the panel. Re-apply the schedule to update the server.", confirmLabel: "Delete entry", tone: "danger" }))) return;
    try {
      await api.del(`/monitoring/cron/${entry.id}`);
      toast("Cron entry deleted");
      await loadCore();
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  if (!overview) {
    return error ? <Alert tone="red">{error}</Alert> : <Spinner label="Reading server metrics…" />;
  }

  const rows = history.map((sample) => ({ cpu: sample.cpu, memory: sample.memory, disk: sample.disk, rx: sample.net_rx, tx: sample.net_tx }));

  return (
    <div className="space-y-4">
      <PageHeader
        title="Server Monitoring"
        subtitle={`${overview.hostname} · ${overview.os.name} · ${overview.kernel} · ${overview.architecture}`}
        actions={
          <Button variant="secondary" onClick={() => void loadCore()}><RefreshCw size={14} /> Refresh</Button>
        }
      />
      {error ? <Alert tone="red">{error}</Alert> : null}

      <div className="grid gap-4 sm:grid-cols-3">
        <div className="panel p-5"><Gauge value={overview.cpu.percent} label="CPU" sublabel={`${overview.cpu.cores} cores · ${overview.cpu.frequency_mhz ? `${overview.cpu.frequency_mhz} MHz` : "frequency n/a"}`} /></div>
        <div className="panel p-5"><Gauge value={overview.memory.percent} label="Memory" sublabel={`${bytes(overview.memory.used)} / ${bytes(overview.memory.total)}`} tone="#8b5cf6" /></div>
        <div className="panel p-5"><Gauge value={overview.disk.percent} label="Disk" sublabel={`${bytes(overview.disk.used)} / ${bytes(overview.disk.total)}`} tone="#10b981" /></div>
      </div>

      <div className="panel">
        <div className="panel-header">
          <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Resource history</h3>
          <span className="text-[11px] text-slate-500 dark:text-slate-400">uptime {duration(overview.uptime_seconds)} · {overview.public_ip ?? "no public IP"}</span>
        </div>
        <div className="grid gap-4 p-4 lg:grid-cols-2">
          <AreaChart data={rows} unit="%" series={[{ key: "cpu", label: "CPU", color: "#4661f2" }, { key: "memory", label: "Memory", color: "#8b5cf6" }, { key: "disk", label: "Disk", color: "#10b981" }]} />
          <AreaChart data={rows} series={[{ key: "rx", label: "Download", color: "#10b981" }, { key: "tx", label: "Upload", color: "#4661f2" }]} />
        </div>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <div className="panel">
          <div className="panel-header"><h3 className="text-sm font-semibold text-slate-900 dark:text-white">Services</h3><Badge tone="slate">{services.filter((service) => service.running).length} running</Badge></div>
          <div className="divide-y divide-slate-100 dark:divide-white/[0.05]">
            {services.map((service) => (
              <div key={service.unit} className="flex flex-wrap items-center gap-2 px-5 py-2.5">
                <StatusDot active={Boolean(service.running)} />
                <span className="mono text-xs text-slate-700 dark:text-slate-300">{service.unit}</span>
                <span className="text-[11px] text-slate-500 dark:text-slate-400">{service.running ? "active" : service.reason ?? service.active ?? "inactive"}</span>
                <div className="ml-auto flex items-center gap-1">
                  {(["start", "restart", "reload", "stop"] as const).map((action) => (
                    <Button key={action} size="sm" variant="ghost" loading={busyUnit === service.unit} disabled={!service.available} onClick={() => void serviceAction(service, action)}>{action}</Button>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="panel">
          <div className="panel-header"><h3 className="text-sm font-semibold text-slate-900 dark:text-white">Top processes</h3><Activity size={15} className="text-slate-400" /></div>
          {processes ? (
            <Table
              head={<tr><th className="px-5 py-2 font-medium">PID</th><th className="px-3 py-2 font-medium">Process</th><th className="px-3 py-2 font-medium">User</th><th className="px-3 py-2 font-medium">CPU</th><th className="px-3 py-2 font-medium">MEM</th></tr>}
            >
              {processes.map((process) => (
                <tr key={process.pid}>
                  <td className="px-5 py-2"><span className="mono text-[11px] text-slate-500 dark:text-slate-400">{process.pid}</span></td>
                  <td className="px-3 py-2 text-xs text-slate-800 dark:text-slate-200">{process.name}</td>
                  <td className="px-3 py-2 text-[11px] text-slate-500 dark:text-slate-400">{process.user ?? "—"}</td>
                  <td className="px-3 py-2 text-[11px] text-slate-500 dark:text-slate-400">{process.cpu_percent.toFixed(1)}%</td>
                  <td className="px-3 py-2 text-[11px] text-slate-500 dark:text-slate-400">{process.memory_percent.toFixed(1)}%</td>
                </tr>
              ))}
            </Table>
          ) : (
            <p className="px-5 py-6 text-sm text-slate-500 dark:text-slate-400">Process listing requires operator privileges.</p>
          )}
        </div>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <div className="panel">
          <div className="panel-header"><h3 className="text-sm font-semibold text-slate-900 dark:text-white">System logs</h3><span className="text-[11px] text-slate-500 dark:text-slate-400">{logs?.source ?? "unavailable"}</span></div>
          <div className="p-4">
            {logs?.error ? <Alert tone="amber">{logs.error}</Alert> : null}
            {logs?.lines.length ? <CodeBlock className="max-h-72">{logs.lines.join("\n")}</CodeBlock> : <p className="text-sm text-slate-500 dark:text-slate-400">No log source available for your role or platform.</p>}
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-white">System updates</h3>
            {updates ? <Badge tone={updates.available ? (updates.count ? "amber" : "green") : "slate"}>{updates.available ? `${updates.count ?? 0} pending` : "unavailable"}</Badge> : null}
          </div>
          <div className="p-4 text-sm text-slate-600 dark:text-slate-300">
            {updates?.available ? (
              <>
                <p>{updates.summary}</p>
                <p className="mt-2 text-[11px] text-slate-500 dark:text-slate-400">Updates are never applied automatically. Run the package manager manually during a maintenance window.</p>
              </>
            ) : (
              <p className="text-slate-500 dark:text-slate-400">{updates?.reason ?? "Update checks require operator privileges."}</p>
            )}
            <div className="mt-3 grid gap-2 text-[11px] text-slate-500 dark:text-slate-400 sm:grid-cols-2">
              <p>Network in: {rate(overview.network.rx_rate)}</p>
              <p>Network out: {rate(overview.network.tx_rate)}</p>
              <p>Memory swap: {percent(overview.memory.swap_percent)}</p>
              <p>Boot: {dateTime(overview.boot_time)}</p>
            </div>
          </div>
        </div>
      </div>

      <div className="panel">
        <div className="panel-header">
          <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Scheduled cron jobs</h3>
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" onClick={() => void applyCron()}>Apply schedule</Button>
            <Button size="sm" onClick={() => setCronOpen(true)}><Plus size={14} /> Add job</Button>
          </div>
        </div>
        {cron.length === 0 ? (
          <p className="px-5 py-6 text-sm text-slate-500 dark:text-slate-400">No panel-managed cron jobs. Commands must be absolute paths without shell operators.</p>
        ) : (
          <Table
            head={<tr><th className="px-5 py-2 font-medium">Name</th><th className="px-3 py-2 font-medium">Schedule</th><th className="px-3 py-2 font-medium">Command</th><th className="px-3 py-2 font-medium">Enabled</th><th className="px-5 py-2 text-right font-medium">Actions</th></tr>}
          >
            {cron.map((entry) => (
              <tr key={entry.id}>
                <td className="px-5 py-2 text-xs text-slate-800 dark:text-slate-200">{entry.name}</td>
                <td className="px-3 py-2"><span className="mono text-[11px] text-slate-500 dark:text-slate-400">{entry.schedule}</span></td>
                <td className="px-3 py-2"><span className="mono text-[11px] text-slate-500 dark:text-slate-400">{entry.command}</span></td>
                <td className="px-3 py-2"><Badge tone={entry.enabled ? "green" : "slate"}>{entry.enabled ? "yes" : "no"}</Badge></td>
                <td className="px-5 py-2 text-right">
                  <button className="rounded-lg p-1.5 text-rose-500 hover:bg-rose-500/10" onClick={() => void deleteCron(entry)} title="Delete"><Trash2 size={14} /></button>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </div>

      <CronModal open={cronOpen} sites={sites} onClose={() => setCronOpen(false)} onCreated={async () => { setCronOpen(false); await loadCore(); }} />
    </div>
  );
}

function CronModal({ open, sites, onClose, onCreated }: { open: boolean; sites: Website[]; onClose: () => void; onCreated: () => Promise<void> }) {
  const [name, setName] = useState("");
  const [schedule, setSchedule] = useState("0 3 * * *");
  const [command, setCommand] = useState("");
  const [siteId, setSiteId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.post("/monitoring/cron", { name, schedule, command, enabled: true, website_id: siteId ? Number(siteId) : null });
      toast("Cron entry saved; apply the schedule to install it");
      await onCreated();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open={open} onClose={onClose} title="Add cron job" description="Absolute commands only. Shell operators and quoting are rejected server-side." size="md">
      <form onSubmit={submit} className="space-y-4">
        {error ? <Alert tone="red">{error}</Alert> : null}
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Name"><Input value={name} onChange={(event) => setName(event.target.value)} required /></Field>
          <Field label="Schedule" hint="minute hour day month weekday"><Input value={schedule} onChange={(event) => setSchedule(event.target.value)} className="mono" required /></Field>
        </div>
        <Field label="Command"><Input value={command} onChange={(event) => setCommand(event.target.value)} placeholder="/usr/bin/php /var/www/site/artisan schedule:run" className="mono" required /></Field>
        <Field label="Run as website user" hint="Leave empty to run as root.">
          <Select value={siteId} onChange={(event) => setSiteId(event.target.value)}>
            <option value="">root</option>
            {sites.map((site) => <option key={site.id} value={site.id}>{site.system_user ?? site.slug}</option>)}
          </Select>
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={busy}>Save job</Button>
        </div>
      </form>
    </Modal>
  );
}

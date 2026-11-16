import { useCallback, useEffect, useState } from "react";
import { Activity, Archive, Database, Globe, ShieldCheck, Server, Cpu, MemoryStick, HardDrive, ArrowDownUp } from "lucide-react";
import PageHeader from "../components/PageHeader";
import { AreaChart, Gauge } from "../components/charts";
import { Alert, Badge, Spinner, StatusDot } from "../components/ui";
import { api, DashboardData, MetricSample, Me } from "../lib/api";
import { bytes, dateTime, duration, percent, rate, relative } from "../lib/format";

function Stat({ icon, label, value, detail }: { icon: React.ReactNode; label: string; value: string; detail?: string }) {
  return (
    <div className="panel flex items-center gap-3 px-4 py-3.5">
      <div className="grid h-9 w-9 place-items-center rounded-lg bg-slate-100 text-slate-500 dark:bg-white/5 dark:text-slate-300">{icon}</div>
      <div className="min-w-0">
        <p className="truncate text-[11px] uppercase tracking-wide text-slate-500 dark:text-slate-400">{label}</p>
        <p className="truncate text-lg font-semibold text-slate-900 dark:text-white">{value}</p>
        {detail ? <p className="truncate text-[11px] text-slate-500 dark:text-slate-400">{detail}</p> : null}
      </div>
    </div>
  );
}

function Card({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={`panel ${className ?? ""}`}>{children}</div>;
}

export default function Dashboard({ me }: { me: Me }) {
  const [data, setData] = useState<DashboardData | null>(null);
  const [history, setHistory] = useState<MetricSample[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [dashboard, samples] = await Promise.all([
        api.get<DashboardData>("/dashboard"),
        api.get<MetricSample[]>("/monitoring/history?limit=60"),
      ]);
      setData(dashboard);
      setHistory(samples);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = window.setInterval(load, 10000);
    return () => window.clearInterval(timer);
  }, [load]);

  if (!data) {
    return error ? <Alert tone="red">{error}</Alert> : <Spinner label="Collecting server metrics…" />;
  }

  const server = data.server;
  const chartRows = history.map((sample) => ({
    cpu: sample.cpu,
    memory: sample.memory,
    disk: sample.disk,
    rx: sample.net_rx,
    tx: sample.net_tx,
  }));
  const services = data.services.filter((service) => service.available || service.running);

  return (
    <div className="space-y-5">
      <PageHeader
        title={`Welcome back, ${me.user.username}`}
        subtitle={`${server.hostname} · ${server.os.name} · ${server.architecture} · up ${duration(server.uptime_seconds)}`}
        actions={
          <>
            <Badge tone={server.platform_supported ? "green" : "amber"}>
              <Server size={12} /> {server.public_ip ?? "no public IP"}
            </Badge>
            <Badge tone="blue">kernel {server.kernel}</Badge>
          </>
        }
      />

      {error ? <Alert tone="red">{error}</Alert> : null}
      {!data.capabilities.privileged_ready ? (
        <Alert tone="amber" title="Privileged operations are disabled on this host">
          {data.capabilities.notes[0] ?? "The panel is not running as root on Linux."} Configuration is staged, but not applied to Nginx or systemd.
        </Alert>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card className="p-5">
          <Gauge value={server.cpu.percent} label="CPU load" sublabel={`${server.cpu.cores} cores · ${server.cpu.load[0].toFixed(2)} load`} tone="#4661f2" />
        </Card>
        <Card className="p-5">
          <Gauge
            value={server.memory.percent}
            label="Memory"
            sublabel={`${bytes(server.memory.used)} of ${bytes(server.memory.total)}`}
            tone="#8b5cf6"
          />
        </Card>
        <Card className="p-5">
          <Gauge
            value={server.disk.percent}
            label="Disk"
            sublabel={`${bytes(server.disk.used)} of ${bytes(server.disk.total)}`}
            tone="#10b981"
          />
        </Card>
        <Card className="p-5">
          <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
            <ArrowDownUp size={14} /> Network
          </div>
          <p className="mt-3 text-sm text-slate-600 dark:text-slate-300">
            <span className="text-emerald-500">↓ {rate(server.network.rx_rate)}</span>
            <span className="mx-2 text-slate-300 dark:text-slate-600">|</span>
            <span className="text-brand-400">↑ {rate(server.network.tx_rate)}</span>
          </p>
          <div className="mt-3 space-y-1 text-[11px] text-slate-500 dark:text-slate-400">
            <p>Received total: {bytes(server.network.bytes_recv)}</p>
            <p>Sent total: {bytes(server.network.bytes_sent)}</p>
            <p>{server.processes} running processes</p>
          </div>
        </Card>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <Stat icon={<Globe size={16} />} label="Websites" value={String(data.counts.websites)} detail={data.counts.suspended_websites ? `${data.counts.suspended_websites} suspended` : "all active"} />
        <Stat icon={<Globe size={16} />} label="Domains" value={String(data.counts.domains)} detail="mapped domains" />
        <Stat icon={<Database size={16} />} label="Databases" value={String(data.counts.databases)} detail="managed instances" />
        <Stat icon={<ShieldCheck size={16} />} label="Certificates" value={String(data.counts.certificates)} detail={data.counts.certificates_expiring ? `${data.counts.certificates_expiring} expiring soon` : "none expiring soon"} />
        <Stat icon={<Archive size={16} />} label="Backups" value={String(data.counts.verified_backups)} detail={`last ${relative(data.backup.last_verified_at)}`} />
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <div className="panel xl:col-span-2">
          <div className="panel-header">
            <div>
              <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Resource utilisation</h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">Live samples every few seconds · last {duration(history.length * 5)}</p>
            </div>
            <Badge tone="blue">real-time</Badge>
          </div>
          <div className="p-4">
            <AreaChart
              data={chartRows}
              unit="%"
              series={[
                { key: "cpu", label: "CPU %", color: "#4661f2" },
                { key: "memory", label: "Memory %", color: "#8b5cf6" },
                { key: "disk", label: "Disk %", color: "#10b981" },
              ]}
            />
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Services</h3>
            <span className="text-[11px] text-slate-500 dark:text-slate-400">{services.length} monitored</span>
          </div>
          <div className="divide-y divide-slate-100 dark:divide-white/[0.05]">
            {services.length === 0 ? (
              <p className="px-5 py-6 text-sm text-slate-500 dark:text-slate-400">No systemd services detected on this host.</p>
            ) : (
              services.slice(0, 8).map((service) => (
                <div key={service.unit} className="flex items-center justify-between gap-2 px-5 py-2.5">
                  <div className="flex items-center gap-2">
                    <StatusDot active={Boolean(service.running)} />
                    <span className="mono text-xs text-slate-700 dark:text-slate-300">{service.unit}</span>
                  </div>
                  <span className="text-[11px] text-slate-500 dark:text-slate-400">{service.running ? service.active : service.reason ?? service.active ?? "inactive"}</span>
                </div>
              ))
            )}
          </div>
          <div className="border-t border-slate-200 px-5 py-3 text-[11px] text-slate-500 dark:border-white/[0.07] dark:text-slate-400">
            <p>Load average: {server.cpu.load.map((value) => value.toFixed(2)).join(" / ")}</p>
            <p>Booted: {dateTime(server.boot_time)}</p>
          </div>
        </div>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <div className="panel">
          <div className="panel-header">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Network throughput</h3>
            <span className="text-[11px] text-slate-500 dark:text-slate-400">bytes per second</span>
          </div>
          <div className="p-4">
            <AreaChart
              data={chartRows}
              series={[
                { key: "rx", label: "Download", color: "#10b981" },
                { key: "tx", label: "Upload", color: "#4661f2" },
              ]}
              height={150}
            />
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-white">System</h3>
            <Cpu size={15} className="text-slate-400" />
          </div>
          <div className="grid gap-3 p-4 sm:grid-cols-2">
            {server.disk.partitions.slice(0, 4).map((partition) => (
              <div key={partition.mountpoint} className="rounded-lg border border-slate-200 p-3 dark:border-white/[0.07]">
                <div className="flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400">
                  <span className="mono truncate">{partition.mountpoint}</span>
                  <span>{percent(partition.percent)}</span>
                </div>
                <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-200 dark:bg-white/10">
                  <div className="h-full rounded-full bg-brand-500" style={{ width: `${Math.min(100, partition.percent)}%` }} />
                </div>
                <p className="mt-1.5 text-[10px] text-slate-400">{bytes(partition.used)} / {bytes(partition.total)} · {partition.fstype}</p>
              </div>
            ))}
            <div className="rounded-lg border border-slate-200 p-3 text-[11px] dark:border-white/[0.07]">
              <p className="flex items-center gap-1.5 text-slate-500 dark:text-slate-400"><MemoryStick size={12} /> Swap</p>
              <p className="mt-1 text-sm font-medium text-slate-800 dark:text-slate-200">{percent(server.memory.swap_percent)}</p>
              <p className="mt-1 flex items-center gap-1.5 text-slate-500 dark:text-slate-400"><HardDrive size={12} /> {server.os.version}</p>
            </div>
          </div>
        </div>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <div className="panel">
          <div className="panel-header">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Recent activity</h3>
            <Activity size={15} className="text-slate-400" />
          </div>
          <div className="divide-y divide-slate-100 dark:divide-white/[0.05]">
            {data.recent_activity.length === 0 ? (
              <p className="px-5 py-6 text-sm text-slate-500 dark:text-slate-400">No administrative actions recorded yet.</p>
            ) : (
              data.recent_activity.slice(0, 6).map((entry) => (
                <div key={entry.id} className="flex items-start justify-between gap-3 px-5 py-2.5">
                  <div className="min-w-0">
                    <p className="truncate text-xs font-medium text-slate-800 dark:text-slate-200">{entry.action}</p>
                    <p className="truncate text-[11px] text-slate-500 dark:text-slate-400">{entry.target || entry.detail || "—"}</p>
                  </div>
                  <div className="shrink-0 text-right">
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">{relative(entry.created_at)}</p>
                    <p className="text-[10px] text-slate-400">{entry.username}</p>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-white">System events</h3>
            <span className="text-[11px] text-slate-500 dark:text-slate-400">backup {data.backup.schedule} · retain {data.backup.retention}</span>
          </div>
          <div className="divide-y divide-slate-100 dark:divide-white/[0.05]">
            {data.recent_events.length === 0 ? (
              <p className="px-5 py-6 text-sm text-slate-500 dark:text-slate-400">No events recorded.</p>
            ) : (
              data.recent_events.map((event) => (
                <div key={event.id} className="flex items-start gap-2.5 px-5 py-2.5">
                  <StatusDot active tone={event.level === "warning" ? "amber" : event.level === "error" ? "red" : "green"} />
                  <div className="min-w-0 flex-1">
                    <p className="text-xs text-slate-700 dark:text-slate-300">{event.message}</p>
                    <p className="mt-0.5 text-[10px] uppercase tracking-wide text-slate-400">{event.source} · {relative(event.created_at)}</p>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

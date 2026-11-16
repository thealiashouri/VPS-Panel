import { FormEvent, useCallback, useEffect, useState } from "react";
import { Archive, CheckCircle2, Download, Plus, RefreshCw, RotateCcw, ShieldCheck, Trash2 } from "lucide-react";
import PageHeader from "../components/PageHeader";
import { Alert, Badge, Button, Field, Input, Modal, Select, Spinner, Table } from "../components/ui";
import { useConfirm, useToast } from "../components/feedback";
import { api, Backup, DatabaseRecord, Website } from "../lib/api";
import { bytes, dateTime, errorMessage, relative, shortHash } from "../lib/format";

type Schedule = { schedule: string; retention: number; last_run: string | null; encryption: string };
type StorageConfig = { type: string; bucket?: string; prefix?: string; endpoint_url?: string; region?: string; host?: string; username?: string; path?: string };

const kindTone: Record<string, "blue" | "violet" | "green"> = { site: "blue", database: "violet", panel: "green" };

export default function Backups() {
  const [backups, setBackups] = useState<Backup[]>([]);
  const [schedule, setSchedule] = useState<Schedule | null>(null);
  const [storageConfig, setStorageConfig] = useState<StorageConfig | null>(null);
  const [sites, setSites] = useState<Website[]>([]);
  const [databases, setDatabases] = useState<DatabaseRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const confirm = useConfirm();

  const load = useCallback(async () => {
    try {
      const [data, scheduleData, siteData, databaseData] = await Promise.all([
        api.get<Backup[]>("/backups"),
        api.get<Schedule>("/backups/settings/schedule"),
        api.get<Website[]>("/websites"),
        api.get<DatabaseRecord[]>("/databases"),
      ]);
      setBackups(data);
      setSchedule(scheduleData);
      setSites(siteData);
      setDatabases(databaseData);
      setError("");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    api.get<StorageConfig>("/backups/settings/storage").then(setStorageConfig).catch(() => undefined);
  }, [load]);

  async function verify(backup: Backup) {
    try {
      await api.post(`/backups/${backup.id}/verify`);
      toast("Integrity verified");
      await load();
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  async function restore(backup: Backup) {
    if (!(await confirm({ title: "Restore this backup?", message: `${backup.label} will overwrite current data. A safety backup of the current state is created first.`, confirmLabel: "Verify and restore", tone: "danger" }))) return;
    setBusy(true);
    try {
      const result = await api.post<{ restored: string; safety_backup_id: number; note?: string }>(`/backups/${backup.id}/restore`);
      toast(`Restored ${result.restored}; safety backup #${result.safety_backup_id}`);
      if (result.note) toast(result.note, "info");
      await load();
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setBusy(false);
    }
  }

  async function remove(backup: Backup) {
    if (!(await confirm({ title: "Delete this backup?", message: "The encrypted archive and its checksum are removed from disk and the record is deleted.", confirmLabel: "Delete backup", tone: "danger" }))) return;
    try {
      await api.del(`/backups/${backup.id}`);
      toast("Backup deleted");
      await load();
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  async function download(backup: Backup) {
    try {
      await api.download(`/backups/${backup.id}/download`, `backup-${backup.kind}-${backup.id}.tar.gz.enc`);
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Backups"
        subtitle="Encrypted, verified archives of website files, databases and panel metadata. A backup is only marked verified after decrypting and validating it."
        actions={
          <>
            <Button variant="secondary" onClick={() => void load()}><RefreshCw size={14} /> Refresh</Button>
            <Button variant="secondary" onClick={() => setSettingsOpen(true)}>Settings</Button>
            <Button onClick={() => setCreateOpen(true)}><Plus size={15} /> Create backup</Button>
          </>
        }
      />
      {error ? <Alert tone="red">{error}</Alert> : null}

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="panel p-5 lg:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="text-sm font-semibold text-slate-900 dark:text-white">Scheduled backups</p>
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                {schedule ? `${schedule.schedule} · retain ${schedule.retention} per target · last run ${schedule.last_run ? relative(schedule.last_run) : "never"}` : "Loading…"}
              </p>
            </div>
            <Badge tone={schedule && schedule.schedule !== "off" ? "green" : "slate"}>{schedule?.schedule === "off" ? "disabled" : "enabled"}</Badge>
          </div>
          <div className="mt-3 rounded-lg border border-slate-200 p-3 text-[11px] leading-relaxed text-slate-500 dark:border-white/[0.07] dark:text-slate-400">
            <p><ShieldCheck size={12} className="mr-1 inline" /> {schedule?.encryption ?? "AES-256-GCM streaming encryption"}</p>
            <p className="mt-1">Retention never deletes the newest verified archive or the last remaining copy. Keys live in the panel secrets directory, outside the backup tree.</p>
          </div>
        </div>
        <div className="panel p-5">
          <p className="text-sm font-semibold text-slate-900 dark:text-white">Remote storage</p>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            {storageConfig?.type && storageConfig.type !== "none" ? `${storageConfig.type}${storageConfig.bucket ? ` · ${storageConfig.bucket}` : ""}${storageConfig.host ? ` · ${storageConfig.host}` : ""}` : "Local only"}
          </p>
          <p className="mt-2 text-[11px] text-slate-500 dark:text-slate-400">S3-compatible (including Backblaze B2), SFTP and local adapters are supported. Credentials are encrypted at rest.</p>
          <Button size="sm" variant="secondary" className="mt-3" onClick={() => setSettingsOpen(true)}>Configure storage</Button>
        </div>
      </div>

      <div className="panel">
        <div className="panel-header">
          <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Backup history</h3>
          <span className="text-xs text-slate-500 dark:text-slate-400">{backups.length}</span>
        </div>
        {loading ? (
          <Spinner />
        ) : backups.length === 0 ? (
          <div className="px-6 py-12 text-center">
            <Archive className="mx-auto mb-2 text-slate-300 dark:text-slate-600" size={26} />
            <p className="text-sm font-medium text-slate-700 dark:text-slate-200">No backups yet</p>
            <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">Create a website, database or panel backup. It is verified before it appears as verified.</p>
          </div>
        ) : (
          <Table
            head={
              <tr>
                <th className="px-5 py-2.5 font-medium">Backup</th>
                <th className="px-3 py-2.5 font-medium">Kind</th>
                <th className="px-3 py-2.5 font-medium">Size</th>
                <th className="px-3 py-2.5 font-medium">Checksum</th>
                <th className="px-3 py-2.5 font-medium">Status</th>
                <th className="px-5 py-2.5 text-right font-medium">Actions</th>
              </tr>
            }
          >
            {backups.map((backup) => (
              <tr key={backup.id} className="hover:bg-slate-50/80 dark:hover:bg-white/[0.02]">
                <td className="px-5 py-3">
                  <p className="text-xs font-medium text-slate-800 dark:text-slate-200">{backup.label}</p>
                  <p className="text-[10px] text-slate-500 dark:text-slate-400">{dateTime(backup.created_at)} · {backup.remote}</p>
                  {backup.error ? <p className="text-[10px] text-rose-500">{backup.error}</p> : null}
                </td>
                <td className="px-3 py-3"><Badge tone={kindTone[backup.kind]}>{backup.kind}</Badge></td>
                <td className="px-3 py-3 text-xs text-slate-500 dark:text-slate-400">{bytes(backup.size_bytes)}</td>
                <td className="px-3 py-3"><span className="mono text-[10px] text-slate-500 dark:text-slate-400">{shortHash(backup.sha256)}</span></td>
                <td className="px-3 py-3">
                  <Badge tone={backup.status === "verified" ? "green" : backup.status === "failed" ? "red" : backup.status === "pruned" ? "slate" : "amber"}>{backup.status}</Badge>
                </td>
                <td className="px-5 py-3">
                  <div className="flex items-center justify-end gap-1">
                    <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" title="Verify" onClick={() => void verify(backup)}><CheckCircle2 size={15} /></button>
                    <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" title="Download encrypted archive" disabled={!backup.downloadable} onClick={() => void download(backup)}><Download size={15} /></button>
                    <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" title="Restore" disabled={backup.status !== "verified" || busy} onClick={() => void restore(backup)}><RotateCcw size={15} /></button>
                    <button className="rounded-lg p-1.5 text-rose-500 hover:bg-rose-500/10" title="Delete" onClick={() => void remove(backup)}><Trash2 size={15} /></button>
                  </div>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </div>

      <CreateBackupModal
        open={createOpen}
        sites={sites}
        databases={databases}
        onClose={() => setCreateOpen(false)}
        onCreated={async () => { setCreateOpen(false); await load(); }}
      />

      {settingsOpen && schedule ? (
        <BackupSettingsModal
          schedule={schedule}
          storage={storageConfig ?? { type: "local" }}
          onClose={() => setSettingsOpen(false)}
          onSaved={async () => {
            setSettingsOpen(false);
            await load();
            api.get<StorageConfig>("/backups/settings/storage").then(setStorageConfig).catch(() => undefined);
          }}
        />
      ) : null}
    </div>
  );
}

function CreateBackupModal({
  open,
  onClose,
  onCreated,
  sites,
  databases,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: () => Promise<void>;
  sites: Website[];
  databases: DatabaseRecord[];
}) {
  const [kind, setKind] = useState<"site" | "database" | "panel">("site");
  const [targetId, setTargetId] = useState("");
  const [label, setLabel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const backup = await api.post<Backup>("/backups", { kind, target_id: kind === "panel" ? null : Number(targetId), label });
      toast(`Backup ${backup.status === "verified" ? "created and verified" : backup.status}`);
      await onCreated();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open={open} onClose={onClose} title="Create backup" description="Archives are compressed, encrypted with AES-256-GCM and verified immediately." size="md">
      <form onSubmit={submit} className="space-y-4">
        {error ? <Alert tone="red">{error}</Alert> : null}
        <Field label="What to back up">
          <Select value={kind} onChange={(event) => { setKind(event.target.value as typeof kind); setTargetId(""); }}>
            <option value="site">Website files and configuration</option>
            <option value="database">Database dump</option>
            <option value="panel">Panel metadata (admin only)</option>
          </Select>
        </Field>
        {kind !== "panel" ? (
          <Field label={kind === "site" ? "Website" : "Database"}>
            <Select value={targetId} onChange={(event) => setTargetId(event.target.value)} required>
              <option value="">Select…</option>
              {(kind === "site" ? sites : databases).map((item) => (
                <option key={item.id} value={item.id}>
                  {"primary_domain" in item ? item.primary_domain : `${item.name} (${item.engine})`}
                </option>
              ))}
            </Select>
          </Field>
        ) : null}
        <Field label="Label (optional)">
          <Input value={label} onChange={(event) => setLabel(event.target.value)} placeholder="Before migration" />
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={busy} disabled={kind !== "panel" && !targetId}>Create and verify</Button>
        </div>
      </form>
    </Modal>
  );
}

function BackupSettingsModal({
  schedule,
  storage,
  onClose,
  onSaved,
}: {
  schedule: Schedule;
  storage: StorageConfig;
  onClose: () => void;
  onSaved: () => Promise<void>;
}) {
  const [frequency, setFrequency] = useState(schedule.schedule);
  const [retention, setRetention] = useState(String(schedule.retention));
  const [type, setType] = useState(storage.type || "local");
  const [form, setForm] = useState<Record<string, string>>({
    bucket: storage.bucket ?? "",
    prefix: storage.prefix ?? "",
    endpoint_url: storage.endpoint_url ?? "",
    region: storage.region ?? "",
    host: storage.host ?? "",
    username: storage.username ?? "",
    path: storage.path ?? "",
  });
  const [secrets, setSecrets] = useState({ access_key: "", secret_key: "", password: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.put("/backups/settings/schedule", { schedule: frequency, retention: Number(retention) });
      await api.put("/backups/settings/storage", { type, ...form, ...secrets });
      toast("Backup settings saved");
      await onSaved();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open onClose={onClose} title="Backup settings" description="Schedules are checked every minute by the panel scheduler. Retention applies per target." size="lg">
      <form onSubmit={save} className="space-y-4">
        {error ? <Alert tone="red">{error}</Alert> : null}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Schedule">
            <Select value={frequency} onChange={(event) => setFrequency(event.target.value)}>
              <option value="off">Disabled</option>
              <option value="daily">Daily</option>
              <option value="weekly">Weekly</option>
              <option value="monthly">Monthly</option>
            </Select>
          </Field>
          <Field label="Retention (verified copies per target)">
            <Input type="number" min={1} max={365} value={retention} onChange={(event) => setRetention(event.target.value)} />
          </Field>
        </div>
        <Field label="Remote storage">
          <Select value={type} onChange={(event) => setType(event.target.value)}>
            <option value="local">Local panel directory</option>
            <option value="none">Do not upload remotely</option>
            <option value="s3">S3-compatible (AWS, Backblaze B2, MinIO…)</option>
            <option value="sftp">SFTP</option>
          </Select>
        </Field>
        {type === "s3" ? (
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Bucket"><Input value={form.bucket} onChange={(event) => setForm({ ...form, bucket: event.target.value })} required /></Field>
            <Field label="Prefix"><Input value={form.prefix} onChange={(event) => setForm({ ...form, prefix: event.target.value })} placeholder="vpspanel" /></Field>
            <Field label="Endpoint URL"><Input value={form.endpoint_url} onChange={(event) => setForm({ ...form, endpoint_url: event.target.value })} placeholder="https://s3.us-west-002.backblazeb2.com" /></Field>
            <Field label="Region"><Input value={form.region} onChange={(event) => setForm({ ...form, region: event.target.value })} placeholder="us-east-1" /></Field>
            <Field label="Access key"><Input value={secrets.access_key} onChange={(event) => setSecrets({ ...secrets, access_key: event.target.value })} autoComplete="off" /></Field>
            <Field label="Secret key"><Input type="password" value={secrets.secret_key} onChange={(event) => setSecrets({ ...secrets, secret_key: event.target.value })} autoComplete="new-password" /></Field>
          </div>
        ) : type === "sftp" ? (
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Host"><Input value={form.host} onChange={(event) => setForm({ ...form, host: event.target.value })} required /></Field>
            <Field label="Username"><Input value={form.username} onChange={(event) => setForm({ ...form, username: event.target.value })} /></Field>
            <Field label="Remote path"><Input value={form.path} onChange={(event) => setForm({ ...form, path: event.target.value })} placeholder="/backups" /></Field>
            <Field label="Password" hint="Prefer key-based auth via key_path when possible."><Input type="password" value={secrets.password} onChange={(event) => setSecrets({ ...secrets, password: event.target.value })} /></Field>
          </div>
        ) : null}
        <Alert tone="blue">Credentials are encrypted with the panel key. They are never included in backups or returned by the API.</Alert>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={busy}>Save settings</Button>
        </div>
      </form>
    </Modal>
  );
}

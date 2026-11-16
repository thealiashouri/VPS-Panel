import { FormEvent, useCallback, useEffect, useState } from "react";
import { Database, Download, Eye, KeyRound, Plus, RefreshCw, Trash2, Upload } from "lucide-react";
import PageHeader from "../components/PageHeader";
import { Alert, Badge, Button, CodeBlock, Field, Input, Modal, Select, Spinner, Table } from "../components/ui";
import { useConfirm, useToast } from "../components/feedback";
import { api, DatabaseRecord, Website } from "../lib/api";
import { dateTime, errorMessage } from "../lib/format";

type Engine = { engine: string; available: boolean; detail: string };
type Credentials = { host: string; port: number | null; database: string; username: string; password: string; engine: string };

export default function Databases() {
  const [records, setRecords] = useState<DatabaseRecord[]>([]);
  const [engines, setEngines] = useState<Engine[]>([]);
  const [sites, setSites] = useState<Website[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [credentials, setCredentials] = useState<Credentials | null>(null);
  const [resetPassword, setResetPassword] = useState<{ username: string; password: string } | null>(null);
  const [importTarget, setImportTarget] = useState<DatabaseRecord | null>(null);
  const toast = useToast();
  const confirm = useConfirm();

  const load = useCallback(async () => {
    try {
      const [data, engineData, siteData] = await Promise.all([
        api.get<DatabaseRecord[]>("/databases"),
        api.get<Engine[]>("/databases/engines"),
        api.get<Website[]>("/websites"),
      ]);
      setRecords(data);
      setEngines(engineData);
      setSites(siteData);
      setError("");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function reveal(record: DatabaseRecord) {
    try {
      setCredentials(await api.get<Credentials>(`/databases/${record.id}/credentials`));
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  async function reset(record: DatabaseRecord) {
    if (!(await confirm({ title: `Reset password for ${record.name}?`, message: "The new password is shown once. Update your application configuration immediately.", confirmLabel: "Reset password" }))) return;
    try {
      const result = await api.post<{ password: string; username: string }>(`/databases/${record.id}/password`);
      setResetPassword(result);
      toast("Database password reset");
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  async function exportDatabase(record: DatabaseRecord) {
    try {
      const suffix = record.engine === "sqlite" ? ".sqlite3" : ".sql";
      await api.download(`/databases/${record.id}/export`, `${record.name}${suffix}`);
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  async function remove(record: DatabaseRecord) {
    if (!(await confirm({ title: `Drop database ${record.name}?`, message: "The database and its user are removed from the engine. This cannot be undone; take a backup first.", confirmLabel: "Drop database", tone: "danger" }))) return;
    try {
      await api.del(`/databases/${record.id}`);
      toast("Database deleted");
      await load();
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Databases"
        subtitle="Engine-native databases with dedicated users and per-database grants. Credentials are encrypted at rest and never placed in URLs."
        actions={
          <>
            <Button variant="secondary" onClick={() => void load()}><RefreshCw size={14} /> Refresh</Button>
            <Button onClick={() => setCreateOpen(true)}><Plus size={15} /> New database</Button>
          </>
        }
      />

      {error ? <Alert tone="red">{error}</Alert> : null}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {engines.map((engine) => (
          <div key={engine.engine} className="panel p-4">
            <div className="flex items-center justify-between">
              <p className="text-sm font-semibold capitalize text-slate-900 dark:text-white">{engine.engine}</p>
              <Badge tone={engine.available ? "green" : "slate"}>{engine.available ? "available" : "unavailable"}</Badge>
            </div>
            <p className="mt-1.5 line-clamp-2 text-[11px] leading-relaxed text-slate-500 dark:text-slate-400">{engine.detail}</p>
          </div>
        ))}
      </div>

      <div className="panel">
        <div className="panel-header">
          <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Managed databases</h3>
          <span className="text-xs text-slate-500 dark:text-slate-400">{records.length}</span>
        </div>
        {loading ? (
          <Spinner />
        ) : records.length === 0 ? (
          <div className="px-6 py-12 text-center">
            <Database className="mx-auto mb-2 text-slate-300 dark:text-slate-600" size={26} />
            <p className="text-sm font-medium text-slate-700 dark:text-slate-200">No databases yet</p>
            <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">Create a database, optionally scoped to a website and its owner.</p>
          </div>
        ) : (
          <Table
            head={
              <tr>
                <th className="px-5 py-2.5 font-medium">Database</th>
                <th className="px-3 py-2.5 font-medium">Engine</th>
                <th className="px-3 py-2.5 font-medium">User</th>
                <th className="px-3 py-2.5 font-medium">Website</th>
                <th className="px-3 py-2.5 font-medium">Created</th>
                <th className="px-5 py-2.5 text-right font-medium">Actions</th>
              </tr>
            }
          >
            {records.map((record) => (
              <tr key={record.id} className="hover:bg-slate-50/80 dark:hover:bg-white/[0.02]">
                <td className="px-5 py-3"><span className="mono text-xs font-medium text-slate-800 dark:text-slate-200">{record.name}</span></td>
                <td className="px-3 py-3"><Badge tone="blue">{record.engine}</Badge></td>
                <td className="px-3 py-3"><span className="mono text-xs text-slate-600 dark:text-slate-300">{record.db_user}</span></td>
                <td className="px-3 py-3 text-xs text-slate-600 dark:text-slate-300">{record.website ?? "—"}</td>
                <td className="px-3 py-3 text-[11px] text-slate-500 dark:text-slate-400">{dateTime(record.created_at)}</td>
                <td className="px-5 py-3">
                  <div className="flex items-center justify-end gap-1">
                    <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" title="Show credentials" onClick={() => void reveal(record)}><Eye size={15} /></button>
                    <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" title="Reset password" onClick={() => void reset(record)}><KeyRound size={15} /></button>
                    <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" title="Export" onClick={() => void exportDatabase(record)}><Download size={15} /></button>
                    <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" title="Import SQL dump" onClick={() => setImportTarget(record)}><Upload size={15} /></button>
                    <button className="rounded-lg p-1.5 text-rose-500 hover:bg-rose-500/10" title="Drop" onClick={() => void remove(record)}><Trash2 size={15} /></button>
                  </div>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </div>

      <CreateDatabaseModal
        open={createOpen}
        engines={engines}
        sites={sites}
        onClose={() => setCreateOpen(false)}
        onCreated={async (result) => {
          setCreateOpen(false);
          setResetPassword({ username: result.db_user, password: result.password ?? "" });
          await load();
        }}
      />

      <Modal
        open={Boolean(credentials)}
        onClose={() => setCredentials(null)}
        title={`Credentials · ${credentials?.database ?? ""}`}
        description="Served over an authenticated, no-store endpoint. Do not paste these into public issue trackers."
        size="md"
        footer={<Button variant="secondary" onClick={() => setCredentials(null)}>Close</Button>}
      >
        {credentials ? (
          <div className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-2">
              {[
                ["Host", credentials.host],
                ["Port", credentials.port ? String(credentials.port) : "n/a"],
                ["Database", credentials.database],
                ["Username", credentials.username],
              ].map(([label, value]) => (
                <div key={label} className="rounded-lg border border-slate-200 p-2.5 dark:border-white/[0.07]">
                  <p className="text-[10px] uppercase tracking-wide text-slate-500 dark:text-slate-400">{label}</p>
                  <p className="mono mt-0.5 break-all text-xs text-slate-800 dark:text-slate-200">{value}</p>
                </div>
              ))}
            </div>
            <div>
              <p className="label">Password</p>
              <CodeBlock>{credentials.password}</CodeBlock>
            </div>
          </div>
        ) : null}
      </Modal>

      <Modal
        open={Boolean(resetPassword)}
        onClose={() => setResetPassword(null)}
        title="New database password"
        description="This value is shown once. Store it in your application's environment configuration."
        size="sm"
        footer={<Button onClick={() => setResetPassword(null)}>I have stored it</Button>}
      >
        <div className="space-y-2">
          <p className="text-xs text-slate-500 dark:text-slate-400">User</p>
          <CodeBlock>{resetPassword?.username}</CodeBlock>
          <p className="text-xs text-slate-500 dark:text-slate-400">Password</p>
          <CodeBlock>{resetPassword?.password}</CodeBlock>
        </div>
      </Modal>

      {importTarget ? (
        <ImportModal record={importTarget} onClose={() => setImportTarget(null)} onDone={async () => { setImportTarget(null); await load(); }} />
      ) : null}
    </div>
  );
}

function CreateDatabaseModal({
  open,
  onClose,
  engines,
  sites,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  engines: Engine[];
  sites: Website[];
  onCreated: (record: DatabaseRecord & { password?: string }) => Promise<void>;
}) {
  const [name, setName] = useState("");
  const [engine, setEngine] = useState(engines.find((item) => item.available)?.engine ?? "mysql");
  const [websiteId, setWebsiteId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const created = await api.post<DatabaseRecord>("/databases", {
        name: name.trim(),
        engine,
        website_id: websiteId ? Number(websiteId) : null,
      });
      let password: string | undefined;
      try {
        const creds = await api.get<Credentials>(`/databases/${created.id}/credentials`);
        password = creds.password;
      } catch {
        password = undefined;
      }
      toast("Database created");
      await onCreated({ ...created, password });
      setName("");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open={open} onClose={onClose} title="Create database" description="The panel creates the database, a dedicated user and scoped grants." size="md">
      <form onSubmit={submit} className="space-y-4">
        {error ? <Alert tone="red">{error}</Alert> : null}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Database name" hint="Lowercase letters, digits and underscores.">
            <Input value={name} onChange={(event) => setName(event.target.value)} placeholder="app_production" required minLength={2} />
          </Field>
          <Field label="Engine">
            <Select value={engine} onChange={(event) => setEngine(event.target.value)}>
              {engines.map((item) => (
                <option key={item.engine} value={item.engine} disabled={!item.available}>
                  {item.engine} {item.available ? "" : "(unavailable)"}
                </option>
              ))}
            </Select>
          </Field>
        </div>
        <Field label="Attach to website" hint="Optional; website owners can then manage this database.">
          <Select value={websiteId} onChange={(event) => setWebsiteId(event.target.value)}>
            <option value="">Unassigned (administrators only)</option>
            {sites.map((site) => <option key={site.id} value={site.id}>{site.primary_domain}</option>)}
          </Select>
        </Field>
        <Alert tone="blue">Unavailable engines need their server package and client tools installed; the panel reports the exact reason.</Alert>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={busy} disabled={!name.trim()}>Create database</Button>
        </div>
      </form>
    </Modal>
  );
}

function ImportModal({ record, onClose, onDone }: { record: DatabaseRecord; onClose: () => void; onDone: () => Promise<void> }) {
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();

  async function submit() {
    if (!file) return;
    setBusy(true);
    setError("");
    try {
      const form = new FormData();
      form.append("file", file);
      await api.upload(`/databases/${record.id}/import`, form);
      toast("SQL dump imported");
      await onDone();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      onClose={onClose}
      title={`Import into ${record.name}`}
      description="The dump is applied to the existing database. Take a backup first."
      size="sm"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button loading={busy} disabled={!file} onClick={() => void submit()}>Import</Button>
        </>
      }
    >
      <div className="space-y-3">
        {error ? <Alert tone="red">{error}</Alert> : null}
        <input type="file" accept=".sql,.sqlite3,.db" onChange={(event) => setFile(event.target.files?.[0] ?? null)} className="block w-full text-sm" />
      </div>
    </Modal>
  );
}

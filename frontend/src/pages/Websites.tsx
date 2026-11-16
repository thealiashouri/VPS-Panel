import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ExternalLink, FolderTree, Globe, Pause, Play, Plus, RefreshCw, Search, ShieldCheck, Trash2 } from "lucide-react";
import PageHeader from "../components/PageHeader";
import { Alert, Badge, Button, CodeBlock, Field, Input, Modal, Select, Spinner, Table, Tabs, Textarea } from "../components/ui";
import { useConfirm, useToast } from "../components/feedback";
import { api, Me, User, Website } from "../lib/api";
import { dateTime, errorMessage } from "../lib/format";

const runtimeTone: Record<string, "blue" | "violet" | "green" | "amber"> = {
  static: "blue",
  php: "violet",
  node: "green",
  python: "amber",
};

export default function Websites({ me }: { me: Me }) {
  const [sites, setSites] = useState<Website[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [selected, setSelected] = useState<Website | null>(null);
  const [users, setUsers] = useState<User[]>([]);
  const navigate = useNavigate();
  const toast = useToast();
  const confirm = useConfirm();
  const isAdmin = me.user.role === "admin";

  const load = useCallback(async () => {
    try {
      const data = await api.get<Website[]>("/websites");
      setSites(data);
      setError("");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    if (isAdmin) {
      api.get<User[]>("/users").then(setUsers).catch(() => undefined);
    }
  }, [load, isAdmin]);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return sites;
    return sites.filter((site) =>
      [site.name, site.primary_domain, site.slug, site.runtime, site.owner ?? ""].some((value) =>
        value.toLowerCase().includes(needle),
      ),
    );
  }, [sites, query]);

  async function toggleStatus(site: Website) {
    const next = site.status === "active" ? "suspended" : "active";
    const approved = await confirm({
      title: next === "suspended" ? `Suspend ${site.primary_domain}?` : `Activate ${site.primary_domain}?`,
      message:
        next === "suspended"
          ? "The site will return HTTP 503 while its files and configuration are kept."
          : "The site will serve traffic again with its current configuration.",
      confirmLabel: next === "suspended" ? "Suspend site" : "Activate site",
      tone: next === "suspended" ? "danger" : "primary",
    });
    if (!approved) return;
    try {
      await api.post(`/websites/${site.id}/status`, { status: next });
      toast(`Website ${next === "suspended" ? "suspended" : "activated"}`);
      await load();
      if (selected?.id === site.id) {
        setSelected(await api.get<Website>(`/websites/${site.id}`));
      }
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  async function remove(site: Website) {
    const approved = await confirm({
      title: `Delete ${site.primary_domain}?`,
      message: `This permanently removes the website record, its Nginx configuration and ${isAdmin ? "its files on disk" : "its files"}. This cannot be undone.`,
      confirmLabel: "Delete website",
      tone: "danger",
    });
    if (!approved) return;
    try {
      await api.del(`/websites/${site.id}?confirm=${encodeURIComponent(site.slug)}`);
      toast("Website deleted");
      setSelected(null);
      await load();
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Websites"
        subtitle="Each website gets an isolated system user, document root, Nginx server block and optional per-site PHP-FPM pool."
        actions={
          <>
            <Button variant="secondary" onClick={() => void load()}>
              <RefreshCw size={14} /> Refresh
            </Button>
            <Button onClick={() => setCreateOpen(true)}>
              <Plus size={15} /> Add website
            </Button>
          </>
        }
      />

      {error ? <Alert tone="red">{error}</Alert> : null}

      <div className="panel">
        <div className="panel-header gap-3">
          <div className="flex flex-1 items-center gap-2">
            <div className="relative w-full max-w-xs">
              <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search websites…" className="pl-8" />
            </div>
          </div>
          <span className="text-xs text-slate-500 dark:text-slate-400">{filtered.length} of {sites.length}</span>
        </div>
        {loading ? (
          <Spinner />
        ) : filtered.length === 0 ? (
          <div className="px-6 py-12 text-center">
            <Globe className="mx-auto mb-2 text-slate-300 dark:text-slate-600" size={26} />
            <p className="text-sm font-medium text-slate-700 dark:text-slate-200">
              {sites.length === 0 ? "No websites yet" : "No matching websites"}
            </p>
            <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
              {sites.length === 0 ? "Create your first website to generate a document root and Nginx configuration." : "Try a different search term."}
            </p>
            {sites.length === 0 ? (
              <Button className="mt-4" onClick={() => setCreateOpen(true)}>
                <Plus size={15} /> Add website
              </Button>
            ) : null}
          </div>
        ) : (
          <Table
            head={
              <tr>
                <th className="px-5 py-2.5 font-medium">Website</th>
                <th className="px-3 py-2.5 font-medium">Runtime</th>
                <th className="px-3 py-2.5 font-medium">Owner</th>
                <th className="px-3 py-2.5 font-medium">HTTPS</th>
                <th className="px-3 py-2.5 font-medium">Status</th>
                <th className="px-5 py-2.5 text-right font-medium">Actions</th>
              </tr>
            }
          >
            {filtered.map((site) => (
              <tr key={site.id} className="transition hover:bg-slate-50/80 dark:hover:bg-white/[0.02]">
                <td className="px-5 py-3">
                  <button className="text-left" onClick={() => setSelected(site)}>
                    <p className="text-sm font-medium text-slate-900 hover:text-brand-600 dark:text-white dark:hover:text-brand-300">{site.primary_domain}</p>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">{site.name} · {site.domains.length} domain{site.domains.length === 1 ? "" : "s"}</p>
                  </button>
                </td>
                <td className="px-3 py-3">
                  <Badge tone={runtimeTone[site.runtime]}>
                    {site.runtime}
                    {site.runtime === "php" && site.php_version ? ` ${site.php_version}` : ""}
                  </Badge>
                </td>
                <td className="px-3 py-3 text-xs text-slate-600 dark:text-slate-300">{site.owner ?? "—"}</td>
                <td className="px-3 py-3">
                  {site.ssl_enabled ? <Badge tone="green"><ShieldCheck size={11} /> enabled</Badge> : <Badge tone="slate">off</Badge>}
                </td>
                <td className="px-3 py-3">
                  <Badge tone={site.status === "active" ? "green" : "amber"}>{site.status}</Badge>
                </td>
                <td className="px-5 py-3">
                  <div className="flex items-center justify-end gap-1">
                    <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" title="File manager" onClick={() => navigate(`/files?site=${site.id}`)}>
                      <FolderTree size={15} />
                    </button>
                    <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" title={site.status === "active" ? "Suspend" : "Activate"} onClick={() => void toggleStatus(site)}>
                      {site.status === "active" ? <Pause size={15} /> : <Play size={15} />}
                    </button>
                    <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" title="Manage" onClick={() => setSelected(site)}>
                      <ExternalLink size={15} />
                    </button>
                    <button className="rounded-lg p-1.5 text-rose-500 hover:bg-rose-500/10" title="Delete" onClick={() => void remove(site)}>
                      <Trash2 size={15} />
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </div>

      <CreateWebsiteModal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        users={isAdmin ? users : []}
        canAssignOwner={isAdmin}
        onCreated={async (site, warning) => {
          setCreateOpen(false);
          if (warning) toast(warning, "info");
          toast(`Website ${site.primary_domain} created`);
          await load();
          setSelected(await api.get<Website>(`/websites/${site.id}`));
        }}
      />

      {selected ? (
        <WebsiteDetail
          site={selected}
          me={me}
          onClose={() => setSelected(null)}
          onChanged={async () => {
            await load();
            setSelected(await api.get<Website>(`/websites/${selected.id}`));
          }}
          onDelete={() => void remove(selected)}
        />
      ) : null}
    </div>
  );
}

function CreateWebsiteModal({
  open,
  onClose,
  onCreated,
  users,
  canAssignOwner,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (site: Website, warning?: string) => void;
  users: User[];
  canAssignOwner: boolean;
}) {
  const [name, setName] = useState("");
  const [domain, setDomain] = useState("");
  const [runtime, setRuntime] = useState<"static" | "php" | "node" | "python">("static");
  const [phpVersion, setPhpVersion] = useState("8.3");
  const [appPort, setAppPort] = useState("3000");
  const [ownerId, setOwnerId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const site = await api.post<Website>("/websites", {
        name,
        domain: domain.trim(),
        runtime,
        php_version: runtime === "php" ? phpVersion : null,
        app_port: runtime === "node" || runtime === "python" ? Number(appPort) : null,
        owner_id: ownerId ? Number(ownerId) : null,
      });
      const apply = (site as unknown as { apply?: { applied: boolean; reason?: string } }).apply;
      onCreated(site, apply && !apply.applied ? apply.reason ?? "Configuration staged but not applied" : undefined);
      setName("");
      setDomain("");
      setRuntime("static");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open={open} onClose={onClose} title="Add website" description="Creates the document root, site user and a validated Nginx configuration." size="md">
      <form onSubmit={submit} className="space-y-4">
        {error ? <Alert tone="red">{error}</Alert> : null}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Website name">
            <Input value={name} onChange={(event) => setName(event.target.value)} placeholder="Marketing site" required minLength={2} />
          </Field>
          <Field label="Primary domain">
            <Input value={domain} onChange={(event) => setDomain(event.target.value)} placeholder="example.com" required />
          </Field>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Runtime">
            <Select value={runtime} onChange={(event) => setRuntime(event.target.value as typeof runtime)}>
              <option value="static">Static / HTML</option>
              <option value="php">PHP</option>
              <option value="node">Node.js (reverse proxy)</option>
              <option value="python">Python (reverse proxy)</option>
            </Select>
          </Field>
          {runtime === "php" ? (
            <Field label="PHP version">
              <Select value={phpVersion} onChange={(event) => setPhpVersion(event.target.value)}>
                {["8.1", "8.2", "8.3", "8.4"].map((version) => (
                  <option key={version} value={version}>{version}</option>
                ))}
              </Select>
            </Field>
          ) : runtime === "node" || runtime === "python" ? (
            <Field label="Application port" hint="Nginx proxies to 127.0.0.1 on this port.">
              <Input type="number" min={1024} max={65535} value={appPort} onChange={(event) => setAppPort(event.target.value)} />
            </Field>
          ) : (
            <div className="hidden sm:block" />
          )}
        </div>
        {canAssignOwner && users.length ? (
          <Field label="Owner" hint="Leave empty to own this website yourself.">
            <Select value={ownerId} onChange={(event) => setOwnerId(event.target.value)}>
              <option value="">Me ({users.find((user) => user.role === "admin")?.username ?? "admin"})</option>
              {users.map((user) => (
                <option key={user.id} value={user.id}>{user.username} ({user.role})</option>
              ))}
            </Select>
          </Field>
        ) : null}
        <Alert tone="blue">DNS must point this domain at the server before HTTPS issuance can pass its checks.</Alert>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={busy}>Create website</Button>
        </div>
      </form>
    </Modal>
  );
}

function WebsiteDetail({
  site,
  me,
  onClose,
  onChanged,
  onDelete,
}: {
  site: Website;
  me: Me;
  onClose: () => void;
  onChanged: () => Promise<void>;
  onDelete: () => void;
}) {
  const [tab, setTab] = useState<"overview" | "config" | "logs">("overview");
  const [domainName, setDomainName] = useState("");
  const [envText, setEnvText] = useState(Object.entries(site.env_vars).map(([key, value]) => `${key}=${value}`).join("\n"));
  const [nginxExtra, setNginxExtra] = useState(site.nginx_extra);
  const [config, setConfig] = useState<{ nginx: string; php_pool: string | null; applies_to: string } | null>(null);
  const [logs, setLogs] = useState<string[]>([]);
  const [logKind, setLogKind] = useState<"error" | "access">("error");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();
  const confirm = useConfirm();

  const loadConfig = useCallback(async () => {
    try {
      setConfig(await api.get(`/websites/${site.id}/config`));
    } catch (err) {
      setError(errorMessage(err));
    }
  }, [site.id]);

  const loadLogs = useCallback(async () => {
    try {
      const data = await api.get<{ lines: string[] }>(`/websites/${site.id}/logs?kind=${logKind}&lines=300`);
      setLogs(data.lines);
      setError("");
    } catch (err) {
      setError(errorMessage(err));
    }
  }, [site.id, logKind]);

  useEffect(() => {
    if (tab === "config") void loadConfig();
    if (tab === "logs") void loadLogs();
  }, [tab, loadConfig, loadLogs]);

  async function addDomain(event: FormEvent) {
    event.preventDefault();
    if (!domainName.trim()) return;
    try {
      await api.post(`/websites/${site.id}/domains`, { name: domainName.trim(), kind: domainName.includes(".") ? "alias" : "subdomain" });
      setDomainName("");
      toast("Domain added to the website");
      await onChanged();
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  async function removeDomain(domainId: number, name: string) {
    if (!(await confirm({ title: `Remove ${name}?`, message: "The domain mapping is removed from Nginx. DNS records you control are untouched.", confirmLabel: "Remove domain", tone: "danger" }))) return;
    try {
      await api.del(`/websites/${site.id}/domains/${domainId}`);
      toast("Domain removed");
      await onChanged();
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  async function checkDns(domainId: number) {
    try {
      const result = await api.post<{ status: string; detail: string }>(`/domains/${domainId}/dns-check`);
      toast(result.detail, result.status === "ok" ? "success" : "info");
      await onChanged();
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  async function saveSettings() {
    setBusy(true);
    setError("");
    try {
      const envVars: Record<string, string> = {};
      for (const line of envText.split("\n")) {
        const trimmed = line.trim();
        if (!trimmed || trimmed.startsWith("#")) continue;
        const index = trimmed.indexOf("=");
        if (index < 1) throw new Error(`Invalid environment line: ${trimmed}`);
        envVars[trimmed.slice(0, index).trim()] = trimmed.slice(index + 1).trim();
      }
      await api.patch(`/websites/${site.id}`, { env_vars: envVars, nginx_extra: nginxExtra });
      toast("Website settings saved and configuration staged");
      await onChanged();
      if (tab === "config") await loadConfig();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function applyConfig() {
    const approved = await confirm({
      title: "Apply configuration to Nginx?",
      message: "The panel writes the site configuration, runs nginx -t and reloads only if validation succeeds. A backup of the previous file is kept.",
      confirmLabel: "Validate and apply",
    });
    if (!approved) return;
    try {
      await api.post(`/websites/${site.id}/apply`);
      toast("Nginx configuration validated and applied");
      await loadConfig();
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  return (
    <Modal open onClose={onClose} title={site.primary_domain} description={`${site.runtime} · ${site.document_root}`} size="xl">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <Tabs
          value={tab}
          onChange={setTab}
          tabs={[
            { id: "overview", label: "Overview" },
            { id: "config", label: "Configuration" },
            { id: "logs", label: "Logs" },
          ]}
        />
        <div className="flex items-center gap-2">
          <Badge tone={site.status === "active" ? "green" : "amber"}>{site.status}</Badge>
          {site.ssl_enabled ? <Badge tone="green">HTTPS</Badge> : <Badge tone="slate">HTTP only</Badge>}
        </div>
      </div>

      {error ? <Alert tone="red">{error}</Alert> : null}

      {tab === "overview" ? (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {[
              ["Owner", site.owner ?? "—"],
              ["System user", site.system_user ?? "not created"],
              ["Created", dateTime(site.created_at)],
              ["App", site.app_kind ?? "—"],
            ].map(([label, value]) => (
              <div key={label} className="rounded-lg border border-slate-200 p-3 dark:border-white/[0.07]">
                <p className="text-[10px] uppercase tracking-wide text-slate-500 dark:text-slate-400">{label}</p>
                <p className="mt-1 truncate text-xs font-medium text-slate-800 dark:text-slate-200">{value}</p>
              </div>
            ))}
          </div>

          <div className="rounded-xl border border-slate-200 p-4 dark:border-white/[0.07]">
            <div className="mb-3 flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Domains</h3>
              <span className="text-[11px] text-slate-500 dark:text-slate-400">Mappings only · authoritative DNS is not managed</span>
            </div>
            <div className="space-y-2">
              {site.domains.map((domain) => (
                <div key={domain.id} className="flex flex-wrap items-center gap-2 rounded-lg bg-slate-50 px-3 py-2 dark:bg-white/[0.03]">
                  <Globe size={14} className="text-slate-400" />
                  <span className="text-xs font-medium text-slate-800 dark:text-slate-200">{domain.name}</span>
                  <Badge tone="slate">{domain.kind}</Badge>
                  <Badge tone={domain.dns_status === "ok" ? "green" : domain.dns_status === "mismatch" ? "red" : "amber"}>{domain.dns_status}</Badge>
                  <div className="ml-auto flex items-center gap-1">
                    <Button size="sm" variant="ghost" onClick={() => void checkDns(domain.id)}>Check DNS</Button>
                    {domain.kind !== "primary" ? (
                      <button className="rounded-lg p-1.5 text-rose-500 hover:bg-rose-500/10" onClick={() => void removeDomain(domain.id, domain.name)} title="Remove domain">
                        <Trash2 size={14} />
                      </button>
                    ) : null}
                  </div>
                </div>
              ))}
            </div>
            <form onSubmit={addDomain} className="mt-3 flex gap-2">
              <Input value={domainName} onChange={(event) => setDomainName(event.target.value)} placeholder="shop.example.com" />
              <Button type="submit" variant="secondary">Add domain</Button>
            </form>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <div>
              <Field label="Environment variables" hint="Stored server-side and written to .env.panel in the site root.">
                <Textarea rows={6} value={envText} onChange={(event) => setEnvText(event.target.value)} placeholder="DATABASE_URL=...&#10;APP_ENV=production" className="mono" />
              </Field>
            </div>
            <div>
              <Field label="Custom Nginx directives" hint="Inserted inside the server block. include/load_module are rejected.">
                <Textarea rows={6} value={nginxExtra} onChange={(event) => setNginxExtra(event.target.value)} placeholder="add_header X-Robots-Tag noindex;" className="mono" />
              </Field>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex gap-2">
              <Button variant="secondary" onClick={() => void saveSettings()} loading={busy}>Save settings</Button>
              <Button variant="secondary" onClick={() => void applyConfig()}>
                <RefreshCw size={14} /> Apply to Nginx
              </Button>
            </div>
            <div className="flex gap-2">
              <Button variant="ghost" onClick={onDelete} className="text-rose-600 dark:text-rose-300">
                <Trash2 size={14} /> Delete website
              </Button>
            </div>
          </div>
          {me.user.role === "viewer" ? <Alert tone="amber">Viewer accounts can inspect this site but cannot modify it.</Alert> : null}
        </div>
      ) : tab === "config" ? (
        <div className="space-y-4">
          <Alert tone="blue">
            Staged at <span className="mono">{config?.applies_to ?? "the panel data directory"}</span>. Applying runs <span className="mono">nginx -t</span> and rolls back on failure.
          </Alert>
          {config ? (
            <>
              <div>
                <p className="label">Nginx server block</p>
                <CodeBlock>{config.nginx}</CodeBlock>
              </div>
              {config.php_pool ? (
                <div>
                  <p className="label">PHP-FPM pool (per-site isolation)</p>
                  <CodeBlock>{config.php_pool}</CodeBlock>
                </div>
              ) : null}
            </>
          ) : (
            <Spinner />
          )}
          <div className="flex justify-end">
            <Button onClick={() => void applyConfig()}>Validate and apply</Button>
          </div>
        </div>
      ) : (
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <Tabs value={logKind} onChange={setLogKind} tabs={[{ id: "error", label: "Error log" }, { id: "access", label: "Access log" }]} />
            <Button size="sm" variant="secondary" onClick={() => void loadLogs()}>
              <RefreshCw size={13} /> Refresh
            </Button>
          </div>
          {logs.length ? <CodeBlock>{logs.join("\n")}</CodeBlock> : <Alert tone="blue">No log lines yet. Logs appear here after the site receives traffic.</Alert>}
        </div>
      )}
    </Modal>
  );
}

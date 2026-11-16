import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { Globe, Plus, RefreshCw, Search, ShieldCheck, Trash2 } from "lucide-react";
import PageHeader from "../components/PageHeader";
import { Alert, Badge, Button, Field, Input, Modal, Select, Spinner, Table } from "../components/ui";
import { useConfirm, useToast } from "../components/feedback";
import { api, Domain, Website } from "../lib/api";
import { dateTime, errorMessage } from "../lib/format";

type DomainRow = Domain & { website: string };

export default function Domains() {
  const [domains, setDomains] = useState<DomainRow[]>([]);
  const [sites, setSites] = useState<Website[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [addOpen, setAddOpen] = useState(false);
  const [editing, setEditing] = useState<DomainRow | null>(null);
  const [checking, setChecking] = useState<number | null>(null);
  const [dnsResult, setDnsResult] = useState<{ domain: string; detail: string; status: string } | null>(null);
  const toast = useToast();
  const confirm = useConfirm();

  const load = useCallback(async () => {
    try {
      const [data, websiteData] = await Promise.all([api.get<DomainRow[]>("/domains"), api.get<Website[]>("/websites")]);
      setDomains(data);
      setSites(websiteData);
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

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return needle ? domains.filter((domain) => `${domain.name} ${domain.website} ${domain.kind}`.toLowerCase().includes(needle)) : domains;
  }, [domains, query]);

  async function check(domain: DomainRow) {
    setChecking(domain.id);
    setDnsResult(null);
    try {
      const result = await api.post<{ domain: string; detail: string; status: string }>(`/domains/${domain.id}/dns-check`);
      setDnsResult(result);
      toast(result.detail, result.status === "ok" ? "success" : "info");
      await load();
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setChecking(null);
    }
  }

  async function remove(domain: DomainRow) {
    if (!(await confirm({ title: `Remove ${domain.name}?`, message: "This removes the Nginx mapping only. Any DNS records remain untouched.", confirmLabel: "Remove mapping", tone: "danger" }))) return;
    try {
      await api.del(`/websites/${domain.website_id}/domains/${domain.id}`);
      toast("Domain mapping removed");
      await load();
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Domains"
        subtitle="Domain-to-website mappings rendered into Nginx. Authoritative DNS zones require a connected DNS provider and are not part of this release."
        actions={
          <>
            <Button variant="secondary" onClick={() => void load()}><RefreshCw size={14} /> Refresh</Button>
            <Button onClick={() => setAddOpen(true)} disabled={!sites.length}><Plus size={15} /> Add domain</Button>
          </>
        }
      />
      {error ? <Alert tone="red">{error}</Alert> : null}
      <Alert tone="blue" title="Mappings vs. authoritative DNS">
        VPS Panel manages which domains answer on a website and verifies public resolution against this server's IP.
        It does not host DNS zones; create A/AAAA/CNAME records at your DNS provider (Cloudflare, registrar, etc.).
      </Alert>

      {dnsResult ? (
        <Alert tone={dnsResult.status === "ok" ? "green" : dnsResult.status === "mismatch" ? "red" : "amber"} title={`DNS check · ${dnsResult.domain}`}>
          {dnsResult.detail}
        </Alert>
      ) : null}

      <div className="panel">
        <div className="panel-header gap-3">
          <div className="relative w-full max-w-xs">
            <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search domains…" className="pl-8" />
          </div>
          <span className="text-xs text-slate-500 dark:text-slate-400">{filtered.length} domains</span>
        </div>
        {loading ? (
          <Spinner />
        ) : filtered.length === 0 ? (
          <div className="px-6 py-12 text-center">
            <Globe className="mx-auto mb-2 text-slate-300 dark:text-slate-600" size={26} />
            <p className="text-sm font-medium text-slate-700 dark:text-slate-200">No domain mappings</p>
            <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">Add a website first, then attach additional domains or subdomains.</p>
          </div>
        ) : (
          <Table
            head={
              <tr>
                <th className="px-5 py-2.5 font-medium">Domain</th>
                <th className="px-3 py-2.5 font-medium">Website</th>
                <th className="px-3 py-2.5 font-medium">Type</th>
                <th className="px-3 py-2.5 font-medium">DNS</th>
                <th className="px-3 py-2.5 font-medium">Checked</th>
                <th className="px-5 py-2.5 text-right font-medium">Actions</th>
              </tr>
            }
          >
            {filtered.map((domain) => (
              <tr key={domain.id} className="hover:bg-slate-50/80 dark:hover:bg-white/[0.02]">
                <td className="px-5 py-3">
                  <p className="text-sm font-medium text-slate-900 dark:text-white">{domain.name}</p>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">{domain.redirect_www ? "www alias" : "no www alias"} · {domain.force_https ? "HTTPS redirect" : "HTTPS optional"}</p>
                </td>
                <td className="px-3 py-3 text-xs text-slate-600 dark:text-slate-300">{domain.website}</td>
                <td className="px-3 py-3"><Badge tone={domain.kind === "primary" ? "blue" : "slate"}>{domain.kind}</Badge></td>
                <td className="px-3 py-3">
                  <Badge tone={domain.dns_status === "ok" ? "green" : domain.dns_status === "mismatch" ? "red" : "amber"}>{domain.dns_status}</Badge>
                </td>
                <td className="px-3 py-3 text-[11px] text-slate-500 dark:text-slate-400">{domain.last_checked_at ? dateTime(domain.last_checked_at) : "never"}</td>
                <td className="px-5 py-3">
                  <div className="flex items-center justify-end gap-1">
                    <Button size="sm" variant="ghost" loading={checking === domain.id} onClick={() => void check(domain)}>Check</Button>
                    <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" title="Edit redirects" onClick={() => setEditing(domain)}>
                      <ShieldCheck size={15} />
                    </button>
                    {domain.kind !== "primary" ? (
                      <button className="rounded-lg p-1.5 text-rose-500 hover:bg-rose-500/10" title="Remove" onClick={() => void remove(domain)}>
                        <Trash2 size={15} />
                      </button>
                    ) : null}
                  </div>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </div>

      <AddDomainModal open={addOpen} onClose={() => setAddOpen(false)} sites={sites} onAdded={async () => { setAddOpen(false); await load(); }} />
      {editing ? (
        <EditDomainModal
          domain={editing}
          onClose={() => setEditing(null)}
          onSaved={async () => { setEditing(null); await load(); }}
        />
      ) : null}
    </div>
  );
}

function AddDomainModal({ open, onClose, sites, onAdded }: { open: boolean; onClose: () => void; sites: Website[]; onAdded: () => Promise<void> }) {
  const [siteId, setSiteId] = useState(String(sites[0]?.id ?? ""));
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.post(`/websites/${siteId}/domains`, { name: name.trim(), kind: name.split(".").length > 2 ? "subdomain" : "alias" });
      toast("Domain mapped; configuration staged");
      setName("");
      await onAdded();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open={open} onClose={onClose} title="Attach a domain" description="The domain must be added to the website's Nginx server block and point at this server." size="sm">
      <form onSubmit={submit} className="space-y-4">
        {error ? <Alert tone="red">{error}</Alert> : null}
        <Field label="Website">
          <Select value={siteId} onChange={(event) => setSiteId(event.target.value)}>
            {sites.map((site) => <option key={site.id} value={site.id}>{site.primary_domain}</option>)}
          </Select>
        </Field>
        <Field label="Domain or subdomain">
          <Input value={name} onChange={(event) => setName(event.target.value)} placeholder="shop.example.com" required />
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={busy}>Attach domain</Button>
        </div>
      </form>
    </Modal>
  );
}

function EditDomainModal({ domain, onClose, onSaved }: { domain: DomainRow; onClose: () => void; onSaved: () => Promise<void> }) {
  const [redirectWww, setRedirectWww] = useState(domain.redirect_www);
  const [forceHttps, setForceHttps] = useState(domain.force_https);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();

  async function save() {
    setBusy(true);
    setError("");
    try {
      await api.patch(`/domains/${domain.id}`, { redirect_www: redirectWww, force_https: forceHttps });
      toast("Redirect settings saved; configuration staged");
      await onSaved();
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
      title={`Redirects · ${domain.name}`}
      description="These settings change the generated Nginx configuration. Apply it from the website page."
      size="sm"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button onClick={() => void save()} loading={busy}>Save</Button>
        </>
      }
    >
      <div className="space-y-3">
        {error ? <Alert tone="red">{error}</Alert> : null}
        <label className="flex items-center justify-between gap-3 rounded-lg border border-slate-200 px-3 py-2.5 text-sm dark:border-white/[0.07]">
          <span>Include the www alias and redirect it to the apex domain</span>
          <input type="checkbox" checked={redirectWww} onChange={(event) => setRedirectWww(event.target.checked)} className="h-4 w-4 accent-brand-600" />
        </label>
        <label className="flex items-center justify-between gap-3 rounded-lg border border-slate-200 px-3 py-2.5 text-sm dark:border-white/[0.07]">
          <span>Force HTTP → HTTPS once a certificate is installed</span>
          <input type="checkbox" checked={forceHttps} onChange={(event) => setForceHttps(event.target.checked)} className="h-4 w-4 accent-brand-600" />
        </label>
      </div>
    </Modal>
  );
}

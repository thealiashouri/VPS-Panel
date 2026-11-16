import { ChangeEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Archive,
  ChevronRight,
  Download,
  File as FileIcon,
  FileText,
  Folder,
  FolderPlus,
  Lock,
  Pencil,
  RefreshCw,
  Search,
  Trash2,
  Upload,
} from "lucide-react";
import PageHeader from "../components/PageHeader";
import { Alert, Badge, Button, CodeBlock, Field, Input, Modal, Select, Spinner, Table, Textarea } from "../components/ui";
import { useConfirm, useToast } from "../components/feedback";
import { api, FileEntry, FileListing, Website } from "../lib/api";
import { bytes, dateTime, errorMessage, percent } from "../lib/format";

export default function Files() {
  const [params, setParams] = useSearchParams();
  const sites = useSites();
  const [listing, setListing] = useState<FileListing | null>(null);
  const [path, setPath] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [searchResults, setSearchResults] = useState<FileEntry[] | null>(null);
  const [newFolder, setNewFolder] = useState(false);
  const [renameTarget, setRenameTarget] = useState<FileEntry | null>(null);
  const [chmodTarget, setChmodTarget] = useState<FileEntry | null>(null);
  const [editTarget, setEditTarget] = useState<FileEntry | null>(null);
  const [editContent, setEditContent] = useState("");
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const toast = useToast();
  const confirm = useConfirm();

  const siteId = Number(params.get("site") ?? sites[0]?.id ?? 0);
  const site = sites.find((item) => item.id === siteId);

  const load = useCallback(async () => {
    if (!siteId) return;
    setLoading(true);
    setError("");
    try {
      setListing(await api.get<FileListing>(`/websites/${siteId}/files?path=${encodeURIComponent(path)}`));
    } catch (err) {
      setError(errorMessage(err));
      setListing(null);
    } finally {
      setLoading(false);
    }
  }, [siteId, path]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!params.get("site") && sites.length) setParams({ site: String(sites[0].id) }, { replace: true });
  }, [sites, params, setParams]);

  const breadcrumbs = useMemo(() => {
    const parts = path ? path.split("/").filter(Boolean) : [];
    return parts.map((part, index) => ({ label: part, path: parts.slice(0, index + 1).join("/") }));
  }, [path]);

  async function run(action: () => Promise<unknown>, message: string) {
    setBusy(true);
    try {
      await action();
      toast(message);
      setSearchResults(null);
      await load();
      return true;
    } catch (err) {
      toast(errorMessage(err), "error");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function search() {
    if (query.trim().length < 2) {
      toast("Enter at least two characters", "error");
      return;
    }
    try {
      setSearchResults(await api.get<FileEntry[]>(`/websites/${siteId}/files/search?q=${encodeURIComponent(query.trim())}`));
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? []);
    event.target.value = "";
    if (!files.length || !siteId) return;
    setUploading(true);
    try {
      for (const file of files) {
        const form = new FormData();
        form.append("file", file);
        form.append("path", path);
        form.append("overwrite", "false");
        await api.upload(`/websites/${siteId}/files/upload`, form);
      }
      toast(`${files.length} file${files.length === 1 ? "" : "s"} uploaded`);
      await load();
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setUploading(false);
    }
  }

  async function openEditor(entry: FileEntry) {
    try {
      const data = await api.get<{ content: string }>(`/websites/${siteId}/files/read?path=${encodeURIComponent(entry.path)}`);
      setEditContent(data.content);
      setEditTarget(entry);
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  async function saveFile() {
    if (!editTarget) return;
    const ok = await run(
      () => api.put(`/websites/${siteId}/files/content`, { path: editTarget.path, content: editContent }),
      "File saved",
    );
    if (ok) setEditTarget(null);
  }

  async function removeEntry(entry: FileEntry) {
    if (!(await confirm({ title: `Delete ${entry.name}?`, message: entry.is_dir ? "The directory and everything inside it will be permanently removed." : "The file will be permanently removed.", confirmLabel: "Delete", tone: "danger" }))) return;
    await run(() => api.post(`/websites/${siteId}/files/delete`, { path: entry.path, recursive: entry.is_dir }), "Deleted");
  }

  async function download(entry: FileEntry) {
    try {
      await api.download(`/websites/${siteId}/files/download?path=${encodeURIComponent(entry.path)}`, entry.name);
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  async function archiveEntry(entry: FileEntry) {
    const destination = `${entry.path.replace(/\/$/, "")}.zip`;
    await run(() => api.post(`/websites/${siteId}/files/zip`, { paths: [entry.path], destination }), "ZIP archive created");
  }

  async function extractEntry(entry: FileEntry) {
    await run(() => api.post(`/websites/${siteId}/files/extract`, { archive: entry.path, destination: path }), "Archive extracted");
  }

  const entries = searchResults ?? listing?.entries ?? [];
  const usagePercent = listing ? (listing.usage.disk_total - listing.usage.disk_free) / Math.max(1, listing.usage.disk_total) * 100 : 0;

  return (
    <div className="space-y-4">
      <PageHeader
        title="File Manager"
        subtitle="Every path is resolved and jailed server-side to the selected website document root. Symlinks that escape the jail are rejected."
        actions={
          <>
            <Select
              value={String(siteId || "")}
              onChange={(event) => {
                setPath("");
                setSearchResults(null);
                setParams({ site: event.target.value });
              }}
              className="w-56"
            >
              {sites.length === 0 ? <option value="">No websites</option> : null}
              {sites.map((item) => (
                <option key={item.id} value={item.id}>{item.primary_domain}</option>
              ))}
            </Select>
            <Button variant="secondary" onClick={() => void load()}><RefreshCw size={14} /> Refresh</Button>
            <Button variant="secondary" onClick={() => setNewFolder(true)} disabled={!siteId}><FolderPlus size={14} /> Folder</Button>
            <Button onClick={() => fileInput.current?.click()} loading={uploading} disabled={!siteId}><Upload size={14} /> Upload</Button>
            <input ref={fileInput} type="file" multiple className="hidden" onChange={(event) => void upload(event)} />
          </>
        }
      />

      {error ? <Alert tone="red">{error}</Alert> : null}
      {!siteId ? <Alert tone="amber">Create a website first; the file manager is scoped to website document roots.</Alert> : null}

      {site ? (
        <div className="panel">
          <div className="panel-header flex-wrap gap-2">
            <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1 text-xs">
              <button className="rounded px-1.5 py-1 font-medium text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-white/5" onClick={() => { setPath(""); setSearchResults(null); }}>
                {site.primary_domain}
              </button>
              {breadcrumbs.map((crumb) => (
                <span key={crumb.path} className="flex items-center gap-1">
                  <ChevronRight size={12} className="text-slate-400" />
                  <button className="rounded px-1.5 py-1 text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-white/5" onClick={() => { setPath(crumb.path); setSearchResults(null); }}>
                    {crumb.label}
                  </button>
                </span>
              ))}
            </div>
            <div className="flex items-center gap-2">
              <div className="relative">
                <Search size={14} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
                <Input
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  onKeyDown={(event) => { if (event.key === "Enter") void search(); }}
                  placeholder="Search files…"
                  className="w-44 py-1.5 pl-8 text-xs"
                />
              </div>
              {searchResults ? (
                <Button size="sm" variant="ghost" onClick={() => setSearchResults(null)}>Clear</Button>
              ) : null}
            </div>
          </div>

          {listing ? (
            <div className="flex flex-wrap items-center gap-4 border-b border-slate-200 px-5 py-2 text-[11px] text-slate-500 dark:border-white/[0.07] dark:text-slate-400">
              <span>{listing.usage.files} files · {bytes(listing.usage.bytes)} in this tree</span>
              <span className="flex items-center gap-2">
                disk {percent(usagePercent)}
                <span className="h-1.5 w-24 overflow-hidden rounded-full bg-slate-200 dark:bg-white/10">
                  <span className="block h-full bg-brand-500" style={{ width: `${Math.min(100, usagePercent)}%` }} />
                </span>
                {bytes(listing.usage.disk_free)} free
              </span>
              {searchResults ? <Badge tone="amber">search results for “{query}”</Badge> : null}
            </div>
          ) : null}

          {loading ? (
            <Spinner />
          ) : entries.length === 0 ? (
            <div className="px-6 py-12 text-center">
              <Folder className="mx-auto mb-2 text-slate-300 dark:text-slate-600" size={26} />
              <p className="text-sm font-medium text-slate-700 dark:text-slate-200">This directory is empty</p>
              <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">Upload files or install an application to populate it.</p>
            </div>
          ) : (
            <Table
              head={
                <tr>
                  <th className="px-5 py-2.5 font-medium">Name</th>
                  <th className="px-3 py-2.5 font-medium">Size</th>
                  <th className="px-3 py-2.5 font-medium">Modified</th>
                  <th className="px-3 py-2.5 font-medium">Mode</th>
                  <th className="px-5 py-2.5 text-right font-medium">Actions</th>
                </tr>
              }
            >
              {listing && !searchResults && path ? (
                <tr className="hover:bg-slate-50/80 dark:hover:bg-white/[0.02]">
                  <td colSpan={5} className="px-5 py-2.5">
                    <button className="flex items-center gap-2 text-xs text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200" onClick={() => setPath(listing.parent ?? "")}>
                      <Folder size={15} className="text-slate-400" /> ..
                    </button>
                  </td>
                </tr>
              ) : null}
              {entries.map((entry) => (
                <tr key={entry.path} className="hover:bg-slate-50/80 dark:hover:bg-white/[0.02]">
                  <td className="px-5 py-2.5">
                    <button
                      className="flex items-center gap-2 text-left"
                      onClick={() => {
                        if (entry.is_dir) {
                          setPath(entry.path);
                          setSearchResults(null);
                        } else if (/\.(txt|md|json|js|ts|tsx|css|html|php|py|env|yml|yaml|conf|sql|xml|log|sh)$/i.test(entry.name)) {
                          void openEditor(entry);
                        }
                      }}
                    >
                      {entry.is_dir ? <Folder size={16} className="text-brand-500" /> : <FileIcon size={16} className="text-slate-400" />}
                      <span className="text-xs font-medium text-slate-800 dark:text-slate-200">{entry.name}</span>
                      {entry.is_link ? <Badge tone="amber">link</Badge> : null}
                    </button>
                  </td>
                  <td className="px-3 py-2.5 text-xs text-slate-500 dark:text-slate-400">{entry.is_dir ? "—" : bytes(entry.size)}</td>
                  <td className="px-3 py-2.5 text-[11px] text-slate-500 dark:text-slate-400">{dateTime(entry.modified)}</td>
                  <td className="px-3 py-2.5"><span className="mono text-[11px] text-slate-500 dark:text-slate-400">{entry.permissions}</span></td>
                  <td className="px-5 py-2.5">
                    <div className="flex items-center justify-end gap-1">
                      {!entry.is_dir ? (
                        <>
                          <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" title="Edit" onClick={() => void openEditor(entry)}><FileText size={14} /></button>
                          <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" title="Download" onClick={() => void download(entry)}><Download size={14} /></button>
                        </>
                      ) : null}
                      {/\.(zip|tar|gz|tgz)$/i.test(entry.name) ? (
                        <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" title="Extract here" onClick={() => void extractEntry(entry)}><Archive size={14} /></button>
                      ) : (
                        <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" title="Create ZIP" onClick={() => void archiveEntry(entry)}><Archive size={14} /></button>
                      )}
                      <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" title="Rename" onClick={() => setRenameTarget(entry)}><Pencil size={14} /></button>
                      <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" title="Permissions" onClick={() => setChmodTarget(entry)}><Lock size={14} /></button>
                      <button className="rounded-lg p-1.5 text-rose-500 hover:bg-rose-500/10" title="Delete" onClick={() => void removeEntry(entry)}><Trash2 size={14} /></button>
                    </div>
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </div>
      ) : null}

      <NewFolderModal open={newFolder} onClose={() => setNewFolder(false)} onCreate={async (name) => {
        const ok = await run(() => api.post(`/websites/${siteId}/files/mkdir`, { path: path ? `${path}/${name}` : name }), "Directory created");
        if (ok) setNewFolder(false);
      }} />

      {renameTarget ? (
        <NameModal
          title={`Rename ${renameTarget.name}`}
          label="New name"
          initial={renameTarget.name}
          onClose={() => setRenameTarget(null)}
          onSubmit={async (name) => {
            const ok = await run(() => api.post(`/websites/${siteId}/files/rename`, { path: renameTarget.path, name }), "Renamed");
            if (ok) setRenameTarget(null);
          }}
        />
      ) : null}

      {chmodTarget ? (
        <ChmodModal
          entry={chmodTarget}
          busy={busy}
          onClose={() => setChmodTarget(null)}
          onSubmit={async (mode, recursive) => {
            const ok = await run(() => api.post(`/websites/${siteId}/files/chmod`, { path: chmodTarget.path, mode, recursive }), "Permissions updated");
            if (ok) setChmodTarget(null);
          }}
        />
      ) : null}

      <Modal
        open={Boolean(editTarget)}
        onClose={() => setEditTarget(null)}
        title={editTarget ? `Edit ${editTarget.name}` : "Edit file"}
        description={editTarget?.path}
        size="xl"
        footer={
          <>
            <Button variant="secondary" onClick={() => setEditTarget(null)}>Cancel</Button>
            <Button onClick={() => void saveFile()} loading={busy}>Save file</Button>
          </>
        }
      >
        <Textarea rows={22} value={editContent} onChange={(event) => setEditContent(event.target.value)} className="mono" spellCheck={false} />
      </Modal>

      <div className="panel p-4 text-[11px] leading-relaxed text-slate-500 dark:text-slate-400">
        <p className="mb-1 text-xs font-semibold text-slate-700 dark:text-slate-200">Path security</p>
        <p>
          Requests are rejected for absolute paths, <span className="mono">..</span> segments, symlinks resolving outside the root, and
          archive entries that would escape the target (zip-slip). Uploads stream with a hard size limit of 512 MB per file by default.
        </p>
      </div>
    </div>
  );
}

function useSites() {
  const [sites, setSites] = useState<Website[]>([]);
  useEffect(() => {
    api.get<Website[]>("/websites").then(setSites).catch(() => undefined);
  }, []);
  return sites;
}

function NewFolderModal({ open, onClose, onCreate }: { open: boolean; onClose: () => void; onCreate: (name: string) => Promise<void> }) {
  const [name, setName] = useState("");
  return (
    <Modal
      open={open}
      onClose={onClose}
      title="New directory"
      size="sm"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button
            disabled={!name.trim()}
            onClick={async () => {
              await onCreate(name.trim());
              setName("");
            }}
          >
            Create
          </Button>
        </>
      }
    >
      <Field label="Directory name">
        <Input value={name} onChange={(event) => setName(event.target.value)} placeholder="uploads" autoFocus />
      </Field>
    </Modal>
  );
}

function NameModal({ title, label, initial, onSubmit, onClose }: { title: string; label: string; initial: string; onSubmit: (value: string) => Promise<void>; onClose: () => void }) {
  const [value, setValue] = useState(initial);
  return (
    <Modal
      open
      onClose={onClose}
      title={title}
      size="sm"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button disabled={!value.trim() || value === initial} onClick={() => void onSubmit(value.trim())}>Save</Button>
        </>
      }
    >
      <Field label={label}>
        <Input value={value} onChange={(event) => setValue(event.target.value)} autoFocus />
      </Field>
    </Modal>
  );
}

function ChmodModal({ entry, busy, onClose, onSubmit }: { entry: FileEntry; busy: boolean; onClose: () => void; onSubmit: (mode: string, recursive: boolean) => Promise<void> }) {
  const [mode, setMode] = useState(entry.permissions.replace(/^0+/, "") || "644");
  const [recursive, setRecursive] = useState(false);
  return (
    <Modal
      open
      onClose={onClose}
      title={`Permissions · ${entry.name}`}
      description="Only 000–777 bits are allowed. setuid, setgid and sticky bits are rejected."
      size="sm"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button loading={busy} onClick={() => void onSubmit(mode, recursive)}>Apply</Button>
        </>
      }
    >
      <div className="space-y-3">
        <Field label="Octal mode">
          <Input value={mode} onChange={(event) => setMode(event.target.value.replace(/[^0-7]/g, "").slice(0, 4))} className="mono" />
        </Field>
        {entry.is_dir ? (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={recursive} onChange={(event) => setRecursive(event.target.checked)} className="h-4 w-4 accent-brand-600" />
            Apply recursively
          </label>
        ) : null}
        <CodeBlock>chmod {mode} {entry.path}</CodeBlock>
      </div>
    </Modal>
  );
}

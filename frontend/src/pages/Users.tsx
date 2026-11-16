import { FormEvent, useCallback, useEffect, useState } from "react";
import { KeyRound, Plus, RefreshCw, UserX } from "lucide-react";
import PageHeader from "../components/PageHeader";
import { Alert, Badge, Button, Field, Input, Modal, Select, Spinner, Table } from "../components/ui";
import { useConfirm, useToast } from "../components/feedback";
import { api, Me, Role, User } from "../lib/api";
import { dateTime, errorMessage } from "../lib/format";

export default function Users({ me }: { me: Me }) {
  const [users, setUsers] = useState<User[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [resetTarget, setResetTarget] = useState<User | null>(null);
  const toast = useToast();
  const confirm = useConfirm();
  const isAdmin = me.user.role === "admin";

  const load = useCallback(async () => {
    if (!isAdmin) {
      setLoading(false);
      return;
    }
    try {
      setUsers(await api.get<User[]>("/users"));
      setError("");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [isAdmin]);

  useEffect(() => {
    void load();
  }, [load]);

  async function update(user: User, changes: { role?: Role; is_active?: boolean }) {
    try {
      await api.patch(`/users/${user.id}`, changes);
      toast("User updated");
      await load();
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  async function remove(user: User) {
    if (!(await confirm({ title: `Delete ${user.username}?`, message: "The account and its sessions are removed. Websites they own become unassigned.", confirmLabel: "Delete account", tone: "danger" }))) return;
    try {
      await api.del(`/users/${user.id}`);
      toast("User deleted");
      await load();
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  if (!isAdmin) {
    return (
      <div className="space-y-4">
        <PageHeader title="Users" subtitle="Account administration is restricted to administrators." />
        <Alert tone="amber">Your role ({me.user.role}) cannot view or manage panel accounts.</Alert>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Users"
        subtitle="Role-based access control: administrators manage the server, operators manage hosting, users own websites, viewers are read-only."
        actions={
          <>
            <Button variant="secondary" onClick={() => void load()}><RefreshCw size={14} /> Refresh</Button>
            <Button onClick={() => setCreateOpen(true)}><Plus size={15} /> Add user</Button>
          </>
        }
      />
      {error ? <Alert tone="red">{error}</Alert> : null}

      <div className="panel">
        <div className="panel-header"><h3 className="text-sm font-semibold text-slate-900 dark:text-white">Panel accounts</h3><span className="text-xs text-slate-500 dark:text-slate-400">{users.length}</span></div>
        {loading ? (
          <Spinner />
        ) : (
          <Table
            head={
              <tr>
                <th className="px-5 py-2.5 font-medium">User</th>
                <th className="px-3 py-2.5 font-medium">Role</th>
                <th className="px-3 py-2.5 font-medium">MFA</th>
                <th className="px-3 py-2.5 font-medium">Websites</th>
                <th className="px-3 py-2.5 font-medium">Last login</th>
                <th className="px-3 py-2.5 font-medium">Status</th>
                <th className="px-5 py-2.5 text-right font-medium">Actions</th>
              </tr>
            }
          >
            {users.map((user) => (
              <tr key={user.id} className="hover:bg-slate-50/80 dark:hover:bg-white/[0.02]">
                <td className="px-5 py-3">
                  <p className="text-sm font-medium text-slate-900 dark:text-white">{user.username} {user.id === me.user.id ? <Badge tone="blue">you</Badge> : null}</p>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">{user.email}</p>
                </td>
                <td className="px-3 py-3">
                  <Select
                    value={user.role}
                    onChange={(event) => void update(user, { role: event.target.value as Role })}
                    className="w-28 py-1 text-xs"
                    disabled={user.id === me.user.id}
                  >
                    {["admin", "operator", "user", "viewer"].map((role) => <option key={role} value={role}>{role}</option>)}
                  </Select>
                </td>
                <td className="px-3 py-3"><Badge tone={user.totp_enabled ? "green" : "slate"}>{user.totp_enabled ? "on" : "off"}</Badge></td>
                <td className="px-3 py-3 text-xs text-slate-500 dark:text-slate-400">{user.websites ?? 0}</td>
                <td className="px-3 py-3 text-[11px] text-slate-500 dark:text-slate-400">{user.last_login_at ? dateTime(user.last_login_at) : "never"}</td>
                <td className="px-3 py-3">
                  <button
                    className="rounded-full"
                    onClick={() => void update(user, { is_active: !user.is_active })}
                    title={user.is_active ? "Deactivate" : "Activate"}
                    disabled={user.id === me.user.id}
                  >
                    <Badge tone={user.is_active ? "green" : "red"}>{user.is_active ? "active" : "disabled"}</Badge>
                  </button>
                </td>
                <td className="px-5 py-3">
                  <div className="flex items-center justify-end gap-1">
                    <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" title="Reset password" onClick={() => setResetTarget(user)}><KeyRound size={15} /></button>
                    <button className="rounded-lg p-1.5 text-rose-500 hover:bg-rose-500/10" title="Delete" disabled={user.id === me.user.id} onClick={() => void remove(user)}><UserX size={15} /></button>
                  </div>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </div>

      <CreateUserModal open={createOpen} onClose={() => setCreateOpen(false)} onCreated={async () => { setCreateOpen(false); await load(); }} />
      {resetTarget ? (
        <ResetPasswordModal user={resetTarget} onClose={() => setResetTarget(null)} onDone={async () => { setResetTarget(null); await load(); }} />
      ) : null}
    </div>
  );
}

function CreateUserModal({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: () => Promise<void> }) {
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<Role>("user");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.post("/users", { username, email, password, role });
      toast("User created");
      setUsername("");
      setEmail("");
      setPassword("");
      await onCreated();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open={open} onClose={onClose} title="Add panel user" description="Passwords must be at least 12 characters and combine three character classes." size="md">
      <form onSubmit={submit} className="space-y-4">
        {error ? <Alert tone="red">{error}</Alert> : null}
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Username"><Input value={username} onChange={(event) => setUsername(event.target.value)} required minLength={3} /></Field>
          <Field label="Email"><Input type="email" value={email} onChange={(event) => setEmail(event.target.value)} required /></Field>
        </div>
        <Field label="Role">
          <Select value={role} onChange={(event) => setRole(event.target.value as Role)}>
            <option value="admin">Administrator — full server control</option>
            <option value="operator">Operator — hosting + monitoring</option>
            <option value="user">User — own websites only</option>
            <option value="viewer">Viewer — read-only</option>
          </Select>
        </Field>
        <Field label="Initial password"><Input type="password" value={password} onChange={(event) => setPassword(event.target.value)} required minLength={12} autoComplete="new-password" /></Field>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={busy}>Create user</Button>
        </div>
      </form>
    </Modal>
  );
}

function ResetPasswordModal({ user, onClose, onDone }: { user: User; onClose: () => void; onDone: () => Promise<void> }) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.post(`/users/${user.id}/password`, { new_password: password });
      toast("Password reset; other sessions were revoked");
      await onDone();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open onClose={onClose} title={`Reset password · ${user.username}`} description="All other sessions for this account are signed out." size="sm">
      <form onSubmit={submit} className="space-y-4">
        {error ? <Alert tone="red">{error}</Alert> : null}
        <Field label="New password"><Input type="password" value={password} onChange={(event) => setPassword(event.target.value)} required minLength={12} autoComplete="new-password" /></Field>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={busy}>Reset password</Button>
        </div>
      </form>
    </Modal>
  );
}

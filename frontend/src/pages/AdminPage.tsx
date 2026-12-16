import React, { useEffect, useState } from "react";
import { UserPlus } from "lucide-react";
import { apiRequest } from "../api/client";
import { useAuth } from "../context/AuthContext";

const ROLES = [
  "Super Admin",
  "Workforce Manager",
  "Service Desk Manager",
  "Team Lead",
  "Agent",
];

export const AdminPage: React.FC = () => {
  const { hasRole } = useAuth();
  const isSuperAdmin = hasRole(["Super Admin"]);

  const [users, setUsers] = useState<any[]>([]);
  const [logs, setLogs] = useState<any[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({
    username: "",
    email: "",
    full_name: "",
    password: "",
    role: "Team Lead",
  });

  const loadAll = async () => {
    try {
      const [u, l] = await Promise.all([
        apiRequest<any[]>("/auth/users"),
        apiRequest<any[]>("/auth/audit-logs?limit=50"),
      ]);
      setUsers(u);
      setLogs(l);
    } catch (err: any) {
      setError(err.message);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/auth/users", {
        method: "POST",
        body: JSON.stringify(form),
      });
      setForm({ username: "", email: "", full_name: "", password: "", role: "Team Lead" });
      loadAll();
    } catch (err: any) {
      setError(err.message);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900 dark:text-white">
          RBAC Users & System Audit Logs
        </h1>
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Manage enterprise access control roles and inspect roster/configuration audit trail
        </p>
      </div>

      {error && (
        <div className="rounded-lg border border-red-300 bg-red-50 dark:bg-red-950/40 px-4 py-2 text-xs text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      {isSuperAdmin && (
        <form
          onSubmit={handleCreateUser}
          className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-3"
        >
          <div className="text-sm font-semibold flex items-center gap-2">
            <UserPlus className="h-4 w-4 text-blue-600" />
            <span>Provision New RBAC User</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-5 gap-2.5 text-xs">
            <input required placeholder="Username" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5" />
            <input required placeholder="Full Name" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5" />
            <input required type="email" placeholder="Email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5" />
            <input required type="password" placeholder="Password (min 6)" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5" />
            <div className="flex gap-2">
              <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })} className="flex-1 rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1.5">
                {ROLES.map((r) => <option key={r} value={r}>{r}</option>)}
              </select>
              <button type="submit" className="rounded bg-blue-600 text-white px-3 py-1.5 font-semibold">Add</button>
            </div>
          </div>
        </form>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden">
          <div className="border-b border-slate-200 dark:border-slate-800 px-4 py-3 text-sm font-semibold">
            Registered Accounts ({users.length})
          </div>
          <table className="w-full text-xs">
            <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500 uppercase">
              <tr>
                <th className="px-4 py-2 text-left">Username</th>
                <th className="px-4 py-2 text-left">Name</th>
                <th className="px-4 py-2 text-left">Role</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {users.map((u) => (
                <tr key={u.id}>
                  <td className="px-4 py-2.5 font-mono font-semibold">{u.username}</td>
                  <td className="px-4 py-2.5">{u.full_name}</td>
                  <td className="px-4 py-2.5">
                    <span className="rounded bg-blue-50 dark:bg-blue-950/60 px-2 py-0.5 text-[11px] font-medium text-blue-700 dark:text-blue-300">
                      {u.role}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden">
          <div className="border-b border-slate-200 dark:border-slate-800 px-4 py-3 text-sm font-semibold">
            Recent Audit Trail
          </div>
          <div className="max-h-96 overflow-y-auto divide-y divide-slate-200 dark:divide-slate-800 text-xs">
            {logs.map((l) => (
              <div key={l.id} className="px-4 py-2.5 flex items-start justify-between gap-3">
                <div>
                  <div className="font-semibold text-slate-800 dark:text-slate-100">
                    {l.action} <span className="font-normal text-slate-400">({l.entity_type})</span>
                  </div>
                  <div className="text-[11px] text-slate-500">
                    Actor: {l.username || "system"} • {JSON.stringify(l.details)}
                  </div>
                </div>
                <div className="text-[10px] text-slate-400 whitespace-nowrap">
                  {new Date(l.created_at).toLocaleString()}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};

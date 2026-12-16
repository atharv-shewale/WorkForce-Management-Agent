import React, { useEffect, useState } from "react";
import { CalendarPlus, Edit2, Plus, Search, Trash2, Upload, X } from "lucide-react";
import { apiRequest } from "../api/client";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { useAuth } from "../context/AuthContext";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export const EmployeesPage: React.FC = () => {
  const { hasRole } = useAuth();
  const canManage = hasRole(["Super Admin", "Workforce Manager", "Service Desk Manager", "Team Lead"]);

  const [tab, setTab] = useState<"directory" | "leaves">("directory");
  const [employees, setEmployees] = useState<any[]>([]);
  const [leaves, setLeaves] = useState<any[]>([]);
  const [skills, setSkills] = useState<any[]>([]);
  const [shifts, setShifts] = useState<any[]>([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<any>(null);
  const [leaveModalOpen, setLeaveModalOpen] = useState(false);
  const [bulkModalOpen, setBulkModalOpen] = useState(false);
  const [bulkCsvText, setBulkCsvText] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);

  const [form, setForm] = useState<any>({
    employee_code: "",
    full_name: "",
    designation: "Service Desk Analyst",
    email: "",
    contact_number: "",
    joining_date: new Date().toISOString().slice(0, 10),
    employment_status: "Active",
    assigned_shift_id: "",
    weekly_off_preferences: [5, 6],
    max_working_hours: 40,
    shift_eligibility: ["M", "E", "N"],
    leave_status: "Available",
    skill_ids: [],
  });

  const [leaveForm, setLeaveForm] = useState({
    employee_id: "",
    start_date: new Date().toISOString().slice(0, 10),
    end_date: new Date().toISOString().slice(0, 10),
    leave_type: "Annual Leave",
    status: "approved",
    reason: "",
  });

  const loadData = async () => {
    try {
      const q = new URLSearchParams();
      if (search) q.set("search", search);
      if (statusFilter) q.set("status_filter", statusFilter);
      const [emps, lvs, cfg] = await Promise.all([
        apiRequest<any[]>(`/employees?${q.toString()}`),
        apiRequest<any[]>("/employees/leaves/list"),
        apiRequest<any>("/config/all"),
      ]);
      setEmployees(emps);
      setLeaves(lvs);
      setSkills(cfg.skills || []);
      setShifts(cfg.shifts || []);
    } catch (err: any) {
      setError(err.message);
    }
  };

  useEffect(() => {
    loadData();
  }, [search, statusFilter]);

  const openCreate = () => {
    setEditing(null);
    setForm({
      employee_code: `M${String(employees.length + 1).padStart(3, "0")}`,
      full_name: "",
      designation: "Service Desk Analyst",
      email: "",
      contact_number: "+1-555-0199",
      joining_date: new Date().toISOString().slice(0, 10),
      employment_status: "Active",
      assigned_shift_id: shifts[0]?.id ?? "",
      weekly_off_preferences: [5, 6],
      max_working_hours: 40,
      shift_eligibility: ["M", "E", "N"],
      leave_status: "Available",
      skill_ids: skills.slice(0, 3).map((s) => s.id),
    });
    setModalOpen(true);
  };

  const openEdit = (emp: any) => {
    setEditing(emp);
    setForm({
      employee_code: emp.employee_code,
      full_name: emp.full_name,
      designation: emp.designation,
      email: emp.email,
      contact_number: emp.contact_number,
      joining_date: emp.joining_date,
      employment_status: emp.employment_status,
      assigned_shift_id: emp.assigned_shift_id || "",
      weekly_off_preferences: emp.weekly_off_preferences || [],
      max_working_hours: emp.max_working_hours,
      shift_eligibility: emp.shift_eligibility || ["M", "E", "N"],
      leave_status: emp.leave_status,
      skill_ids: emp.skills.map((s: any) => s.id),
    });
    setModalOpen(true);
  };

  const handleSaveEmployee = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const payload = {
      ...form,
      assigned_shift_id: form.assigned_shift_id ? Number(form.assigned_shift_id) : null,
      max_working_hours: Number(form.max_working_hours),
    };
    try {
      if (editing) {
        const { employee_code, ...updateBody } = payload;
        await apiRequest(`/employees/${editing.id}`, {
          method: "PUT",
          body: JSON.stringify(updateBody),
        });
      } else {
        await apiRequest("/employees", {
          method: "POST",
          body: JSON.stringify(payload),
        });
      }
      setModalOpen(false);
      await loadData();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    try {
      await apiRequest(`/employees/${deleteTarget.id}`, { method: "DELETE" });
      setDeleteTarget(null);
      await loadData();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleCreateLeave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/employees/leaves", {
        method: "POST",
        body: JSON.stringify({
          ...leaveForm,
          employee_id: Number(leaveForm.employee_id || employees[0]?.id),
        }),
      });
      setLeaveModalOpen(false);
      await loadData();
    } catch (err: any) {
      setError(err.message);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-bold text-slate-900 dark:text-white">
            Employee & Cross-Skill Management
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Manage service desk agents, ITIL & channel skills, shift eligibility, weekly off preferences, and approved leaves
          </p>
        </div>

        <div className="flex gap-2">
          <button
            onClick={() => {
              setLeaveForm((f) => ({ ...f, employee_id: String(employees[0]?.id || "") }));
              setLeaveModalOpen(true);
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-xs font-medium hover:bg-slate-50 dark:hover:bg-slate-800"
          >
            <CalendarPlus className="h-4 w-4" />
            Add Leave Request
          </button>
          {canManage && (
            <>
              <button
                onClick={() => setBulkModalOpen(true)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-xs font-medium hover:bg-slate-50 dark:hover:bg-slate-800"
              >
                <Upload className="h-4 w-4" />
                Bulk CSV Import
              </button>
              <button
                onClick={openCreate}
                className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 px-3.5 py-2 text-xs font-semibold text-white"
              >
                <Plus className="h-4 w-4" />
                Add Employee
              </button>
            </>
          )}
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-red-300 bg-red-50 dark:bg-red-950/40 px-4 py-2 text-sm text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      <div className="flex items-center justify-between gap-3 border-b border-slate-200 dark:border-slate-800 pb-2">
        <div className="flex gap-2">
          <button
            onClick={() => setTab("directory")}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
              tab === "directory"
                ? "bg-blue-600 text-white"
                : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
            }`}
          >
            Employee Directory ({employees.length})
          </button>
          <button
            onClick={() => setTab("leaves")}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
              tab === "leaves"
                ? "bg-blue-600 text-white"
                : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
            }`}
          >
            Leave Requests ({leaves.length})
          </button>
        </div>

        {tab === "directory" && (
          <div className="flex items-center gap-2">
            <div className="relative">
              <Search className="h-3.5 w-3.5 absolute left-2.5 top-2.5 text-slate-400" />
              <input
                type="text"
                placeholder="Search ID, name, role..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 pl-8 pr-3 py-1.5 text-xs"
              />
            </div>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1.5 text-xs"
            >
              <option value="">All Statuses</option>
              <option value="Active">Active</option>
              <option value="Probation">Probation</option>
              <option value="On Leave">On Leave</option>
              <option value="Inactive">Inactive</option>
            </select>
          </div>
        )}
      </div>

      {tab === "directory" ? (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500 uppercase">
              <tr>
                <th className="px-4 py-3 text-left">ID</th>
                <th className="px-4 py-3 text-left">Employee</th>
                <th className="px-4 py-3 text-left">Primary Shift</th>
                <th className="px-4 py-3 text-left">Eligibility</th>
                <th className="px-4 py-3 text-left">Off Prefs</th>
                <th className="px-4 py-3 text-left">Skills</th>
                <th className="px-4 py-3 text-left">Status</th>
                {canManage && <th className="px-4 py-3 text-right">Actions</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {employees.map((e) => (
                <tr key={e.id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
                  <td className="px-4 py-3 font-mono font-semibold text-blue-600 dark:text-blue-400">
                    {e.employee_code}
                  </td>
                  <td className="px-4 py-3">
                    <div className="font-semibold text-slate-900 dark:text-white">{e.full_name}</div>
                    <div className="text-slate-500">{e.designation} • {e.email}</div>
                  </td>
                  <td className="px-4 py-3">{e.assigned_shift_name || "Flexible"}</td>
                  <td className="px-4 py-3">
                    <div className="flex gap-1">
                      {(e.shift_eligibility || []).map((sc: string) => (
                        <span key={sc} className="rounded bg-slate-100 dark:bg-slate-800 px-1.5 py-0.5 font-mono">
                          {sc}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    {(e.weekly_off_preferences || []).map((d: number) => DAYS[d]).join(", ") || "Any"}
                  </td>
                  <td className="px-4 py-3 max-w-xs">
                    <div className="flex flex-wrap gap-1">
                      {e.skills.map((s: any) => (
                        <span
                          key={s.id}
                          className="rounded-full bg-blue-50 dark:bg-blue-950/60 border border-blue-200 dark:border-blue-800 px-2 py-0.5 text-[10px] text-blue-700 dark:text-blue-300"
                        >
                          {s.name}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                        e.employment_status === "Active"
                          ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300"
                          : "bg-amber-100 text-amber-700 dark:bg-amber-950 dark:text-amber-300"
                      }`}
                    >
                      {e.employment_status}
                    </span>
                  </td>
                  {canManage && (
                    <td className="px-4 py-3 text-right whitespace-nowrap">
                      <button
                        onClick={() => openEdit(e)}
                        className="rounded p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 hover:text-blue-600"
                      >
                        <Edit2 className="h-3.5 w-3.5" />
                      </button>
                      <button
                        onClick={() => setDeleteTarget(e)}
                        className="rounded p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 hover:text-red-600"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500 uppercase">
              <tr>
                <th className="px-4 py-3 text-left">Employee</th>
                <th className="px-4 py-3 text-left">Type</th>
                <th className="px-4 py-3 text-left">Dates</th>
                <th className="px-4 py-3 text-left">Reason</th>
                <th className="px-4 py-3 text-left">Status</th>
                {canManage && <th className="px-4 py-3 text-right">Actions</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {leaves.map((l) => (
                <tr key={l.id}>
                  <td className="px-4 py-3 font-medium">
                    {l.employee_code} — {l.employee_name}
                  </td>
                  <td className="px-4 py-3">{l.leave_type}</td>
                  <td className="px-4 py-3 font-mono">{l.start_date} to {l.end_date}</td>
                  <td className="px-4 py-3 text-slate-500">{l.reason || "-"}</td>
                  <td className="px-4 py-3">
                    <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                      l.status === "approved"
                        ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300"
                        : l.status === "rejected"
                        ? "bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300"
                        : "bg-amber-100 text-amber-700 dark:bg-amber-950 dark:text-amber-300"
                    }`}>
                      {l.status}
                    </span>
                  </td>
                  {canManage && (
                    <td className="px-4 py-3 text-right space-x-2">
                      <button
                        onClick={async () => {
                          await apiRequest(`/employees/leaves/${l.id}/status?status_value=approved`, { method: "PUT" });
                          loadData();
                        }}
                        className="text-emerald-600 hover:underline font-medium"
                      >
                        Approve
                      </button>
                      <button
                        onClick={async () => {
                          await apiRequest(`/employees/leaves/${l.id}/status?status_value=rejected`, { method: "PUT" });
                          loadData();
                        }}
                        className="text-red-600 hover:underline font-medium"
                      >
                        Reject
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Employee Create / Edit Modal */}
      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-6 shadow-2xl">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-base font-bold">{editing ? `Edit ${editing.employee_code}` : "Add Employee"}</h2>
              <button onClick={() => setModalOpen(false)}><X className="h-4 w-4" /></button>
            </div>
            <form onSubmit={handleSaveEmployee} className="space-y-4 text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <Input label="Employee ID" disabled={!!editing} value={form.employee_code} onChange={(v) => setForm({ ...form, employee_code: v })} required />
                <Input label="Full Name" value={form.full_name} onChange={(v) => setForm({ ...form, full_name: v })} required />
                <Input label="Designation" value={form.designation} onChange={(v) => setForm({ ...form, designation: v })} required />
                <Input label="Email" type="email" value={form.email} onChange={(v) => setForm({ ...form, email: v })} required />
                <Input label="Contact Number" value={form.contact_number} onChange={(v) => setForm({ ...form, contact_number: v })} required />
                <Input label="Joining Date" type="date" value={form.joining_date} onChange={(v) => setForm({ ...form, joining_date: v })} required />
                <div>
                  <label className="block font-medium mb-1">Employment Status</label>
                  <select
                    value={form.employment_status}
                    onChange={(e) => setForm({ ...form, employment_status: e.target.value })}
                    className="w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5"
                  >
                    <option value="Active">Active</option>
                    <option value="Probation">Probation</option>
                    <option value="On Leave">On Leave</option>
                    <option value="Inactive">Inactive</option>
                  </select>
                </div>
                <div>
                  <label className="block font-medium mb-1">Assigned Primary Shift</label>
                  <select
                    value={form.assigned_shift_id}
                    onChange={(e) => setForm({ ...form, assigned_shift_id: e.target.value })}
                    className="w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5"
                  >
                    <option value="">Flexible</option>
                    {shifts.map((s) => (
                      <option key={s.id} value={s.id}>{s.name} ({s.code})</option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <label className="block font-medium mb-1.5">Shift Eligibility</label>
                <div className="flex gap-3">
                  {shifts.map((s) => (
                    <label key={s.code} className="inline-flex items-center gap-1.5">
                      <input
                        type="checkbox"
                        checked={form.shift_eligibility.includes(s.code)}
                        onChange={(e) => {
                          const next = e.target.checked
                            ? [...form.shift_eligibility, s.code]
                            : form.shift_eligibility.filter((c: string) => c !== s.code);
                          setForm({ ...form, shift_eligibility: next });
                        }}
                      />
                      <span>{s.name} ({s.code})</span>
                    </label>
                  ))}
                </div>
              </div>

              <div>
                <label className="block font-medium mb-1.5">Weekly Off Preferences</label>
                <div className="flex flex-wrap gap-3">
                  {DAYS.map((d, idx) => (
                    <label key={d} className="inline-flex items-center gap-1.5">
                      <input
                        type="checkbox"
                        checked={form.weekly_off_preferences.includes(idx)}
                        onChange={(e) => {
                          const next = e.target.checked
                            ? [...form.weekly_off_preferences, idx]
                            : form.weekly_off_preferences.filter((x: number) => x !== idx);
                          setForm({ ...form, weekly_off_preferences: next });
                        }}
                      />
                      <span>{d}</span>
                    </label>
                  ))}
                </div>
              </div>

              <div>
                <label className="block font-medium mb-1.5">Assigned Skills (Cross-Skilled Support)</label>
                <div className="grid grid-cols-2 gap-2">
                  {skills.map((sk) => (
                    <label key={sk.id} className="inline-flex items-center gap-1.5">
                      <input
                        type="checkbox"
                        checked={form.skill_ids.includes(sk.id)}
                        onChange={(e) => {
                          const next = e.target.checked
                            ? [...form.skill_ids, sk.id]
                            : form.skill_ids.filter((id: number) => id !== sk.id);
                          setForm({ ...form, skill_ids: next });
                        }}
                      />
                      <span>{sk.name}</span>
                    </label>
                  ))}
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-3 border-t border-slate-200 dark:border-slate-800">
                <button type="button" onClick={() => setModalOpen(false)} className="rounded-lg border px-4 py-2">
                  Cancel
                </button>
                <button type="submit" className="rounded-lg bg-blue-600 text-white px-4 py-2 font-semibold">
                  Save Employee
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Leave Modal */}
      {leaveModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="w-full max-w-md rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-6 shadow-2xl">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-base font-bold">Schedule Employee Leave</h2>
              <button onClick={() => setLeaveModalOpen(false)}><X className="h-4 w-4" /></button>
            </div>
            <form onSubmit={handleCreateLeave} className="space-y-3 text-xs">
              <div>
                <label className="block font-medium mb-1">Employee</label>
                <select
                  value={leaveForm.employee_id}
                  onChange={(e) => setLeaveForm({ ...leaveForm, employee_id: e.target.value })}
                  className="w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5"
                >
                  {employees.map((e) => (
                    <option key={e.id} value={e.id}>{e.employee_code} — {e.full_name}</option>
                  ))}
                </select>
              </div>
              <Input label="Start Date" type="date" value={leaveForm.start_date} onChange={(v) => setLeaveForm({ ...leaveForm, start_date: v })} required />
              <Input label="End Date" type="date" value={leaveForm.end_date} onChange={(v) => setLeaveForm({ ...leaveForm, end_date: v })} required />
              <Input label="Leave Type" value={leaveForm.leave_type} onChange={(v) => setLeaveForm({ ...leaveForm, leave_type: v })} required />
              <Input label="Reason" value={leaveForm.reason} onChange={(v) => setLeaveForm({ ...leaveForm, reason: v })} />
              <div className="flex justify-end gap-2 pt-3">
                <button type="button" onClick={() => setLeaveModalOpen(false)} className="rounded-lg border px-4 py-2">Cancel</button>
                <button type="submit" className="rounded-lg bg-blue-600 text-white px-4 py-2 font-semibold">Submit Leave</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Bulk CSV Import Modal */}
      {bulkModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="w-full max-w-lg rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-6 shadow-2xl space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-bold">Bulk CSV Employee Import</h2>
              <button onClick={() => setBulkModalOpen(false)}><X className="h-4 w-4" /></button>
            </div>
            <p className="text-xs text-slate-500">
              Paste rows in CSV format: <code>employee_code,full_name,designation,email,contact_number,joining_date</code> (YYYY-MM-DD). All cross-channel skills are assigned by default.
            </p>
            <textarea
              rows={7}
              value={bulkCsvText}
              onChange={(e) => setBulkCsvText(e.target.value)}
              placeholder={"EMP001,Jane Doe,Service Desk Analyst,jane.doe@company.com,+1-555-0100,2026-01-10"}
              className="w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent p-2.5 text-xs font-mono"
            />
            <div className="flex justify-end gap-2">
              <button onClick={() => setBulkModalOpen(false)} className="rounded-lg border px-4 py-2 text-xs">Cancel</button>
              <button
                onClick={async () => {
                  setError(null);
                  try {
                    const lines = bulkCsvText.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
                    const defaultSkillIds = skills.slice(0, 3).map((s) => s.id);
                    const items = lines.map((line) => {
                      const [employee_code, full_name, designation, email, contact_number, joining_date] = line.split(",").map((x) => x.trim());
                      return {
                        employee_code,
                        full_name,
                        designation: designation || "Service Desk Analyst",
                        email,
                        contact_number: contact_number || "+1-555-0000",
                        joining_date: joining_date || new Date().toISOString().slice(0, 10),
                        skill_ids: defaultSkillIds,
                      };
                    });
                    await apiRequest("/employees/bulk", { method: "POST", body: JSON.stringify(items) });
                    setBulkModalOpen(false);
                    setBulkCsvText("");
                    await loadData();
                  } catch (err: any) {
                    setError(err.message);
                  }
                }}
                className="rounded-lg bg-blue-600 text-white px-4 py-2 text-xs font-semibold"
              >
                Import Employees
              </button>
            </div>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={!!deleteTarget}
        title="Delete Employee"
        message={`Remove ${deleteTarget?.employee_code} (${deleteTarget?.full_name}) from the workforce database? This will also remove their historical assignments.`}
        confirmLabel="Delete"
        danger
        onConfirm={handleDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
};

const Input: React.FC<{
  label: string;
  value: any;
  type?: string;
  required?: boolean;
  disabled?: boolean;
  onChange: (val: string) => void;
}> = ({ label, value, type = "text", required, disabled, onChange }) => (
  <div>
    <label className="block font-medium mb-1">{label}</label>
    <input
      type={type}
      required={required}
      disabled={disabled}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5 disabled:opacity-60"
    />
  </div>
);

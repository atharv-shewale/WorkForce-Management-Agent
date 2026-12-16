import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowLeftRight,
  CheckCircle2,
  Copy,
  Download,
  Lock,
  Sparkles,
  Unlock,
  X,
} from "lucide-react";
import { apiRequest, downloadFile } from "../api/client";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { useAuth } from "../context/AuthContext";

const BADGE_MAP: Record<string, string> = {
  M: "bg-blue-100 text-blue-800 border-blue-300 dark:bg-blue-950/70 dark:text-blue-200 dark:border-blue-800",
  E: "bg-amber-100 text-amber-800 border-amber-300 dark:bg-amber-950/70 dark:text-amber-200 dark:border-amber-800",
  N: "bg-violet-100 text-violet-800 border-violet-300 dark:bg-violet-950/70 dark:text-violet-200 dark:border-violet-800",
  OFF: "bg-slate-100 text-slate-600 border-slate-300 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700",
  LEAVE: "bg-rose-100 text-rose-800 border-rose-300 dark:bg-rose-950/70 dark:text-rose-200 dark:border-rose-800",
  UNASSIGNED: "bg-red-100 text-red-700 border-red-400 border-dashed dark:bg-red-950/60 dark:text-red-300",
};

export const RosterPage: React.FC = () => {
  const { hasRole } = useAuth();
  const canEdit = hasRole(["Super Admin", "Workforce Manager", "Service Desk Manager", "Team Lead"]);
  const canApprove = hasRole(["Super Admin", "Workforce Manager", "Service Desk Manager"]);

  const [rosters, setRosters] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [roster, setRoster] = useState<any>(null);
  const [weekStart, setWeekStart] = useState(() => {
    const now = new Date();
    const day = now.getDay();
    const diff = now.getDate() - day + (day === 0 ? -6 : 1);
    const mon = new Date(now.setDate(diff));
    return mon.toISOString().slice(0, 10);
  });
  const [weeksCount, setWeeksCount] = useState(1);
  const [generating, setGenerating] = useState(false);
  const [conflicts, setConflicts] = useState<string[]>([]);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Edit cell modal
  const [editCell, setEditCell] = useState<{ employeeId: number; employeeCode: string; cell: any } | null>(null);
  const [editType, setEditType] = useState("shift");
  const [editShiftCode, setEditShiftCode] = useState("M");

  // Swap modal
  const [swapOpen, setSwapOpen] = useState(false);
  const [swapForm, setSwapForm] = useState({ requester_id: 0, target_employee_id: 0, swap_date: "" });

  // Lock confirm
  const [confirmLock, setConfirmLock] = useState<boolean | null>(null);

  const loadRosterList = async (pickId?: number) => {
    const list = await apiRequest<any[]>("/rosters");
    setRosters(list);
    const targetId = pickId ?? selectedId ?? list[0]?.id;
    if (targetId) {
      setSelectedId(targetId);
      const detail = await apiRequest<any>(`/rosters/${targetId}`);
      setRoster(detail);
    }
  };

  useEffect(() => {
    loadRosterList();
  }, []);

  const handleSelectRoster = async (id: number) => {
    setSelectedId(id);
    setConflicts([]);
    setErrorMsg(null);
    const detail = await apiRequest<any>(`/rosters/${id}`);
    setRoster(detail);
  };

  const handleGenerate = async (count = weeksCount) => {
    setGenerating(true);
    setConflicts([]);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await apiRequest<any>("/rosters/generate", {
        method: "POST",
        body: JSON.stringify({ week_start_date: weekStart, weeks_count: count }),
      });
      setSuccessMsg(`Generated ${res.created_ids.length} optimal roster week(s) via Google OR-Tools CP-SAT.`);
      await loadRosterList(res.roster.id);
    } catch (err: any) {
      if (err.detail?.conflicts) {
        setConflicts(err.detail.conflicts);
        setErrorMsg(err.detail.message || "Infeasible roster constraints");
      } else {
        setErrorMsg(err.message);
      }
    } finally {
      setGenerating(false);
    }
  };

  const handleSaveCell = async () => {
    if (!editCell || !roster) return;
    setErrorMsg(null);
    setConflicts([]);
    try {
      const updated = await apiRequest<any>(`/rosters/${roster.id}/assignment`, {
        method: "PUT",
        body: JSON.stringify({
          employee_id: editCell.employeeId,
          work_date: editCell.cell.work_date,
          assignment_type: editType,
          shift_code: editType === "shift" ? editShiftCode : null,
          force_save: false,
        }),
      });
      setRoster(updated);
      setEditCell(null);
      setSuccessMsg("Assignment updated and validated against all constraints.");
    } catch (err: any) {
      if (err.detail?.violations) {
        setConflicts(err.detail.violations.map((v: any) => v.message));
        setErrorMsg(err.detail.message);
      } else {
        setErrorMsg(err.message);
      }
    }
  };

  const handleSwap = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!roster) return;
    setErrorMsg(null);
    setConflicts([]);
    try {
      const updated = await apiRequest<any>(`/rosters/${roster.id}/swap`, {
        method: "POST",
        body: JSON.stringify(swapForm),
      });
      setRoster(updated);
      setSwapOpen(false);
      setSuccessMsg("Shift swap completed and validated.");
    } catch (err: any) {
      if (err.detail?.violations) {
        setConflicts(err.detail.violations.map((v: any) => v.message));
      }
      setErrorMsg(err.detail?.message || err.message);
    }
  };

  const handleDuplicate = async () => {
    if (!roster) return;
    const nextWeek = new Date(roster.week_start_date);
    nextWeek.setDate(nextWeek.getDate() + 7);
    const cloned = await apiRequest<any>(`/rosters/${roster.id}/duplicate`, {
      method: "POST",
      body: JSON.stringify({ target_week_start: nextWeek.toISOString().slice(0, 10) }),
    });
    setSuccessMsg(`Duplicated roster into week of ${cloned.week_start_date}.`);
    await loadRosterList(cloned.id);
  };

  const handleApprove = async () => {
    if (!roster) return;
    try {
      await apiRequest(`/rosters/${roster.id}/approve`, { method: "POST" });
      setSuccessMsg("Roster approved.");
      await loadRosterList(roster.id);
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const handleToggleLock = async () => {
    if (!roster || confirmLock === null) return;
    await apiRequest(`/rosters/${roster.id}/lock?locked=${confirmLock}`, { method: "POST" });
    setConfirmLock(null);
    setSuccessMsg(confirmLock ? "Roster locked." : "Roster unlocked.");
    await loadRosterList(roster.id);
  };

  const validation = roster?.validation;

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h1 className="text-xl font-bold text-slate-900 dark:text-white">
            Automatic 3-Shift Roster Management
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Google OR-Tools CP-SAT optimization with 5-day workweek, 2 weekly offs, 11h rest, leave awareness & daily coverage validation
          </p>
        </div>

        {canEdit && (
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="date"
              value={weekStart}
              onChange={(e) => setWeekStart(e.target.value)}
              className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1.5 text-xs"
            />
            <select
              value={weeksCount}
              onChange={(e) => setWeeksCount(Number(e.target.value))}
              className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1.5 text-xs"
            >
              <option value={1}>1 Week</option>
              <option value={4}>New Month (4 Weeks)</option>
              <option value={5}>5 Weeks</option>
            </select>
            <button
              onClick={() => handleGenerate(weeksCount)}
              disabled={generating}
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 px-3.5 py-1.5 text-xs font-semibold text-white"
            >
              <Sparkles className="h-3.5 w-3.5" />
              {generating ? "Optimizing..." : "Auto-Generate Roster"}
            </button>
          </div>
        )}
      </div>

      {/* Exact Constraint Conflicts Banner */}
      {(errorMsg || conflicts.length > 0) && (
        <div className="rounded-xl border border-red-300 dark:border-red-800 bg-red-50 dark:bg-red-950/50 p-4 text-xs text-red-800 dark:text-red-200">
          <div className="flex items-center gap-2 font-bold mb-1">
            <AlertTriangle className="h-4 w-4 text-red-600" />
            <span>{errorMsg || "Roster Constraint Conflict Detected"}</span>
          </div>
          {conflicts.length > 0 && (
            <ul className="list-disc pl-5 space-y-1 mt-1">
              {conflicts.map((c, idx) => (
                <li key={idx}>{c}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      {successMsg && (
        <div className="flex items-center gap-2 rounded-lg border border-emerald-300 bg-emerald-50 dark:bg-emerald-950/40 px-4 py-2 text-xs text-emerald-700 dark:text-emerald-300">
          <CheckCircle2 className="h-4 w-4" />
          <span>{successMsg}</span>
        </div>
      )}

      {/* Roster Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-3">
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedId ?? ""}
            onChange={(e) => handleSelectRoster(Number(e.target.value))}
            className="rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-1.5 text-xs font-medium"
          >
            {rosters.map((r) => (
              <option key={r.id} value={r.id}>
                {r.title} • [{r.status.toUpperCase()}] ({r.coverage_percentage}% cov)
              </option>
            ))}
          </select>

          {roster && (
            <span className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase ${
              roster.is_locked
                ? "bg-slate-200 text-slate-800 dark:bg-slate-800 dark:text-slate-200"
                : roster.status === "approved"
                ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                : "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300"
            }`}>
              {roster.is_locked ? "LOCKED" : roster.status}
            </span>
          )}
        </div>

        {roster && (
          <div className="flex flex-wrap items-center gap-2 text-xs">
            {canEdit && !roster.is_locked && (
              <button
                onClick={() => {
                  setSwapForm({
                    requester_id: roster.rows[0]?.employee_id || 0,
                    target_employee_id: roster.rows[1]?.employee_id || 0,
                    swap_date: roster.week_dates[0]?.date || "",
                  });
                  setSwapOpen(true);
                }}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 dark:border-slate-700 px-2.5 py-1.5 hover:bg-slate-50 dark:hover:bg-slate-800"
              >
                <ArrowLeftRight className="h-3.5 w-3.5" />
                Swap Shifts
              </button>
            )}
            {canEdit && (
              <button
                onClick={handleDuplicate}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 dark:border-slate-700 px-2.5 py-1.5 hover:bg-slate-50 dark:hover:bg-slate-800"
              >
                <Copy className="h-3.5 w-3.5" />
                Duplicate +1 Wk
              </button>
            )}
            {canApprove && roster.status !== "approved" && !roster.is_locked && (
              <button
                onClick={handleApprove}
                className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-2.5 py-1.5 font-medium"
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                Approve
              </button>
            )}
            {canApprove && (
              <button
                onClick={() => setConfirmLock(!roster.is_locked)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 dark:border-slate-700 px-2.5 py-1.5 hover:bg-slate-50 dark:hover:bg-slate-800"
              >
                {roster.is_locked ? <Unlock className="h-3.5 w-3.5" /> : <Lock className="h-3.5 w-3.5" />}
                {roster.is_locked ? "Unlock" : "Lock"}
              </button>
            )}
            <button
              onClick={() => downloadFile(`/rosters/${roster.id}/export?format=excel`, `roster_${roster.week_start_date}.xlsx`)}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-300 dark:border-slate-700 px-2.5 py-1.5 hover:bg-slate-50 dark:hover:bg-slate-800"
            >
              <Download className="h-3.5 w-3.5" />
              Excel
            </button>
            <button
              onClick={() => downloadFile(`/rosters/${roster.id}/export?format=pdf`, `roster_${roster.week_start_date}.pdf`)}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-300 dark:border-slate-700 px-2.5 py-1.5 hover:bg-slate-50 dark:hover:bg-slate-800"
            >
              <Download className="h-3.5 w-3.5" />
              PDF
            </button>
          </div>
        )}
      </div>

      {/* Legend */}
      <div className="flex flex-wrap items-center gap-3 text-[11px]">
        <span className={`rounded border px-2 py-0.5 font-semibold ${BADGE_MAP.M}`}>M: Morning (06:00–14:00)</span>
        <span className={`rounded border px-2 py-0.5 font-semibold ${BADGE_MAP.E}`}>E: Evening (14:00–22:00)</span>
        <span className={`rounded border px-2 py-0.5 font-semibold ${BADGE_MAP.N}`}>N: Night (22:00–06:00)</span>
        <span className={`rounded border px-2 py-0.5 font-semibold ${BADGE_MAP.OFF}`}>OFF: Weekly Off</span>
        <span className={`rounded border px-2 py-0.5 font-semibold ${BADGE_MAP.LEAVE}`}>LEAVE: Approved Leave</span>
        <span className="rounded border border-red-400 bg-red-100 text-red-700 px-2 py-0.5 font-semibold">SHORTAGE: Below Min Required</span>
      </div>

      {/* Mandatory 10-Point Pre-Publish Validation Score & Checklist */}
      {validation?.checklist && (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-3">
              <span className="text-sm font-bold">Pre-Publish Validation Score:</span>
              <span
                className={`rounded-full px-3 py-0.5 text-sm font-bold ${
                  (validation.validation_score ?? 100) >= 90
                    ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300"
                    : "bg-amber-100 text-amber-700 dark:bg-amber-950 dark:text-amber-300"
                }`}
              >
                {validation.validation_score ?? 100} / 100
              </span>
              <span className="text-xs text-slate-500">
                {validation.can_publish ? "Ready to Publish" : "Hard Exceptions Must Be Resolved"}
              </span>
            </div>
            <button
              onClick={async () => {
                if (!roster) return;
                const val = await apiRequest<any>(`/rosters/${roster.id}/validate`, { method: "POST" });
                setRoster({ ...roster, validation: val });
                setSuccessMsg(`Pre-publish validation completed: Score ${val.validation_score}/100.`);
              }}
              className="rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1 text-xs font-medium hover:bg-slate-50 dark:hover:bg-slate-800"
            >
              Re-Run 10-Point Validation
            </button>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-[11px]">
            {validation.checklist.map((item: any) => (
              <div
                key={item.rule}
                className={`rounded-lg border px-2.5 py-1.5 flex items-center justify-between ${
                  item.passed
                    ? "border-emerald-200 bg-emerald-50/50 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-300"
                    : "border-red-300 bg-red-50 text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300"
                }`}
              >
                <span className="truncate">{item.rule}</span>
                <span className="font-bold ml-1">{item.passed ? "OK" : item.severity}</span>
              </div>
            ))}
          </div>
          {validation.soft_warnings?.length > 0 && (
            <div className="text-[11px] text-amber-700 dark:text-amber-300">
              Soft Exceptions ({validation.soft_warnings.length}): {validation.soft_warnings.map((w: any) => w.message).slice(0, 3).join(" | ")}
            </div>
          )}
        </div>
      )}

      {/* Weekly Calendar Grid */}
      {roster && (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-x-auto shadow-sm">
          <table className="w-full text-xs">
            <thead className="bg-slate-50 dark:bg-slate-800/70 text-slate-600 dark:text-slate-300">
              <tr>
                <th className="px-4 py-3 text-left min-w-[180px]">Employee</th>
                {roster.week_dates.map((wd: any) => (
                  <th
                    key={wd.date}
                    className={`px-3 py-3 text-center ${wd.is_weekend ? "bg-amber-50/60 dark:bg-amber-950/20" : ""}`}
                  >
                    <div className="font-bold">{wd.day_name}</div>
                    <div className="text-[10px] text-slate-400 font-normal">{wd.date.slice(5)}</div>
                  </th>
                ))}
                <th className="px-3 py-3 text-center">Work / Off</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {roster.rows.map((row: any) => (
                <tr key={row.employee_id} className="hover:bg-slate-50/50 dark:hover:bg-slate-800/30">
                  <td className="px-4 py-2.5">
                    <div className="font-semibold text-slate-900 dark:text-white">
                      <span className="font-mono text-blue-600 dark:text-blue-400 mr-1.5">{row.employee_code}</span>
                      {row.full_name}
                    </div>
                    <div className="text-[10px] text-slate-400">{row.designation}</div>
                  </td>
                  {row.cells.map((cell: any) => {
                    const label =
                      cell.assignment_type === "shift"
                        ? cell.shift_code
                        : cell.assignment_type.toUpperCase();
                    const cls = BADGE_MAP[label] || BADGE_MAP.UNASSIGNED;
                    return (
                      <td key={cell.work_date} className="px-2 py-2 text-center">
                        <button
                          disabled={!canEdit || roster.is_locked}
                          onClick={() => {
                            setEditCell({ employeeId: row.employee_id, employeeCode: row.employee_code, cell });
                            setEditType(cell.assignment_type === "unassigned" ? "shift" : cell.assignment_type);
                            setEditShiftCode(cell.shift_code || "M");
                          }}
                          title={canEdit && !roster.is_locked ? "Click to edit assignment" : "Locked / Read-only"}
                          className={`w-16 rounded-md border py-1.5 font-bold transition-transform hover:scale-105 disabled:hover:scale-100 ${cls}`}
                        >
                          {label}
                        </button>
                      </td>
                    );
                  })}
                  <td className="px-3 py-2.5 text-center font-mono">
                    <span className="font-semibold text-emerald-600">{row.worked_days}</span> /{" "}
                    <span className="text-slate-500">{row.off_days}</span>
                  </td>
                </tr>
              ))}
            </tbody>

            {/* Daily Coverage & Shortage Footer */}
            {validation?.daily_coverage && (
              <tfoot className="bg-slate-50 dark:bg-slate-800/60 border-t-2 border-slate-200 dark:border-slate-700">
                <tr>
                  <td className="px-4 py-3 font-semibold text-slate-700 dark:text-slate-200">
                    Actual Daily Attendance (M / E / N)
                  </td>
                  {validation.daily_coverage.map((dc: any) => (
                    <td key={dc.date} className="px-2 py-2.5 text-center">
                      <div className="font-mono text-[11px] font-semibold">
                        {dc.shifts.M?.scheduled ?? 0} / {dc.shifts.E?.scheduled ?? 0} / {dc.shifts.N?.scheduled ?? 0}
                      </div>
                      {dc.shortage_total > 0 ? (
                        <div className="mt-0.5 rounded bg-red-100 text-red-700 px-1 py-0.5 text-[10px] font-bold">
                          Short -{dc.shortage_total}
                        </div>
                      ) : (
                        <div className="mt-0.5 text-[10px] text-emerald-600 font-medium">
                          Total {dc.total_scheduled} OK
                        </div>
                      )}
                    </td>
                  ))}
                  <td className="px-3 py-2.5 text-center text-[11px] font-bold text-blue-600">
                    {validation.coverage_percentage}%
                  </td>
                </tr>
              </tfoot>
            )}
          </table>
        </div>
      )}

      {/* Manual Assignment Modal */}
      {editCell && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="w-full max-w-sm rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-5 shadow-2xl space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold">
                Edit {editCell.employeeCode} — {editCell.cell.work_date}
              </h3>
              <button onClick={() => setEditCell(null)}><X className="h-4 w-4" /></button>
            </div>
            <div className="space-y-3 text-xs">
              <div>
                <label className="block font-medium mb-1">Assignment Type</label>
                <select
                  value={editType}
                  onChange={(e) => setEditType(e.target.value)}
                  className="w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5"
                >
                  <option value="shift">Shift Assignment</option>
                  <option value="off">Weekly Off</option>
                  <option value="leave">Leave</option>
                  <option value="unassigned">Unassigned</option>
                </select>
              </div>
              {editType === "shift" && (
                <div>
                  <label className="block font-medium mb-1">Shift</label>
                  <select
                    value={editShiftCode}
                    onChange={(e) => setEditShiftCode(e.target.value)}
                    className="w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5"
                  >
                    {roster.shifts.map((s: any) => (
                      <option key={s.code} value={s.code}>
                        {s.name} ({s.start_time}–{s.end_time})
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>
            <div className="flex justify-end gap-2">
              <button onClick={() => setEditCell(null)} className="rounded-lg border px-3 py-1.5 text-xs">Cancel</button>
              <button onClick={handleSaveCell} className="rounded-lg bg-blue-600 text-white px-3 py-1.5 text-xs font-semibold">
                Validate & Save
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Shift Swap Modal */}
      {swapOpen && roster && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="w-full max-w-md rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-5 shadow-2xl space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold">Swap Shifts Between Employees</h3>
              <button onClick={() => setSwapOpen(false)}><X className="h-4 w-4" /></button>
            </div>
            <form onSubmit={handleSwap} className="space-y-3 text-xs">
              <div>
                <label className="block font-medium mb-1">Swap Date</label>
                <select
                  value={swapForm.swap_date}
                  onChange={(e) => setSwapForm({ ...swapForm, swap_date: e.target.value })}
                  className="w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5"
                >
                  {roster.week_dates.map((d: any) => (
                    <option key={d.date} value={d.date}>{d.day_name} ({d.date})</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block font-medium mb-1">Employee 1</label>
                <select
                  value={swapForm.requester_id}
                  onChange={(e) => setSwapForm({ ...swapForm, requester_id: Number(e.target.value) })}
                  className="w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5"
                >
                  {roster.rows.map((r: any) => (
                    <option key={r.employee_id} value={r.employee_id}>{r.employee_code} — {r.full_name}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block font-medium mb-1">Employee 2</label>
                <select
                  value={swapForm.target_employee_id}
                  onChange={(e) => setSwapForm({ ...swapForm, target_employee_id: Number(e.target.value) })}
                  className="w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5"
                >
                  {roster.rows.map((r: any) => (
                    <option key={r.employee_id} value={r.employee_id}>{r.employee_code} — {r.full_name}</option>
                  ))}
                </select>
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setSwapOpen(false)} className="rounded-lg border px-3 py-1.5">Cancel</button>
                <button type="submit" className="rounded-lg bg-blue-600 text-white px-3 py-1.5 font-semibold">Validate & Swap</button>
              </div>
            </form>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={confirmLock !== null}
        title={confirmLock ? "Lock Published Roster" : "Unlock Roster"}
        message={
          confirmLock
            ? "Locking prevents further manual shift edits or swaps until unlocked by a manager."
            : "Unlocking allows authorized managers to modify shifts and weekly offs."
        }
        confirmLabel={confirmLock ? "Lock Roster" : "Unlock"}
        onConfirm={handleToggleLock}
        onCancel={() => setConfirmLock(null)}
      />
    </div>
  );
};

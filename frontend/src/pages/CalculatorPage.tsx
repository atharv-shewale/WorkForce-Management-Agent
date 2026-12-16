import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Calculator, CheckCircle2, Save, Users } from "lucide-react";
import { apiRequest } from "../api/client";
import { useAuth } from "../context/AuthContext";

export const CalculatorPage: React.FC = () => {
  const { hasRole } = useAuth();
  const canEdit = hasRole(["Super Admin", "Workforce Manager", "Service Desk Manager"]);

  const [config, setConfig] = useState<any>(null);
  const [inputs, setInputs] = useState({
    call_volume: "2000",
    call_aht: "7",
    email_volume: "4000",
    email_aht: "7",
    ticket_volume: "4000",
    ticket_aht: "10",
    weekly_working_hours: "40",
    weekly_working_days: "5",
    required_agents_per_shift: "2",
    shrinkage_pct: "30",
    safety_buffer_agents: "0",
  });
  const [plan, setPlan] = useState<any>(null);
  const [calculating, setCalculating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const runCalculate = async (curInputs = inputs, shiftCount = 3) => {
    setCalculating(true);
    setError(null);
    try {
      const payload = {
        call_volume: Math.max(0, Number(curInputs.call_volume) || 0),
        email_volume: Math.max(0, Number(curInputs.email_volume) || 0),
        ticket_volume: Math.max(0, Number(curInputs.ticket_volume) || 0),
        call_aht: Math.max(0.5, Number(curInputs.call_aht) || 7),
        email_aht: Math.max(0.5, Number(curInputs.email_aht) || 7),
        ticket_aht: Math.max(0.5, Number(curInputs.ticket_aht) || 10),
        weekly_working_hours: Math.max(1, Number(curInputs.weekly_working_hours) || 40),
        weekly_working_days: Math.min(7, Math.max(1, Number(curInputs.weekly_working_days) || 5)),
        num_shifts: shiftCount,
        shrinkage_pct: Math.min(99, Math.max(0, Number(curInputs.shrinkage_pct) || 0)),
        required_agents_per_shift: Math.max(1, Number(curInputs.required_agents_per_shift) || 2),
        safety_buffer_agents: Math.max(0, Number(curInputs.safety_buffer_agents) || 0),
      };
      const res = await apiRequest<any>("/calculator/calculate-plan", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setPlan(res);
    } catch (err: any) {
      setError(err.message || "Calculation failed");
    } finally {
      setCalculating(false);
    }
  };

  useEffect(() => {
    apiRequest<any>("/config/all")
      .then((cfg) => {
        setConfig(cfg);
        const vols: Record<string, number> = {};
        for (const v of cfg.volumes || []) vols[v.channel] = v.monthly_volume;
        const ahts: Record<string, number> = {};
        for (const a of cfg.ahts || []) ahts[a.channel] = a.aht_minutes;

        const init = {
          call_volume: String(vols.calls ?? 2000),
          call_aht: String(ahts.calls ?? 7),
          email_volume: String(vols.emails ?? 4000),
          email_aht: String(ahts.emails ?? 7),
          ticket_volume: String(vols.tickets ?? 4000),
          ticket_aht: String(ahts.tickets ?? 10),
          weekly_working_hours: String(cfg.operational?.weekly_working_hours ?? 40),
          weekly_working_days: String(cfg.operational?.weekly_working_days ?? 5),
          required_agents_per_shift: String(cfg.operational?.required_agents_per_shift ?? 2),
          shrinkage_pct: String(cfg.shrinkage?.total_shrinkage_pct ?? 30),
          safety_buffer_agents: String(cfg.operational?.safety_buffer_agents ?? 0),
        };
        setInputs(init);
        runCalculate(init, (cfg.shifts || []).length || 3);
      })
      .catch((err) => setError(err.message));
  }, []);

  const handleSaveConfig = async () => {
    if (!config) return;
    setSaving(true);
    setMessage(null);
    setError(null);
    try {
      const wkDays = Math.min(7, Math.max(1, Number(inputs.weekly_working_days) || 5));
      await apiRequest("/config/operational", {
        method: "PUT",
        body: JSON.stringify({
          ...config.operational,
          weekly_working_hours: Number(inputs.weekly_working_hours) || 40,
          weekly_working_days: wkDays,
          weekly_offs: Math.max(0, 7 - wkDays),
          required_agents_per_shift: Number(inputs.required_agents_per_shift) || 2,
          safety_buffer_agents: Number(inputs.safety_buffer_agents) || 0,
        }),
      });
      await apiRequest("/config/volumes", {
        method: "PUT",
        body: JSON.stringify([
          { channel: "calls", monthly_volume: Number(inputs.call_volume) || 0, weekend_workload_pct: 18 },
          { channel: "emails", monthly_volume: Number(inputs.email_volume) || 0, weekend_workload_pct: 20 },
          { channel: "tickets", monthly_volume: Number(inputs.ticket_volume) || 0, weekend_workload_pct: 22 },
        ]),
      });
      await apiRequest("/config/aht", {
        method: "PUT",
        body: JSON.stringify([
          { channel: "calls", aht_minutes: Number(inputs.call_aht) || 7, target_sla_seconds: 20, target_sla_pct: 80, max_occupancy_pct: 85 },
          { channel: "emails", aht_minutes: Number(inputs.email_aht) || 7, target_sla_seconds: 14400, target_sla_pct: 90, max_occupancy_pct: 85 },
          { channel: "tickets", aht_minutes: Number(inputs.ticket_aht) || 10, target_sla_seconds: 14400, target_sla_pct: 90, max_occupancy_pct: 85 },
        ]),
      });
      const shrinkTotal = Math.min(99, Math.max(0, Number(inputs.shrinkage_pct) || 30));
      await apiRequest("/config/shrinkage", {
        method: "PUT",
        body: JSON.stringify({
          name: config.shrinkage?.name || "Configured Shrinkage",
          planned_leave_pct: Number((shrinkTotal * 0.33).toFixed(2)),
          breaks_pct: Number((shrinkTotal * 0.33).toFixed(2)),
          training_meetings_pct: Number((shrinkTotal * 0.17).toFixed(2)),
          unplanned_absence_pct: Number((shrinkTotal * 0.17).toFixed(2)),
          total_shrinkage_pct: shrinkTotal,
        }),
      });
      for (const sh of config.shifts || []) {
        await apiRequest(`/config/shifts/${sh.id}`, {
          method: "PUT",
          body: JSON.stringify({
            start_time: sh.start_time,
            end_time: sh.end_time,
            min_required_agents: Number(sh.min_required_agents) || 2,
          }),
        });
      }
      await apiRequest("/calculator/live?save_snapshot=true");
      await runCalculate(inputs, (config.shifts || []).length || 3);
      setMessage("Parameters saved to database and workforce snapshot audited.");
    } catch (err: any) {
      setError(err.message || "Failed to save parameters");
    } finally {
      setSaving(false);
    }
  };

  if (!config) {
    return <div className="p-6 text-sm text-slate-500">Loading workforce planner...</div>;
  }

  const calc = plan?.calculation;
  const wf = calc?.hours_waterfall;
  const fp = calc?.four_pillars;

  return (
    <div className="space-y-4">
      {message && (
        <div className="flex items-center gap-2 rounded-lg border border-emerald-300 bg-emerald-50 dark:bg-emerald-950/40 px-4 py-2 text-xs text-emerald-700 dark:text-emerald-300">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{message}</span>
        </div>
      )}
      {error && (
        <div className="rounded-lg border border-red-300 bg-red-50 dark:bg-red-950/40 px-4 py-2 text-xs text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      {/* Side-by-side compact manual typing form (Left) + Complete Needed & Assignment Results (Right) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        {/* LEFT PANEL: Manual Fill Form (Fits cleanly without vertical scrolling) */}
        <div className="lg:col-span-5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-3.5 shadow-sm">
          <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 pb-2.5">
            <div>
              <h2 className="text-sm font-bold text-slate-900 dark:text-white">
                Manual Workforce Inputs
              </h2>
              <p className="text-[11px] text-slate-500">Type values directly and click Calculate</p>
            </div>
            <div className="flex gap-1.5">
              <button
                type="button"
                onClick={() => runCalculate(inputs, (config.shifts || []).length || 3)}
                disabled={calculating}
                className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 px-3 py-1.5 text-xs font-semibold text-white shadow-sm"
              >
                <Calculator className="h-3.5 w-3.5" />
                {calculating ? "..." : "Calculate"}
              </button>
              {canEdit && (
                <button
                  type="button"
                  onClick={handleSaveConfig}
                  disabled={saving}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-300 dark:border-slate-700 px-2.5 py-1.5 text-xs font-medium hover:bg-slate-50 dark:hover:bg-slate-800"
                >
                  <Save className="h-3.5 w-3.5" />
                  {saving ? "..." : "Save"}
                </button>
              )}
            </div>
          </div>

          {/* Interaction Volumes & AHT (Compact 3x2 grid) */}
          <div className="space-y-2">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              Monthly Volumes & AHT (Minutes)
            </div>
            <div className="grid grid-cols-2 gap-2">
              <TypeInput label="Calls / Month" value={inputs.call_volume} onChange={(v) => setInputs({ ...inputs, call_volume: v })} />
              <TypeInput label="Call AHT (min)" value={inputs.call_aht} onChange={(v) => setInputs({ ...inputs, call_aht: v })} />
              <TypeInput label="Emails / Month" value={inputs.email_volume} onChange={(v) => setInputs({ ...inputs, email_volume: v })} />
              <TypeInput label="Email AHT (min)" value={inputs.email_aht} onChange={(v) => setInputs({ ...inputs, email_aht: v })} />
              <TypeInput label="Tickets / Month" value={inputs.ticket_volume} onChange={(v) => setInputs({ ...inputs, ticket_volume: v })} />
              <TypeInput label="Ticket AHT (min)" value={inputs.ticket_aht} onChange={(v) => setInputs({ ...inputs, ticket_aht: v })} />
            </div>
          </div>

          {/* Operational Parameters (Compact 3x2 grid) */}
          <div className="space-y-2 pt-1 border-t border-slate-100 dark:border-slate-800">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              Operational & Coverage Rules
            </div>
            <div className="grid grid-cols-3 gap-2">
              <TypeInput label="Hours / Week" value={inputs.weekly_working_hours} onChange={(v) => setInputs({ ...inputs, weekly_working_hours: v })} />
              <TypeInput label="Work Days / Wk" value={inputs.weekly_working_days} onChange={(v) => setInputs({ ...inputs, weekly_working_days: v })} />
              <TypeInput label="Shrinkage (%)" value={inputs.shrinkage_pct} onChange={(v) => setInputs({ ...inputs, shrinkage_pct: v })} />
              <TypeInput label="Min / Shift" value={inputs.required_agents_per_shift} onChange={(v) => setInputs({ ...inputs, required_agents_per_shift: v })} />
              <TypeInput label="Safety Buffer" value={inputs.safety_buffer_agents} onChange={(v) => setInputs({ ...inputs, safety_buffer_agents: v })} />
              <TypeInput
                label="Min Rest (h)"
                value={String(config.operational?.min_rest_hours ?? 11)}
                onChange={(v) =>
                  setConfig({
                    ...config,
                    operational: { ...config.operational, min_rest_hours: Number(v) || 11 },
                  })
                }
              />
            </div>
          </div>

          {/* Shift Timings (Compact inline rows) */}
          <div className="space-y-1.5 pt-1 border-t border-slate-100 dark:border-slate-800">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              3-Shift Timings & Daily Minimums
            </div>
            {(config.shifts || []).map((sh: any, idx: number) => (
              <div key={sh.id} className="grid grid-cols-4 gap-1.5 items-center text-xs">
                <span className="font-semibold text-slate-700 dark:text-slate-200">{sh.name} ({sh.code})</span>
                <input
                  type="text"
                  value={sh.start_time}
                  onChange={(e) => {
                    const next = [...config.shifts];
                    next[idx] = { ...sh, start_time: e.target.value };
                    setConfig({ ...config, shifts: next });
                  }}
                  className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1 text-center font-mono"
                />
                <input
                  type="text"
                  value={sh.end_time}
                  onChange={(e) => {
                    const next = [...config.shifts];
                    next[idx] = { ...sh, end_time: e.target.value };
                    setConfig({ ...config, shifts: next });
                  }}
                  className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1 text-center font-mono"
                />
                <input
                  type="text"
                  inputMode="numeric"
                  value={String(sh.min_required_agents)}
                  title="Minimum agents for this shift"
                  onChange={(e) => {
                    const next = [...config.shifts];
                    next[idx] = { ...sh, min_required_agents: Number(e.target.value) || 0 };
                    setConfig({ ...config, shifts: next });
                  }}
                  className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1 text-right"
                />
              </div>
            ))}
          </div>

          {/* Collapsible Advanced Optimization Rules */}
          <details className="pt-1 border-t border-slate-100 dark:border-slate-800 text-xs">
            <summary className="cursor-pointer font-semibold text-slate-500 hover:text-slate-800 dark:hover:text-slate-200">
              Advanced Roster Fatigue & Penalty Settings
            </summary>
            <div className="mt-2 grid grid-cols-2 gap-2">
              <TypeInput
                label="Max Consec. Nights"
                value={String(config.operational?.max_consecutive_nights ?? 3)}
                onChange={(v) => setConfig({ ...config, operational: { ...config.operational, max_consecutive_nights: Number(v) || 3 } })}
              />
              <TypeInput
                label="Max Weekly OT (h)"
                value={String(config.operational?.max_weekly_overtime_hours ?? 8)}
                onChange={(v) => setConfig({ ...config, operational: { ...config.operational, max_weekly_overtime_hours: Number(v) || 8 } })}
              />
            </div>
          </details>

          <button
            type="button"
            onClick={() => runCalculate(inputs, (config.shifts || []).length || 3)}
            disabled={calculating}
            className="w-full inline-flex items-center justify-center gap-2 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 py-2.5 text-sm font-semibold text-white shadow-sm"
          >
            <Calculator className="h-4 w-4" />
            {calculating ? "Calculating..." : "Calculate What We Need & Who Is Assigned"}
          </button>
        </div>

        {/* RIGHT PANEL: Immediate Results — What All We Need + Who Is Assigned */}
        <div className="lg:col-span-7 space-y-4">
          {plan && calc && (
            <>
              {/* 1. Headline Workforce Result */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <ResultTile
                  label="Total Needed"
                  value={`${calc.recommended_headcount} Agents`}
                  sub={`Workload ${fp.workload_headcount} | Cov ${fp.minimum_coverage_headcount} | Int ${fp.interval_staffing_headcount}`}
                  highlight
                />
                <ResultTile
                  label="Currently Active"
                  value={`${calc.active_employees} Agents`}
                  sub={
                    calc.staffing_gap_agents > 0
                      ? `Shortfall: hire ${calc.staffing_gap_agents} more`
                      : `Balanced (${Math.abs(calc.staffing_gap_agents)} surplus)`
                  }
                  danger={calc.staffing_gap_agents > 0}
                />
                <ResultTile
                  label="Total Workload"
                  value={`${calc.total_workload_hours} hrs`}
                  sub={`${calc.total_monthly_volume.toLocaleString()} interactions/mo`}
                />
                <ResultTile
                  label="Agent Capacity"
                  value={`${calc.productive_capacity_per_agent} hrs`}
                  sub={`Occ: ${wf.occupancy_pct}% | Util: ${wf.utilization_pct}%`}
                />
              </div>

              {/* 2. What All We Need by Shift (Morning / Evening / Night) */}
              <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden shadow-sm">
                <div className="border-b border-slate-200 dark:border-slate-800 px-4 py-2.5 flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wide text-slate-700 dark:text-slate-200">
                    What We Need by Shift (24×7 Staffing Blueprint)
                  </span>
                  <span className="text-[11px] text-slate-500">
                    Paid: {wf.paid_hours}h • Productive: {wf.productive_hours}h
                  </span>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500">
                      <tr>
                        <th className="px-3 py-2 text-left">Shift</th>
                        <th className="px-3 py-2 text-right">Min/Day</th>
                        <th className="px-3 py-2 text-right">Needed Pool</th>
                        <th className="px-3 py-2 text-right">Assigned</th>
                        <th className="px-3 py-2 text-right">To Hire</th>
                        <th className="px-3 py-2 text-left">Assigned Staff IDs</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                      {plan.shift_needs.map((sh: any) => (
                        <tr key={sh.shift_code}>
                          <td className="px-3 py-2 font-semibold">
                            {sh.shift_name} ({sh.shift_code})
                            <div className="text-[10px] text-slate-400 font-normal">{sh.window}</div>
                          </td>
                          <td className="px-3 py-2 text-right">{sh.min_daily_required}</td>
                          <td className="px-3 py-2 text-right font-bold text-blue-600">{sh.recommended_pool_size}</td>
                          <td className="px-3 py-2 text-right">{sh.currently_assigned_pool}</td>
                          <td className="px-3 py-2 text-right">
                            {sh.shortfall > 0 ? (
                              <span className="rounded bg-red-100 text-red-700 px-1.5 py-0.5 font-bold">-{sh.shortfall}</span>
                            ) : (
                              <span className="text-emerald-600 font-semibold">OK</span>
                            )}
                          </td>
                          <td className="px-3 py-2 text-slate-500 font-mono">
                            {sh.assigned_employee_codes.length > 0 ? sh.assigned_employee_codes.join(", ") : "None assigned"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* 3. What All We Need by Channel & Skill */}
              <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden shadow-sm">
                <div className="border-b border-slate-200 dark:border-slate-800 px-4 py-2.5 text-xs font-bold uppercase tracking-wide text-slate-700 dark:text-slate-200">
                  What We Need by Channel & Skill
                </div>
                <table className="w-full text-xs">
                  <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500">
                    <tr>
                      <th className="px-3 py-2 text-left">Channel</th>
                      <th className="px-3 py-2 text-right">Workload</th>
                      <th className="px-3 py-2 text-right">FTE Needed</th>
                      <th className="px-3 py-2 text-left">Required Skill</th>
                      <th className="px-3 py-2 text-right">Skilled Staff</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                    {plan.channel_needs.map((ch: any) => (
                      <tr key={ch.channel}>
                        <td className="px-3 py-2 font-medium">{ch.display_name}</td>
                        <td className="px-3 py-2 text-right">{ch.workload_hours} h ({ch.share_pct}%)</td>
                        <td className="px-3 py-2 text-right font-bold text-blue-600">{ch.fte_needed} FTE</td>
                        <td className="px-3 py-2">{ch.required_skill}</td>
                        <td className="px-3 py-2 text-right font-semibold">{ch.skilled_employees_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* 4. Who & What They Are Assigned */}
              <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden shadow-sm">
                <div className="border-b border-slate-200 dark:border-slate-800 px-4 py-2.5 flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wide text-slate-700 dark:text-slate-200 flex items-center gap-1.5">
                    <Users className="h-3.5 w-3.5 text-blue-600" />
                    <span>Who & What They Are Assigned ({plan.assigned_staff.length})</span>
                  </span>
                  <div className="flex gap-2 text-[11px]">
                    <Link to="/employees" className="text-blue-600 hover:underline font-medium">Manage Team</Link>
                    <Link to="/roster" className="text-blue-600 hover:underline font-medium">Open Roster</Link>
                  </div>
                </div>
                {plan.assigned_staff.length === 0 ? (
                  <div className="p-4 text-xs text-slate-500">
                    No employees in the database yet. You need <strong>{calc.recommended_headcount}</strong> agents total (
                    {plan.shift_needs.map((s: any) => `${s.shift_name}: ${s.recommended_pool_size}`).join(", ")}).{" "}
                    <Link to="/employees" className="text-blue-600 underline font-semibold">Add employees in Team & Leaves</Link>.
                  </div>
                ) : (
                  <div className="max-h-60 overflow-y-auto overflow-x-auto">
                    <table className="w-full text-xs">
                      <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500">
                        <tr>
                          <th className="px-3 py-2 text-left">Employee</th>
                          <th className="px-3 py-2 text-left">Assigned Shift</th>
                          <th className="px-3 py-2 text-left">Skills</th>
                          <th className="px-3 py-2 text-left">Weekly Roster Assignment</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                        {plan.assigned_staff.map((emp: any) => (
                          <tr key={emp.employee_id}>
                            <td className="px-3 py-2 font-medium whitespace-nowrap">
                              <span className="font-mono text-blue-600 mr-1">{emp.employee_code}</span>
                              {emp.full_name}
                            </td>
                            <td className="px-3 py-2 whitespace-nowrap">{emp.primary_shift}</td>
                            <td className="px-3 py-2">{emp.skills.slice(0, 3).join(", ")}</td>
                            <td className="px-3 py-2 font-mono text-[11px] text-slate-500">{emp.weekly_schedule}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};

const TypeInput: React.FC<{ label: string; value: string; onChange: (val: string) => void }> = ({
  label, value, onChange,
}) => (
  <div>
    <label className="block text-[11px] font-medium text-slate-600 dark:text-slate-300 mb-0.5 truncate">{label}</label>
    <input
      type="text"
      inputMode="decimal"
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="w-full rounded-md border border-slate-300 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800/50 px-2.5 py-1.5 text-xs font-medium text-slate-900 dark:text-white focus:border-blue-500 focus:outline-none"
    />
  </div>
);

const ResultTile: React.FC<{ label: string; value: string; sub: string; highlight?: boolean; danger?: boolean }> = ({
  label, value, sub, highlight, danger,
}) => (
  <div
    className={`rounded-xl border p-3 ${
      danger
        ? "border-red-300 bg-red-50/70 dark:border-red-800 dark:bg-red-950/30"
        : highlight
        ? "border-blue-500 bg-blue-50/70 dark:bg-blue-950/40"
        : "border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900"
    }`}
  >
    <div className="text-[11px] text-slate-500 dark:text-slate-400">{label}</div>
    <div className={`mt-0.5 text-lg font-bold ${danger ? "text-red-600 dark:text-red-400" : "text-slate-900 dark:text-white"}`}>
      {value}
    </div>
    <div className="mt-0.5 text-[10px] text-slate-500 dark:text-slate-400 truncate" title={sub}>{sub}</div>
  </div>
);

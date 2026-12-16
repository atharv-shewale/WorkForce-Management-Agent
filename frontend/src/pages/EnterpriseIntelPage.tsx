import React, { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { DollarSign, Play, Sliders } from "lucide-react";
import { apiRequest } from "../api/client";
import { useAuth } from "../context/AuthContext";

export const EnterpriseIntelPage: React.FC = () => {
  const { hasRole } = useAuth();
  const canViewFinance = hasRole(["Super Admin", "Workforce Manager", "Service Desk Manager"]);

  const [tab, setTab] = useState<"whatif" | "demand" | "financial">("whatif");
  const [whatIfForm, setWhatIfForm] = useState({
    scenario_name: "Growth + Attrition + Client Onboarding",
    volume_increase_pct: 15,
    aht_increase_pct: 5,
    shrinkage_delta_pp: 3,
    attrition_agents: 2,
    absenteeism_spike_pp: 2,
    new_client_calls: 400,
    new_client_emails: 800,
    new_client_tickets: 1000,
    extra_agents_per_shift: 0,
    target_sl_pct: 80,
    target_asa_seconds: 20,
  });
  const [whatIfResult, setWhatIfResult] = useState<any>(null);

  const [intervalMins, setIntervalMins] = useState(30);
  const [targetDate, setTargetDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [peakMult, setPeakMult] = useState(1.0);
  const [demandData, setDemandData] = useState<any>(null);
  const [fva, setFva] = useState<any>(null);
  const [financials, setFinancials] = useState<any>(null);

  const runWhatIf = async () => {
    const res = await apiRequest<any>("/enterprise/what-if", {
      method: "POST",
      body: JSON.stringify(whatIfForm),
    });
    setWhatIfResult(res);
  };

  const loadDemand = async (mins = intervalMins, dt = targetDate, pm = peakMult) => {
    const [d, f] = await Promise.all([
      apiRequest<any>(`/enterprise/demand/intervals?interval_minutes=${mins}&target_date=${dt}&peak_multiplier=${pm}`),
      apiRequest<any>("/enterprise/demand/forecast-vs-actual"),
    ]);
    setDemandData(d);
    setFva(f);
  };

  const loadFinancials = async () => {
    if (!canViewFinance) return;
    const f = await apiRequest<any>("/enterprise/financial/summary");
    setFinancials(f);
  };

  useEffect(() => {
    runWhatIf();
    loadDemand();
    loadFinancials();
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900 dark:text-white">
          Management Intelligence, Interval Demand & Financial Planning
        </h1>
        <p className="text-xs text-slate-500 dark:text-slate-400">
          8-lever What-If simulations, 30/60-min seasonal & holiday demand modeling, forecast-vs-actual accuracy, and monthly cost analysis
        </p>
      </div>

      <div className="flex gap-2 border-b border-slate-200 dark:border-slate-800 pb-2">
        <button onClick={() => setTab("whatif")} className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${tab === "whatif" ? "bg-blue-600 text-white" : "text-slate-600 dark:text-slate-300"}`}>
          8-Lever What-If Intelligence
        </button>
        <button onClick={() => setTab("demand")} className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${tab === "demand" ? "bg-blue-600 text-white" : "text-slate-600 dark:text-slate-300"}`}>
          30/60-Min Interval Demand & Forecast vs Actual
        </button>
        {canViewFinance && (
          <button onClick={() => setTab("financial")} className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${tab === "financial" ? "bg-blue-600 text-white" : "text-slate-600 dark:text-slate-300"}`}>
            Financial Planning & Scenario Costs
          </button>
        )}
      </div>

      {tab === "whatif" && (
        <div className="space-y-5">
          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-4">
            <div className="flex items-center justify-between">
              <div className="text-sm font-semibold flex items-center gap-2">
                <Sliders className="h-4 w-4 text-blue-600" />
                <span>Configure What-If Levers</span>
              </div>
              <button onClick={runWhatIf} className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 text-white px-4 py-1.5 text-xs font-semibold">
                <Play className="h-3.5 w-3.5" />
                Run What-If Simulation
              </button>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-3 text-xs">
              <Num label="Volume Increase (%)" value={whatIfForm.volume_increase_pct} onChange={(v) => setWhatIfForm({ ...whatIfForm, volume_increase_pct: v })} />
              <Num label="AHT Increase (%)" value={whatIfForm.aht_increase_pct} onChange={(v) => setWhatIfForm({ ...whatIfForm, aht_increase_pct: v })} />
              <Num label="Shrinkage + (pp)" value={whatIfForm.shrinkage_delta_pp} onChange={(v) => setWhatIfForm({ ...whatIfForm, shrinkage_delta_pp: v })} />
              <Num label="Attrition (Agents)" value={whatIfForm.attrition_agents} onChange={(v) => setWhatIfForm({ ...whatIfForm, attrition_agents: v })} />
              <Num label="Absenteeism + (pp)" value={whatIfForm.absenteeism_spike_pp} onChange={(v) => setWhatIfForm({ ...whatIfForm, absenteeism_spike_pp: v })} />
              <Num label="New Client Calls" value={whatIfForm.new_client_calls} onChange={(v) => setWhatIfForm({ ...whatIfForm, new_client_calls: v })} />
              <Num label="New Client Emails" value={whatIfForm.new_client_emails} onChange={(v) => setWhatIfForm({ ...whatIfForm, new_client_emails: v })} />
              <Num label="New Client Tickets" value={whatIfForm.new_client_tickets} onChange={(v) => setWhatIfForm({ ...whatIfForm, new_client_tickets: v })} />
              <Num label="Extra Agents / Shift" value={whatIfForm.extra_agents_per_shift} onChange={(v) => setWhatIfForm({ ...whatIfForm, extra_agents_per_shift: v })} />
              <Num label="Target SL (%)" value={whatIfForm.target_sl_pct} onChange={(v) => setWhatIfForm({ ...whatIfForm, target_sl_pct: v })} />
              <Num label="Target ASA (sec)" value={whatIfForm.target_asa_seconds} onChange={(v) => setWhatIfForm({ ...whatIfForm, target_asa_seconds: v })} />
            </div>
          </div>

          {whatIfResult && (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <ImpactCard label="Required Headcount" value={`${whatIfResult.simulated.recommended_headcount} agents`} delta={`${whatIfResult.deltas.headcount_delta >= 0 ? "+" : ""}${whatIfResult.deltas.headcount_delta} vs baseline`} />
              <ImpactCard label="Projected Shift Coverage" value={`${whatIfResult.simulated.projected_shift_coverage_pct}%`} delta={`Remaining active: ${whatIfResult.simulated.remaining_staff} | Hires needed: ${whatIfResult.simulated.additional_hires_needed}`} />
              <ImpactCard label="Voice Service Level (Erlang C)" value={`${whatIfResult.simulated.projected_voice_sl_pct}%`} delta={`Peak voice seats: ${whatIfResult.simulated.peak_voice_agents}`} />
              <ImpactCard label="Monthly Operational Cost" value={`$${whatIfResult.simulated.financials.total_monthly_cost.toLocaleString()}`} delta={`${whatIfResult.deltas.monthly_cost_delta >= 0 ? "+" : ""}$${whatIfResult.deltas.monthly_cost_delta.toLocaleString()} vs baseline`} />
            </div>
          )}
        </div>
      )}

      {tab === "demand" && demandData && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-3 text-xs">
            <input type="date" value={targetDate} onChange={(e) => setTargetDate(e.target.value)} className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5" />
            <select value={intervalMins} onChange={(e) => setIntervalMins(Number(e.target.value))} className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5">
              <option value={30}>30-Minute Intervals (48/day)</option>
              <option value={60}>60-Minute Intervals (24/day)</option>
            </select>
            <input type="number" step="0.1" value={peakMult} onChange={(e) => setPeakMult(Number(e.target.value))} className="w-24 rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5" title="Peak Multiplier" />
            <button onClick={() => loadDemand(intervalMins, targetDate, peakMult)} className="rounded bg-blue-600 text-white px-3 py-1.5 font-semibold">Compute Interval Profile</button>
            <span className="text-slate-500">
              Pattern: <b>{demandData.day_type}</b> • Seasonality: <b>{demandData.seasonal_label} ({demandData.seasonal_multiplier}×)</b>
              {demandData.holiday_name ? ` • Holiday: ${demandData.holiday_name} (${demandData.holiday_multiplier}×)` : ""}
            </span>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
              <h2 className="text-sm font-semibold mb-3">{intervalMins}-Minute Interval Staffing Requirement</h2>
              <ResponsiveContainer width="100%" height={260}>
                <LineChart data={demandData.intervals}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#94a3b825" />
                  <XAxis dataKey="time_label" tick={{ fontSize: 10 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend />
                  <Line type="monotone" dataKey="required_rostered_total" name="Rostered Needed" stroke="#2563eb" strokeWidth={2} />
                  <Line type="monotone" dataKey="required_voice_agents" name="Voice Erlang C" stroke="#10b981" strokeWidth={2} />
                </LineChart>
              </ResponsiveContainer>
            </div>

            {fva && (
              <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
                <div className="flex items-center justify-between mb-3">
                  <h2 className="text-sm font-semibold">Forecast vs Actual Demand Accuracy</h2>
                  <span className="text-xs text-slate-500">MAPE: <b>{fva.mape_pct}%</b> | MAE: <b>{fva.mae}</b></span>
                </div>
                <ResponsiveContainer width="100%" height={260}>
                  <BarChart data={fva.rows.slice(0, 12)}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#94a3b825" />
                    <XAxis dataKey="channel" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Legend />
                    <Bar dataKey="forecast_volume" name="Forecast" fill="#64748b" />
                    <Bar dataKey="actual_volume" name="Actual" fill="#2563eb" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
        </div>
      )}

      {tab === "financial" && financials && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3">
            <ImpactCard label="Base Labor" value={`$${financials.current.base_labor_cost.toLocaleString()}`} delta={`${financials.current.headcount} agents`} />
            <ImpactCard label="Benefits" value={`$${financials.current.benefits_cost.toLocaleString()}`} delta={`${financials.config.benefits_overhead_pct}% overhead`} />
            <ImpactCard label="Night Allowance" value={`$${financials.current.night_allowance_cost.toLocaleString()}`} delta={`${financials.config.night_allowance_pct}% diff`} />
            <ImpactCard label="Weekend Allowance" value={`$${financials.current.weekend_allowance_cost.toLocaleString()}`} delta={`${financials.config.weekend_allowance_pct}% diff`} />
            <ImpactCard label="Overtime Cost" value={`$${financials.current.overtime_cost.toLocaleString()}`} delta={`${financials.current.overtime_hours}h approved`} />
            <ImpactCard label="Total Monthly Cost" value={`$${financials.current.total_monthly_cost.toLocaleString()}`} delta="Recurring + Onboarding" />
            <ImpactCard label="Cost / Interaction" value={`$${financials.current.cost_per_interaction}`} delta="Blended unit cost" />
          </div>

          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-x-auto">
            <div className="border-b border-slate-200 dark:border-slate-800 px-4 py-3 text-sm font-semibold flex items-center gap-2">
              <DollarSign className="h-4 w-4 text-emerald-600" />
              <span>Staffing Scenario Financial Comparison</span>
            </div>
            <table className="w-full text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500 uppercase">
                <tr>
                  <th className="px-4 py-2.5 text-left">Scenario</th>
                  <th className="px-4 py-2.5 text-right">Headcount</th>
                  <th className="px-4 py-2.5 text-right">Base + Benefits</th>
                  <th className="px-4 py-2.5 text-right">Allowances (Night/Wknd)</th>
                  <th className="px-4 py-2.5 text-right">Recruit & Train</th>
                  <th className="px-4 py-2.5 text-right">Total Monthly Cost</th>
                  <th className="px-4 py-2.5 text-right">Cost / Interaction</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                {financials.scenario_comparisons.map((sc: any) => (
                  <tr key={sc.scenario}>
                    <td className="px-4 py-2.5 font-semibold">{sc.scenario}</td>
                    <td className="px-4 py-2.5 text-right">{sc.headcount}</td>
                    <td className="px-4 py-2.5 text-right">${(sc.base_labor_cost + sc.benefits_cost).toLocaleString()}</td>
                    <td className="px-4 py-2.5 text-right">${(sc.night_allowance_cost + sc.weekend_allowance_cost).toLocaleString()}</td>
                    <td className="px-4 py-2.5 text-right">${(sc.recruitment_cost + sc.training_cost).toLocaleString()}</td>
                    <td className="px-4 py-2.5 text-right font-bold text-blue-600">${sc.total_monthly_cost.toLocaleString()}</td>
                    <td className="px-4 py-2.5 text-right">${sc.cost_per_interaction}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};

const Num: React.FC<{ label: string; value: number; onChange: (v: number) => void }> = ({ label, value, onChange }) => (
  <div>
    <label className="block text-[11px] text-slate-500 mb-1">{label}</label>
    <input type="number" value={value} onChange={(e) => onChange(Number(e.target.value))} className="w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1" />
  </div>
);

const ImpactCard: React.FC<{ label: string; value: string; delta: string }> = ({ label, value, delta }) => (
  <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
    <div className="text-[11px] text-slate-500">{label}</div>
    <div className="mt-1 text-xl font-bold text-slate-900 dark:text-white">{value}</div>
    <div className="mt-1 text-[11px] text-blue-600 dark:text-blue-400 font-medium">{delta}</div>
  </div>
);

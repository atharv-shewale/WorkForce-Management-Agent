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
import { Plus, Trash2 } from "lucide-react";
import { apiRequest } from "../api/client";
import { useAuth } from "../context/AuthContext";

export const ForecastingPage: React.FC = () => {
  const { hasRole } = useAuth();
  const canEdit = hasRole(["Super Admin", "Workforce Manager", "Service Desk Manager"]);

  const [scenarios, setScenarios] = useState<any[]>([]);
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [form, setForm] = useState({
    name: "Custom Peak Growth Scenario",
    description: "Custom volume & shrinkage sensitivity",
    call_volume: 2500,
    email_volume: 5000,
    ticket_volume: 5500,
    call_aht: 7,
    email_aht: 7,
    ticket_aht: 10,
    monthly_growth_pct: 5,
    shrinkage_pct: 30,
    working_days_per_week: 5,
    weekend_workload_pct: 22,
    horizon_months: 6,
  });

  const loadScenarios = async () => {
    const list = await apiRequest<any[]>("/forecast/scenarios");
    setScenarios(list);
  };

  useEffect(() => {
    loadScenarios();
  }, []);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiRequest("/forecast/scenarios", {
      method: "POST",
      body: JSON.stringify(form),
    });
    await loadScenarios();
  };

  const activeScenario = scenarios[selectedIdx];
  const comparisonData = scenarios.map((sc) => ({
    name: sc.name.split(":")[0],
    Baseline: sc.results.baseline_headcount,
    Final: sc.results.final_headcount,
    AdditionalHires: sc.results.additional_hires_needed,
  }));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900 dark:text-white">
          Workload Forecasting & Scenario Modeling
        </h1>
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Compare baseline, volume surge (+20% / +30% tickets), AHT reduction, and custom multi-month growth scenarios
        </p>
      </div>

      {/* Scenario Comparison Table */}
      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-x-auto">
        <table className="w-full text-xs">
          <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500 uppercase">
            <tr>
              <th className="px-4 py-3 text-left">Scenario</th>
              <th className="px-4 py-3 text-right">Calls</th>
              <th className="px-4 py-3 text-right">Emails</th>
              <th className="px-4 py-3 text-right">Tickets</th>
              <th className="px-4 py-3 text-right">Growth %/mo</th>
              <th className="px-4 py-3 text-right">Baseline HC</th>
              <th className="px-4 py-3 text-right">Horizon HC</th>
              <th className="px-4 py-3 text-right">Additional Hires</th>
              <th className="px-4 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
            {scenarios.map((sc, idx) => (
              <tr
                key={sc.id}
                onClick={() => setSelectedIdx(idx)}
                className={`cursor-pointer ${
                  idx === selectedIdx ? "bg-blue-50/70 dark:bg-blue-950/30" : "hover:bg-slate-50 dark:hover:bg-slate-800/40"
                }`}
              >
                <td className="px-4 py-3">
                  <div className="font-semibold text-slate-900 dark:text-white">{sc.name}</div>
                  <div className="text-[11px] text-slate-500">{sc.description}</div>
                </td>
                <td className="px-4 py-3 text-right">{sc.call_volume.toLocaleString()}</td>
                <td className="px-4 py-3 text-right">{sc.email_volume.toLocaleString()}</td>
                <td className="px-4 py-3 text-right">{sc.ticket_volume.toLocaleString()}</td>
                <td className="px-4 py-3 text-right">{sc.monthly_growth_pct}%</td>
                <td className="px-4 py-3 text-right font-semibold">{sc.results.baseline_headcount}</td>
                <td className="px-4 py-3 text-right font-bold text-blue-600">{sc.results.final_headcount}</td>
                <td className="px-4 py-3 text-right font-semibold text-amber-600">
                  +{sc.results.additional_hires_needed}
                </td>
                <td className="px-4 py-3 text-right">
                  {canEdit && idx >= 4 && (
                    <button
                      onClick={async (e) => {
                        e.stopPropagation();
                        await apiRequest(`/forecast/scenarios/${sc.id}`, { method: "DELETE" });
                        loadScenarios();
                      }}
                      className="text-red-500 hover:text-red-700"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
          <h2 className="text-sm font-semibold mb-3">Scenario Headcount Comparison</h2>
          <ResponsiveContainer width="100%" height={250}>
            <BarChart data={comparisonData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#94a3b825" />
              <XAxis dataKey="name" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Legend />
              <Bar dataKey="Baseline" fill="#64748b" radius={[4, 4, 0, 0]} />
              <Bar dataKey="Final" fill="#2563eb" radius={[4, 4, 0, 0]} />
              <Bar dataKey="AdditionalHires" name="Additional Hires" fill="#f59e0b" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>

        {activeScenario && (
          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
            <h2 className="text-sm font-semibold mb-3">
              {activeScenario.name} — Multi-Month Workload & Shift Demand
            </h2>
            <ResponsiveContainer width="100%" height={250}>
              <LineChart data={activeScenario.results.projections}>
                <CartesianGrid strokeDasharray="3 3" stroke="#94a3b825" />
                <XAxis dataKey="month_label" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend />
                <Line type="monotone" dataKey="total_workload_hours" name="Workload (hrs)" stroke="#2563eb" strokeWidth={2} />
                <Line type="monotone" dataKey="recommended_headcount" name="Required Agents" stroke="#10b981" strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>

      {/* Create Scenario Form */}
      {canEdit && (
        <form
          onSubmit={handleCreate}
          className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-4"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Create Custom Forecast Scenario</h2>
            <button
              type="submit"
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 px-3.5 py-1.5 text-xs font-semibold text-white"
            >
              <Plus className="h-3.5 w-3.5" />
              Save Scenario
            </button>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-3 text-xs">
            <div className="col-span-2">
              <label className="block text-[11px] text-slate-500 mb-1">Scenario Name</label>
              <input
                type="text"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                className="w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5"
              />
            </div>
            <Field label="Monthly Calls" value={form.call_volume} onChange={(v) => setForm({ ...form, call_volume: v })} />
            <Field label="Monthly Emails" value={form.email_volume} onChange={(v) => setForm({ ...form, email_volume: v })} />
            <Field label="Monthly Tickets" value={form.ticket_volume} onChange={(v) => setForm({ ...form, ticket_volume: v })} />
            <Field label="Growth % / mo" value={form.monthly_growth_pct} onChange={(v) => setForm({ ...form, monthly_growth_pct: v })} />
            <Field label="Call AHT (min)" value={form.call_aht} onChange={(v) => setForm({ ...form, call_aht: v })} />
            <Field label="Email AHT (min)" value={form.email_aht} onChange={(v) => setForm({ ...form, email_aht: v })} />
            <Field label="Ticket AHT (min)" value={form.ticket_aht} onChange={(v) => setForm({ ...form, ticket_aht: v })} />
            <Field label="Shrinkage (%)" value={form.shrinkage_pct} onChange={(v) => setForm({ ...form, shrinkage_pct: v })} />
            <Field label="Weekend Load (%)" value={form.weekend_workload_pct} onChange={(v) => setForm({ ...form, weekend_workload_pct: v })} />
            <Field label="Horizon (Months)" value={form.horizon_months} onChange={(v) => setForm({ ...form, horizon_months: v })} />
          </div>
        </form>
      )}
    </div>
  );
};

const Field: React.FC<{ label: string; value: number; onChange: (v: number) => void }> = ({ label, value, onChange }) => (
  <div>
    <label className="block text-[11px] text-slate-500 mb-1">{label}</label>
    <input
      type="number"
      step="0.5"
      value={value}
      onChange={(e) => onChange(Number(e.target.value))}
      className="w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5"
    />
  </div>
);

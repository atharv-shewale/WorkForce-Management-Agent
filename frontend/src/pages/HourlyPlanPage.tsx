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
import { Play } from "lucide-react";
import { apiRequest } from "../api/client";

export const HourlyPlanPage: React.FC = () => {
  const [params, setParams] = useState<any>(null);
  const [result, setResult] = useState<any>(null);
  const [loading, setLoading] = useState(false);

  const runAnalysis = async (p = params) => {
    if (!p) return;
    setLoading(true);
    try {
      const data = await apiRequest<any>("/calculator/erlang", {
        method: "POST",
        body: JSON.stringify(p),
      });
      setResult(data);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    Promise.all([apiRequest<any>("/config/all"), apiRequest<any>("/dashboard/summary")]).then(
      ([cfg, dash]) => {
        const vols: Record<string, number> = {};
        for (const v of cfg.volumes || []) vols[v.channel] = v.monthly_volume;
        const ahts: Record<string, any> = {};
        for (const a of cfg.ahts || []) ahts[a.channel] = a;

        const shiftCounts: Record<string, number> = { M: 0, E: 0, N: 0 };
        for (const row of dash.charts?.employee_shift_distribution || []) {
          if (row.shift.startsWith("Morning")) shiftCounts.M = Math.round(row.avg_daily_agents);
          if (row.shift.startsWith("Evening")) shiftCounts.E = Math.round(row.avg_daily_agents);
          if (row.shift.startsWith("Night")) shiftCounts.N = Math.round(row.avg_daily_agents);
        }

        const initParams = {
          monthly_calls: vols.calls ?? 0,
          monthly_emails: vols.emails ?? 0,
          monthly_tickets: vols.tickets ?? 0,
          call_aht_minutes: ahts.calls?.aht_minutes ?? 7,
          email_aht_minutes: ahts.emails?.aht_minutes ?? 7,
          ticket_aht_minutes: ahts.tickets?.aht_minutes ?? 10,
          target_sl_pct: ahts.calls?.target_sla_pct ?? 80,
          target_asa_seconds: ahts.calls?.target_sla_seconds ?? 20,
          max_occupancy_pct: ahts.calls?.max_occupancy_pct ?? 85,
          max_abandonment_pct: 5,
          shrinkage_pct: cfg.shrinkage?.total_shrinkage_pct ?? 30,
          peak_day_multiplier: 1.25,
          scheduled_agents_by_shift: shiftCounts,
        };
        setParams(initParams);
        runAnalysis(initParams);
      }
    );
  }, []);

  if (!params) {
    return <div className="p-6 text-sm text-slate-500">Loading live configuration for Erlang C planner...</div>;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-bold text-slate-900 dark:text-white">
            Hourly Demand, Erlang C & Backlog Ageing Planner
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Queueing validation initialized from your live database configuration and active roster shift staffing
          </p>
        </div>
        <button
          onClick={() => runAnalysis()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 px-4 py-2 text-xs font-semibold text-white"
        >
          <Play className="h-3.5 w-3.5" />
          {loading ? "Simulating..." : "Run Erlang C Simulation"}
        </button>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 text-xs">
        <NumInput label="Target SL (%)" value={params.target_sl_pct} onChange={(v) => setParams({ ...params, target_sl_pct: v })} />
        <NumInput label="Target ASA (sec)" value={params.target_asa_seconds} onChange={(v) => setParams({ ...params, target_asa_seconds: v })} />
        <NumInput label="Max Occupancy (%)" value={params.max_occupancy_pct} onChange={(v) => setParams({ ...params, max_occupancy_pct: v })} />
        <NumInput label="Max Abandon (%)" value={params.max_abandonment_pct} onChange={(v) => setParams({ ...params, max_abandonment_pct: v })} />
        <NumInput label="Peak Day Mult" step="0.05" value={params.peak_day_multiplier} onChange={(v) => setParams({ ...params, peak_day_multiplier: v })} />
        <NumInput label="Morning Scheduled" value={params.scheduled_agents_by_shift.M} onChange={(v) => setParams({ ...params, scheduled_agents_by_shift: { ...params.scheduled_agents_by_shift, M: v } })} />
        <NumInput label="Evening Scheduled" value={params.scheduled_agents_by_shift.E} onChange={(v) => setParams({ ...params, scheduled_agents_by_shift: { ...params.scheduled_agents_by_shift, E: v } })} />
        <NumInput label="Night Scheduled" value={params.scheduled_agents_by_shift.N} onChange={(v) => setParams({ ...params, scheduled_agents_by_shift: { ...params.scheduled_agents_by_shift, N: v } })} />
        <NumInput label="Monthly Calls" value={params.monthly_calls} onChange={(v) => setParams({ ...params, monthly_calls: v })} />
        <NumInput label="Call AHT (min)" value={params.call_aht_minutes} onChange={(v) => setParams({ ...params, call_aht_minutes: v })} />
        <NumInput label="Monthly Emails" value={params.monthly_emails} onChange={(v) => setParams({ ...params, monthly_emails: v })} />
        <NumInput label="Monthly Tickets" value={params.monthly_tickets} onChange={(v) => setParams({ ...params, monthly_tickets: v })} />
      </div>

      {result && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-3.5">
            <MetricBox label="Peak Demand Hour" value={result.summary.peak_hour} />
            <MetricBox label="Peak Voice Staff (Erlang C)" value={`${result.summary.peak_voice_agents_required} agents`} />
            <MetricBox label="Peak Total Rostered Needed" value={`${result.summary.peak_total_rostered_required} agents`} />
            <MetricBox label="Avg Projected Service Level" value={`${result.summary.avg_projected_sl_pct}%`} />
            <MetricBox label="End-of-Day Async Backlog" value={`${result.summary.total_end_of_day_backlog} items`} />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
              <h2 className="text-sm font-semibold mb-3">24-Hour Concurrent Staffing: Required vs Scheduled</h2>
              <ResponsiveContainer width="100%" height={260}>
                <BarChart data={result.hourly_profile}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#94a3b825" />
                  <XAxis dataKey="hour_label" tick={{ fontSize: 10 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="required_total_rostered" name="Required Rostered" fill="#ef4444" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="scheduled_raw_agents" name="Scheduled Shift Agents" fill="#2563eb" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>

            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
              <h2 className="text-sm font-semibold mb-3">Projected Service Level (%) & Async Backlog Carry-Over</h2>
              <ResponsiveContainer width="100%" height={260}>
                <LineChart data={result.hourly_profile}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#94a3b825" />
                  <XAxis dataKey="hour_label" tick={{ fontSize: 10 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend />
                  <Line type="monotone" dataKey="projected_actual_sl_pct" name="Projected SL %" stroke="#10b981" strokeWidth={2} />
                  <Line type="monotone" dataKey="ticket_backlog_end" name="Ticket Backlog" stroke="#f59e0b" strokeWidth={2} />
                  <Line type="monotone" dataKey="email_backlog_end" name="Email Backlog" stroke="#8b5cf6" strokeWidth={2} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden">
            <div className="border-b border-slate-200 dark:border-slate-800 px-4 py-3 text-sm font-semibold">
              Email & Ticket Ageing-Based Priority Queue
            </div>
            <table className="w-full text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500 uppercase">
                <tr>
                  <th className="px-4 py-2.5 text-left">Ageing Bucket</th>
                  <th className="px-4 py-2.5 text-right">Emails</th>
                  <th className="px-4 py-2.5 text-right">Tickets</th>
                  <th className="px-4 py-2.5 text-left">Priority Tier</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                {result.ageing_buckets.map((b: any) => (
                  <tr key={b.bucket}>
                    <td className="px-4 py-2.5 font-medium">{b.bucket}</td>
                    <td className="px-4 py-2.5 text-right">{b.emails}</td>
                    <td className="px-4 py-2.5 text-right">{b.tickets}</td>
                    <td className="px-4 py-2.5 font-semibold">{b.priority}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
};

const NumInput: React.FC<{ label: string; value: number; step?: string; onChange: (v: number) => void }> = ({
  label, value, step = "1", onChange,
}) => (
  <div>
    <label className="block text-[11px] font-medium text-slate-500 mb-1">{label}</label>
    <input
      type="number"
      step={step}
      value={value}
      onChange={(e) => onChange(Number(e.target.value))}
      className="w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1"
    />
  </div>
);

const MetricBox: React.FC<{ label: string; value: string }> = ({ label, value }) => (
  <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-3.5">
    <div className="text-[11px] text-slate-500">{label}</div>
    <div className="mt-1 text-lg font-bold text-slate-900 dark:text-white">{value}</div>
  </div>
);

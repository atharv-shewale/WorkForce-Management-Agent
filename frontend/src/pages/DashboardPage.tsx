import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AlertCircle,
  ArrowRight,
  Calendar,
  CheckCircle2,
  Clock,
  Gauge,
  Layers,
  ShieldAlert,
  TrendingUp,
  Users,
} from "lucide-react";
import { apiRequest } from "../api/client";

const COLORS = ["#2563eb", "#0ea5e9", "#8b5cf6", "#f59e0b", "#10b981"];

export const DashboardPage: React.FC = () => {
  const [data, setData] = useState<any>(null);
  const [rosters, setRosters] = useState<any[]>([]);
  const [selectedRosterId, setSelectedRosterId] = useState<string>("");
  const [startDate, setStartDate] = useState<string>("");
  const [endDate, setEndDate] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadDashboard = async (rid = selectedRosterId, sd = startDate, ed = endDate) => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams();
      if (rid) params.set("roster_id", rid);
      if (sd) params.set("start_date", sd);
      if (ed) params.set("end_date", ed);
      const q = params.toString() ? `?${params.toString()}` : "";
      const [summary, rosterList] = await Promise.all([
        apiRequest<any>(`/dashboard/summary${q}`),
        apiRequest<any[]>("/rosters"),
      ]);
      setData(summary);
      setRosters(rosterList);
    } catch (err: any) {
      setError(err.message || "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDashboard();
  }, []);

  if (loading && !data) {
    return (
      <div className="flex h-64 items-center justify-center text-sm text-slate-500">
        Loading executive WFM telemetry...
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded-xl border border-red-300 bg-red-50 dark:bg-red-950/40 p-4 text-sm text-red-700 dark:text-red-300">
        {error}
      </div>
    );
  }

  const k = data.kpis;
  const c = data.charts;

  const kpiCards = [
    { label: "Total Employees", value: k.total_employees, sub: "Active roster pool", icon: Users, accent: "text-blue-600 bg-blue-50 dark:bg-blue-950/60" },
    { label: "Required Headcount", value: k.required_headcount, sub: `Workload: ${k.workload_headcount} | Cov: ${k.coverage_headcount}`, icon: Layers, accent: "text-indigo-600 bg-indigo-50 dark:bg-indigo-950/60" },
    { label: "Available Employees", value: k.available_employees, sub: "Not on scheduled leave", icon: CheckCircle2, accent: "text-emerald-600 bg-emerald-50 dark:bg-emerald-950/60" },
    { label: "Monthly Interaction Vol", value: k.monthly_interaction_volume.toLocaleString(), sub: "Calls + Emails + Tickets", icon: TrendingUp, accent: "text-sky-600 bg-sky-50 dark:bg-sky-950/60" },
    { label: "Monthly Workload Hours", value: `${k.monthly_workload_hours.toLocaleString()} h`, sub: "Weighted AHT demand", icon: Clock, accent: "text-violet-600 bg-violet-50 dark:bg-violet-950/60" },
    { label: "Productive Capacity", value: `${k.productive_capacity_per_agent} h`, sub: "Per agent / month", icon: Gauge, accent: "text-cyan-600 bg-cyan-50 dark:bg-cyan-950/60" },
    { label: "Shrinkage Percentage", value: `${k.shrinkage_percentage}%`, sub: "Leave, breaks, training", icon: AlertCircle, accent: "text-amber-600 bg-amber-50 dark:bg-amber-950/60" },
    { label: "Staffing Gap", value: k.staffing_gap > 0 ? `-${k.staffing_gap}` : `+${Math.abs(k.staffing_gap)}`, sub: k.staffing_gap > 0 ? "Additional agents needed" : "Headcount balanced", icon: ShieldAlert, accent: k.staffing_gap > 0 ? "text-red-600 bg-red-50 dark:bg-red-950/60" : "text-emerald-600 bg-emerald-50 dark:bg-emerald-950/60" },
    { label: "Shift Coverage %", value: `${k.shift_coverage_percentage}%`, sub: data.active_roster ? data.active_roster.title : "No active roster", icon: Calendar, accent: "text-teal-600 bg-teal-50 dark:bg-teal-950/60" },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div>
          <h1 className="text-xl font-bold text-slate-900 dark:text-white">
            Executive Workforce Dashboard
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Real-time interaction workload, shrinkage capacity, and 24×7 three-shift coverage telemetry
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedRosterId}
            onChange={(e) => {
              setSelectedRosterId(e.target.value);
              loadDashboard(e.target.value, startDate, endDate);
            }}
            className="rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-1.5 text-xs"
          >
            <option value="">Latest Roster Week</option>
            {rosters.map((r) => (
              <option key={r.id} value={r.id}>
                {r.week_start_date} ({r.status})
              </option>
            ))}
          </select>
          <input
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className="rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1.5 text-xs"
          />
          <input
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className="rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1.5 text-xs"
          />
          <button
            onClick={() => loadDashboard(selectedRosterId, startDate, endDate)}
            className="rounded-lg bg-blue-600 hover:bg-blue-700 px-3 py-1.5 text-xs font-medium text-white"
          >
            Apply Filter
          </button>
        </div>
      </div>

      {/* Onboarding notice when DB has 0 real employees or no roster yet */}
      {(k.total_employees === 0 || !data.active_roster) && (
        <div className="rounded-xl border border-blue-300 dark:border-blue-800 bg-blue-50/70 dark:bg-blue-950/30 p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div className="text-xs text-slate-700 dark:text-slate-200">
            <div className="font-bold text-slate-900 dark:text-white">
              {k.total_employees === 0
                ? "Workspace Ready — Add Your Real Team"
                : "Employees Added — Generate Your First Shift Roster"}
            </div>
            <p className="mt-0.5">
              {k.total_employees === 0
                ? `No mock employees exist in the database. Based on your configured volumes, you need ${k.required_headcount} agents.`
                : `You have ${k.total_employees} active employee(s). Open Shift Roster to run OR-Tools optimization.`}
            </p>
          </div>
          <Link
            to={k.total_employees === 0 ? "/employees" : "/roster"}
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 px-3.5 py-2 text-xs font-semibold text-white shrink-0"
          >
            <span>{k.total_employees === 0 ? "Add Employees" : "Generate Roster"}</span>
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      )}

      {/* 9 KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5 gap-3.5">
        {kpiCards.map((card) => {
          const Icon = card.icon;
          return (
            <div
              key={card.label}
              className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 shadow-sm"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-500 dark:text-slate-400">
                  {card.label}
                </span>
                <div className={`rounded-lg p-1.5 ${card.accent}`}>
                  <Icon className="h-4 w-4" />
                </div>
              </div>
              <div className="mt-2 text-2xl font-bold text-slate-900 dark:text-white">
                {card.value}
              </div>
              <div className="mt-1 text-[11px] text-slate-500 dark:text-slate-400 truncate">
                {card.sub}
              </div>
            </div>
          );
        })}
      </div>

      {/* 8 Interactive Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* 1. Monthly interaction volume by channel */}
        <ChartCard title="1. Monthly Interaction Volume by Channel">
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={c.channel_volume}>
              <CartesianGrid strokeDasharray="3 3" stroke="#94a3b825" />
              <XAxis dataKey="channel" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Bar dataKey="volume" name="Monthly Interactions" radius={[6, 6, 0, 0]}>
                {c.channel_volume.map((_: any, idx: number) => (
                  <Cell key={idx} fill={COLORS[idx % COLORS.length]} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        {/* 2. Workload distribution by channel */}
        <ChartCard title="2. Workload Distribution by Channel (Hours)">
          <ResponsiveContainer width="100%" height={240}>
            <PieChart>
              <Pie
                data={c.workload_distribution}
                dataKey="workload_hours"
                nameKey="channel"
                cx="50%"
                cy="50%"
                innerRadius={55}
                outerRadius={88}
                label={(e: any) => `${e.channel}: ${e.workload_hours}h`}
              >
                {c.workload_distribution.map((_: any, idx: number) => (
                  <Cell key={idx} fill={COLORS[idx % COLORS.length]} />
                ))}
              </Pie>
              <Tooltip />
              <Legend />
            </PieChart>
          </ResponsiveContainer>
        </ChartCard>

        {/* 3. Employee distribution by shift */}
        <ChartCard title="3. Employee Distribution by Shift (Weekly Shift-Days & Avg Daily)">
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={c.employee_shift_distribution}>
              <CartesianGrid strokeDasharray="3 3" stroke="#94a3b825" />
              <XAxis dataKey="shift" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Legend />
              <Bar dataKey="assigned_shifts_week" name="Weekly Shift-Days" fill="#2563eb" radius={[6, 6, 0, 0]} />
              <Bar dataKey="avg_daily_agents" name="Avg Daily Agents" fill="#10b981" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        {/* 4. Daily staffing coverage */}
        <ChartCard title="4. Daily Staffing Coverage (Scheduled vs Required)">
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={c.daily_staffing_coverage}>
              <CartesianGrid strokeDasharray="3 3" stroke="#94a3b825" />
              <XAxis dataKey="day" tick={{ fontSize: 10 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Legend />
              <Bar dataKey="Morning" stackId="a" fill="#2563eb" />
              <Bar dataKey="Evening" stackId="a" fill="#d97706" />
              <Bar dataKey="Night" stackId="a" fill="#7c3aed" />
              <Line type="monotone" dataKey="required" name="Required" stroke="#ef4444" strokeWidth={2} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        {/* 5. Weekly off distribution */}
        <ChartCard title="5. Weekly Off Distribution Across Weekdays & Weekends">
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={c.weekly_off_distribution}>
              <CartesianGrid strokeDasharray="3 3" stroke="#94a3b825" />
              <XAxis dataKey="day" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Bar dataKey="weekly_offs" name="Agents on Weekly Off" fill="#64748b" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        {/* 6. Monthly headcount requirement */}
        <ChartCard title="6. Monthly Headcount Requirement Trajectory">
          <ResponsiveContainer width="100%" height={240}>
            <LineChart data={c.monthly_headcount_requirement}>
              <CartesianGrid strokeDasharray="3 3" stroke="#94a3b825" />
              <XAxis dataKey="month" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Legend />
              <Line type="monotone" dataKey="recommended_headcount" name="Recommended HC" stroke="#2563eb" strokeWidth={2.5} />
              <Line type="monotone" dataKey="workload_headcount" name="Workload HC" stroke="#0ea5e9" strokeDasharray="4 4" />
              <Line type="monotone" dataKey="current_staff" name="Current Staff" stroke="#10b981" strokeWidth={2} />
            </LineChart>
          </ResponsiveContainer>
        </ChartCard>

        {/* 7. Workload vs available capacity */}
        <ChartCard title="7. Monthly Workload vs Available Productive Capacity (Hours)">
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={c.workload_vs_capacity}>
              <CartesianGrid strokeDasharray="3 3" stroke="#94a3b825" />
              <XAxis dataKey="metric" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Legend />
              <Bar dataKey="required_workload" name="Required Workload (h)" fill="#f59e0b" radius={[6, 6, 0, 0]} />
              <Bar dataKey="available_capacity" name="Net Productive Capacity (h)" fill="#10b981" radius={[6, 6, 0, 0]} />
              <Bar dataKey="gross_capacity" name="Gross Rostered Hours (h)" fill="#94a3b8" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        {/* 8. Shift-wise staffing shortage */}
        <ChartCard title="8. Shift-Wise Staffing Required vs Scheduled & Shortages">
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={c.shift_wise_shortage}>
              <CartesianGrid strokeDasharray="3 3" stroke="#94a3b825" />
              <XAxis dataKey="shift" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Legend />
              <Bar dataKey="required" name="Required Weekly Slots" fill="#64748b" radius={[6, 6, 0, 0]} />
              <Bar dataKey="scheduled" name="Scheduled Slots" fill="#2563eb" radius={[6, 6, 0, 0]} />
              <Bar dataKey="shortage" name="Shortage Slots" fill="#ef4444" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>
      </div>
    </div>
  );
};

const ChartCard: React.FC<{ title: string; children: React.ReactNode }> = ({ title, children }) => (
  <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 shadow-sm">
    <h2 className="text-sm font-semibold text-slate-800 dark:text-slate-100 mb-3">{title}</h2>
    {children}
  </div>
);

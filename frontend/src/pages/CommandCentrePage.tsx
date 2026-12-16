import React, { useEffect, useState } from "react";
import { CheckCircle2, Radio, RefreshCw, ShieldAlert, UserCheck, Wrench } from "lucide-react";
import { apiRequest } from "../api/client";
import { useAuth } from "../context/AuthContext";

const STATES = ["Available", "Logged In", "On Call", "Handling Ticket", "On Break", "Training", "Absent", "Offline"];

export const CommandCentrePage: React.FC = () => {
  const { user, hasRole } = useAuth();
  const canManage = hasRole(["Super Admin", "Workforce Manager", "Service Desk Manager", "Team Lead"]);

  const [tab, setTab] = useState<"live" | "itsm" | "resilience">("live");
  const [cc, setCc] = useState<any>(null);
  const [itsm, setItsm] = useState<any>(null);
  const [overtime, setOvertime] = useState<any[]>([]);
  const [crossTraining, setCrossTraining] = useState<any[]>([]);
  const [replacements, setReplacements] = useState<any[]>([]);
  const [repShift, setRepShift] = useState("M");
  const [repDate, setRepDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const [newTicket, setNewTicket] = useState({
    ticket_key: `INC-${Math.floor(1100 + Math.random() * 8800)}`,
    channel: "tickets",
    subject: "",
    priority: "P2",
    severity: "Sev2",
    is_major_incident: false,
    actual_handling_minutes: 12,
    elapsed_resolution_minutes: 45,
  });

  const [otForm, setOtForm] = useState({
    employee_id: 1,
    work_date: new Date().toISOString().slice(0, 10),
    hours: 4,
    request_type: "overtime",
    reason: "",
  });

  const loadAll = async () => {
    try {
      const [ccRes, itsmRes, otRes, ctRes] = await Promise.all([
        apiRequest<any>("/enterprise/command-centre"),
        apiRequest<any>("/enterprise/itsm/tickets"),
        apiRequest<any[]>("/enterprise/resilience/overtime"),
        apiRequest<any[]>("/enterprise/resilience/cross-training"),
      ]);
      setCc(ccRes);
      setItsm(itsmRes);
      setOvertime(otRes);
      setCrossTraining(ctRes);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const updatePresence = async (employeeId: number, state: string, activeChannel = "calls") => {
    setErr(null);
    try {
      await apiRequest("/enterprise/command-centre/presence", {
        method: "PUT",
        body: JSON.stringify({ employee_id: employeeId, state, active_channel: activeChannel }),
      });
      await loadAll();
      setMsg(`Updated live presence state to '${state}'.`);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleCreateTicket = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      await apiRequest("/enterprise/itsm/tickets", { method: "POST", body: JSON.stringify(newTicket) });
      setNewTicket({ ...newTicket, ticket_key: `INC-${Math.floor(1100 + Math.random() * 8800)}`, subject: "" });
      await loadAll();
      setMsg("ITSM ticket created.");
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleReassignMajor = async (ticketId: number, empId: number) => {
    setErr(null);
    try {
      await apiRequest("/enterprise/itsm/major-incident-reassign", {
        method: "POST",
        body: JSON.stringify({ ticket_id: ticketId, employee_id: empId, from_channel: "emails/tickets", to_role: "Major Incident Bridge" }),
      });
      await loadAll();
      setMsg("Agent reassigned to Major Incident Bridge.");
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const findReplacements = async () => {
    const res = await apiRequest<any[]>(`/enterprise/resilience/replacements?target_date=${repDate}&shift_code=${repShift}`);
    setReplacements(res);
  };

  const submitOvertime = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      await apiRequest("/enterprise/resilience/overtime", { method: "POST", body: JSON.stringify(otForm) });
      await loadAll();
      setMsg("Overtime / emergency staffing request logged.");
    } catch (e: any) {
      setErr(e.message);
    }
  };

  if (!cc) return <div className="p-6 text-sm text-slate-500">Loading Command Centre...</div>;
  const m = cc.metrics;

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold text-slate-900 dark:text-white">
              Real-Time Operations Command Centre & ITSM
            </h1>
            <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 dark:bg-emerald-950 px-2.5 py-0.5 text-[10px] font-semibold text-emerald-700 dark:text-emerald-300">
              <Radio className="h-3 w-3" />
              Live DB Telemetry (Zero Simulated Data)
            </span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Active Shift: {cc.current_shift_code} • Roster: {cc.roster_linked || "No active week roster"} • As of {new Date(cc.timestamp).toLocaleTimeString()}
          </p>
        </div>
        <button onClick={loadAll} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-medium">
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh Live State
        </button>
      </div>

      {msg && <div className="rounded-lg border border-emerald-300 bg-emerald-50 dark:bg-emerald-950/40 px-4 py-2 text-xs text-emerald-700 dark:text-emerald-300">{msg}</div>}
      {err && <div className="rounded-lg border border-red-300 bg-red-50 dark:bg-red-950/40 px-4 py-2 text-xs text-red-700 dark:text-red-300">{err}</div>}

      <div className="flex gap-2 border-b border-slate-200 dark:border-slate-800 pb-2">
        {[
          ["live", "Live Command Centre"],
          ["itsm", `ITSM Lifecycle & Major Incidents (${itsm?.tickets?.length || 0})`],
          ["resilience", "Workforce Resilience & Overtime"],
        ].map(([k, lbl]) => (
          <button
            key={k}
            onClick={() => setTab(k as any)}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
              tab === k ? "bg-blue-600 text-white" : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
            }`}
          >
            {lbl}
          </button>
        ))}
      </div>

      {tab === "live" && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
            <Tile label="Scheduled (Shift)" value={m.scheduled_agents_current_shift} />
            <Tile label="Logged-In Agents" value={m.logged_in_agents} />
            <Tile label="Available Agents" value={m.available_agents} />
            <Tile label="On Break" value={m.agents_on_break} />
            <Tile label="Absenteeism" value={m.absenteeism_count} danger={m.absenteeism_count > 0} />
            <Tile label="Shift Coverage %" value={`${m.shift_coverage_pct}%`} />
            <Tile label="Active Voice Queue" value={m.active_voice_queue} />
            <Tile label="Pending Emails" value={m.pending_emails} />
            <Tile label="Open Tickets" value={m.open_tickets} />
            <Tile label="SLA Risks" value={m.sla_risks_count} danger={m.sla_risks_count > 0} />
            <Tile label="Major Incidents" value={m.major_incidents_active} danger={m.major_incidents_active > 0} />
            <Tile label="Staffing Shortages" value={m.staffing_shortages} danger={m.staffing_shortages > 0} />
          </div>

          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-x-auto">
            <div className="border-b border-slate-200 dark:border-slate-800 px-4 py-3 text-sm font-semibold">
              Live Agent Presence Sessions (Check-In / State Control)
            </div>
            <table className="w-full text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500 uppercase">
                <tr>
                  <th className="px-4 py-2.5 text-left">Agent</th>
                  <th className="px-4 py-2.5 text-left">Scheduled Today</th>
                  <th className="px-4 py-2.5 text-left">Current State</th>
                  <th className="px-4 py-2.5 text-left">Active Channel / Notes</th>
                  <th className="px-4 py-2.5 text-right">Update Presence</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                {cc.agents.map((a: any) => {
                  const canUpdateThis = canManage || user?.employee_id === a.employee_id;
                  return (
                    <tr key={a.employee_id}>
                      <td className="px-4 py-2.5 font-medium">
                        <span className="font-mono text-blue-600 mr-1.5">{a.employee_code}</span>
                        {a.full_name}
                      </td>
                      <td className="px-4 py-2.5">{a.scheduled_today ? "Scheduled" : "Off / Unscheduled"}</td>
                      <td className="px-4 py-2.5">
                        <span className="rounded-full bg-slate-100 dark:bg-slate-800 px-2 py-0.5 font-semibold">
                          {a.state}
                        </span>
                      </td>
                      <td className="px-4 py-2.5 text-slate-500">{a.active_channel || "-"} {a.notes ? `• ${a.notes}` : ""}</td>
                      <td className="px-4 py-2.5 text-right">
                        {canUpdateThis && (
                          <select
                            value={a.state}
                            onChange={(e) => updatePresence(a.employee_id, e.target.value)}
                            className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1"
                          >
                            {STATES.map((st) => <option key={st} value={st}>{st}</option>)}
                          </select>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "itsm" && itsm && (
        <div className="space-y-5">
          <form onSubmit={handleCreateTicket} className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-3 text-xs">
            <div className="font-semibold text-sm">Log ITSM Ticket / Incident</div>
            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2.5">
              <input required placeholder="Ticket Key" value={newTicket.ticket_key} onChange={(e) => setNewTicket({ ...newTicket, ticket_key: e.target.value })} className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1.5" />
              <input required placeholder="Subject" value={newTicket.subject} onChange={(e) => setNewTicket({ ...newTicket, subject: e.target.value })} className="col-span-2 rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1.5" />
              <select value={newTicket.channel} onChange={(e) => setNewTicket({ ...newTicket, channel: e.target.value })} className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1.5">
                <option value="tickets">Tickets</option>
                <option value="emails">Emails</option>
                <option value="calls">Calls</option>
              </select>
              <select value={newTicket.priority} onChange={(e) => setNewTicket({ ...newTicket, priority: e.target.value })} className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1.5">
                <option value="P1">P1 (Critical)</option>
                <option value="P2">P2 (High)</option>
                <option value="P3">P3 (Medium)</option>
                <option value="P4">P4 (Low)</option>
              </select>
              <label className="inline-flex items-center gap-1.5 px-2">
                <input type="checkbox" checked={newTicket.is_major_incident} onChange={(e) => setNewTicket({ ...newTicket, is_major_incident: e.target.checked })} />
                <span>Major Incident</span>
              </label>
              <button type="submit" className="rounded bg-blue-600 text-white font-semibold px-3 py-1.5">Create Ticket</button>
            </div>
          </form>

          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500 uppercase">
                <tr>
                  <th className="px-4 py-2.5 text-left">Key</th>
                  <th className="px-4 py-2.5 text-left">Subject</th>
                  <th className="px-4 py-2.5 text-left">Priority / Sev</th>
                  <th className="px-4 py-2.5 text-right">Agent Handle Time</th>
                  <th className="px-4 py-2.5 text-right">Elapsed Resolution</th>
                  <th className="px-4 py-2.5 text-left">Status / Reopens</th>
                  <th className="px-4 py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                {itsm.tickets.map((t: any) => (
                  <tr key={t.id}>
                    <td className="px-4 py-2.5 font-mono font-bold">
                      {t.ticket_key}
                      {t.is_major_incident && (
                        <span className="ml-1.5 rounded bg-red-100 text-red-700 px-1.5 py-0.5 text-[10px]">MI</span>
                      )}
                    </td>
                    <td className="px-4 py-2.5">{t.subject}</td>
                    <td className="px-4 py-2.5">{t.priority} / {t.severity}</td>
                    <td className="px-4 py-2.5 text-right font-semibold">{t.actual_handling_minutes} min</td>
                    <td className="px-4 py-2.5 text-right">
                      <span className={t.sla_breach_risk ? "text-red-600 font-bold" : ""}>
                        {t.elapsed_resolution_minutes} / {t.resolution_sla_minutes} min
                      </span>
                    </td>
                    <td className="px-4 py-2.5">{t.status} (Reopened: {t.reopen_count})</td>
                    <td className="px-4 py-2.5 text-right space-x-2">
                      {t.status !== "Resolved" ? (
                        <button onClick={async () => { await apiRequest(`/enterprise/itsm/tickets/${t.id}`, { method: "PATCH", body: JSON.stringify({ status: "Resolved" }) }); loadAll(); }} className="text-emerald-600 hover:underline">Resolve</button>
                      ) : (
                        <button onClick={async () => { await apiRequest(`/enterprise/itsm/tickets/${t.id}`, { method: "PATCH", body: JSON.stringify({ reopen: true }) }); loadAll(); }} className="text-amber-600 hover:underline">Reopen</button>
                      )}
                      {canManage && t.status !== "Resolved" && (
                        <button onClick={() => handleReassignMajor(t.id, cc.agents[0]?.employee_id || 1)} className="text-blue-600 hover:underline">
                          Assign MI Bridge
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "resilience" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {/* Absence Replacement Finder */}
          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-3 text-xs">
            <div className="flex items-center justify-between">
              <div className="font-semibold text-sm flex items-center gap-1.5">
                <UserCheck className="h-4 w-4 text-blue-600" />
                <span>Absence Replacement & On-Call Finder</span>
              </div>
              <div className="flex gap-2">
                <input type="date" value={repDate} onChange={(e) => setRepDate(e.target.value)} className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1" />
                <select value={repShift} onChange={(e) => setRepShift(e.target.value)} className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1">
                  <option value="M">Morning</option>
                  <option value="E">Evening</option>
                  <option value="N">Night</option>
                </select>
                <button onClick={findReplacements} className="rounded bg-blue-600 text-white px-3 py-1 font-semibold">Find</button>
              </div>
            </div>
            <div className="divide-y divide-slate-200 dark:divide-slate-800">
              {replacements.length === 0 ? (
                <div className="py-4 text-slate-400">Click Find to list rest-compliant, eligible backup agents.</div>
              ) : (
                replacements.map((c) => (
                  <div key={c.employee_id} className="py-2 flex items-center justify-between">
                    <div>
                      <span className="font-mono font-bold text-blue-600 mr-1.5">{c.employee_code}</span>
                      <span className="font-medium">{c.full_name}</span>
                      <div className="text-[11px] text-slate-400">{c.rest_status} • {c.on_call_eligible ? "On-Call Eligible" : "Backup Pool"}</div>
                    </div>
                    <span className="rounded bg-emerald-100 text-emerald-700 px-2 py-0.5 font-semibold">Score {c.match_score}</span>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* Overtime & Emergency Staffing */}
          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-3 text-xs">
            <div className="font-semibold text-sm flex items-center gap-1.5">
              <Wrench className="h-4 w-4 text-amber-600" />
              <span>Overtime & Emergency Staffing Requests</span>
            </div>
            <form onSubmit={submitOvertime} className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              <select value={otForm.employee_id} onChange={(e) => setOtForm({ ...otForm, employee_id: Number(e.target.value) })} className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1">
                {cc.agents.map((a: any) => <option key={a.employee_id} value={a.employee_id}>{a.employee_code} — {a.full_name}</option>)}
              </select>
              <input type="date" value={otForm.work_date} onChange={(e) => setOtForm({ ...otForm, work_date: e.target.value })} className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1" />
              <input type="number" step="0.5" value={otForm.hours} onChange={(e) => setOtForm({ ...otForm, hours: Number(e.target.value) })} className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1" />
              <button type="submit" className="rounded bg-amber-600 text-white font-semibold px-3 py-1">Request OT</button>
            </form>
            <div className="divide-y divide-slate-200 dark:divide-slate-800 max-h-48 overflow-y-auto">
              {overtime.map((o) => (
                <div key={o.id} className="py-2 flex items-center justify-between">
                  <div>
                    <span className="font-semibold">{o.employee_code}</span> • {o.work_date} ({o.hours}h {o.request_type})
                  </div>
                  <span className="uppercase font-semibold text-blue-600">{o.status}</span>
                </div>
              ))}
            </div>
          </div>

          {/* Cross-Training */}
          <div className="lg:col-span-2 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 text-xs">
            <div className="font-semibold text-sm mb-2">Active Cross-Training & Ramp-Up Pipeline</div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              {crossTraining.map((ct) => (
                <div key={ct.id} className="rounded-lg border border-slate-200 dark:border-slate-800 p-3">
                  <div className="font-semibold">{ct.employee_code} — {ct.employee_name}</div>
                  <div className="text-slate-500">Target Skill: {ct.target_skill_name}</div>
                  <div className="mt-1 font-bold text-blue-600">{ct.progress_pct}% ({ct.status})</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

const Tile: React.FC<{ label: string; value: any; danger?: boolean }> = ({ label, value, danger }) => (
  <div className={`rounded-xl border p-3 ${danger ? "border-red-400 bg-red-50/70 dark:bg-red-950/30" : "border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900"}`}>
    <div className="text-[11px] text-slate-500">{label}</div>
    <div className={`mt-1 text-xl font-bold ${danger ? "text-red-600" : "text-slate-900 dark:text-white"}`}>{value}</div>
  </div>
);

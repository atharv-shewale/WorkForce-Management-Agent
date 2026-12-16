import React, { useState } from "react";
import { Calculator, Clock, Sliders, TrendingUp } from "lucide-react";
import { CalculatorPage } from "./CalculatorPage";
import { EnterpriseIntelPage } from "./EnterpriseIntelPage";
import { ForecastingPage } from "./ForecastingPage";
import { HourlyPlanPage } from "./HourlyPlanPage";

export const PlanningHubPage: React.FC<{ initialTab?: "calc" | "erlang" | "intel" | "forecast" }> = ({
  initialTab = "calc",
}) => {
  const [tab, setTab] = useState<"calc" | "erlang" | "intel" | "forecast">(initialTab);

  const tabs = [
    { key: "calc", label: "1. Headcount & Parameters", icon: Calculator },
    { key: "erlang", label: "2. Hourly Erlang C & SLA", icon: Clock },
    { key: "intel", label: "3. Demand, Cost & What-If", icon: Sliders },
    { key: "forecast", label: "4. Growth Scenarios", icon: TrendingUp },
  ] as const;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-2">
        {tabs.map((t) => {
          const Icon = t.icon;
          const active = tab === t.key;
          return (
            <button
              key={t.key}
              onClick={() => setTab(t.key)}
              className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-semibold transition-colors ${
                active
                  ? "bg-blue-600 text-white shadow-sm"
                  : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              <span>{t.label}</span>
            </button>
          );
        })}
      </div>

      {tab === "calc" && <CalculatorPage />}
      {tab === "erlang" && <HourlyPlanPage />}
      {tab === "intel" && <EnterpriseIntelPage />}
      {tab === "forecast" && <ForecastingPage />}
    </div>
  );
};

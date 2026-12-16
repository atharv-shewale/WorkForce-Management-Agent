import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { ThemeProvider } from "./context/ThemeContext";
import { AdminPage } from "./pages/AdminPage";
import { CommandCentrePage } from "./pages/CommandCentrePage";
import { DashboardPage } from "./pages/DashboardPage";
import { EmployeesPage } from "./pages/EmployeesPage";
import { PlanningHubPage } from "./pages/PlanningHubPage";
import { LoginPage } from "./pages/LoginPage";
import { ReportsPage } from "./pages/ReportsPage";
import { RosterPage } from "./pages/RosterPage";

const AppRoutes: React.FC = () => {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div className="flex h-screen items-center justify-center bg-slate-950 text-slate-300 text-sm">
        Initializing OpsPulse WFM...
      </div>
    );
  }

  if (!user) {
    return <LoginPage />;
  }

  return (
    <Layout>
      <Routes>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/command-centre" element={<CommandCentrePage />} />
        <Route path="/calculator" element={<PlanningHubPage initialTab="calc" />} />
        <Route path="/roster" element={<RosterPage />} />
        <Route path="/employees" element={<EmployeesPage />} />
        <Route path="/hourly-planning" element={<PlanningHubPage initialTab="erlang" />} />
        <Route path="/intelligence" element={<PlanningHubPage initialTab="intel" />} />
        <Route path="/forecasting" element={<PlanningHubPage initialTab="forecast" />} />
        <Route path="/reports" element={<ReportsPage />} />
        <Route path="/admin" element={<AdminPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
};

export const App: React.FC = () => {
  return (
    <ThemeProvider>
      <AuthProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </AuthProvider>
    </ThemeProvider>
  );
};

export default App;

import React, { useEffect, useState } from "react";
import { Download, Eye, FileSpreadsheet, FileText } from "lucide-react";
import { apiRequest, downloadFile } from "../api/client";

export const ReportsPage: React.FC = () => {
  const [catalog, setCatalog] = useState<any[]>([]);
  const [preview, setPreview] = useState<any>(null);
  const [loadingKey, setLoadingKey] = useState<string | null>(null);

  useEffect(() => {
    apiRequest<any[]>("/reports/catalog").then((list) => {
      setCatalog(list);
      if (list[0]) {
        loadPreview(list[0].key);
      }
    });
  }, []);

  const loadPreview = async (key: string) => {
    setLoadingKey(key);
    try {
      const data = await apiRequest<any>(`/reports/${key}/preview`);
      setPreview(data);
    } finally {
      setLoadingKey(null);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900 dark:text-white">
          Operational Reports & Analytics Exports
        </h1>
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Generate and download management-ready Excel (.xlsx) and PDF reports dynamically from live database metrics
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {catalog.map((rep, idx) => (
          <div
            key={rep.key}
            className={`rounded-xl border p-4 bg-white dark:bg-slate-900 flex flex-col justify-between ${
              preview?.key === rep.key
                ? "border-blue-500 ring-1 ring-blue-500/30"
                : "border-slate-200 dark:border-slate-800"
            }`}
          >
            <div>
              <div className="text-[11px] font-semibold text-blue-600 dark:text-blue-400">
                Report #{idx + 1}
              </div>
              <h2 className="mt-0.5 text-sm font-bold text-slate-900 dark:text-white">
                {rep.title}
              </h2>
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                {rep.description}
              </p>
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              <button
                onClick={() => loadPreview(rep.key)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 dark:border-slate-700 px-2.5 py-1.5 text-xs font-medium hover:bg-slate-50 dark:hover:bg-slate-800"
              >
                <Eye className="h-3.5 w-3.5" />
                {loadingKey === rep.key ? "Loading..." : "Preview"}
              </button>
              <button
                onClick={() => downloadFile(`/reports/${rep.key}/download?format=excel`, `${rep.key}.xlsx`)}
                className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 px-2.5 py-1.5 text-xs font-medium text-white"
              >
                <FileSpreadsheet className="h-3.5 w-3.5" />
                Excel
              </button>
              <button
                onClick={() => downloadFile(`/reports/${rep.key}/download?format=pdf`, `${rep.key}.pdf`)}
                className="inline-flex items-center gap-1 rounded-lg bg-slate-800 hover:bg-slate-900 dark:bg-slate-700 px-2.5 py-1.5 text-xs font-medium text-white"
              >
                <FileText className="h-3.5 w-3.5" />
                PDF
              </button>
            </div>
          </div>
        ))}
      </div>

      {preview && (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden">
          <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 px-5 py-3">
            <div>
              <h3 className="text-sm font-bold">{preview.title}</h3>
              <p className="text-xs text-slate-500">{preview.subtitle}</p>
            </div>
            <div className="flex gap-2">
              <button
                onClick={() => downloadFile(`/reports/${preview.key}/download?format=excel`, `${preview.key}.xlsx`)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-medium"
              >
                <Download className="h-3.5 w-3.5" />
                Export XLSX
              </button>
              <button
                onClick={() => downloadFile(`/reports/${preview.key}/download?format=pdf`, `${preview.key}.pdf`)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-medium"
              >
                <Download className="h-3.5 w-3.5" />
                Export PDF
              </button>
            </div>
          </div>

          <div className="overflow-x-auto">
            {preview.rows.length === 0 ? (
              <div className="p-6 text-xs text-slate-500">No rows available for this report.</div>
            ) : (
              <table className="w-full text-xs">
                <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500 uppercase">
                  <tr>
                    {Object.keys(preview.rows[0]).map((col) => (
                      <th key={col} className="px-4 py-2.5 text-left whitespace-nowrap">{col}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {preview.rows.map((row: any, rIdx: number) => (
                    <tr key={rIdx} className="hover:bg-slate-50/50 dark:hover:bg-slate-800/30">
                      {Object.values(row).map((val: any, cIdx: number) => (
                        <td key={cIdx} className="px-4 py-2.5 whitespace-nowrap">
                          {String(val)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

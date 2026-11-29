"use client";

import React, { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { DatabaseItem, HealthResponse } from "@/lib/types";
import { Navbar, type NavTab } from "@/components/Navbar";
import { WorkbenchView } from "@/components/WorkbenchView";
import { CompareView } from "@/components/CompareView";
import { ExplorerView } from "@/components/ExplorerView";
import { MetricsView } from "@/components/MetricsView";
import { TaxonomyView } from "@/components/TaxonomyView";

export default function HomePage() {
  const [activeTab, setActiveTab] = useState<NavTab>("workbench");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [databases, setDatabases] = useState<DatabaseItem[]>([]);
  const [apiError, setApiError] = useState<string | null>(null);

  const loadInitial = useCallback(async () => {
    try {
      const [h, d] = await Promise.all([api.getHealth(), api.getDatabases()]);
      setHealth(h);
      setDatabases(d.databases);
      setApiError(null);
    } catch (err) {
      setApiError(
        err instanceof Error
          ? err.message
          : "Cannot reach FastAPI backend at http://127.0.0.1:8000"
      );
    }
  }, []);

  useEffect(() => {
    loadInitial();
  }, [loadInitial]);

  return (
    <div className="min-h-screen flex flex-col bg-zinc-50">
      <Navbar
        activeTab={activeTab}
        onTabChange={setActiveTab}
        health={health}
      />

      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">
        {apiError && (
          <div className="mb-6 rounded-lg border border-rose-200 bg-rose-50 p-4 text-xs text-rose-800">
            <div className="font-semibold">Backend Connection Error</div>
            <p className="mt-1">{apiError}</p>
            <p className="mt-1 font-mono text-[11px] text-rose-700">
              Start the FastAPI server: uvicorn api.server:app --reload --port 8000
            </p>
          </div>
        )}

        {activeTab === "workbench" && <WorkbenchView databases={databases} />}
        {activeTab === "compare" && <CompareView databases={databases} />}
        {activeTab === "explorer" && <ExplorerView databases={databases} />}
        {activeTab === "metrics" && <MetricsView />}
        {activeTab === "taxonomy" && <TaxonomyView />}
      </main>
    </div>
  );
}

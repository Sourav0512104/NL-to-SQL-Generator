"use client";

import React from "react";
import {
  Database,
  GitCompare,
  Terminal,
  BarChart3,
  BookOpen,
  Cpu,
} from "lucide-react";
import type { HealthResponse } from "@/lib/types";

export type NavTab = "workbench" | "compare" | "explorer" | "metrics" | "taxonomy";

interface NavbarProps {
  activeTab: NavTab;
  onTabChange: (tab: NavTab) => void;
  health: HealthResponse | null;
}

const TABS: Array<{
  id: NavTab;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { id: "workbench", label: "Query Workbench", icon: Terminal },
  { id: "compare", label: "Side-by-Side", icon: GitCompare },
  { id: "explorer", label: "Schema Explorer", icon: Database },
  { id: "metrics", label: "Benchmark Metrics", icon: BarChart3 },
  { id: "taxonomy", label: "Noise Taxonomy", icon: BookOpen },
];

export function Navbar({ activeTab, onTabChange, health }: NavbarProps) {
  return (
    <header className="sticky top-0 z-30 border-b border-zinc-200 bg-white/95 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-7xl items-center justify-between px-4 sm:px-6">
        <div className="flex items-center gap-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded bg-zinc-900 text-white font-mono text-xs font-semibold">
              SQL
            </div>
            <div>
              <span className="text-sm font-semibold tracking-tight text-zinc-900">
                Noise-Aware Text-to-SQL
              </span>
              <span className="ml-2 hidden rounded bg-zinc-100 px-1.5 py-0.5 font-mono text-[10px] text-zinc-600 sm:inline-block">
                Phase 1 Baseline
              </span>
            </div>
          </div>

          <nav className="hidden md:flex items-center gap-1">
            {TABS.map((t) => {
              const Icon = t.icon;
              const active = activeTab === t.id;
              return (
                <button
                  key={t.id}
                  onClick={() => onTabChange(t.id)}
                  className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                    active
                      ? "bg-zinc-900 text-white"
                      : "text-zinc-600 hover:bg-zinc-100 hover:text-zinc-900"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {t.label}
                </button>
              );
            })}
          </nav>
        </div>

        <div className="flex items-center gap-3">
          <div
            className="flex items-center gap-2 rounded-md border border-zinc-200 bg-zinc-50 px-2.5 py-1 text-xs text-zinc-700"
            title={
              health
                ? `${health.hardware.device_name} · ${health.database_count} DBs`
                : "Local SLM"
            }
          >
            <span
              className={`h-2 w-2 rounded-full ${
                health ? "bg-emerald-500" : "bg-zinc-400"
              }`}
            />
            <Cpu className="h-3.5 w-3.5 text-zinc-500" />
            <span className="font-mono text-[11px] max-w-[200px] truncate">
              {health?.generator.model || "qwen2.5-coder:1.5b (Ollama)"}
            </span>
          </div>
        </div>
      </div>

      {/* Mobile navigation */}
      <div className="flex md:hidden overflow-x-auto border-t border-zinc-100 px-3 py-1.5 gap-1">
        {TABS.map((t) => {
          const Icon = t.icon;
          const active = activeTab === t.id;
          return (
            <button
              key={t.id}
              onClick={() => onTabChange(t.id)}
              className={`flex shrink-0 items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium ${
                active
                  ? "bg-zinc-900 text-white"
                  : "text-zinc-600 hover:bg-zinc-100"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {t.label}
            </button>
          );
        })}
      </div>
    </header>
  );
}

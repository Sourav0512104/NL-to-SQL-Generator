"use client";

import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { NoiseTaxonomyResponse } from "@/lib/types";

export function TaxonomyView() {
  const [taxonomy, setTaxonomy] = useState<NoiseTaxonomyResponse | null>(null);

  useEffect(() => {
    api
      .getNoiseTaxonomy()
      .then((res) => setTaxonomy(res))
      .catch(() => setTaxonomy(null));
  }, []);

  const entries = Object.entries(taxonomy?.noise_types || {});

  return (
    <div className="space-y-4">
      <div className="rounded-lg border border-zinc-200 bg-white p-4">
        <h2 className="text-sm font-semibold text-zinc-900">
          Schema Noise Taxonomy (7 Categories × 3 Severities)
        </h2>
        <p className="mt-1 text-xs text-zinc-600">
          Controlled schema retrieval perturbations used to measure baseline SLM
          degradation and verify fine-tuning improvements in Phase 2.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {entries.map(([key, cfg]) => (
          <div
            key={key}
            className="rounded-lg border border-zinc-200 bg-white p-4 space-y-3"
          >
            <div className="flex items-center justify-between border-b border-zinc-100 pb-2">
              <span className="font-mono text-xs font-semibold text-zinc-900">
                {key}
              </span>
            </div>
            <p className="text-xs text-zinc-700">{cfg.description}</p>
            <p className="text-[11px] text-zinc-500">
              <span className="font-medium text-zinc-700">Tests: </span>
              {cfg.tests}
            </p>
            <div className="grid grid-cols-3 gap-2 pt-1">
              {(["low", "medium", "high"] as const).map((sev) => {
                const params = cfg.severity_levels?.[sev] || {};
                return (
                  <div
                    key={sev}
                    className="rounded border border-zinc-200 bg-zinc-50 p-2"
                  >
                    <div className="font-mono text-[10px] font-semibold uppercase text-zinc-500">
                      {sev}
                    </div>
                    <div className="mt-1 space-y-0.5 font-mono text-[10px] text-zinc-700">
                      {Object.entries(params).map(([pk, pv]) => (
                        <div key={pk}>
                          {pk}: {String(pv)}
                        </div>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

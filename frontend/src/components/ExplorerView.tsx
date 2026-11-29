"use client";

import React, { useEffect, useState } from "react";
import { Key, Link2, Search } from "lucide-react";
import { api } from "@/lib/api";
import type { DatabaseItem, SchemaResponse } from "@/lib/types";

interface ExplorerViewProps {
  databases: DatabaseItem[];
}

export function ExplorerView({ databases }: ExplorerViewProps) {
  const [selectedDb, setSelectedDb] = useState<string>("ecommerce");
  const [schemaData, setSchemaData] = useState<SchemaResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [filter, setFilter] = useState("");
  const [showDdl, setShowDdl] = useState(false);

  useEffect(() => {
    if (databases.length > 0 && !databases.some((d) => d.db_id === selectedDb)) {
      setSelectedDb(databases[0].db_id);
    }
  }, [databases, selectedDb]);

  useEffect(() => {
    if (!selectedDb) return;
    setLoading(true);
    api
      .getSchema(selectedDb)
      .then((res) => setSchemaData(res))
      .catch(() => setSchemaData(null))
      .finally(() => setLoading(false));
  }, [selectedDb]);

  const tables =
    schemaData?.schema.tables.filter((t) =>
      t.name.toLowerCase().includes(filter.toLowerCase())
    ) || [];

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
      {/* Sidebar DB List */}
      <div className="lg:col-span-3 space-y-2">
        <div className="rounded-lg border border-zinc-200 bg-white overflow-hidden">
          <div className="border-b border-zinc-200 bg-zinc-50 px-3.5 py-2.5 text-xs font-semibold text-zinc-800">
            Available Databases ({databases.length})
          </div>
          <div className="divide-y divide-zinc-100">
            {databases.map((db) => {
              const active = db.db_id === selectedDb;
              return (
                <button
                  key={db.db_id}
                  onClick={() => setSelectedDb(db.db_id)}
                  className={`flex w-full items-center justify-between px-3.5 py-2.5 text-left text-xs transition-colors ${
                    active
                      ? "bg-zinc-900 text-white"
                      : "text-zinc-700 hover:bg-zinc-50"
                  }`}
                >
                  <div>
                    <div className="font-mono font-medium">{db.db_id}</div>
                    <div
                      className={`text-[10px] ${
                        active ? "text-zinc-300" : "text-zinc-400"
                      }`}
                    >
                      {db.source} · {db.table_count} tables · {db.fk_count} FKs
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Main Schema View */}
      <div className="lg:col-span-9 space-y-4">
        <div className="flex flex-col gap-3 rounded-lg border border-zinc-200 bg-white p-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="font-mono text-sm font-semibold text-zinc-900">
              {selectedDb}
            </h2>
            <p className="text-xs text-zinc-500">
              {schemaData?.schema.tables.length ?? 0} tables ·{" "}
              {schemaData?.schema.foreign_keys.length ?? 0} foreign key relationships
            </p>
          </div>
          <div className="flex items-center gap-2">
            <div className="relative">
              <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-zinc-400" />
              <input
                type="text"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
                placeholder="Filter tables..."
                className="rounded-md border border-zinc-300 pl-8 pr-3 py-1.5 text-xs text-zinc-900 focus:border-zinc-900 focus:outline-none"
              />
            </div>
            <button
              onClick={() => setShowDdl((v) => !v)}
              className={`rounded-md border px-3 py-1.5 text-xs font-medium transition-colors ${
                showDdl
                  ? "border-zinc-900 bg-zinc-900 text-white"
                  : "border-zinc-200 bg-white text-zinc-700 hover:bg-zinc-50"
              }`}
            >
              {showDdl ? "Table View" : "Raw DDL"}
            </button>
          </div>
        </div>

        {loading ? (
          <div className="rounded-lg border border-zinc-200 bg-white p-8 text-center text-xs text-zinc-500">
            Loading schema...
          </div>
        ) : showDdl && schemaData ? (
          <pre className="max-h-[640px] overflow-auto rounded-lg border border-zinc-200 bg-zinc-950 p-4 font-mono text-xs leading-relaxed text-zinc-100">
            {schemaData.ddl}
          </pre>
        ) : (
          <div className="space-y-4">
            {tables.map((tbl) => (
              <div
                key={tbl.name}
                className="rounded-lg border border-zinc-200 bg-white overflow-hidden"
              >
                <div className="flex items-center justify-between border-b border-zinc-200 bg-zinc-50 px-4 py-2.5">
                  <span className="font-mono text-xs font-semibold text-zinc-900">
                    {tbl.name}
                  </span>
                  <span className="font-mono text-[11px] text-zinc-500">
                    {tbl.columns.length} columns
                  </span>
                </div>
                <div className="overflow-x-auto">
                  <table className="min-w-full divide-y divide-zinc-100 text-xs">
                    <thead>
                      <tr className="bg-zinc-50/50 text-left text-[11px] text-zinc-500">
                        <th className="px-4 py-2 font-medium">Column</th>
                        <th className="px-4 py-2 font-medium">Type</th>
                        <th className="px-4 py-2 font-medium">Constraints</th>
                        <th className="px-4 py-2 font-medium">Sample Values</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-zinc-100">
                      {tbl.columns.map((col) => (
                        <tr key={col.name} className="hover:bg-zinc-50">
                          <td className="px-4 py-2 font-mono text-[11px] font-medium text-zinc-900">
                            <span className="inline-flex items-center gap-1.5">
                              {col.primary_key && (
                                <Key className="h-3 w-3 text-amber-500" />
                              )}
                              {col.name}
                            </span>
                          </td>
                          <td className="px-4 py-2 font-mono text-[11px] text-zinc-600">
                            {col.type}
                          </td>
                          <td className="px-4 py-2 text-[11px] text-zinc-500">
                            {col.primary_key ? "PK" : col.nullable ? "NULL" : "NOT NULL"}
                          </td>
                          <td className="px-4 py-2 font-mono text-[11px] text-zinc-500 max-w-xs truncate">
                            {col.sample_values && col.sample_values.length > 0
                              ? col.sample_values.slice(0, 3).join(", ")
                              : "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ))}

            {schemaData && schemaData.schema.foreign_keys.length > 0 && (
              <div className="rounded-lg border border-zinc-200 bg-white p-4 space-y-2.5">
                <div className="flex items-center gap-2 text-xs font-semibold text-zinc-800">
                  <Link2 className="h-3.5 w-3.5 text-zinc-500" />
                  Foreign Key Relationships
                </div>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {schemaData.schema.foreign_keys.map((fk, idx) => (
                    <div
                      key={idx}
                      className="rounded border border-zinc-200 bg-zinc-50 px-3 py-1.5 font-mono text-[11px] text-zinc-700"
                    >
                      {fk.from_table}.{fk.from_column} → {fk.to_table}.{fk.to_column}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

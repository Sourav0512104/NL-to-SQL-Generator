import React from "react";

interface StatusBadgeProps {
  status: string;
  size?: "sm" | "md";
}

export function StatusBadge({ status, size = "sm" }: StatusBadgeProps) {
  const norm = status.toUpperCase();
  let classes = "bg-zinc-100 text-zinc-700 border-zinc-200";

  if (["PASS", "VALID", "OK", "ANSWERABLE", "EXACT MATCH"].includes(norm)) {
    classes = "bg-emerald-50 text-emerald-700 border-emerald-200";
  } else if (["FLAG", "WARN", "WARNING", "ABSTAINED", "MEDIUM"].includes(norm)) {
    classes = "bg-amber-50 text-amber-700 border-amber-200";
  } else if (["FAIL", "REJECT", "ERROR", "HALLUCINATION", "UNANSWERABLE", "HIGH"].includes(norm)) {
    classes = "bg-rose-50 text-rose-700 border-rose-200";
  } else if (["LOW", "CLEAN", "ORACLE"].includes(norm)) {
    classes = "bg-sky-50 text-sky-700 border-sky-200";
  }

  const sizeClass =
    size === "sm" ? "px-2 py-0.5 text-[11px]" : "px-2.5 py-1 text-xs";

  return (
    <span
      className={`inline-flex items-center font-mono font-medium uppercase tracking-wide rounded border ${classes} ${sizeClass}`}
    >
      {status}
    </span>
  );
}

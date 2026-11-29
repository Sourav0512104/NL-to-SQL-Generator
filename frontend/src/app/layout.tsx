import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Noise-Aware Text-to-SQL | Local SLM Workbench",
  description:
    "Evaluating baseline Small Language Model SQL generation, schema hallucinations, and abstention under noisy schema retrieval.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full bg-zinc-50 text-zinc-900 font-sans">
        {children}
      </body>
    </html>
  );
}

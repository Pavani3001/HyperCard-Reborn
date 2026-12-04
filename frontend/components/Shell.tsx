"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { AppProvider, useApp } from "./AppContext";

const NAV = [
  { href: "/", label: "Dashboard", icon: "▦" },
  { href: "/workspace", label: "Workspace", icon: "🗂" },
  { href: "/documents", label: "Documents", icon: "📄" },
  { href: "/graph", label: "Knowledge Graph", icon: "🕸" },
  { href: "/assistant", label: "Assistant", icon: "💬" },
  { href: "/actions", label: "Action Studio", icon: "⚡" },
  { href: "/history", label: "History", icon: "🕘" },
];

function Inner({ children }: { children: ReactNode }) {
  const path = usePathname();
  const { stacks, stackId, setStackId, llm, apiDown, theme, toggleTheme } = useApp();
  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <aside className="flex shrink-0 flex-col gap-4 border-b p-3 md:min-h-screen md:w-60 md:border-r md:border-b-0" style={{ borderColor: "var(--border)", background: "var(--panel)" }}>
        <Link href="/" className="flex items-center gap-2 px-1">
          <span className="grid h-9 w-9 place-items-center rounded-md border-2 text-lg font-bold" style={{ borderColor: "var(--fg)", boxShadow: "2px 2px 0 var(--fg)" }}>
            H
          </span>
          <span className="leading-tight">
            <span className="block text-sm font-bold">HyperCard Reborn</span>
            <span className="muted block text-[11px]">The AI Knowledge Machine</span>
          </span>
        </Link>
        <nav className="flex flex-wrap gap-1 md:flex-col" aria-label="Main">
          {NAV.map((n) => {
            const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
            return (
              <Link
                key={n.href}
                href={n.href}
                aria-current={active ? "page" : undefined}
                className="flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium"
                style={{ background: active ? "var(--accent)" : "transparent", color: active ? "var(--accent-fg)" : "var(--fg)" }}
              >
                <span aria-hidden>{n.icon}</span>
                {n.label}
              </Link>
            );
          })}
        </nav>
        <div className="md:mt-auto">
          <label className="label" htmlFor="stack-select">
            Active stack
          </label>
          <select id="stack-select" className="input" value={stackId ?? ""} onChange={(e) => setStackId(e.target.value ? Number(e.target.value) : null)}>
            <option value="">All stacks</option>
            {stacks.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} ({s.card_count})
              </option>
            ))}
          </select>
          <div className="mt-3 flex items-center justify-between gap-2">
            <span className="chip" title={llm?.note}>
              {llm ? (llm.llm_enabled ? `LLM: ${llm.mode.replace("llm:", "")}` : "Extractive mode · no LLM") : "…"}
            </span>
            <button className="btn btn-sm" onClick={toggleTheme} aria-label="Toggle theme">
              {theme === "light" ? "🌙 Dark" : "☀ Light"}
            </button>
          </div>
        </div>
      </aside>
      <main className="min-w-0 flex-1 p-4 md:p-6">
        {apiDown && (
          <div role="alert" className="mb-4 rounded-lg border px-3 py-2 text-sm" style={{ borderColor: "var(--bad)", color: "var(--bad)" }}>
            The API is not reachable. Start the backend (see README) and reload.
          </div>
        )}
        {children}
      </main>
    </div>
  );
}

export default function Shell({ children }: { children: ReactNode }) {
  return (
    <AppProvider>
      <Inner>{children}</Inner>
    </AppProvider>
  );
}

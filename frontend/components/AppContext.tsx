"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import type { LlmStatus, Stack, Page } from "@/lib/types";
import DocViewer from "./DocViewer";

interface ViewerState {
  docId: number;
  page?: number | null;
  quote?: string;
  name?: string;
}
interface Ctx {
  stacks: Stack[];
  stackId: number | null; // null = all stacks
  setStackId: (id: number | null) => void;
  refreshStacks: () => Promise<void>;
  llm: LlmStatus | null;
  apiDown: boolean;
  theme: "light" | "dark";
  toggleTheme: () => void;
  openDoc: (v: ViewerState) => void;
  openCard: (id: number) => void;
}
const AppCtx = createContext<Ctx | null>(null);
export const useApp = () => {
  const c = useContext(AppCtx);
  if (!c) throw new Error("useApp outside provider");
  return c;
};

export function AppProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [stacks, setStacks] = useState<Stack[]>([]);
  const [stackId, setStackIdState] = useState<number | null>(null);
  const [llm, setLlm] = useState<LlmStatus | null>(null);
  const [apiDown, setApiDown] = useState(false);
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [viewer, setViewer] = useState<ViewerState | null>(null);

  const refreshStacks = useCallback(async () => {
    try {
      const [p, h] = await Promise.all([api<Page<Stack>>("/stacks?limit=200"), api<{ llm: LlmStatus }>("/health")]);
      setStacks(p.items);
      setLlm(h.llm);
      setApiDown(false);
      setStackIdState((cur) => (cur !== null && !p.items.some((s) => s.id === cur) ? null : cur));
    } catch {
      setApiDown(true);
    }
  }, []);

  useEffect(() => {
    const saved = localStorage.getItem("hcr-theme") as "light" | "dark" | null;
    const t = saved ?? (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    setTheme(t);
    document.documentElement.dataset.theme = t;
    const s = localStorage.getItem("hcr-stack");
    if (s) setStackIdState(Number(s));
    refreshStacks();
  }, [refreshStacks]);

  const setStackId = (id: number | null) => {
    setStackIdState(id);
    if (id === null) localStorage.removeItem("hcr-stack");
    else localStorage.setItem("hcr-stack", String(id));
  };
  const toggleTheme = () => {
    const t = theme === "light" ? "dark" : "light";
    setTheme(t);
    document.documentElement.dataset.theme = t;
    localStorage.setItem("hcr-theme", t);
  };

  const value = useMemo<Ctx>(
    () => ({
      stacks,
      stackId,
      setStackId,
      refreshStacks,
      llm,
      apiDown,
      theme,
      toggleTheme,
      openDoc: setViewer,
      openCard: (id) => router.push(`/workspace?card=${id}`),
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [stacks, stackId, llm, apiDown, theme, refreshStacks, router],
  );

  return (
    <AppCtx.Provider value={value}>
      {children}
      {viewer && <DocViewer {...viewer} onClose={() => setViewer(null)} />}
    </AppCtx.Provider>
  );
}

import { expect, test, type APIRequestContext } from "@playwright/test";

const API = process.env.API_URL ?? "http://localhost:8000/api";

type G = { nodes: { id: number; title: string }[]; edges: { id: number; source: number; target: number; status: string }[]; document?: { id: number; filename: string } };

async function graphFor(request: APIRequestContext, docId: number): Promise<G> {
  const r = await request.get(`${API}/graph?document_id=${docId}`);
  expect(r.status()).toBe(200);
  return r.json();
}

test("document-specific graph: navigation, refresh, full graph, review", async ({ page, request }) => {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(`pageerror: ${e.message}`));

  const sample = await (await request.post(`${API}/sample/load`)).json();
  const docs = (await (await request.get(`${API}/documents?stack_id=${sample.stack_id}&limit=50`)).json()).items as { id: number; filename: string; status: string }[];
  // Pick the processed document whose graph has the most suggested edges (needed for approve + reject).
  let doc = docs[0];
  let g: G = { nodes: [], edges: [] };
  for (const d of docs.filter((d) => d.status === "processed")) {
    const cand = await graphFor(request, d.id);
    if (cand.edges.filter((e) => e.status === "suggested").length > g.edges.filter((e) => e.status === "suggested").length) {
      doc = d;
      g = cand;
    }
  }
  const suggested = g.edges.filter((e) => e.status === "suggested");
  expect(suggested.length, "sample needs >=2 suggested edges inside one document").toBeGreaterThanOrEqual(2);

  await page.addInitScript((id) => localStorage.setItem("hcr-stack", String(id)), sample.stack_id);
  const graphCalls: string[] = [];
  page.on("request", (r) => r.url().includes("/api/graph") && graphCalls.push(r.url()));

  // Documents -> View graph
  await page.goto("/documents");
  await page.getByRole("button", { name: new RegExp(doc.filename.replace(/\./g, "\\.")) }).first().click();
  await page.getByRole("link", { name: "View graph", exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`/graph\\?document=${doc.id}$`));
  await expect(page.getByRole("heading", { name: `Knowledge graph: ${doc.filename}` })).toBeVisible();
  await expect(page.getByText(`${g.nodes.length} cards · ${g.edges.length} relationships`)).toBeVisible();
  await expect.poll(() => graphCalls.some((u) => u.includes(`document_id=${doc.id}`))).toBe(true);
  expect(graphCalls.filter((u) => u.includes("document_id")).every((u) => !u.includes("stack_id="))).toBe(true);

  // Bulk approve is disabled here; it is a stack-wide action.
  await expect(page.getByRole("button", { name: /Approve all suggested/ })).toBeDisabled();

  // Refresh keeps the document filter.
  graphCalls.length = 0;
  await page.reload();
  await expect(page).toHaveURL(new RegExp(`/graph\\?document=${doc.id}$`));
  await expect(page.getByRole("heading", { name: `Knowledge graph: ${doc.filename}` })).toBeVisible();
  await expect.poll(() => graphCalls.some((u) => u.includes(`document_id=${doc.id}`))).toBe(true);

  // Individual approve and reject still work in document view (selected via the node's edge list).
  const byId = new Map(g.nodes.map((n) => [n.id, n.title]));
  async function review(edgeId: number, button: "Approve" | "Reject") {
    const e = suggested.find((x) => x.id === edgeId)!;
    await page.locator(`.react-flow__node[data-id="${e.source}"]`).click();
    const panel = page.getByRole("complementary", { name: "Selection details" });
    await expect(panel.getByRole("heading", { name: byId.get(e.source)! })).toBeVisible();
    await panel.locator("li").filter({ hasText: "(suggested)" }).filter({ hasText: byId.get(e.target)!.slice(0, 22) }).first().getByRole("button").click();
    await panel.getByRole("button", { name: button, exact: true }).click();
    await expect
      .poll(async () => (await graphFor(request, doc.id)).edges.find((x) => x.id === edgeId)?.status ?? "gone")
      .toBe(button === "Approve" ? "approved" : "gone");
  }
  await review(suggested[0].id, "Approve");
  await review(suggested[1].id, "Reject");
  const rejected = (await (await request.get(`${API}/relationships?status=rejected&card_id=${suggested[1].source}&limit=500`)).json()).items as { id: number }[];
  expect(rejected.map((r) => r.id)).toContain(suggested[1].id);

  // View full graph drops the document filter.
  graphCalls.length = 0;
  await page.getByRole("link", { name: "View full graph" }).click();
  await expect(page).toHaveURL(/\/graph$/);
  await expect(page.getByRole("heading", { name: "Knowledge graph", exact: true })).toBeVisible();
  await expect.poll(() => graphCalls.length).toBeGreaterThan(0);
  expect(graphCalls.every((u) => !u.includes("document_id"))).toBe(true);
  await expect(page.getByRole("link", { name: "View full graph" })).toHaveCount(0);

  expect(problems).toEqual([]);
});

test("document graph for an unknown document shows the API error", async ({ page }) => {
  await page.goto("/graph?document=999999");
  await expect(page.getByText(/Document.*not found/i)).toBeVisible();
  await expect(page.getByRole("button", { name: /Approve all suggested/ })).toBeDisabled();
});

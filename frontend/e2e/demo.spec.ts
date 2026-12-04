import { expect, test } from "@playwright/test";
import path from "node:path";

const API = process.env.API_URL ?? "http://localhost:8000/api";
const PDF = path.resolve(__dirname, "../../samples/object_detection_survey.pdf");

test("full demo workflow through the real UI", async ({ page, request }) => {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(`pageerror: ${e.message}`));
  page.on("console", (m) => m.type() === "error" && !m.text().includes("favicon") && problems.push(`console: ${m.text()}`));

  // Fresh stack so the test does not depend on earlier data.
  const stack = await (await request.post(`${API}/stacks`, { data: { name: `UI test ${Date.now()}` } })).json();
  await page.addInitScript((id) => localStorage.setItem("hcr-stack", String(id)), stack.id);

  // 1. Dashboard
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /From forgotten cards to living intelligence/ })).toBeVisible();
  await expect(page.getByText("Extractive mode").first()).toBeVisible();

  // 2-3. Upload a PDF and wait for processing
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Documents", exact: true }).click();
  await page.locator('input[type="file"]').setInputFiles(PDF);
  await expect(page.getByText("object_detection_survey.pdf").first()).toBeVisible();
  await expect(page.getByText("processed").first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("Generated cards (")).toBeVisible();
  await expect(page.getByText("Extractive (no LLM)").first()).toBeVisible(); // honest provenance badge

  // 4-5. Workspace: cards, sources open the document viewer
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Workspace", exact: true }).click();
  await expect(page.getByText(/\d+ of \d+ cards/)).toBeVisible();
  await page.getByRole("button", { name: /YOLO/ }).first().click();
  await expect(page.getByText(/Card \d+ of \d+/)).toBeVisible();
  await page.getByRole("button", { name: /object_detection_survey\.pdf, p\.\d/ }).first().click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page.locator("mark").first()).toBeVisible(); // quote highlighted in source text
  await page.keyboard.press("Escape");

  // card CRUD: create, edit, delete
  await page.getByRole("button", { name: "+ New card" }).click();
  await page.getByLabel("Title").fill("My manual note");
  await page.getByLabel("Summary").fill("Written by hand");
  await page.getByRole("button", { name: "Create card" }).click();
  await expect(page.getByRole("heading", { name: "My manual note" })).toBeVisible();
  await page.getByRole("button", { name: "Edit", exact: true }).click();
  await page.getByLabel("Title").fill("My edited note");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByRole("heading", { name: "My edited note" })).toBeVisible();
  await page.getByRole("button", { name: /History \(v2\)/ }).click();
  await expect(page.getByText("Version history")).toBeVisible();
  page.once("dialog", (d) => d.accept());
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await expect(page.getByRole("heading", { name: "My edited note" })).toHaveCount(0);

  // 6. Graph
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Knowledge Graph", exact: true }).click();
  await expect(page.locator(".react-flow__node").first()).toBeVisible({ timeout: 15_000 });
  const nodes = await page.locator(".react-flow__node").count();
  expect(nodes).toBeGreaterThan(5);
  await page.locator(".react-flow__node").first().click();
  await expect(page.getByRole("button", { name: "Open card" })).toBeVisible();
  await page.locator(".react-flow__edge").first().click({ force: true });
  await expect(page.getByText("Evidence").first()).toBeVisible();

  // 7-8. Assistant with evidence
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Assistant", exact: true }).click();
  await page.getByLabel("Question").fill("How does YOLO compare with Faster R-CNN on COCO?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByLabel("Sources")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByLabel("Sources").getByText(/object_detection_survey\.pdf, p\.\d/).first()).toBeVisible();
  await page.getByLabel("Question").fill("Explain quantum chromodynamics lattice gauge theory");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByText(/could not find this in your uploaded knowledge/i)).toBeVisible({ timeout: 20_000 });

  // 9-10. Action Studio: select, request, approve, result, history
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Action Studio", exact: true }).click();
  await page.getByRole("button", { name: /Calculate metrics/ }).click();
  const boxes = page.getByRole("checkbox");
  await expect(boxes.first()).toBeVisible();
  await page.getByPlaceholder("Search cards…").fill("runs at");
  await expect(page.getByText(/YOLO runs at 45 fps/).first()).toBeVisible();
  await page.locator("label", { hasText: "YOLO runs at 45 fps" }).getByRole("checkbox").check();
  await page.getByPlaceholder("Search cards…").fill("achieves a mAP");
  await expect(page.getByText(/Faster R-CNN achieves a mAP/).first()).toBeVisible();
  await page.locator("label", { hasText: "We show that Faster R-CNN achieves" }).getByRole("checkbox").check();
  await page.getByRole("button", { name: /Review and request run/ }).click();
  await expect(page.getByRole("dialog", { name: "Approve this action?" })).toBeVisible();
  await page.getByRole("button", { name: "Approve and run" }).click();
  await expect(page.getByText("Metric statistics")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText(/frame rate/)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("cell", { name: "succeeded" }).first()).toBeVisible();

  // History page
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "History", exact: true }).click();
  await expect(page.getByText(/Possible contradictions/)).toBeVisible();
  await expect(page.getByText(/Action approved|Action succeeded/).first()).toBeVisible();

  // theme toggle works
  await page.getByRole("button", { name: "Toggle theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

  expect(problems, problems.join("\n")).toEqual([]);
});

test("sample stack, graph review and contradiction candidates", async ({ page, request }) => {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(e.message));
  const r = await (await request.post(`${API}/sample/load`)).json();
  await page.addInitScript((id) => localStorage.setItem("hcr-stack", String(id)), r.stack_id);
  await page.goto("/graph");
  await expect(page.locator(".react-flow__node").first()).toBeVisible({ timeout: 15_000 });
  // reject a suggested relationship from the UI
  const edges = page.locator(".react-flow__edge-textwrapper, .react-flow__edge").first();
  await edges.click({ force: true });
  await page.goto("/history");
  await expect(page.getByText(/planning time/i).first()).toBeVisible({ timeout: 15_000 });
  expect(problems).toEqual([]);
});

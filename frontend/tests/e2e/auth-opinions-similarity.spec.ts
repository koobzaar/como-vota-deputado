import { expect, test } from "@playwright/test";

import {
  apiPut,
  loadRealDataContext,
  propositionLabel,
  searchTermFrom,
  uniqueToken,
} from "./support";

test("login sends new users without UF through onboarding", async ({ page }) => {
  const token = uniqueToken("no-uf");
  await page.goto("/login?next=/similarity");
  await page.getByLabel("Bearer subject").fill(token);
  await page.getByTestId("login-button").click();

  await expect(page).toHaveURL(/\/onboarding\?next=/);
  await page.getByTestId("uf-select").selectOption("RJ");
  await page.getByTestId("save-uf").click();
  await expect(page).toHaveURL(/\/similarity/);
  await expect(page.getByTestId("empty")).toContainText("No similarity results yet");
});

test("my opinions can remove saved votes and similarity stops using them", async ({ page }) => {
  const data = await loadRealDataContext();
  const token = uniqueToken("opinions");

  await apiPut("/api/v1/me", token, { uf: data.deputy.uf || "SP" });
  await apiPut(`/api/v1/me/votes/${data.proposition.id}`, token, { value: "FOR", weight: 1.0 });

  await page.addInitScript((value) => window.localStorage.setItem("astraea-auth-token", value), token);
  await page.goto("/my-opinions");

  await expect(page.getByRole("heading", { name: "My Opinions" })).toBeVisible();
  await expect(page.getByTestId("my-votes")).toContainText(propositionLabel(data.proposition));
  await expect(page.getByRole("button", { name: "Remove opinion" })).toBeVisible();

  await page.getByTestId("my-vote-row").first().getByLabel("Preference").selectOption("AGAINST");
  await page.getByTestId("my-vote-row").first().getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Vote saved")).toBeVisible();

  await page.getByTestId("my-vote-row").first().getByRole("button", { name: "Remove opinion" }).click();
  await expect(page.getByText("Vote removed")).toBeVisible();
  await expect(page.getByTestId("empty")).toContainText("You have not registered opinions yet.");

  const themeSelect = page.getByTestId("theme-weights").locator("select").first();
  if ((await themeSelect.count()) > 0) {
    await themeSelect.selectOption("2");
    await expect(page.getByText("Theme weight saved")).toBeVisible();
  }

  await page.goto("/similarity");
  await expect(page.getByTestId("empty")).toContainText("No similarity results yet");
});

test("proposition cards expose quick remove opinion controls", async ({ page }) => {
  const data = await loadRealDataContext();
  const token = uniqueToken("quick-remove");
  const search = searchTermFrom(data.proposition.ementa);

  await apiPut("/api/v1/me", token, { uf: data.deputy.uf || "SP" });
  await apiPut(`/api/v1/me/votes/${data.proposition.id}`, token, { value: "FOR", weight: 1.0 });

  await page.addInitScript((value) => window.localStorage.setItem("astraea-auth-token", value), token);
  await page.goto(`/propositions?search=${encodeURIComponent(search)}`);

  const card = page.getByTestId("proposition-card").filter({ hasText: propositionLabel(data.proposition) }).first();
  await expect(card.getByRole("button", { name: "Remove opinion" })).toBeVisible();
  await card.getByRole("button", { name: "Remove opinion" }).click();
  await expect(card.getByText("Opinion removed")).toBeVisible();
  await expect(card.getByRole("button", { name: "Remove opinion" })).toHaveCount(0);
});

test("similarity renders real state results and switches to nationwide", async ({ page }) => {
  const data = await loadRealDataContext();
  const token = uniqueToken("similarity");

  await apiPut("/api/v1/me", token, { uf: data.deputy.uf || "SP" });
  await apiPut(`/api/v1/me/votes/${data.proposition.id}`, token, { value: "FOR", weight: 1.0 });

  await page.addInitScript((value) => window.localStorage.setItem("astraea-auth-token", value), token);
  await page.goto("/similarity");

  await expect(page.getByRole("heading", { name: "Similarity Result" })).toBeVisible();
  await expect(page.getByTestId("similarity-results")).toContainText("Based on");

  await page.getByTestId("nationwide-toggle").check();
  await expect(page.getByTestId("similarity-results")).toContainText("NATIONWIDE");
});

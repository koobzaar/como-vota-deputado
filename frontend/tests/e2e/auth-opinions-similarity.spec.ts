import { expect, test } from "@playwright/test";

import {
  apiPut,
  loadRealDataContext,
  propositionLabel,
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

test("my opinions updates real votes and never shows delete UI", async ({ page }) => {
  const data = await loadRealDataContext();
  const token = uniqueToken("opinions");

  await apiPut("/api/v1/me", token, { uf: data.deputy.uf || "SP" });
  await apiPut(`/api/v1/me/votes/${data.proposition.id}`, token, { value: "FOR", weight: 1.0 });

  await page.addInitScript((value) => window.localStorage.setItem("astraea-auth-token", value), token);
  await page.goto("/my-opinions");

  await expect(page.getByRole("heading", { name: "My Opinions" })).toBeVisible();
  await expect(page.getByTestId("my-votes")).toContainText(propositionLabel(data.proposition));
  await expect(page.getByRole("button", { name: /delete/i })).toHaveCount(0);

  await page.getByTestId("my-vote-row").first().getByLabel("Preference").selectOption("AGAINST");
  await page.getByTestId("my-vote-row").first().getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Vote saved")).toBeVisible();

  const themeSelect = page.getByTestId("theme-weights").locator("select").first();
  if ((await themeSelect.count()) > 0) {
    await themeSelect.selectOption("2");
    await expect(page.getByText("Theme weight saved")).toBeVisible();
  }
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

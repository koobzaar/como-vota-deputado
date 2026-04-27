import { expect, test } from "@playwright/test";

import { loadRealDataContext, propositionLabel, uniqueToken } from "./support";

test("theme pages handle empty real-theme catalogs and themed propositions", async ({ page }) => {
  const data = await loadRealDataContext();
  const token = uniqueToken("themes");

  await page.addInitScript((value) => window.localStorage.setItem("astraea-auth-token", value), token);
  await page.goto("/themes");

  await expect(page.getByRole("heading", { name: "Themes" })).toBeVisible();

  if (!data.theme) {
    await expect(page.getByText("No themes found.")).toBeVisible();
    return;
  }

  await page.getByRole("link", { name: data.theme.name }).click();
  await expect(page).toHaveURL(new RegExp(`/themes/${data.theme.slug}`));
  await expect(page.getByRole("heading", { name: data.theme.name })).toBeVisible();
  await expect(page.getByTestId("theme-propositions")).toContainText(
    propositionLabel(data.proposition),
  );
});

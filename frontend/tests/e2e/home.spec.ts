import { expect, test } from "@playwright/test";

import { loadRealDataContext, propositionLabel } from "./support";

test("home shows real recent propositions, optional themes, and login CTA", async ({ page }) => {
  const data = await loadRealDataContext();

  await page.goto("/");

  await expect(page.getByRole("heading", { name: "Astraea" })).toBeVisible();
  await expect(page.getByTestId("featured-propositions")).toContainText(
    propositionLabel(data.proposition),
  );
  await expect(page.getByTestId("featured-propositions")).toContainText("Latest nominal session");
  await expect(page.getByTestId("match-cta")).toHaveAttribute("href", "/login?next=/similarity");

  if (data.theme) {
    await expect(page.getByTestId("theme-links").getByRole("link", { name: data.theme.name })).toBeVisible();
    await page.getByTestId("theme-links").getByRole("link", { name: data.theme.name }).click();
    await expect(page).toHaveURL(new RegExp(`/propositions\\?theme=${data.theme.slug}`));
  } else {
    await expect(page.getByTestId("theme-links").getByRole("link")).toHaveCount(0);
  }
});

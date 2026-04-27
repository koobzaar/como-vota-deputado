import { expect, test } from "@playwright/test";

import { loadRealDataContext } from "./support";

test("deputy listing filters real data and deputy profile shows voting history", async ({ page }) => {
  const data = await loadRealDataContext();

  await page.goto("/deputies");

  await expect(page.getByRole("heading", { name: "Deputies" })).toBeVisible();
  await expect(page.getByTestId("deputy-list")).toContainText(data.deputy.name);

  if (data.deputy.photo_url) {
    await expect(page.getByAltText(`Photo of ${data.deputy.name}`)).toBeVisible();
  } else {
    await expect(page.getByTestId("photo-placeholder").first()).toBeVisible();
  }

  if (data.deputy.uf) {
    await page.getByLabel("UF").selectOption(data.deputy.uf);
    await expect(page).toHaveURL(new RegExp(`uf=${data.deputy.uf}`));
    await expect(page.getByTestId("deputy-list")).toContainText(data.deputy.name);
  }

  if (data.deputy.party) {
    await page.getByLabel("Party").fill(data.deputy.party);
    await expect(page).toHaveURL(new RegExp(`party=${data.deputy.party}`));
  }

  if (data.deputy.legislature_id) {
    await page.getByLabel("Legislature").selectOption(String(data.deputy.legislature_id));
    await expect(page).toHaveURL(new RegExp(`legislature_id=${data.deputy.legislature_id}`));
  }

  await page.goto(`/deputies/${data.deputy.id}`);
  await expect(page.getByRole("heading", { name: data.deputy.name })).toBeVisible();
  await expect(page.getByTestId("terms")).toContainText(
    `Legislature ${data.deputy.terms[0]?.legislature_id || data.deputy.legislature_id}`,
  );
  await expect(page.getByTestId("voting-history")).toContainText(
    data.deputy.votes[0]?.proposition_label || data.votingSession.proposition.ementa,
  );
});

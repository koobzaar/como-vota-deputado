import { expect, test } from "@playwright/test";

import { loadRealDataContext } from "./support";

test("deputy annual summary stays slim while switching years", async ({ page }) => {
  const data = await loadRealDataContext();

  await page.goto(`/deputies/${data.deputy.id}`);

  await expect(page.getByRole("heading", { name: data.deputyFullProfile.header.name })).toBeVisible();
  await expect(page.getByText("Resumo anual")).toBeVisible();
  await expect(page.getByText("Cota parlamentar")).toBeVisible();
  await expect(page.getByText("Comissões e cargos")).not.toBeVisible();
  await expect(page.getByText("Trajetória e vínculos")).not.toBeVisible();
  await expect(page.getByText("Histórico parlamentar")).not.toBeVisible();

  const yearSelect = page.getByTestId("deputy-year-select");
  const years = data.deputy.vote_totals_by_year.map((item) => item.year);
  const expectedOptions = years.length > 0 ? years : [data.deputyFullProfile.selected_year];
  await expect(yearSelect.locator("option")).toHaveCount(expectedOptions.length);
  if (years.length > 1) {
    const targetYear = years[0];
    await yearSelect.selectOption(String(targetYear));
    await expect(page).toHaveURL(new RegExp(`year=${targetYear}`));
    await expect(yearSelect).toHaveValue(String(targetYear));
  } else {
    await expect(yearSelect).toHaveValue(String(data.deputyFullProfile.selected_year));
  }

  await expect(page.getByTestId("voting-history")).toBeVisible();
});

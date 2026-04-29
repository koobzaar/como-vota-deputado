import { expect, test } from "@playwright/test";

import { apiGet, loadRealDataContext } from "./support";

type Page<T> = {
  items: T[];
  total: number;
  page: number;
  size: number;
};

type LegislatorSummary = {
  id: number;
  name: string;
  is_active: boolean;
};

test("deputy listing filters real data and deputy profile stays focused on quantitative data", async ({ page }) => {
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

  const activeDeputies = await apiGet<Page<LegislatorSummary>>(
    "/api/v1/legislators?is_active=true&size=1",
  );
  if (activeDeputies.items[0]) {
    await page.goto("/deputies");
    await page.getByLabel("Active only").check();
    await expect(page).toHaveURL(/is_active=true/);
    await expect(page.getByTestId("deputy-list")).toContainText(activeDeputies.items[0].name);
    await expect(page.getByTestId("deputy-list").getByText("Active").first()).toBeVisible();
  }

  await page.goto(`/deputies/${data.deputy.id}`);
  await expect(page.getByRole("heading", { name: data.deputy.name })).toBeVisible();
  await expect(page.getByTestId("deputy-full-profile")).toContainText("Resumo anual");
  await expect(page.getByTestId("deputy-year-select")).toHaveValue(
    String(data.deputyFullProfile.selected_year),
  );
  await expect(page.getByText("Cota parlamentar")).toBeVisible();
  await expect(page.getByText("Comissões e cargos")).not.toBeVisible();
  await expect(page.getByText("Histórico parlamentar")).not.toBeVisible();
  await expect(page.getByTestId("voting-history")).toContainText(
    data.deputy.votes[0]?.proposition_label || data.votingSession.proposition.ementa,
  );
});

import { expect, test } from "@playwright/test";

import {
  loadRealDataContext,
  propositionLabel,
  searchTermFrom,
  uniqueToken,
} from "./support";

test("proposition listing filters real data and allows quick voting for signed-in users", async ({
  page,
}) => {
  const data = await loadRealDataContext();
  const token = uniqueToken("listing-vote");
  const label = propositionLabel(data.proposition);
  const searchTerm = searchTermFrom(data.proposition.ementa);

  await page.addInitScript((value) => window.localStorage.setItem("astraea-auth-token", value), token);
  await page.goto("/propositions");

  await expect(page.getByRole("heading", { name: "Propositions" })).toBeVisible();
  await expect(page.getByTestId("proposition-list")).toContainText(label);

  await page.getByLabel("Type").selectOption(data.proposition.type_acronym);
  await expect(page).toHaveURL(
    new RegExp(`type=${data.proposition.type_acronym}`),
  );
  await expect(page.getByTestId("proposition-list")).toContainText(label);

  await page.getByLabel("Search").fill(searchTerm);
  await page.getByRole("button", { name: "Apply" }).click();
  await expect(page).toHaveURL(new RegExp(`search=${encodeURIComponent(searchTerm)}`));
  await expect(page.getByTestId("proposition-list")).toContainText(label);

  await page.goto("/propositions");
  const propositionCard = page.getByTestId("proposition-card").filter({ hasText: label }).first();
  await propositionCard.getByRole("button", { name: "Contra" }).click();
  await propositionCard.getByRole("button", { name: "Save opinion" }).click();
  await expect(propositionCard).toContainText("Saved");

  if (data.theme) {
    await propositionCard.getByRole("link", { name: data.theme.name }).click();
    await expect(page).toHaveURL(new RegExp(`theme=${data.theme.slug}`));
    await expect(page.getByTestId("proposition-list")).toContainText(label);
  }
});

test("proposition detail renders real official data and persists votes", async ({ page }) => {
  const data = await loadRealDataContext();
  const token = uniqueToken("detail-vote");
  const label = propositionLabel(data.proposition);
  const firstVote = data.votingSession.votes[0];

  await page.addInitScript((value) => window.localStorage.setItem("astraea-auth-token", value), token);
  await page.goto(`/propositions/${data.proposition.id}`);

  await expect(page.getByRole("heading", { name: label })).toBeVisible();
  await expect(page.getByTestId("proposition-metadata")).toBeVisible();
  await expect(page.getByRole("link", { name: "Official Camara page" })).toBeVisible();

  if (data.propositionDetail.full_text_source_url) {
    await expect(page.getByRole("link", { name: "Official PDF" })).toBeVisible();
  }

  if (data.propositionDetail.authors.length > 0) {
    await expect(page.getByTestId("authors")).toContainText(data.propositionDetail.authors[0].nome);
  } else {
    await expect(page.getByTestId("authors")).toContainText("No author data available.");
  }

  if (data.propositionDetail.tramitations.length > 0) {
    const text = data.propositionDetail.tramitations[0].descricao_tramitacao;
    if (text) {
      await expect(page.getByTestId("tramitations")).toContainText(text);
    }
  } else {
    await expect(page.getByTestId("tramitations")).toContainText(
      "No tramitation timeline is available.",
    );
  }

  if (data.propositionDetail.full_text) {
    await expect(page.getByTestId("full-text")).toContainText(data.propositionDetail.full_text.slice(0, 24));
  } else {
    await expect(page.getByTestId("full-text")).toContainText(/No extracted full text|could not be converted/);
  }

  await expect(page.getByTestId("vote-groups")).toContainText("A favor");
  await expect(page.getByTestId("vote-groups")).toContainText("Contra");
  await expect(page.getByTestId("voting-sessions")).toContainText(data.votingSession.id);
  await expect(page.getByTestId("vote-table").first()).toContainText(firstVote.value);

  await page.getByRole("button", { name: "Contra" }).click();
  await page.getByRole("button", { name: "Save opinion" }).click();
  await expect(page.getByTestId("opinion-controls")).toContainText("Saved");

  if (firstVote.party) {
    await page.getByTestId("vote-party-filter").first().selectOption(firstVote.party);
    await expect(page.getByTestId("vote-table").first()).toContainText(firstVote.party);
  }
});

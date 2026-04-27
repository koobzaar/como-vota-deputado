import { expect, test } from "@playwright/test";

import { loadRealDataContext, propositionLabel } from "./support";

test("voting session detail audits real votes and links back to the proposition", async ({ page }) => {
  const data = await loadRealDataContext();
  const firstVote = data.votingSession.votes[0];

  await page.goto(`/voting-sessions/${data.votingSession.id}`);

  await expect(
    page.getByRole("heading", { name: data.votingSession.description || data.votingSession.id }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: new RegExp(propositionLabel(data.proposition).replace("/", "\\/")) }),
  ).toBeVisible();
  await expect(page.getByTestId("vote-table")).toContainText(firstVote.value);

  if (firstVote.uf) {
    await page.getByTestId("vote-uf-filter").selectOption(firstVote.uf);
    await expect(page.getByTestId("vote-table")).toContainText(firstVote.uf);
  }
});

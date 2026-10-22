import { expect, test, type Page } from "@playwright/test";

// Public study-abroad pages with the API mocked: no backend or Clerk needed.
const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const SCHOLARSHIP = {
  id: "00000000-0000-0000-0000-000000000001",
  slug: "fulbright-vietnam-masters",
  name: "Fulbright Vietnam Graduate Student Program",
  provider: "Fulbright Vietnam",
  countries: ["US"],
  levels: ["master"],
  fields: [],
  coverage: "full",
  amount_text: "Tuition, living stipend, travel",
  eligibility_vn: "Công dân Việt Nam có bằng cử nhân.",
  deadline_rule: "Usually opens in February; check the official page.",
  next_deadline: "2027-05-15",
  url: "https://vn.usembassy.gov/education-culture/fulbright-program/",
  language: "en",
  source_url: "https://vn.usembassy.gov/education-culture/fulbright-program/",
  verified_at: "2026-10-17T00:00:00Z",
};

async function mockApi(page: Page, waitlistBodies: unknown[]): Promise<void> {
  await page.route(/clerk\.example\.com/, (route) => route.abort());
  await page.route(`${API_URL}/**`, async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith("/catalog/scholarships")) {
      return route.fulfill({ json: { items: [SCHOLARSHIP] } });
    }
    if (url.pathname.endsWith("/catalog/calendar")) {
      return route.fulfill({
        json: {
          items: [
            {
              uid: "scholarship-1@pathwiseprep.com",
              date: "2027-05-15",
              kind: "scholarship",
              title: SCHOLARSHIP.name,
              ref_kind: "scholarship",
              ref_id: SCHOLARSHIP.id,
              url: SCHOLARSHIP.url,
              source_url: SCHOLARSHIP.source_url,
              verified_at: SCHOLARSHIP.verified_at,
              levels: ["master"],
            },
          ],
        },
      });
    }
    if (url.pathname.endsWith("/journey/waitlist")) {
      waitlistBodies.push(route.request().postDataJSON());
      return route.fulfill({ json: { status: "ok" } });
    }
    return route.fulfill({ status: 404, json: { detail: "Not found" } });
  });
}

test("study-abroad landing: waitlist needs adult confirmation, then submits", async ({ page }) => {
  const bodies: unknown[] = [];
  await mockApi(page, bodies);
  await page.goto("/study-abroad");

  await page.locator("#waitlist-email").fill("parent@example.com");
  await page.locator('input[name="waitlist-role"][value="parent"]').check();
  await page.locator('form button[type="submit"]').click();
  await expect(page.locator('form [role="alert"]')).toBeVisible();
  expect(bodies).toHaveLength(0);

  await page.locator('form input[type="checkbox"]').check();
  await page.locator('form button[type="submit"]').click();
  await expect(page.getByRole("status")).toBeVisible();
  expect(bodies).toEqual([
    expect.objectContaining({
      email: "parent@example.com",
      role: "parent",
      is_adult_confirmed: true,
      pillar: "master",
    }),
  ]);
  await page.screenshot({ path: "test-results/study-abroad-waitlist.png", fullPage: true });
});

test("scholarships page lists verified rows with official links and the .ics feed", async ({
  page,
}) => {
  await mockApi(page, []);
  await page.goto("/scholarships");

  await expect(page.getByText(SCHOLARSHIP.name).first()).toBeVisible();
  await expect(page.locator(`a[href="${SCHOLARSHIP.url}"]`).first()).toBeVisible();
  await expect(page.locator(`a[href="${API_URL}/catalog/calendar.ics"]`)).toBeVisible();
  await page.screenshot({ path: "test-results/scholarships.png", fullPage: true });
});

import { expect, test, type Page } from "@playwright/test";

async function loginAs(page: Page, email: string, password: string): Promise<void> {
  await page.context().clearCookies();
  await page.goto("/");
  await page.evaluate(() => {
    localStorage.clear();
    sessionStorage.clear();
  });
  await page.goto("/login");
  await page.locator("#login-email").fill(email);
  await page.locator("#login-password").fill(password);
  await page.locator('button[type="submit"]').click();
}

test.describe("AgriDirect E2E Critical Flows", () => {
  test("login flow rejects invalid credentials and routes verified farmer to dashboard", async ({
    page,
  }) => {
    await loginAs(page, "farmer@example.com", "WrongPassword!");
    await expect(
      page.getByRole("alert").filter({ hasText: /invalid email or password/i })
    ).toBeVisible();

    await loginAs(page, "farmer@example.com", "FarmerPass123!");
    await expect(page).toHaveURL(/\/dashboard\/farmer$/);
  });

  test("role-based dashboard routing redirects buyer, transporter, and admin properly", async ({
    page,
  }) => {
    await loginAs(page, "buyer@example.com", "BuyerPass123!");
    await expect(page).toHaveURL(/\/dashboard\/buyer$/);

    await loginAs(page, "transporter@example.com", "TransporterPass123!");
    await expect(page).toHaveURL(/\/dashboard\/transporter$/);
    await expect(page.getByText("Highway Agri Logistics")).toBeVisible();

    await loginAs(page, "admin@example.com", "AdminPass123!");
    await expect(page).toHaveURL(/\/admin\/users$/);
  });

  test("farmer creates produce listing -> buyer discovers on marketplace -> buyer places direct order", async ({
    page,
  }) => {
    const uniqueLotTitle = `E2E Sharbati Wheat Lot ${Date.now()}`;

    // 1. Farmer signs in and publishes an active listing
    await loginAs(page, "farmer@example.com", "FarmerPass123!");
    await expect(page).toHaveURL(/\/dashboard\/farmer$/);

    await page.goto("/dashboard/listings");
    await page.getByRole("button", { name: /create produce listing/i }).click();

    await page.locator("#listing-product-name").fill("Sharbati Wheat");
    await page.locator("#listing-title").fill(uniqueLotTitle);
    await page.locator("#listing-initial-quantity").fill("250");
    await page.locator("#listing-price-per-unit").fill("2450");
    await page.locator("#listing-location-state").fill("Madhya Pradesh");
    await page.locator("#listing-location-city").fill("Sehore");
    await page.getByRole("button", { name: /publish listing/i }).click();

    await expect(page.getByText(uniqueLotTitle).first()).toBeVisible();

    // 2. Buyer signs in, discovers the lot on marketplace, and places a direct order
    await loginAs(page, "buyer@example.com", "BuyerPass123!");
    await expect(page).toHaveURL(/\/dashboard\/buyer$/);

    await page.goto("/dashboard/marketplace");
    await expect(page.getByText(uniqueLotTitle).first()).toBeVisible();
    await page.getByText(uniqueLotTitle).first().click();

    const detailModal = page.getByRole("dialog").first();
    await expect(detailModal).toBeVisible();
    await detailModal.getByRole("button", { name: /place order/i }).click();

    const orderQty = page.locator("#order-quantity");
    await expect(orderQty).toBeVisible();
    await orderQty.fill("25");
    await page.getByRole("button", { name: /confirm & place order/i }).click();

    await expect(page).toHaveURL(/\/dashboard\/orders$/);
    await expect(page.getByRole("table").getByText(/ORD-/).first()).toBeVisible();
    await expect(page.getByRole("table").getByText(/61,250/).first()).toBeVisible();
    await page.getByRole("table").getByRole("button", { name: /view order/i }).first().click();
    await expect(page.getByRole("dialog").getByText(/sharbati wheat/i).first()).toBeVisible();
  });

  test("analytics dashboard and admin verification queue render live backend data", async ({
    page,
  }) => {
    // Analytics dashboard for verified farmer
    await loginAs(page, "farmer@example.com", "FarmerPass123!");
    await expect(page).toHaveURL(/\/dashboard\/farmer$/);
    await page.goto("/dashboard/analytics");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.locator("body")).not.toContainText("NaN");

    // Admin verification queue shows seeded pending farmer submission
    await loginAs(page, "admin@example.com", "AdminPass123!");
    await expect(page).toHaveURL(/\/admin\/users$/);
    await page.goto("/admin/verification");
    await expect(page.getByText("pending.farmer@example.com")).toBeVisible();
  });

  test("language switching persists across reload and applies RTL dir for Urdu", async ({
    page,
  }) => {
    await page.goto("/login");

    const selectorButton = page.locator('button[aria-label^="Language selector"]').first();
    await selectorButton.click();
    await page.getByLabel("Search language").fill("ur");
    await page.getByRole("dialog", { name: /language selection/i }).getByText("اُردُو").click();

    await expect(page.locator("html")).toHaveAttribute("lang", "ur");
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");

    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("lang", "ur");
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");

    // Restore English cleanly
    await page.evaluate(() => {
      localStorage.setItem("agridirect_language", "en");
    });
  });
});

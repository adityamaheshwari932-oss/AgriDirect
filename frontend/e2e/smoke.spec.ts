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

  test("verified transporter opens workspace from landing and updates profile", async ({
    page,
  }) => {
    await loginAs(page, "transporter@example.com", "TransporterPass123!");
    await expect(page).toHaveURL(/\/dashboard\/transporter$/);

    // Landing page routes authenticated transporter to /dashboard/transporter
    await page.goto("/");
    const openWorkspaceLink = page.getByRole("link", {
      name: /open active workspace/i,
    });
    await expect(openWorkspaceLink).toHaveAttribute(
      "href",
      "/dashboard/transporter",
    );
    await openWorkspaceLink.click();
    await expect(page).toHaveURL(/\/dashboard\/transporter$/);

    // Transporter profile page renders real transporter details & saves edits
    await page.goto("/dashboard/profile");
    await expect(
      page.getByRole("main").getByText("Highway Agri Logistics"),
    ).toBeVisible();
    await page.getByRole("button", { name: /edit profile/i }).click();

    const updatedBusiness = "Highway Agri Logistics Updated";
    await page.locator("#edit-transporter-business").fill(updatedBusiness);
    await page
      .locator("#edit-transporter-states")
      .fill("Madhya Pradesh, Maharashtra, Gujarat");
    await page.getByRole("button", { name: /save changes/i }).click();

    await expect(page.getByRole("main").getByText(updatedBusiness)).toBeVisible();
    await page.reload();
    await expect(page.getByRole("main").getByText(updatedBusiness)).toBeVisible();
  });

  test("offer creation -> farmer acceptance -> bilateral transporter connection & transit E2E", async ({
    page,
  }) => {
    test.setTimeout(90_000);
    const lotTitle = `E2E Offer Transport Lot ${Date.now()}`;

    // 1. Farmer publishes active listing
    await loginAs(page, "farmer@example.com", "FarmerPass123!");
    await expect(page).toHaveURL(/\/dashboard\/farmer$/);
    await page.goto("/dashboard/listings");
    await page.getByRole("button", { name: /create produce listing/i }).click();
    await page.locator("#listing-product-name").fill("Sharbati Wheat");
    await page.locator("#listing-title").fill(lotTitle);
    await page.locator("#listing-initial-quantity").fill("100");
    await page.locator("#listing-price-per-unit").fill("2500");
    await page.locator("#listing-location-state").fill("Madhya Pradesh");
    await page.locator("#listing-location-city").fill("Sehore");
    await page.getByRole("button", { name: /publish listing/i }).click();
    await expect(page.getByText(lotTitle).first()).toBeVisible();

    // 2. Buyer opens listing and submits purchase offer
    await loginAs(page, "buyer@example.com", "BuyerPass123!");
    await expect(page).toHaveURL(/\/dashboard\/buyer$/);
    await page.goto("/dashboard/marketplace");
    await expect(page.getByText(lotTitle).first()).toBeVisible();
    await page.getByText(lotTitle).first().click();

    await page.getByRole("button", { name: /make purchase offer/i }).click();
    await page.locator("#offer-quantity-input").fill("20");
    await page.locator("#offer-unitprice-input").fill("2400");
    await page.locator("#offer-deliverydate-input").fill("2027-06-15");
    await page.getByRole("button", { name: /submit formal proposal/i }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);

    // 3. Farmer opens Offers page, reviews proposal, accepts offer -> creates order
    await loginAs(page, "farmer@example.com", "FarmerPass123!");
    await expect(page).toHaveURL(/\/dashboard\/farmer$/);
    await page.goto("/dashboard/offers");
    await page.getByRole("button", { name: /view details/i }).first().click();
    await expect(page.getByRole("button", { name: /accept offer/i })).toBeVisible();
    await page.getByRole("button", { name: /accept offer/i }).click();
    await page.getByRole("button", { name: /confirm & create order/i }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);

    // Navigate to orders and open created order to request transporter
    await page.goto("/dashboard/orders");
    await page.getByRole("table").getByRole("button", { name: /view order/i }).first().click();
    const orderDialog = page.getByRole("dialog").first();
    await expect(orderDialog.getByText(/ORD-/)).toBeVisible();

    // Request available verified transporter
    await expect(
      orderDialog.getByRole("button", { name: /request transport/i }).first()
    ).toBeVisible();
    await orderDialog.getByRole("button", { name: /request transport/i }).first().click();
    await page.getByRole("button", { name: /send transport request/i }).click();
    await expect(orderDialog.getByText(/pending response/i).first()).toBeVisible();

    // 4. Transporter accepts incoming connection request -> Awaiting Counterparty Approval
    await loginAs(page, "transporter@example.com", "TransporterPass123!");
    await expect(page).toHaveURL(/\/dashboard\/transporter$/);
    await page.getByRole("button", { name: /accept request/i }).first().click();
    await page.getByRole("button", { name: /confirm acceptance/i }).click();
    await expect(
      page.getByText(/accepted — awaiting counterparty approval/i).first()
    ).toBeVisible();

    // 5. Buyer (non-initiating counterparty) bilaterally approves assignment
    await loginAs(page, "buyer@example.com", "BuyerPass123!");
    await expect(page).toHaveURL(/\/dashboard\/buyer$/);
    await page.goto("/dashboard/orders");
    await page.getByRole("table").getByRole("button", { name: /view order/i }).first().click();
    const buyerDialog = page.getByRole("dialog").first();
    await expect(buyerDialog.getByRole("button", { name: /approve assignment/i })).toBeVisible();
    await buyerDialog.getByRole("button", { name: /approve assignment/i }).click();
    await expect(buyerDialog.getByText(/assignment confirmed/i).first()).toBeVisible();

    // 6. Assigned transporter views order and marks In Transit
    await loginAs(page, "transporter@example.com", "TransporterPass123!");
    await expect(page).toHaveURL(/\/dashboard\/transporter$/);
    await page.goto("/dashboard/orders");
    await page.getByRole("table").getByRole("button", { name: /view order/i }).first().click();
    const tpDialog = page.getByRole("dialog").first();
    await expect(tpDialog.getByText(/transporter dispatch & transit controls/i)).toBeVisible();
    await tpDialog.getByRole("button", { name: /mark in transit/i }).click();
    await expect(tpDialog.getByText(/transport status updated to in transit/i)).toBeVisible();
  });

  test("order amendment, cancellation, payment record, dispute & notification workflow E2E", async ({
    page,
  }) => {
    test.setTimeout(90_000);
    const lotTitle = `E2E Amendment Payment Lot ${Date.now()}`;

    // 1. Farmer publishes listing
    await loginAs(page, "farmer@example.com", "FarmerPass123!");
    await expect(page).toHaveURL(/\/dashboard\/farmer$/);
    await page.goto("/dashboard/listings");
    await page.getByRole("button", { name: /create produce listing/i }).click();
    await page.locator("#listing-product-name").fill("Sharbati Wheat");
    await page.locator("#listing-title").fill(lotTitle);
    await page.locator("#listing-initial-quantity").fill("200");
    await page.locator("#listing-price-per-unit").fill("2000");
    await page.locator("#listing-location-state").fill("Madhya Pradesh");
    await page.locator("#listing-location-city").fill("Sehore");
    await page.getByRole("button", { name: /publish listing/i }).click();
    await expect(page.getByText(lotTitle).first()).toBeVisible();

    // 2. Buyer places TWO direct orders cleanly: first for cancel, second for confirm/amend/pay
    await loginAs(page, "buyer@example.com", "BuyerPass123!");
    await expect(page).toHaveURL(/\/dashboard\/buyer$/);

    // Order #1 -> cancel flow
    await page.goto("/dashboard/marketplace");
    await page.getByText(lotTitle).first().click();
    await page.getByRole("dialog").first().getByRole("button", { name: /place order/i }).click();
    await page.locator("#order-quantity").fill("10");
    await page.getByRole("button", { name: /confirm & place order/i }).click();
    await expect(page).toHaveURL(/\/dashboard\/orders$/);
    await page.getByRole("table").getByRole("button", { name: /view order/i }).first().click();
    await page.getByRole("button", { name: /cancel order/i }).click();
    await page.locator("#cancel-order-reason").fill("E2E cancelling initial test order");
    await page.getByRole("button", { name: /confirm cancellation/i }).click();
    await expect(page.getByRole("dialog").first().getByText(/cancelled/i).first()).toBeVisible();

    // Order #2 -> confirm, amend, record payment
    await page.goto("/dashboard/marketplace");
    await page.getByText(lotTitle).first().click();
    await page.getByRole("dialog").first().getByRole("button", { name: /place order/i }).click();
    await page.locator("#order-quantity").fill("15");
    await page.getByRole("button", { name: /confirm & place order/i }).click();
    await expect(page).toHaveURL(/\/dashboard\/orders$/);

    // 3. Farmer checks notification bell -> confirms order -> proposes amendment
    await loginAs(page, "farmer@example.com", "FarmerPass123!");
    await expect(page).toHaveURL(/\/dashboard\/farmer$/);
    const notifBtn = page.locator('button[aria-label^="Notifications"]').first();
    await notifBtn.click();
    await expect(page.getByRole("button", { name: /mark all as read/i })).toBeVisible();
    await page.getByRole("button", { name: /mark all as read/i }).click();

    await page.goto("/dashboard/orders");
    await page.getByRole("table").getByRole("button", { name: /view order/i }).first().click();
    const farmerOrderDlg = page.getByRole("dialog").first();
    await farmerOrderDlg.getByRole("button", { name: /confirm order/i }).click();
    await expect(farmerOrderDlg.getByText(/commercial order confirmed successfully/i)).toBeVisible();

    await farmerOrderDlg.getByRole("button", { name: /\+ propose amendment/i }).click();
    await page.locator("#amendment-new-quantity").fill("12");
    await page.locator("#amendment-justification").fill("E2E adjusted crate load");
    await page.getByRole("button", { name: /submit amendment/i }).click();
    await expect(farmerOrderDlg.getByText(/E2E adjusted crate load/i)).toBeVisible();

    // 4. Buyer accepts amendment and records an off-platform payment
    await loginAs(page, "buyer@example.com", "BuyerPass123!");
    await expect(page).toHaveURL(/\/dashboard\/buyer$/);
    await page.goto("/dashboard/orders");
    await page.getByRole("table").getByRole("button", { name: /view order/i }).first().click();
    const buyerOrderDlg = page.getByRole("dialog").first();
    await buyerOrderDlg.getByRole("button", { name: /accept amendment/i }).click();
    await expect(buyerOrderDlg.getByText(/order amendment accepted and terms updated/i)).toBeVisible();

    await buyerOrderDlg.getByRole("button", { name: /\+ record payment/i }).click();
    await page.locator("#payment-amount-input").fill("4000");
    await page.locator("#payment-ref-input").fill("UTR-E2E-777");
    await page.getByRole("button", { name: /record direct bank payment/i }).click();
    await expect(buyerOrderDlg.getByText(/4,000/).first()).toBeVisible();

    // 5. Farmer views payment history and files a payment dispute complaint
    await loginAs(page, "farmer@example.com", "FarmerPass123!");
    await expect(page).toHaveURL(/\/dashboard\/farmer$/);
    await page.goto("/dashboard/orders");
    await page.getByRole("table").getByRole("button", { name: /view order/i }).first().click();
    await page.getByRole("dialog").first().getByRole("button", { name: /payment history/i }).click();
    await expect(page.getByRole("button", { name: /dispute claim/i }).first()).toBeVisible();
    await page.getByRole("button", { name: /dispute claim/i }).first().click();
    await page
      .locator("#complaint-reason-input")
      .fill("Bank credit not reflected yet in E2E statement check");
    await page.getByRole("button", { name: /submit formal dispute/i }).click();
    await expect(page.getByText(/disputed/i).first()).toBeVisible();
  });
});

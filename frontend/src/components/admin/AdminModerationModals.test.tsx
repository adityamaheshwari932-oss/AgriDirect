import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AdminUserStatusModal } from "./AdminUserStatusModal";
import { AdminListingModerateModal } from "./AdminListingModerateModal";
import { AdminRequirementModerateModal } from "./AdminRequirementModerateModal";
import { AdminReportModerateModal } from "./AdminReportModerateModal";
import { AdminDisputeModerateModal } from "./AdminDisputeModerateModal";
import { AdminVerificationReviewModal } from "./AdminVerificationReviewModal";
import { ToastProvider } from "../ui/toast";
import { adminApi } from "../../api/admin";
import type {
  AdminListingSummary,
  AdminRequirementSummary,
  AdminUserSummary,
} from "../../types/admin";
import type { ReportItem } from "../../types/reports";

describe("Admin Moderation & Review Modals", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  const renderWithToast = (node: React.ReactNode) => render(<ToastProvider>{node}</ToastProvider>);

  it("AdminUserStatusModal prevents self-modification and enforces two-step confirmation for blocked status", async () => {
    const targetAdmin: AdminUserSummary = {
      id: "admin-1",
      email: "admin@agridirect.test",
      display_name: "Admin One",
      phone_number: "+919000000001",
      role: "admin",
      verification_status: "verified",
      account_status: "active",
      created_at: "2026-11-01T00:00:00Z",
      updated_at: "2026-11-01T00:00:00Z",
    };

    const { unmount } = renderWithToast(
      <AdminUserStatusModal
        user={targetAdmin}
        isOpen={true}
        currentAdminId="admin-1"
        onClose={vi.fn()}
        onSuccess={vi.fn()}
      />
    );

    const submitBtn = screen.getByRole("button", { name: /Update Account Status/i });
    expect(submitBtn).toBeDisabled();
    expect(screen.getByText(/You cannot modify your own administrator account status/i)).toBeInTheDocument();
    unmount();

    const otherUser: AdminUserSummary = { ...targetAdmin, id: "user-2", email: "user@test.com", role: "buyer" };
    const statusSpy = vi.spyOn(adminApi, "updateUserStatus").mockResolvedValueOnce({} as never);
    const onSuccess = vi.fn();

    renderWithToast(
      <AdminUserStatusModal
        user={otherUser}
        isOpen={true}
        currentAdminId="admin-1"
        onClose={vi.fn()}
        onSuccess={onSuccess}
      />
    );

    fireEvent.change(screen.getByLabelText(/New Account Status/i), { target: { value: "blocked" } });
    await userEvent.type(
      screen.getByPlaceholderText(/provide a factual administrative explanation/i),
      "Repeated fraudulent invoice uploads"
    );
    await userEvent.click(screen.getByRole("button", { name: /Update Account Status/i }));

    expect(await screen.findByText(/Confirm Consequential Moderation/i)).toBeInTheDocument();
    expect(statusSpy).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: /Confirm & Apply/i }));
    await waitFor(() => {
      expect(statusSpy).toHaveBeenCalledWith("user-2", {
        account_status: "blocked",
        reason: "Repeated fraudulent invoice uploads",
      });
      expect(onSuccess).toHaveBeenCalled();
    });
  });

  it("AdminListingModerateModal defaults soft-deleted listing to restore and handles API failures", async () => {
    const deletedListing: AdminListingSummary = {
      id: "list-del",
      farmer_id: "f-1",
      farmer_email: "f@test.com",
      farmer_name: "Farmer One",
      product_name: "Soybean",
      title: "Soft Deleted Lot",
      initial_quantity: 100,
      available_quantity: 100,
      unit: "kg",
      price_per_unit: 50,
      status: "closed",
      is_deleted: true,
      expires_at: "2026-12-31T00:00:00Z",
      reports_count: 0,
      created_at: "2026-11-01T00:00:00Z",
      updated_at: "2026-11-01T00:00:00Z",
    };

    const modSpy = vi
      .spyOn(adminApi, "moderateListing")
      .mockRejectedValueOnce(new Error("Listing expired; cannot restore"));

    renderWithToast(
      <AdminListingModerateModal
        listing={deletedListing}
        isOpen={true}
        onClose={vi.fn()}
        onSuccess={vi.fn()}
      />
    );

    expect((screen.getByLabelText(/Moderation Action/i) as HTMLSelectElement).value).toBe("restore");
    await userEvent.type(
      screen.getByPlaceholderText(/provide a mandatory administrative reason/i),
      "Appeal approved by compliance review"
    );
    await userEvent.click(screen.getByRole("button", { name: /Apply Moderation/i }));

    expect((await screen.findAllByText(/Listing expired; cannot restore/i)).length).toBeGreaterThanOrEqual(1);
    expect(modSpy).toHaveBeenCalledWith("list-del", {
      action: "restore",
      reason: "Appeal approved by compliance review",
    });
  });

  it("AdminRequirementModerateModal requires >=10 char justification and confirms remove actions", async () => {
    const reqItem: AdminRequirementSummary = {
      id: "req-1",
      buyer_id: "b-1",
      buyer_email: "b@test.com",
      buyer_name: "Buyer One",
      product_name: "Wheat",
      title: "Need 100kg",
      required_quantity: 100,
      remaining_quantity: 100,
      unit: "kg",
      price_condition: "fixed",
      required_by_date: "2026-12-30",
      status: "active",
      is_deleted: false,
      reports_count: 1,
      created_at: "2026-11-01T00:00:00Z",
      updated_at: "2026-11-01T00:00:00Z",
    };

    const spy = vi.spyOn(adminApi, "moderateRequirement").mockResolvedValueOnce({} as never);
    const onSuccess = vi.fn();

    renderWithToast(
      <AdminRequirementModerateModal
        requirement={reqItem}
        isOpen={true}
        onClose={vi.fn()}
        onSuccess={onSuccess}
      />
    );

    const applyBtn = screen.getByRole("button", { name: /Apply Moderation/i });
    expect(applyBtn).toBeDisabled();

    await userEvent.type(
      screen.getByPlaceholderText(/provide a mandatory administrative reason/i),
      "Duplicate spam demand"
    );
    expect(applyBtn).toBeEnabled();
    await userEvent.click(applyBtn);

    expect(await screen.findByText(/Confirm Requirement Moderation/i)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Confirm & Apply/i }));

    await waitFor(() => {
      expect(spy).toHaveBeenCalledWith("req-1", {
        action: "close",
        reason: "Duplicate spam demand",
      });
      expect(onSuccess).toHaveBeenCalled();
    });
  });

  it("AdminReportModerateModal disables save until >=5 char notes and surfaces 409 API errors", async () => {
    const report: ReportItem = {
      id: "rep-9",
      reporter_id: "u-1",
      category: "fraud",
      description: "Suspicious activity",
      status: "open",
      created_at: "2026-11-01T00:00:00Z",
      updated_at: "2026-11-01T00:00:00Z",
    };

    vi.spyOn(adminApi, "moderateReport").mockRejectedValueOnce(
      new Error("Report already in terminal state")
    );

    renderWithToast(
      <AdminReportModerateModal report={report} isOpen={true} onClose={vi.fn()} onSuccess={vi.fn()} />
    );

    const saveBtn = screen.getByRole("button", { name: /Save Resolution/i });
    expect(saveBtn).toBeDisabled();

    await userEvent.type(screen.getByPlaceholderText(/record investigation findings/i), "Verified claim");
    expect(saveBtn).toBeEnabled();
    await userEvent.click(saveBtn);

    expect((await screen.findAllByText(/Report already in terminal state/i)).length).toBeGreaterThanOrEqual(1);
  });

  it("AdminDisputeModerateModal & AdminVerificationReviewModal handle load failures cleanly", async () => {
    vi.spyOn(adminApi, "getPaymentComplaintDetail").mockRejectedValueOnce(
      new Error("Complaint record not found")
    );
    vi.spyOn(adminApi, "getVerification").mockRejectedValueOnce(
      new Error("Submission access denied")
    );

    renderWithToast(
      <>
        <AdminDisputeModerateModal
          complaintId="comp-missing"
          isOpen={true}
          onClose={vi.fn()}
          onSuccess={vi.fn()}
        />
        <AdminVerificationReviewModal
          submissionId="ver-missing"
          isOpen={true}
          onClose={vi.fn()}
          onSuccess={vi.fn()}
        />
      </>
    );

    expect(await screen.findByText(/Complaint record not found/i)).toBeInTheDocument();
    expect(await screen.findByText(/Submission access denied/i)).toBeInTheDocument();
  });
});

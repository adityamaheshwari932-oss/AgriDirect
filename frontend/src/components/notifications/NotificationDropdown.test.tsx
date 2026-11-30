import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { NotificationDropdown } from "./NotificationDropdown";
import { notificationsApi } from "../../api/notifications";
import type { NotificationItem } from "../../types/notifications";

const mockNavigate = vi.fn();
vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual<typeof import("react-router-dom")>("react-router-dom");
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  };
});

const makeNotif = (overrides: Partial<NotificationItem> = {}): NotificationItem => ({
  id: "n-1",
  user_id: "u-1",
  event_type: "order_confirmed",
  title: "Order Confirmed",
  body: "Seller confirmed your wheat order.",
  reference_type: "order",
  reference_id: "ord-1",
  is_read: false,
  created_at: "2026-11-28T09:00:00Z",
  ...overrides,
});

describe("NotificationDropdown", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
  });

  it("renders nothing when closed and shows loading/error/empty states properly", async () => {
    const { container, unmount } = render(
      <MemoryRouter>
        <NotificationDropdown isOpen={false} onClose={vi.fn()} />
      </MemoryRouter>
    );
    expect(container).toBeEmptyDOMElement();
    unmount();

    // Error state
    vi.spyOn(notificationsApi, "listNotifications").mockRejectedValueOnce(
      new Error("Notification service unavailable")
    );
    const { unmount: unmountErr } = render(
      <MemoryRouter>
        <NotificationDropdown isOpen={true} onClose={vi.fn()} />
      </MemoryRouter>
    );
    expect(await screen.findByText(/Notification service unavailable/i)).toBeInTheDocument();
    unmountErr();

    // Empty state
    vi.spyOn(notificationsApi, "listNotifications").mockResolvedValueOnce({
      items: [],
      total: 0,
      unread_count: 0,
      page: 1,
      page_size: 15,
      total_pages: 0,
    });
    render(
      <MemoryRouter>
        <NotificationDropdown isOpen={true} onClose={vi.fn()} />
      </MemoryRouter>
    );
    expect(await screen.findByText(/No notifications/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Mark All as Read/i })).toBeDisabled();
  });

  it("marks unread notification as read on click, triggers unread callback, and routes by reference_type", async () => {
    vi.spyOn(notificationsApi, "listNotifications").mockResolvedValueOnce({
      items: [
        makeNotif({ id: "n-order", title: "Order Alert", reference_type: "order", is_read: false }),
        makeNotif({ id: "n-offer", title: "Offer Alert", reference_type: "offer", is_read: true }),
      ],
      total: 2,
      unread_count: 1,
      page: 1,
      page_size: 15,
      total_pages: 1,
    });
    const markOneSpy = vi
      .spyOn(notificationsApi, "markNotificationRead")
      .mockResolvedValueOnce({
        id: "n-order",
        is_read: true,
        read_at: "2026-11-28T09:05:00Z",
        message: "Marked as read",
      });

    const onClose = vi.fn();
    const onUnreadChanged = vi.fn();
    render(
      <MemoryRouter>
        <NotificationDropdown
          isOpen={true}
          onClose={onClose}
          onUnreadCountChanged={onUnreadChanged}
        />
      </MemoryRouter>
    );

    const orderItem = await screen.findByText("Order Alert");
    await userEvent.click(orderItem);

    await waitFor(() => {
      expect(markOneSpy).toHaveBeenCalledWith("n-order");
      expect(onUnreadChanged).toHaveBeenCalledTimes(1);
      expect(onClose).toHaveBeenCalled();
      expect(mockNavigate).toHaveBeenCalledWith("/dashboard/orders");
    });

    // Already-read offer item navigates without redundant markNotificationRead call
    await userEvent.click(screen.getByText("Offer Alert"));
    expect(markOneSpy).toHaveBeenCalledTimes(1);
    expect(mockNavigate).toHaveBeenCalledWith("/dashboard/offers");
  });

  it("marks all notifications read and disables Mark all read button once all are read", async () => {
    vi.spyOn(notificationsApi, "listNotifications").mockResolvedValueOnce({
      items: [
        makeNotif({ id: "n-1", is_read: false }),
        makeNotif({ id: "n-2", title: "Listing Approved", reference_type: "listing", is_read: false }),
      ],
      total: 2,
      unread_count: 2,
      page: 1,
      page_size: 15,
      total_pages: 1,
    });
    const markAllSpy = vi
      .spyOn(notificationsApi, "markAllRead")
      .mockResolvedValueOnce({ marked_count: 2, message: "All notifications marked read" });

    const onUnreadChanged = vi.fn();
    render(
      <MemoryRouter>
        <NotificationDropdown
          isOpen={true}
          onClose={vi.fn()}
          onUnreadCountChanged={onUnreadChanged}
        />
      </MemoryRouter>
    );

    const markAllBtn = await screen.findByRole("button", { name: /Mark All as Read/i });
    expect(markAllBtn).toBeEnabled();
    await userEvent.click(markAllBtn);

    await waitFor(() => {
      expect(markAllSpy).toHaveBeenCalledTimes(1);
      expect(onUnreadChanged).toHaveBeenCalledTimes(1);
      expect(markAllBtn).toBeDisabled();
    });
  });
});

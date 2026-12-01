import React, { useEffect, useRef, useState } from "react";
import { Bell } from "lucide-react";
import { useTranslation } from "react-i18next";
import { notificationsApi } from "../../api/notifications";
import { useAuth } from "../../store/authStore";
import { NotificationDropdown } from "./NotificationDropdown";

export const NotificationBell: React.FC = () => {
  const { t } = useTranslation(["notifications"]);
  const { user } = useAuth();
  const [unreadCount, setUnreadCount] = useState<number>(0);
  const [isOpen, setIsOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  const canPollNotifications =
    user == null ||
    user.account_status === undefined ||
    user.account_status === "active" ||
    user.account_status === "restricted";

  const fetchUnreadCount = async () => {
    if (!canPollNotifications) return;
    try {
      const res = await notificationsApi.getUnreadCount();
      setUnreadCount(res.unread_count);
    } catch {
      // Best-effort
    }
  };

  useEffect(() => {
    if (!canPollNotifications) return;
    void fetchUnreadCount();

    const interval = setInterval(() => {
      if (!document.hidden) {
        void fetchUnreadCount();
      }
    }, 30000);

    return () => clearInterval(interval);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [canPollNotifications]);

  // Click outside listener
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    };

    if (isOpen) {
      document.addEventListener("mousedown", handleClickOutside);
    }
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, [isOpen]);

  return (
    <div className="relative" ref={containerRef}>
      <button
        type="button"
        aria-label={t("notifications:unread_aria", "Notifications ({{count}} unread)", { count: unreadCount })}
        onClick={() => setIsOpen((prev) => !prev)}
        className="relative p-2 rounded-lg text-muted-foreground hover:bg-secondary hover:text-foreground transition-colors focus:outline-none focus:ring-1 focus:ring-primary"
      >
        <Bell className="w-5 h-5" />
        {unreadCount > 0 && (
          <span className="absolute top-1 end-1 flex items-center justify-center min-w-[18px] h-[18px] px-1 text-[10px] font-bold text-white bg-destructive rounded-full shadow-xs">
            {unreadCount > 99 ? "99+" : unreadCount}
          </span>
        )}
      </button>

      <NotificationDropdown
        isOpen={isOpen}
        onClose={() => setIsOpen(false)}
        onUnreadCountChanged={fetchUnreadCount}
      />
    </div>
  );
};


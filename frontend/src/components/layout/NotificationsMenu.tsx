import { Bell } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem,
  DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useNotifications } from "@/hooks/useNotifications";
import { cn } from "@/lib/utils";
import { notificationStore } from "@/services/notification.store";
import { formatRelativeTime } from "@/utils/format";
import { TONE_DOT } from "@/utils/status";

export function NotificationsMenu() {
  const notifications = useNotifications();
  const navigate = useNavigate();
  const unread = notifications.filter((n) => !n.read).length;

  return (
    <DropdownMenu onOpenChange={(open) => { if (!open && unread > 0) notificationStore.markAllRead(); }}>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon" className="relative" aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}>
          <Bell className="size-5" aria-hidden />
          {unread > 0 && (
            <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-destructive px-1 text-[10px] font-semibold text-white">
              {unread > 9 ? "9+" : unread}
            </span>
          )}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-80">
        <DropdownMenuLabel>Notifications</DropdownMenuLabel>
        <DropdownMenuSeparator />
        {notifications.length === 0 ? (
          <p className="px-3 py-8 text-center text-sm text-muted-foreground">
            Nothing yet. File events will appear here as batches process.
          </p>
        ) : (
          <>
            <div className="max-h-80 overflow-y-auto">
              {notifications.map((n) => (
                <DropdownMenuItem
                  key={n.id}
                  className="flex flex-col items-start gap-0.5 py-2"
                  onSelect={() => { if (n.href) navigate(n.href); }}
                >
                  <span className="flex items-center gap-2 text-sm font-medium">
                    <span className={cn("size-2 shrink-0 rounded-full", TONE_DOT[n.tone])} aria-hidden />
                    {n.title}
                  </span>
                  {n.description && <span className="pl-4 text-xs text-muted-foreground">{n.description}</span>}
                  <span className="pl-4 text-[11px] text-muted-foreground">{formatRelativeTime(n.createdAt)}</span>
                </DropdownMenuItem>
              ))}
            </div>
            <DropdownMenuSeparator />
            <DropdownMenuItem className="justify-center text-sm" onSelect={() => notificationStore.clear()}>
              Clear all
            </DropdownMenuItem>
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

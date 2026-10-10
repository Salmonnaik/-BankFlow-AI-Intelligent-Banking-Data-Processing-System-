import { Menu } from "lucide-react";
import { useLocation } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { findNavItem } from "@/config/navigation";
import { ConnectionStatusIndicator } from "./ConnectionStatusIndicator";
import { NotificationsMenu } from "./NotificationsMenu";
import { ThemeToggle } from "./ThemeToggle";
import { UserMenu } from "./UserMenu";

export function TopBar({ onOpenMobileNav }: { onOpenMobileNav: () => void }) {
  const { pathname } = useLocation();
  const item = findNavItem(pathname);

  return (
    <header className="sticky top-0 z-30 flex h-16 items-center gap-2 border-b bg-background/90 px-4 backdrop-blur md:px-6">
      <Button variant="ghost" size="icon" className="lg:hidden" onClick={onOpenMobileNav} aria-label="Open navigation">
        <Menu className="size-5" aria-hidden />
      </Button>
      <div className="min-w-0 flex-1">
        <h1 className="truncate text-lg font-semibold tracking-tight">{item?.label ?? "BankFlow AI"}</h1>
        {item && <p className="hidden truncate text-xs text-muted-foreground sm:block">{item.description}</p>}
      </div>
      <ConnectionStatusIndicator />
      <NotificationsMenu />
      <ThemeToggle />
      <UserMenu />
    </header>
  );
}

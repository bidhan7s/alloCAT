import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { AccountNavigation } from "../features/auth/AccountNavigation";

const shellClass = "mx-auto w-full max-w-[100rem] px-4 sm:px-6 lg:px-8 xl:px-10";

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col bg-background text-on-surface">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-20 focus:rounded-md focus:bg-surface focus:px-4 focus:py-2 focus:font-semibold focus:text-primary"
      >
        Skip to main content
      </a>

      <header className="border-b-4 border-accent bg-primary text-on-primary">
        <div className={`${shellClass} flex flex-wrap items-center gap-x-6 gap-y-2 py-3`}>
          <Link
            to="/"
            className="text-xl font-bold text-on-primary no-underline hover:text-accent-bright focus-visible:outline-accent-bright"
          >
            Allocat
          </Link>
          <AccountNavigation items={[
            { to: "/resources", label: "Catalog" },
            { to: "/check-in", label: "Check in" },
            { to: "/my-reservations", label: "My Reservations", roles: ["student", "administrator"] },
            { to: "/notifications", label: "Notifications", roles: ["student", "administrator"] },
            { to: "/my-waitlists", label: "My Waitlists", roles: ["student"] },
            { to: "/admin/resources", label: "Manage resources", roles: ["administrator"] },
          ]} />
        </div>
      </header>

      <main id="main-content" tabIndex={-1} className={`${shellClass} flex-1 py-8`}>
        {children}
      </main>

      <footer className="border-t border-accent/30 bg-surface py-6 text-sm text-on-surface">
        <div className={`${shellClass} text-center`}>
          Allocat, a CS 3398 project at Texas State University
        </div>
      </footer>
    </div>
  );
}

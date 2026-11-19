import { Link, Navigate, Route, Routes } from "react-router-dom";

import { AppShell } from "./components/AppShell";
import { AuthForm } from "./features/auth/AuthForm";
import { useAuth } from "./features/auth/context";
import { RequireAccess } from "./features/auth/RequireAccess";
import { BrowserNotifications } from "./features/notifications/BrowserNotifications";
import { NotificationsPage } from "./features/notifications/NotificationsPage";
import { OfferDetailsPage } from "./features/offers/OfferDetailsPage";
import { MyReservationsPage } from "./features/reservations/MyReservationsPage";
import { CheckInPage } from "./features/reservations/CheckInPage";
import { ReservationPage } from "./features/reservations/ReservationPage";
import { BrowseCatalogPage } from "./features/resources/BrowseCatalogPage";
import { BrowseDetailPage } from "./features/resources/BrowseDetailPage";
import { BrowseLayout } from "./features/resources/BrowseLayout";
import { MyWaitlistsPage } from "./features/waitlists/MyWaitlistsPage";
import { WaitlistOfferSession } from "./features/waitlists/WaitlistOfferSession";

export default function App() {
  const { user } = useAuth();
  return (
    <AppShell><WaitlistOfferSession userId={user?.id}>
      <BrowserNotifications />
      <Routes>
        <Route path="/login" element={<AuthForm key="login" />} />
        <Route path="/register" element={<AuthForm key="register" registering />} />
        <Route element={<RequireAccess />}>
          <Route path="/resources" element={<BrowseLayout />}>
            <Route index element={<BrowseCatalogPage />} />
            <Route path=":resourceId" element={<BrowseDetailPage />} />
          </Route>
          <Route path="/reserve" element={<ReservationPage />} />
          <Route path="/check-in" element={<CheckInPage />} />
        </Route>
        <Route element={<RequireAccess roles={["student", "administrator"]} />}>
          <Route path="/my-reservations" element={<MyReservationsPage />} />
          <Route path="/notifications" element={<NotificationsPage />} />
          <Route path="/offers/:offerId" element={<OfferDetailsPage />} />
        </Route>
        <Route element={<RequireAccess roles={["student"]} />}>
          <Route path="/my-waitlists" element={<MyWaitlistsPage />} />
        </Route>
        <Route path="/forbidden" element={<section className="welcome-card mx-auto max-w-2xl" aria-labelledby="access-title">
          <h1 id="access-title">No access</h1><p className="page-purpose">You don't have access to this page.</p>
          <Link to="/resources">Back to catalog</Link>
        </section>} />
        <Route element={<RequireAccess roles={["administrator"]} />}>
          <Route path="/admin/resources" element={<section aria-labelledby="manage-title">
            <h1 id="manage-title">Manage resources</h1>
            <p className="page-purpose">Resource management is planned for a later sprint.</p>
            <Link to="/resources">Back to catalog</Link>
          </section>} />
        </Route>
        <Route path="/" element={<Navigate to={user ? "/resources" : "/login"} replace />} />
        <Route path="*" element={<section className="welcome-card mx-auto max-w-2xl" aria-labelledby="not-found-title">
          <h1 id="not-found-title">Page not found</h1><p className="page-purpose">We couldn't find that page. It may have moved.</p>
          <Link to="/resources">Back to catalog</Link>
        </section>} />
      </Routes>
    </WaitlistOfferSession></AppShell>
  );
}

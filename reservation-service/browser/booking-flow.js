// Run through playwright-cli against the isolated compose.browser.yml stack.
async (page) => {
  const baseUrl = "http://127.0.0.1:5183";
  if (new URL(page.url()).origin !== baseUrl) {
    throw new Error("Open the isolated browser stack on port 5183 first.");
  }
  const roomName = "Demo Group Study Room 01";
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${baseUrl}/login`);
  await page.getByRole("textbox", { name: "Email", exact: true }).fill("demo.student01@example.com");
  await page.getByRole("textbox", { name: "Password", exact: true }).fill("Allocat demo password 2026!");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("heading", { name: "Catalog", exact: true }).waitFor();
  await page.getByRole("link", { name: roomName, exact: true }).click();
  await page.getByRole("link", { name: "Reserve Room", exact: true }).click();

  // Use the browser's local date, matching the form's timezone behavior.
  const date = await page.evaluate(() => {
    const tomorrow = new Date();
    tomorrow.setDate(tomorrow.getDate() + 1);
    return [tomorrow.getFullYear(), String(tomorrow.getMonth() + 1).padStart(2, "0"),
      String(tomorrow.getDate()).padStart(2, "0")].join("-");
  });
  await page.getByRole("textbox", { name: "Reservation date", exact: true }).fill(date);
  await page.getByRole("textbox", { name: "Start time", exact: true }).fill("14:00");
  await page.getByRole("textbox", { name: "End time", exact: true }).fill("15:00");
  const bookingResponse = page.waitForResponse((response) =>
    new URL(response.url()).pathname === "/api/v1/reservations" &&
    response.request().method() === "POST");
  await page.getByRole("button", { name: "Reserve", exact: true }).click();
  const response = await bookingResponse;
  if (response.status() !== 201) {
    throw new Error(`Booking failed: ${response.status()} ${await response.text()}`);
  }
  const booking = await response.json();
  await page.getByRole("heading", { name: "Reservation confirmed", exact: true }).waitFor();
  await page.screenshot({ path: "output/playwright/reservation-confirmed.png", fullPage: true });

  const historyResponse = page.waitForResponse((response) =>
    new URL(response.url()).pathname === "/api/v1/reservations" &&
    response.request().method() === "GET");
  await page.getByRole("link", { name: "My Reservations", exact: true }).click();
  const history = await historyResponse;
  if (history.status() !== 200) throw new Error(`History failed: ${history.status()}`);
  const items = (await history.json()).items;
  // History sorts equal start times by newest ID, so reruns select the new card.
  if (items[0]?.id !== booking.id || items[0]?.status !== "CONFIRMED") {
    throw new Error("The newly confirmed booking is missing from personal history.");
  }
  const card = page.getByRole("article").filter({
    has: page.getByRole("heading", { name: roomName, exact: true }),
  }).first();
  await card.getByText("Confirmed", { exact: true }).waitFor();
  const cancelResponse = page.waitForResponse((response) =>
    new URL(response.url()).pathname === `/api/v1/reservations/${booking.id}/cancel` &&
    response.request().method() === "POST");
  await card.getByRole("button", { name: `Cancel reservation for ${roomName}`, exact: true }).click();
  await card.getByRole("dialog", { name: "Cancel this reservation?" })
    .getByRole("button", { name: "Cancel reservation", exact: true }).click();
  const cancelled = await cancelResponse;
  if (cancelled.status() !== 200 || (await cancelled.json()).status !== "CANCELLED") {
    throw new Error(`Cancellation failed: ${cancelled.status()}`);
  }
  await card.getByText("Cancelled", { exact: true }).waitFor();
  await page.screenshot({ path: "output/playwright/reservation-cancelled.png", fullPage: true });
  return {
    result: "PASS", reservationId: booking.id, date,
    checks: ["student sign-in", "catalog navigation", "booking confirmation", "personal history", "cancellation"],
  };
}

export const apiBaseUrl = import.meta.env.VITE_API_BASE_URL || "/api";

export async function getLiveness(): Promise<{ status: string }> {
  const response = await fetch(`${apiBaseUrl}/health/live`);
  if (!response.ok) throw new Error(`Backend returned ${response.status}`);
  return response.json();
}

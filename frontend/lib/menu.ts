export type MenuItem = {
  id: number;
  name: string;
  price: number;
  is_available: boolean;
  category_id: number | null;
};

export class ApiError extends Error {
  status: number;

  constructor(status: number) {
    super(`Menu API returned HTTP ${status}`);
    this.status = status;
  }
}

export function menuApiUrl(path: string) {
  const baseUrl = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
  return `${baseUrl}${path}`;
}

export async function getMenuItems(): Promise<MenuItem[]> {
  const response = await fetch(menuApiUrl("/menu/items"), { next: { revalidate: 60 } });
  if (!response.ok) throw new ApiError(response.status);
  return response.json() as Promise<MenuItem[]>;
}

export async function getMenuItem(id: string): Promise<MenuItem | null> {
  const response = await fetch(menuApiUrl(`/menu/items/${encodeURIComponent(id)}`), {
    next: { revalidate: 60 },
  });
  if (response.ok) return response.json() as Promise<MenuItem>;
  if (response.status !== 404 && response.status !== 405) throw new ApiError(response.status);

  const items = await getMenuItems();
  return items.find((item) => item.id === Number(id)) ?? null;
}

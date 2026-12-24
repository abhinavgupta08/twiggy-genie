import type { Cart, DietType, Order, OrderPreview, PaymentMethod, SavedAddress, UserProfile } from '../types';

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');

function headers(token?: string | null, extra?: Record<string, string>): HeadersInit {
  const h: Record<string, string> = { 'Content-Type': 'application/json', ...(extra || {}) };
  if (token) h['Authorization'] = `Bearer ${token}`;
  return h;
}

async function handleJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      msg = body?.error?.message || body?.detail || msg;
    } catch {
      // ignore parse failure
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export async function signup(payload: {
  email: string;
  name: string;
  password: string;
  diet: DietType;
  allergens: string[];
  city: string;
  budget: number;
}): Promise<{ token: string; user: UserProfile }> {
  const res = await fetch(`${API_BASE}/api/auth/signup`, {
    method: 'POST',
    headers: headers(),
    body: JSON.stringify(payload),
  });
  return handleJson(res);
}

export async function login(payload: {
  email: string;
  password: string;
}): Promise<{ token: string; user: UserProfile }> {
  const res = await fetch(`${API_BASE}/api/auth/login`, {
    method: 'POST',
    headers: headers(),
    body: JSON.stringify(payload),
  });
  return handleJson(res);
}

export async function createEvalSession(payload: {
  diet: DietType;
  allergens: string[];
  city: string;
  budget: number;
}): Promise<{ token: string }> {
  const res = await fetch(`${API_BASE}/api/eval/token`, {
    method: 'POST',
    headers: headers(),
    body: JSON.stringify(payload),
  });
  return handleJson(res);
}

export async function logout(token: string): Promise<void> {
  await fetch(`${API_BASE}/api/auth/logout`, {
    method: 'POST',
    headers: headers(token),
  });
}

export async function fetchProfile(token: string): Promise<UserProfile> {
  const res = await fetch(`${API_BASE}/api/profile`, { headers: headers(token) });
  return handleJson(res);
}

export async function updateProfile(
  token: string,
  payload: {
    diet?: DietType;
    allergens?: string[];
    city?: string;
    default_budget?: number;
    spice_preference?: string | null;
  }
): Promise<UserProfile> {
  const res = await fetch(`${API_BASE}/api/profile`, {
    method: 'PATCH',
    headers: headers(token),
    body: JSON.stringify(payload),
  });
  return handleJson(res);
}

export async function fetchAddresses(token: string): Promise<SavedAddress[]> {
  const res = await fetch(`${API_BASE}/api/addresses`, { headers: headers(token) });
  return handleJson(res);
}

export async function addAddress(
  token: string,
  payload: { label: string; line1: string; city: string; set_default?: boolean }
): Promise<SavedAddress> {
  const res = await fetch(`${API_BASE}/api/addresses`, {
    method: 'POST',
    headers: headers(token),
    body: JSON.stringify(payload),
  });
  return handleJson(res);
}

export async function setDefaultAddress(token: string, addressId: string): Promise<SavedAddress[]> {
  const res = await fetch(`${API_BASE}/api/addresses/${encodeURIComponent(addressId)}/default`, {
    method: 'PATCH',
    headers: headers(token),
  });
  return handleJson(res);
}

export async function deleteAddress(token: string, addressId: string): Promise<SavedAddress[]> {
  const res = await fetch(`${API_BASE}/api/addresses/${encodeURIComponent(addressId)}`, {
    method: 'DELETE',
    headers: headers(token),
  });
  return handleJson(res);
}

export interface HealthStatus {
  status: string;
  service: string;
  database: string;
  mcp_endpoint: string;
  llm_provider: string;
  llm_configured: boolean;
}

export interface RestaurantItem {
  restaurant_id: string;
  name: string;
  city: string;
  area: string;
  cuisine: string;
  rating: number;
  is_pure_veg: boolean;
  is_open: boolean;
  avg_prep_time_min: number;
  delivery_fee: number;
  eta_minutes: number;
  eta_method: string;
  distance_km: number | null;
  min_matching_dish_price: number | null;
  description: string;
  data_source: string;
}

export interface DishItem {
  dish_id: string;
  restaurant_id: string;
  name: string;
  description: string;
  category: string;
  price: number;
  diet_type: string;
  is_jain_friendly: boolean | null;
  spice_level: string;
  allergens: string[] | null;
  allergens_verified: boolean;
  prep_time_min: number;
  is_available: boolean;
  safe_for_user: boolean;
  safety_note: string | null;
}

export interface MenuResponse {
  restaurant_id: string;
  restaurant_name: string;
  is_open: boolean;
  cuisine: string;
  rating: number;
  delivery_fee: number;
  description: string;
  dishes: DishItem[];
  total_dishes: number;
}

export async function fetchHealth(): Promise<HealthStatus> {
  const res = await fetch(`${API_BASE}/api/health`);
  return handleJson(res);
}

export async function fetchRestaurants(
  token: string,
  params: { city?: string; cuisine?: string; query?: string; max_budget?: number; open_only?: boolean }
): Promise<{ restaurants: RestaurantItem[]; total_found: number; applied_diet_filter: string }> {
  const qs = new URLSearchParams();
  if (params.city) qs.set('city', params.city);
  if (params.cuisine) qs.set('cuisine', params.cuisine);
  if (params.query) qs.set('query', params.query);
  if (params.max_budget) qs.set('max_budget', String(params.max_budget));
  qs.set('open_only', String(params.open_only ?? true));
  qs.set('limit', '24');
  const res = await fetch(`${API_BASE}/api/restaurants?${qs.toString()}`, { headers: headers(token) });
  return handleJson(res);
}

export async function fetchMenu(token: string, restaurantId: string): Promise<MenuResponse> {
  const res = await fetch(`${API_BASE}/api/restaurants/${encodeURIComponent(restaurantId)}/menu`, {
    headers: headers(token),
  });
  return handleJson(res);
}

export async function addToCart(
  token: string,
  dishId: string,
  quantity = 1,
  replaceCart = false
): Promise<Cart> {
  const res = await fetch(`${API_BASE}/api/cart/items`, {
    method: 'POST',
    headers: headers(token),
    body: JSON.stringify({
      dish_id: dishId,
      quantity,
      replace_cart_if_different_restaurant: replaceCart,
    }),
  });
  return handleJson(res);
}

export async function fetchCart(token: string): Promise<Cart> {
  const res = await fetch(`${API_BASE}/api/cart`, { headers: headers(token) });
  return handleJson(res);
}

export async function updateCartItem(token: string, dishId: string, quantity: number): Promise<Cart> {
  const res = await fetch(`${API_BASE}/api/cart/items/${encodeURIComponent(dishId)}`, {
    method: 'PATCH',
    headers: headers(token),
    body: JSON.stringify({ quantity }),
  });
  return handleJson(res);
}

export async function clearCart(token: string): Promise<Cart> {
  const res = await fetch(`${API_BASE}/api/cart`, {
    method: 'DELETE',
    headers: headers(token),
  });
  return handleJson(res);
}

export async function previewOrder(token: string): Promise<OrderPreview> {
  const res = await fetch(`${API_BASE}/api/orders/preview`, {
    method: 'POST',
    headers: headers(token),
  });
  return handleJson(res);
}

export async function placeOrder(
  token: string,
  confirmationId: string,
  highValueApproved: boolean,
  paymentMethod: PaymentMethod = 'COD'
): Promise<Order> {
  const res = await fetch(`${API_BASE}/api/orders`, {
    method: 'POST',
    headers: headers(token),
    body: JSON.stringify({
      confirmation_id: confirmationId,
      high_value_approved: highValueApproved,
      payment_method: paymentMethod,
    }),
  });
  return handleJson(res);
}

export async function fetchOrders(token: string): Promise<Order[]> {
  const res = await fetch(`${API_BASE}/api/orders`, { headers: headers(token) });
  return handleJson(res);
}

export async function cancelOrder(token: string, orderId: string): Promise<{ order_id: string; status: string }> {
  const res = await fetch(`${API_BASE}/api/orders/${encodeURIComponent(orderId)}/cancel`, {
    method: 'POST',
    headers: headers(token),
  });
  return handleJson(res);
}

export interface ChatSessionSummary {
  session_id: string;
  title: string;
  agent_state: string;
  message_count: number;
  updated_at: string;
}

export async function fetchChatSessions(token: string): Promise<ChatSessionSummary[]> {
  const res = await fetch(`${API_BASE}/api/chat/sessions`, { headers: headers(token) });
  return handleJson(res);
}

export async function createNewChatSession(token: string): Promise<{
  session_id: string;
  agent_state: string;
  messages: Array<{ role: string; content?: string }>;
}> {
  const res = await fetch(`${API_BASE}/api/chat/sessions/new`, {
    method: 'POST',
    headers: headers(token),
  });
  return handleJson(res);
}

export async function deleteChatSession(token: string, sessionId: string): Promise<void> {
  await fetch(`${API_BASE}/api/chat/sessions/${encodeURIComponent(sessionId)}`, {
    method: 'DELETE',
    headers: headers(token),
  });
}

export async function fetchChatSession(
  token: string,
  sessionId?: string
): Promise<{
  session_id: string;
  agent_state: string;
  messages: Array<{ role: string; content?: string }>;
}> {
  const qs = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : '';
  const res = await fetch(`${API_BASE}/api/chat/session${qs}`, { headers: headers(token) });
  return handleJson(res);
}

export async function resetChatSession(token: string): Promise<void> {
  await createNewChatSession(token);
}

export async function streamChat(
  token: string,
  message: string,
  onEvent: (event: string, data: Record<string, unknown>) => void,
  explicitUiApproval = false,
  sessionId?: string | null
): Promise<void> {
  const res = await fetch(`${API_BASE}/api/chat/stream`, {
    method: 'POST',
    headers: headers(token),
    body: JSON.stringify({
      message,
      explicit_ui_approval: explicitUiApproval,
      session_id: sessionId || undefined,
    }),
  });

  if (!res.ok || !res.body) {
    throw new Error(`Chat stream failed (${res.status})`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const chunks = buffer.split('\n\n');
    buffer = chunks.pop() || '';
    for (const chunk of chunks) {
      let eventName = 'message';
      let dataLine = '';
      for (const line of chunk.split('\n')) {
        if (line.startsWith('event:')) eventName = line.slice(6).trim();
        if (line.startsWith('data:')) dataLine += line.slice(5).trim();
      }
      if (dataLine) {
        try {
          onEvent(eventName, JSON.parse(dataLine));
        } catch {
          // skip malformed SSE chunk
        }
      }
    }
  }
}

export async function streamOrderUpdates(
  token: string,
  orderId: string,
  signal: AbortSignal,
  onStatus: (order: Order) => void
): Promise<void> {
  const res = await fetch(`${API_BASE}/api/orders/${encodeURIComponent(orderId)}/stream`, {
    headers: { Authorization: `Bearer ${token}` },
    signal,
  });
  if (!res.ok || !res.body) return;

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const chunks = buffer.split('\n\n');
    buffer = chunks.pop() || '';
    for (const chunk of chunks) {
      const dataLine = chunk
        .split('\n')
        .find((l) => l.startsWith('data:'))
        ?.slice(5)
        .trim();
      if (dataLine) {
        try {
          onStatus(JSON.parse(dataLine) as Order);
        } catch {
          // ignore
        }
      }
    }
  }
}

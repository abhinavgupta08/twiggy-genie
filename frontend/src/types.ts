export type DietType = 'veg' | 'jain' | 'eggetarian' | 'nonveg';

export interface SavedAddress {
  id: string;
  label: string;
  line1: string;
  city: string;
  latitude?: number | null;
  longitude?: number | null;
  is_default: boolean;
}

export interface UserProfile {
  user_id: string;
  name: string;
  email: string | null;
  is_eval_user: boolean;
  diet: DietType;
  allergens: string[];
  city: string;
  default_budget: number;
  addresses: SavedAddress[];
  preferred_cuisines: string[];
  spice_preference: string | null;
  preferred_restaurants: string[];
}

export interface CartItem {
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  diet_type: string;
  is_jain_friendly: boolean | null;
  allergens: string[] | null;
  spice_level: string;
  is_available: boolean;
}

export interface Cart {
  cart_id: string;
  cart_version: number;
  restaurant_id: string | null;
  restaurant_name: string | null;
  restaurant_is_open: boolean | null;
  items: CartItem[];
  subtotal: number;
  delivery_fee: number;
  taxes: number;
  total_amount: number;
  requires_high_value_approval: boolean;
  warnings: string[];
}

export interface OrderPreview {
  confirmation_id: string;
  expires_at: string;
  cart_version: number;
  restaurant_id: string;
  restaurant_name: string;
  items: CartItem[];
  subtotal: number;
  delivery_fee: number;
  taxes: number;
  total_amount: number;
  estimated_delivery_minutes: number;
  eta_method: string;
  requires_high_value_approval: boolean;
  high_value_threshold_inr: number;
  warnings: string[];
  message: string;
}

export interface OrderStatusEvent {
  status: string;
  note: string;
  changed_at: string;
}

export type PaymentMethod = 'COD' | 'UPI_DEMO' | 'CARD_DEMO';

export interface Order {
  order_id: string;
  restaurant_id: string;
  restaurant_name: string;
  status: string;
  items: Array<{
    dish_id: string;
    dish_name: string;
    quantity: number;
    unit_price: number;
    line_total: number;
  }>;
  subtotal: number;
  delivery_fee: number;
  taxes: number;
  total_amount: number;
  high_value_approved: boolean;
  payment_method?: PaymentMethod;
  estimated_delivery_minutes: number;
  eta_method: string;
  placed_at: string;
  updated_at: string;
  cancelled_at: string | null;
  history: OrderStatusEvent[];
}

export interface ToolTraceItem {
  tool: string;
  arguments: Record<string, unknown>;
  is_error?: boolean;
  latency_ms?: number;
  injection_detected?: boolean;
  status: 'running' | 'done' | 'error';
  result?: unknown;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'error';
  content: string;
  traces?: ToolTraceItem[];
  meta?: {
    state?: string;
    latency_ms?: number;
    tool_calls?: number;
    input_tokens?: number;
    output_tokens?: number;
  };
}

import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  History,
  LogOut,
  MapPin,
  MessageSquare,
  MessageSquarePlus,
  ReceiptText,
  Send,
  ShoppingBag,
  Sparkles,
  Store,
  UserRound,
  UtensilsCrossed,
} from 'lucide-react';
import { AddressesModal } from './components/AddressesModal';
import { AuthView } from './components/AuthView';
import { BrowsePanel } from './components/BrowsePanel';
import { CartPanel } from './components/CartPanel';
import { ChatHistoryModal } from './components/ChatHistoryModal';
import { MarkdownMessage } from './components/MarkdownMessage';
import { OrdersModal } from './components/OrdersModal';
import { ProfileModal } from './components/ProfileModal';
import { ToolTraceBadge } from './components/ToolTraceBadge';
import {
  cancelOrder,
  clearCart,
  createNewChatSession,
  deleteChatSession,
  fetchCart,
  fetchChatSession,
  fetchChatSessions,
  fetchHealth,
  fetchOrders,
  fetchProfile,
  logout,
  placeOrder,
  previewOrder,
  streamChat,
  streamOrderUpdates,
  updateCartItem,
  type ChatSessionSummary,
} from './lib/api';
import type { Cart, ChatMessage, Order, OrderPreview, ToolTraceItem, UserProfile } from './types';

const SUGGESTED_PROMPTS = [
  'Order something spicy under ₹300 that arrives quickly',
  'Show me Jain-friendly restaurants near me',
  'Show my current cart',
  'Preview my order before placing it',
];

const FRIENDLY_STATUS: Record<string, string> = {
  search_restaurants: 'Finding great restaurants for you...',
  get_menu: 'Checking the menu...',
  add_to_cart: 'Updating your cart...',
  view_cart: 'Checking your cart...',
  preview_order: 'Preparing your order preview...',
  place_order: 'Placing your order...',
  track_order: 'Checking your order status...',
  cancel_order: 'Updating your order...',
};

export function App() {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem('twiggy_token'));
  const [user, setUser] = useState<UserProfile | null>(null);
  const [cart, setCart] = useState<Cart | null>(null);
  const [orders, setOrders] = useState<Order[]>([]);
  const [ordersLoading, setOrdersLoading] = useState(false);
  const [preview, setPreview] = useState<OrderPreview | null>(null);
  const [activeOrder, setActiveOrder] = useState<Order | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [cartBusy, setCartBusy] = useState(false);
  const [, setAgentState] = useState('IDLE');
  const [desktopTab, setDesktopTab] = useState<'chat' | 'browse'>('chat');
  const [llmConfigured, setLlmConfigured] = useState<boolean | null>(null);
  const [mobileTab, setMobileTab] = useState<'chat' | 'cart'>('chat');
  const [bannerError, setBannerError] = useState<string | null>(null);
  const [ordersOpen, setOrdersOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [addressesOpen, setAddressesOpen] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [chatSessions, setChatSessions] = useState<ChatSessionSummary[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [showTechDetails, setShowTechDetails] = useState(false);
  const [friendlyProgress, setFriendlyProgress] = useState('Thinking...');
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    fetchHealth()
      .then((h) => {
        setLlmConfigured(h.llm_configured);
        if (!h.llm_configured) setDesktopTab('browse');
      })
      .catch(() => setLlmConfigured(null));
  }, []);

  const refreshCommerce = useCallback(async (tok: string) => {
    setOrdersLoading(true);
    try {
      const [c, ordList] = await Promise.all([fetchCart(tok), fetchOrders(tok)]);
      setCart(c);
      setOrders(ordList);
      if (ordList.length > 0) setActiveOrder(ordList[0]);
    } catch {
      // ignore transient refresh failure
    } finally {
      setOrdersLoading(false);
    }
  }, []);

  const refreshChatSessions = useCallback(async (tok: string) => {
    setHistoryLoading(true);
    try {
      setChatSessions(await fetchChatSessions(tok));
    } catch {
      // ignore transient error
    } finally {
      setHistoryLoading(false);
    }
  }, []);

  const refreshChatHistory = useCallback(async (tok: string, sessionId?: string) => {
    try {
      const session = await fetchChatSession(tok, sessionId);
      setActiveSessionId(session.session_id);
      setAgentState(session.agent_state || 'IDLE');
      // Show only clean user & assistant text messages (hide internal tool JSON turns)
      const restored: ChatMessage[] = (session.messages || [])
        .filter((m) => (m.role === 'user' || m.role === 'assistant') && typeof m.content === 'string' && m.content.trim().length > 0)
        .map((m, idx) => ({
          id: `hist_${session.session_id}_${idx}`,
          role: m.role === 'user' ? 'user' : 'assistant',
          content: String(m.content),
        }));
      setMessages(restored);
    } catch {
      // ignore transient history load failure
    }
  }, []);

  const handleNewChat = async () => {
    if (!token) return;
    try {
      const fresh = await createNewChatSession(token);
      setActiveSessionId(fresh.session_id);
      setMessages([]);
      setAgentState('IDLE');
      setPreview(null);
      setDesktopTab('chat');
      setHistoryOpen(false);
      await refreshChatSessions(token);
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : 'Failed to start new chat');
    }
  };

  useEffect(() => {
    if (!token) return;
    fetchProfile(token)
      .then((profile) => {
        setUser(profile);
        return Promise.all([refreshCommerce(token), refreshChatHistory(token)]);
      })
      .catch(() => {
        localStorage.removeItem('twiggy_token');
        setToken(null);
        setUser(null);
      });
  }, [token, refreshCommerce, refreshChatHistory]);

  // G3: Subscribe to SSE order updates while active order is in progress
  useEffect(() => {
    if (!token || !activeOrder) return;
    if (activeOrder.status === 'DELIVERED' || activeOrder.status === 'CANCELLED') return;
    const controller = new AbortController();
    streamOrderUpdates(token, activeOrder.order_id, controller.signal, (updated) => {
      setActiveOrder(updated);
    }).catch(() => {});
    return () => controller.abort();
  }, [token, activeOrder?.order_id, activeOrder?.status]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, sending]);

  const handleAuthenticated = (tok: string, profile: UserProfile) => {
    localStorage.setItem('twiggy_token', tok);
    setToken(tok);
    setUser(profile);
    setMessages([]);
    setPreview(null);
    setActiveOrder(null);
    refreshCommerce(tok);
  };

  const handleLogout = async () => {
    if (token) await logout(token).catch(() => {});
    localStorage.removeItem('twiggy_token');
    setToken(null);
    setUser(null);
    setCart(null);
    setPreview(null);
    setActiveOrder(null);
    setMessages([]);
  };

  const sendMessage = async (text: string, explicitUiApproval = false) => {
    if (!token || !text.trim() || sending) return;
    const userMsg: ChatMessage = {
      id: `u_${Date.now()}`,
      role: 'user',
      content: text.trim(),
    };
    const asstId = `a_${Date.now()}`;
    const traces: ToolTraceItem[] = [];
    setMessages((prev) => [
      ...prev,
      userMsg,
      { id: asstId, role: 'assistant', content: '', traces: [] },
    ]);
    setInput('');
    setFriendlyProgress('Thinking...');
    setSending(true);

    try {
      await streamChat(
        token,
        text.trim(),
        (event, data) => {
          if (event === 'tool_start') {
            const toolName = String(data.tool || '');
            setFriendlyProgress(FRIENDLY_STATUS[toolName] || 'Working on it...');
            traces.push({
              tool: toolName,
              arguments: (data.arguments as Record<string, unknown>) || {},
              status: 'running',
            });
            setMessages((prev) =>
              prev.map((m) => (m.id === asstId ? { ...m, traces: [...traces] } : m))
            );
          } else if (event === 'tool_result') {
            const idx = traces.findIndex((t) => t.tool === data.tool && t.status === 'running');
            const updated: ToolTraceItem = {
              tool: String(data.tool || ''),
              arguments: idx >= 0 ? traces[idx].arguments : {},
              is_error: Boolean(data.is_error),
              latency_ms: typeof data.latency_ms === 'number' ? data.latency_ms : undefined,
              injection_detected: Boolean(data.injection_detected),
              status: data.is_error ? 'error' : 'done',
              result: data.result,
            };
            if (idx >= 0) traces[idx] = updated;
            else traces.push(updated);
            setMessages((prev) =>
              prev.map((m) => (m.id === asstId ? { ...m, traces: [...traces] } : m))
            );
          } else if (event === 'token') {
            const chunk = String(data.text || '');
            setMessages((prev) =>
              prev.map((m) => (m.id === asstId ? { ...m, content: m.content + chunk } : m))
            );
          } else if (event === 'done') {
            if (typeof data.session_id === 'string') setActiveSessionId(data.session_id);
            setAgentState(String(data.state || 'IDLE'));
            setMessages((prev) =>
              prev.map((m) =>
                m.id === asstId
                  ? {
                      ...m,
                      content: String(data.reply || m.content),
                      traces: [...traces],
                      meta: {
                        state: String(data.state || ''),
                        latency_ms: Number(data.latency_ms || 0),
                        tool_calls: Number(data.tool_calls || 0),
                        input_tokens: Number(data.input_tokens || 0),
                        output_tokens: Number(data.output_tokens || 0),
                      },
                    }
                  : m
              )
            );
          } else if (event === 'error') {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === asstId
                  ? { ...m, role: 'error', content: String(data.message || 'Agent error'), traces: [...traces] }
                  : m
              )
            );
          }
        },
        explicitUiApproval,
        activeSessionId
      );
      await Promise.all([refreshCommerce(token), refreshChatSessions(token)]);
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === asstId
            ? { ...m, role: 'error', content: err instanceof Error ? err.message : 'Network error' }
            : m
        )
      );
    } finally {
      setSending(false);
    }
  };

  if (!token || !user) {
    return <AuthView onAuthenticated={handleAuthenticated} />;
  }

  return (
    <div className="h-screen flex flex-col bg-stone-50">
      {/* Header */}
      <header className="h-14 px-4 border-b border-stone-200 bg-white flex items-center justify-between shrink-0">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="w-8 h-8 rounded-xl bg-orange-600 text-white flex items-center justify-center shrink-0">
            <UtensilsCrossed className="w-4 h-4" />
          </div>
          <div className="min-w-0">
            <h1 className="font-bold text-sm leading-tight text-stone-900">Twiggy Genie</h1>
            <button
              type="button"
              onClick={() => setAddressesOpen(true)}
              className="text-[11px] text-stone-500 hover:text-orange-600 inline-flex items-center gap-1 truncate max-w-[240px] sm:max-w-sm"
              title="Manage delivery addresses"
            >
              <MapPin className="w-3 h-3 text-orange-500 shrink-0" />
              <span className="truncate">
                {(() => {
                  const activeAddr = user.addresses?.find((a) => a.is_default) || user.addresses?.[0];
                  if (activeAddr && activeAddr.line1) {
                    return `${activeAddr.label} · ${activeAddr.line1}, ${activeAddr.city}`;
                  }
                  return `${user.city || 'Add delivery address'}`;
                })()}
              </span>
            </button>
          </div>
        </div>

        <div className="flex items-center gap-1.5 sm:gap-2">
          <button
            type="button"
            onClick={() => setAddressesOpen(true)}
            className="hidden md:inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl border border-stone-200 bg-stone-50 hover:bg-orange-50 hover:border-orange-200 text-xs font-medium text-stone-700 hover:text-orange-700 transition"
            title="Delivery addresses"
          >
            <MapPin className="w-3.5 h-3.5" />
            <span>Address</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setOrdersOpen(true);
              refreshCommerce(token);
            }}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl border border-stone-200 bg-stone-50 hover:bg-orange-50 hover:border-orange-200 text-xs font-medium text-stone-700 hover:text-orange-700 transition"
            title="Order history"
          >
            <ReceiptText className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Orders</span>
            {orders.length > 0 && (
              <span className="px-1.5 py-0.2 rounded-full bg-orange-100 text-orange-700 text-[10px] font-semibold">
                {orders.length}
              </span>
            )}
          </button>
          <button
            type="button"
            onClick={() => setProfileOpen(true)}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl border border-stone-200 bg-stone-50 hover:bg-orange-50 hover:border-orange-200 text-xs font-medium text-stone-700 hover:text-orange-700 transition"
            title="Your profile"
          >
            <UserRound className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Profile</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setHistoryOpen(true);
              refreshChatSessions(token);
            }}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl border border-stone-200 bg-stone-50 hover:bg-orange-50 hover:border-orange-200 text-xs font-medium text-stone-700 hover:text-orange-700 transition"
            title="Chat history"
          >
            <History className="w-3.5 h-3.5" />
            <span className="hidden lg:inline">Chats</span>
          </button>
          <button
            type="button"
            onClick={handleNewChat}
            className="p-2 rounded-lg text-stone-500 hover:bg-orange-50 hover:text-orange-600"
            title="New chat (saves current conversation to History)"
          >
            <MessageSquarePlus className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => setMobileTab((t) => (t === 'chat' ? 'cart' : 'chat'))}
            className="md:hidden relative p-2 rounded-lg text-stone-600 hover:bg-stone-100"
            aria-label="Toggle cart"
          >
            <ShoppingBag className="w-4 h-4" />
            {cart && cart.items.length > 0 && (
              <span className="absolute -top-0.5 -right-0.5 w-4 h-4 rounded-full bg-orange-600 text-white text-[10px] flex items-center justify-center">
                {cart.items.reduce((s, i) => s + i.quantity, 0)}
              </span>
            )}
          </button>
          <button
            type="button"
            onClick={handleLogout}
            className="p-2 rounded-lg text-stone-500 hover:bg-red-50 hover:text-red-600"
            title="Log out"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </header>

      {/* Main Split Workspace */}
      <div className="flex-1 flex min-h-0">
        {/* Left Column: Browse or Genie Chat */}
        <main className={`flex-1 flex flex-col min-w-0 ${mobileTab === 'cart' ? 'hidden md:flex' : 'flex'}`}>
          <div className="px-4 py-2 border-b border-stone-200 bg-white flex items-center justify-between gap-2 shrink-0">
            <div className="inline-flex rounded-xl bg-stone-100 p-1 text-xs font-medium">
              <button
                type="button"
                onClick={() => setDesktopTab('chat')}
                className={`px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 transition ${
                  desktopTab === 'chat' ? 'bg-white text-orange-600 shadow-sm' : 'text-stone-600 hover:text-stone-900'
                }`}
              >
                <MessageSquare className="w-3.5 h-3.5" /> Genie Chat
              </button>
              <button
                type="button"
                onClick={() => setDesktopTab('browse')}
                className={`px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 transition ${
                  desktopTab === 'browse' ? 'bg-white text-orange-600 shadow-sm' : 'text-stone-600 hover:text-stone-900'
                }`}
              >
                <Store className="w-3.5 h-3.5" /> Browse Menu
              </button>
            </div>
            <div className="flex items-center gap-2">
              {desktopTab === 'chat' && (
                <label className="hidden sm:inline-flex items-center gap-1.5 text-[11px] text-stone-500 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={showTechDetails}
                    onChange={(e) => setShowTechDetails(e.target.checked)}
                    className="rounded border-stone-300 text-orange-600 focus:ring-orange-500"
                  />
                  Show details
                </label>
              )}
              {llmConfigured === false && (
                <span className="hidden lg:inline-flex text-[11px] text-amber-800 bg-amber-50 border border-amber-200 px-2.5 py-1 rounded-full">
                  Add GEMINI_API_KEY in backend/.env to enable AI chat
                </span>
              )}
            </div>
          </div>

          {bannerError && (
            <div className="mx-4 mt-3 p-3 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs flex items-center justify-between gap-2">
              <span>{bannerError}</span>
              <button
                type="button"
                onClick={() => setBannerError(null)}
                className="font-semibold hover:underline shrink-0"
              >
                Dismiss
              </button>
            </div>
          )}

          {desktopTab === 'browse' ? (
            <BrowsePanel
              token={token}
              user={user}
              onCartUpdated={(c) => {
                setCart(c);
                setPreview(null);
                setBannerError(null);
              }}
              onError={(msg) => setBannerError(msg)}
            />
          ) : (
            <>
              <div className="flex-1 overflow-y-auto p-4 space-y-4">
                {llmConfigured === false && (
                  <div className="max-w-xl mx-auto p-3 rounded-2xl bg-amber-50 border border-amber-200 text-amber-900 text-xs">
                    <strong>Gemini API key not configured yet.</strong> Add <code>GEMINI_API_KEY</code> to <code>backend/.env</code> and restart the backend for live AI chat over MCP — or use <strong>Browse Menu</strong> right now to test restaurants, guardrails, cart, confirmation preview, and live SSE order tracking.
                  </div>
                )}
                {messages.length === 0 && (
              <div className="max-w-xl mx-auto mt-10 text-center space-y-5">
                <div className="w-12 h-12 rounded-2xl bg-orange-100 text-orange-600 flex items-center justify-center mx-auto">
                  <Sparkles className="w-6 h-6" />
                </div>
                <div>
                  <h2 className="text-lg font-bold text-stone-900">What are you craving today?</h2>
                  <p className="text-sm text-stone-500 mt-1">
                    Tell Genie your cravings, budget, or spice level — we'll handle your diet and allergy preferences automatically.
                  </p>
                </div>
                <div className="grid sm:grid-cols-2 gap-2">
                  {SUGGESTED_PROMPTS.map((p) => (
                    <button
                      key={p}
                      type="button"
                      onClick={() => sendMessage(p)}
                      className="text-left p-3 rounded-2xl border border-stone-200 bg-white hover:border-orange-300 hover:bg-orange-50/40 text-xs text-stone-700 transition shadow-sm"
                    >
                      {p}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {messages.map((msg) => (
              <div
                key={msg.id}
                className={`max-w-3xl mx-auto flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
              >
                <div
                  className={`max-w-[85%] space-y-2 ${
                    msg.role === 'user'
                      ? 'bg-orange-600 text-white px-4 py-2.5 rounded-2xl rounded-tr-sm text-sm'
                      : msg.role === 'error'
                      ? 'bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-2xl text-sm'
                      : 'bg-white border border-stone-200 text-stone-800 px-4 py-3 rounded-2xl rounded-tl-sm text-sm shadow-sm w-full'
                  }`}
                >
                  {showTechDetails && msg.traces && msg.traces.length > 0 && (
                    <div className="space-y-1.5 mb-2">
                      {msg.traces.map((tr, idx) => (
                        <ToolTraceBadge key={idx} trace={tr} />
                      ))}
                    </div>
                  )}
                  {msg.role === 'assistant' ? (
                    msg.content ? (
                      <MarkdownMessage content={msg.content} />
                    ) : sending ? (
                      <span className="text-stone-500 italic">{friendlyProgress}</span>
                    ) : null
                  ) : (
                    <div className="whitespace-pre-wrap leading-relaxed">{msg.content}</div>
                  )}
                  {showTechDetails && msg.meta && (msg.meta.tool_calls || msg.meta.latency_ms) ? (
                    <p className="text-[10px] text-stone-400 pt-1">
                      {msg.meta.tool_calls} MCP tool call(s) · {msg.meta.latency_ms}ms
                      {msg.meta.input_tokens ? ` · ${msg.meta.input_tokens + (msg.meta.output_tokens || 0)} tok` : ''}
                    </p>
                  ) : null}
                </div>
              </div>
            ))}
            <div ref={bottomRef} />
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendMessage(input);
            }}
            className="p-3 border-t border-stone-200 bg-white shrink-0"
          >
            <div className="max-w-3xl mx-auto flex items-center gap-2">
              <input
                value={input}
                onChange={(e) => setInput(e.target.value)}
                disabled={sending}
                placeholder="Ask Genie to find dishes, edit your cart, or track an order..."
                className="flex-1 px-4 py-2.5 rounded-xl border border-stone-300 text-sm focus:outline-none focus:ring-2 focus:ring-orange-500 disabled:bg-stone-50"
              />
              <button
                type="submit"
                disabled={sending || !input.trim()}
                className="px-4 py-2.5 rounded-xl bg-orange-600 hover:bg-orange-700 disabled:opacity-50 text-white flex items-center gap-1.5 text-sm font-medium transition"
              >
                <Send className="w-4 h-4" />
                <span className="hidden sm:inline">Send</span>
              </button>
            </div>
          </form>
            </>
          )}
        </main>

        {/* Live Cart & Order Sidebar */}
        <aside className={`w-full md:w-80 lg:w-96 shrink-0 ${mobileTab === 'chat' ? 'hidden md:block' : 'block'}`}>
          <CartPanel
            cart={cart}
            preview={preview}
            activeOrder={activeOrder}
            busy={cartBusy}
            onUpdateQty={async (dishId, qty) => {
              setCartBusy(true);
              try {
                const updated = await updateCartItem(token, dishId, qty);
                setCart(updated);
                setPreview(null);
              } finally {
                setCartBusy(false);
              }
            }}
            onClearCart={async () => {
              setCartBusy(true);
              try {
                setCart(await clearCart(token));
                setPreview(null);
              } finally {
                setCartBusy(false);
              }
            }}
            onPreview={async () => {
              setCartBusy(true);
              try {
                setPreview(await previewOrder(token));
              } catch (err) {
                setMessages((prev) => [
                  ...prev,
                  { id: `e_${Date.now()}`, role: 'error', content: err instanceof Error ? err.message : 'Preview failed' },
                ]);
              } finally {
                setCartBusy(false);
              }
            }}
            onConfirmPlace={async (cid, hv, paymentMethod) => {
              setCartBusy(true);
              try {
                const ord = await placeOrder(token, cid, hv, paymentMethod);
                setActiveOrder(ord);
                setPreview(null);
                await refreshCommerce(token);
                setAgentState('ORDER_PLACED');
              } catch (err) {
                setMessages((prev) => [
                  ...prev,
                  { id: `e_${Date.now()}`, role: 'error', content: err instanceof Error ? err.message : 'Order failed' },
                ]);
              } finally {
                setCartBusy(false);
              }
            }}
            onDismissPreview={() => setPreview(null)}
            onCancelOrder={async (orderId) => {
              setCartBusy(true);
              try {
                await cancelOrder(token, orderId);
                await refreshCommerce(token);
              } catch (err) {
                setMessages((prev) => [
                  ...prev,
                  { id: `e_${Date.now()}`, role: 'error', content: err instanceof Error ? err.message : 'Cancel failed' },
                ]);
              } finally {
                setCartBusy(false);
              }
            }}
          />
        </aside>
      </div>

      <OrdersModal
        open={ordersOpen}
        orders={orders}
        loading={ordersLoading}
        busy={cartBusy}
        onClose={() => setOrdersOpen(false)}
        onRefresh={() => refreshCommerce(token)}
        onSelectActive={(order) => setActiveOrder(order)}
        onCancelOrder={async (orderId) => {
          setCartBusy(true);
          try {
            await cancelOrder(token, orderId);
            await refreshCommerce(token);
          } catch (err) {
            setBannerError(err instanceof Error ? err.message : 'Cancel failed');
          } finally {
            setCartBusy(false);
          }
        }}
      />

      <ProfileModal
        open={profileOpen}
        token={token}
        user={user}
        onClose={() => setProfileOpen(false)}
        onSaved={(updated) => {
          setUser(updated);
          refreshCommerce(token);
        }}
      />

      <AddressesModal
        open={addressesOpen}
        token={token}
        addresses={user.addresses || []}
        defaultCity={user.city}
        onClose={() => setAddressesOpen(false)}
        onUpdated={async () => {
          const updated = await fetchProfile(token);
          setUser(updated);
          await refreshCommerce(token);
        }}
      />

      <ChatHistoryModal
        open={historyOpen}
        sessions={chatSessions}
        activeSessionId={activeSessionId}
        loading={historyLoading}
        onClose={() => setHistoryOpen(false)}
        onNewChat={handleNewChat}
        onSelectSession={async (sid) => {
          await refreshChatHistory(token, sid);
          setDesktopTab('chat');
          setHistoryOpen(false);
        }}
        onDeleteSession={async (sid) => {
          await deleteChatSession(token, sid);
          const remaining = await fetchChatSessions(token);
          setChatSessions(remaining);
          if (sid === activeSessionId) {
            if (remaining.length > 0) {
              await refreshChatHistory(token, remaining[0].session_id);
            } else {
              setActiveSessionId(null);
              setMessages([]);
            }
          }
        }}
      />
    </div>
  );
}

export default App;

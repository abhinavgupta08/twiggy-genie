import React, { useState } from 'react';
import {
  AlertTriangle,
  Banknote,
  CheckCircle2,
  Clock,
  CreditCard,
  Minus,
  Plus,
  ShieldCheck,
  ShoppingBag,
  Smartphone,
  Trash2,
  XCircle,
} from 'lucide-react';
import type { Cart, Order, OrderPreview, PaymentMethod } from '../types';

const STAGES = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED'];

const PAYMENT_OPTIONS: Array<{ value: PaymentMethod; label: string; icon: React.ReactNode }> = [
  { value: 'COD', label: 'Cash on Delivery', icon: <Banknote className="w-3.5 h-3.5" /> },
  { value: 'UPI_DEMO', label: 'UPI (Demo)', icon: <Smartphone className="w-3.5 h-3.5" /> },
  { value: 'CARD_DEMO', label: 'Card (Demo)', icon: <CreditCard className="w-3.5 h-3.5" /> },
];

const PAYMENT_LABEL: Record<string, string> = {
  COD: 'Cash on Delivery',
  UPI_DEMO: 'UPI (Simulated)',
  CARD_DEMO: 'Card (Simulated)',
};

interface Props {
  cart: Cart | null;
  preview: OrderPreview | null;
  activeOrder: Order | null;
  busy: boolean;
  onUpdateQty: (dishId: string, qty: number) => void;
  onClearCart: () => void;
  onPreview: () => void;
  onConfirmPlace: (confirmationId: string, highValueApproved: boolean, paymentMethod: PaymentMethod) => void;
  onDismissPreview: () => void;
  onCancelOrder: (orderId: string) => void;
}

export const CartPanel: React.FC<Props> = ({
  cart,
  preview,
  activeOrder,
  busy,
  onUpdateQty,
  onClearCart,
  onPreview,
  onConfirmPlace,
  onDismissPreview,
  onCancelOrder,
}) => {
  const [hvChecked, setHvChecked] = useState(false);
  const [paymentMethod, setPaymentMethod] = useState<PaymentMethod>('COD');

  const canCancel = activeOrder && (activeOrder.status === 'PLACED' || activeOrder.status === 'ACCEPTED');
  const stageIdx = activeOrder ? STAGES.indexOf(activeOrder.status) : -1;

  return (
    <div className="flex flex-col h-full bg-white border-l border-stone-200 overflow-y-auto">
      <div className="p-4 border-b border-stone-200 flex items-center justify-between sticky top-0 bg-white z-10">
        <div className="flex items-center gap-2">
          <ShoppingBag className="w-4 h-4 text-orange-600" />
          <h2 className="font-semibold text-sm text-stone-900">Live Cart & Order</h2>
        </div>
        {cart && cart.items.length > 0 && (
          <button
            type="button"
            disabled={busy}
            onClick={onClearCart}
            className="text-xs text-stone-500 hover:text-red-600 flex items-center gap-1 transition"
          >
            <Trash2 className="w-3.5 h-3.5" /> Clear
          </button>
        )}
      </div>

      <div className="p-4 space-y-4 flex-1">
        {/* Active Cart */}
        {!cart || cart.items.length === 0 ? (
          <div className="text-center py-8 px-4 rounded-2xl bg-stone-50 border border-dashed border-stone-200">
            <ShoppingBag className="w-8 h-8 text-stone-300 mx-auto mb-2" />
            <p className="text-sm font-medium text-stone-600">Your cart is empty</p>
            <p className="text-xs text-stone-400 mt-1">Ask Genie to find dishes matching your diet & budget.</p>
          </div>
        ) : (
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-xs text-stone-500">Restaurant</p>
                <p className="text-sm font-semibold text-stone-900">{cart.restaurant_name}</p>
              </div>
              <span
                className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${
                  cart.restaurant_is_open ? 'bg-emerald-50 text-emerald-700' : 'bg-red-50 text-red-700'
                }`}
              >
                {cart.restaurant_is_open ? 'Open' : 'Closed'}
              </span>
            </div>

            <div className="divide-y divide-stone-100 border border-stone-200 rounded-2xl overflow-hidden">
              {cart.items.map((item) => (
                <div key={item.dish_id} className="p-3 flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-stone-800 truncate">{item.dish_name}</p>
                    <p className="text-xs text-stone-500">
                      ₹{item.unit_price.toFixed(0)} · {item.diet_type} · {item.spice_level}
                    </p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <div className="flex items-center border border-stone-200 rounded-lg">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => onUpdateQty(item.dish_id, item.quantity - 1)}
                        className="p-1 hover:bg-stone-100 text-stone-600"
                        aria-label={`Decrease ${item.dish_name}`}
                      >
                        <Minus className="w-3 h-3" />
                      </button>
                      <span className="px-2 text-xs font-semibold tabular-nums">{item.quantity}</span>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => onUpdateQty(item.dish_id, item.quantity + 1)}
                        className="p-1 hover:bg-stone-100 text-stone-600"
                        aria-label={`Increase ${item.dish_name}`}
                      >
                        <Plus className="w-3 h-3" />
                      </button>
                    </div>
                    <span className="text-xs font-semibold w-12 text-right tabular-nums">
                      ₹{item.line_total.toFixed(0)}
                    </span>
                  </div>
                </div>
              ))}
            </div>

            {cart.warnings.length > 0 && (
              <div className="space-y-1.5">
                {cart.warnings.map((w, idx) => (
                  <div
                    key={idx}
                    className="flex items-start gap-2 p-2.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-800 text-xs"
                  >
                    <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                    <span>{w}</span>
                  </div>
                ))}
              </div>
            )}

            <div className="bg-stone-50 rounded-2xl p-3 text-xs space-y-1.5">
              <div className="flex justify-between text-stone-600">
                <span>Subtotal</span>
                <span className="tabular-nums">₹{cart.subtotal.toFixed(2)}</span>
              </div>
              <div className="flex justify-between text-stone-600">
                <span>Delivery fee</span>
                <span className="tabular-nums">₹{cart.delivery_fee.toFixed(2)}</span>
              </div>
              <div className="flex justify-between text-stone-600">
                <span>Taxes (5% GST)</span>
                <span className="tabular-nums">₹{cart.taxes.toFixed(2)}</span>
              </div>
              <div className="flex justify-between font-bold text-sm text-stone-900 pt-1.5 border-t border-stone-200">
                <span>Total</span>
                <span className="tabular-nums">₹{cart.total_amount.toFixed(2)}</span>
              </div>
            </div>

            {!preview && (
              <button
                type="button"
                disabled={busy || !cart.restaurant_is_open}
                onClick={() => {
                  setHvChecked(false);
                  onPreview();
                }}
                className="w-full py-2.5 rounded-xl bg-orange-600 hover:bg-orange-700 disabled:opacity-50 text-white font-semibold text-sm transition"
              >
                Preview Order (Step 1 of 2)
              </button>
            )}
          </div>
        )}

        {/* Explicit Two-Step Order Confirmation Card */}
        {preview && (
          <div className="rounded-2xl border-2 border-orange-300 bg-orange-50/60 p-4 space-y-3">
            <div className="flex items-center gap-2 text-orange-800">
              <ShieldCheck className="w-4 h-4 shrink-0" />
              <h3 className="text-sm font-bold">Explicit Approval Required</h3>
            </div>
            <p className="text-xs text-stone-700">
              Confirmation ID ready (<span className="font-mono">{preview.confirmation_id.slice(0, 14)}…</span>).
              Total: <strong>₹{preview.total_amount.toFixed(2)}</strong> · ETA ~{preview.estimated_delivery_minutes} min.
            </p>
            <div className="space-y-1.5">
              <p className="text-[11px] font-semibold text-stone-600">Payment Method (Demo / Simulated)</p>
              <div className="grid grid-cols-1 gap-1.5">
                {PAYMENT_OPTIONS.map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => setPaymentMethod(opt.value)}
                    className={`w-full px-3 py-2 rounded-xl border text-xs font-medium flex items-center gap-2 transition ${
                      paymentMethod === opt.value
                        ? 'border-orange-400 bg-white text-orange-700 shadow-sm'
                        : 'border-stone-200 bg-white/70 text-stone-600 hover:border-stone-300'
                    }`}
                  >
                    {opt.icon}
                    <span>{opt.label}</span>
                    {paymentMethod === opt.value && (
                      <CheckCircle2 className="w-3.5 h-3.5 ml-auto text-orange-600" />
                    )}
                  </button>
                ))}
              </div>
              <p className="text-[10px] text-stone-400">No real charge or card/UPI details are collected.</p>
            </div>
            {preview.requires_high_value_approval && (
              <label className="flex items-start gap-2 p-2.5 rounded-xl bg-red-50 border border-red-200 text-red-800 text-xs cursor-pointer">
                <input
                  type="checkbox"
                  checked={hvChecked}
                  onChange={(e) => setHvChecked(e.target.checked)}
                  className="mt-0.5"
                />
                <span>
                  I explicitly approve placing this high-value order for <strong>₹{preview.total_amount.toFixed(2)}</strong> (above ₹{preview.high_value_threshold_inr.toFixed(0)}).
                </span>
              </label>
            )}
            <div className="flex gap-2">
              <button
                type="button"
                disabled={busy || (preview.requires_high_value_approval && !hvChecked)}
                onClick={() => onConfirmPlace(preview.confirmation_id, hvChecked, paymentMethod)}
                className="flex-1 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white font-semibold text-xs transition"
              >
                Approve & Place Order
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={onDismissPreview}
                className="px-3 py-2.5 rounded-xl border border-stone-300 bg-white text-stone-700 text-xs font-medium hover:bg-stone-50"
              >
                Cancel
              </button>
            </div>
          </div>
        )}

        {/* Live Order Tracking (SSE-backed) */}
        {activeOrder && (
          <div className="rounded-2xl border border-stone-200 bg-white p-4 space-y-3 shadow-sm">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-[11px] uppercase tracking-wider text-stone-400">Live Order</p>
                <p className="text-sm font-bold text-stone-900">{activeOrder.restaurant_name}</p>
                <p className="text-[11px] font-mono text-stone-500">{activeOrder.order_id}</p>
              </div>
              <span
                className={`px-2.5 py-1 rounded-full text-[11px] font-semibold ${
                  activeOrder.status === 'CANCELLED'
                    ? 'bg-red-50 text-red-700'
                    : activeOrder.status === 'DELIVERED'
                    ? 'bg-emerald-50 text-emerald-700'
                    : 'bg-orange-50 text-orange-700'
                }`}
              >
                {activeOrder.status.replace(/_/g, ' ')}
              </span>
            </div>

            {activeOrder.status === 'CANCELLED' ? (
              <div className="flex items-center gap-2 text-xs text-red-700 bg-red-50 p-2.5 rounded-xl">
                <XCircle className="w-4 h-4 shrink-0" />
                <span>Order was cancelled.</span>
              </div>
            ) : (
              <div className="space-y-2">
                {STAGES.map((stage, idx) => {
                  const done = stageIdx >= idx;
                  return (
                    <div key={stage} className="flex items-center gap-2.5 text-xs">
                      {done ? (
                        <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                      ) : (
                        <Clock className="w-4 h-4 text-stone-300 shrink-0" />
                      )}
                      <span className={done ? 'font-medium text-stone-900' : 'text-stone-400'}>
                        {stage.replace(/_/g, ' ')}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}

            <div className="pt-2 border-t border-stone-100 flex items-center justify-between text-xs gap-2">
              <div className="text-stone-500">
                <span>
                  Total: <strong className="text-stone-800">₹{activeOrder.total_amount.toFixed(2)}</strong>
                </span>
                <p className="text-[10px] text-stone-400">
                  {PAYMENT_LABEL[activeOrder.payment_method || 'COD'] || 'Cash on Delivery'}
                </p>
              </div>
              {canCancel && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onCancelOrder(activeOrder.order_id)}
                  className="text-red-600 hover:text-red-700 font-medium"
                >
                  Cancel Order
                </button>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

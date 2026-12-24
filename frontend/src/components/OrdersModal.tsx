import React from 'react';
import { Clock, PackageCheck, ReceiptText, X, XCircle } from 'lucide-react';
import type { Order } from '../types';

interface Props {
  open: boolean;
  orders: Order[];
  loading: boolean;
  busy: boolean;
  onClose: () => void;
  onRefresh: () => void;
  onSelectActive: (order: Order) => void;
  onCancelOrder: (orderId: string) => void;
}

const STATUS_STYLES: Record<string, string> = {
  PLACED: 'bg-orange-50 text-orange-700 border-orange-200',
  ACCEPTED: 'bg-amber-50 text-amber-800 border-amber-200',
  PREPARING: 'bg-blue-50 text-blue-700 border-blue-200',
  OUT_FOR_DELIVERY: 'bg-indigo-50 text-indigo-700 border-indigo-200',
  DELIVERED: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  CANCELLED: 'bg-red-50 text-red-700 border-red-200',
};

export const OrdersModal: React.FC<Props> = ({
  open,
  orders,
  loading,
  busy,
  onClose,
  onRefresh,
  onSelectActive,
  onCancelOrder,
}) => {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <div
        className="w-full max-w-lg max-h-[85vh] bg-white rounded-3xl shadow-2xl border border-stone-200 flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-5 py-4 border-b border-stone-200 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <ReceiptText className="w-5 h-5 text-orange-600" />
            <h2 className="font-bold text-base text-stone-900">Order History</h2>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onRefresh}
              disabled={loading}
              className="text-xs font-medium text-orange-600 hover:underline px-2 py-1"
            >
              {loading ? 'Refreshing...' : 'Refresh'}
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg text-stone-500 hover:bg-stone-100"
              aria-label="Close order history"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="p-4 overflow-y-auto space-y-3 flex-1 bg-stone-50/60">
          {loading && orders.length === 0 ? (
            <p className="text-center text-sm text-stone-500 py-10">Loading your orders...</p>
          ) : orders.length === 0 ? (
            <div className="text-center py-12 px-4">
              <PackageCheck className="w-9 h-9 text-stone-300 mx-auto mb-2" />
              <p className="text-sm font-medium text-stone-700">No orders yet</p>
              <p className="text-xs text-stone-500 mt-1">Your past and active orders will appear here.</p>
            </div>
          ) : (
            orders.map((order) => {
              const canCancel = order.status === 'PLACED' || order.status === 'ACCEPTED';
              const placedStr = new Date(order.placed_at).toLocaleString();
              const style = STATUS_STYLES[order.status] || 'bg-stone-100 text-stone-700 border-stone-200';
              return (
                <div
                  key={order.order_id}
                  className="bg-white border border-stone-200 rounded-2xl p-4 shadow-sm space-y-2.5"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h3 className="font-semibold text-sm text-stone-900">{order.restaurant_name}</h3>
                      <p className="text-[11px] text-stone-500 flex items-center gap-1 mt-0.5">
                        <Clock className="w-3 h-3" /> {placedStr}
                      </p>
                    </div>
                    <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold border ${style}`}>
                      {order.status.replace(/_/g, ' ')}
                    </span>
                  </div>

                  <div className="border-t border-b border-stone-100 py-2 space-y-1 text-xs text-stone-700">
                    {order.items.map((item) => (
                      <div key={`${order.order_id}_${item.dish_id}`} className="flex justify-between gap-2">
                        <span>
                          {item.quantity} × {item.dish_name}
                        </span>
                        <span className="tabular-nums font-medium">₹{item.line_total.toFixed(0)}</span>
                      </div>
                    ))}
                  </div>

                  <div className="flex items-center justify-between text-xs gap-2">
                    <div>
                      <span className="font-bold text-stone-900">Total: ₹{order.total_amount.toFixed(2)}</span>
                      <span className="text-[11px] text-stone-400 ml-2">
                        · {order.payment_method === 'UPI_DEMO' ? 'UPI (Demo)' : order.payment_method === 'CARD_DEMO' ? 'Card (Demo)' : 'Cash on Delivery'}
                      </span>
                    </div>
                    <div className="flex items-center gap-3">
                      <button
                        type="button"
                        onClick={() => {
                          onSelectActive(order);
                          onClose();
                        }}
                        className="text-orange-600 hover:underline font-medium"
                      >
                        Track
                      </button>
                      {canCancel && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => onCancelOrder(order.order_id)}
                          className="text-red-600 hover:underline font-medium inline-flex items-center gap-1 disabled:opacity-50"
                        >
                          <XCircle className="w-3.5 h-3.5" /> Cancel
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
};

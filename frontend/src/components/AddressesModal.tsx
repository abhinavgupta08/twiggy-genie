import React, { useState } from 'react';
import { CheckCircle2, MapPin, Plus, Trash2, X } from 'lucide-react';
import { addAddress, deleteAddress, setDefaultAddress } from '../lib/api';
import type { SavedAddress } from '../types';

interface Props {
  open: boolean;
  token: string;
  addresses: SavedAddress[];
  defaultCity: string;
  onClose: () => void;
  onUpdated: () => Promise<void>;
}

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Pune', 'Chennai'];
const LABELS = ['Home', 'Work', "Friend's Place", 'Other'];

export const AddressesModal: React.FC<Props> = ({
  open,
  token,
  addresses,
  defaultCity,
  onClose,
  onUpdated,
}) => {
  const [label, setLabel] = useState('Home');
  const [line1, setLine1] = useState('');
  const [city, setCity] = useState(defaultCity || 'Bengaluru');
  const [setDefault, setSetDefault] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await addAddress(token, { label, line1, city, set_default: setDefault });
      setLine1('');
      await onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save address');
    } finally {
      setBusy(false);
    }
  };

  const handleSelect = async (id: string) => {
    setError(null);
    setBusy(true);
    try {
      await setDefaultAddress(token, id);
      await onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to switch address');
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (id: string) => {
    setError(null);
    setBusy(true);
    try {
      await deleteAddress(token, id);
      await onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete address');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <div
        className="w-full max-w-lg max-h-[85vh] bg-white rounded-3xl shadow-2xl border border-stone-200 flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-5 py-4 border-b border-stone-200 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <MapPin className="w-5 h-5 text-orange-600" />
            <h2 className="font-bold text-base text-stone-900">Delivery Addresses</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-stone-500 hover:bg-stone-100"
            aria-label="Close addresses"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 overflow-y-auto space-y-5 flex-1">
          {/* Saved Addresses */}
          <div className="space-y-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-stone-400">Saved Locations</h3>
            {addresses.length === 0 ? (
              <p className="text-xs text-stone-500 bg-stone-50 rounded-xl p-3 border border-stone-200">
                No delivery addresses saved yet. Add one below (for yourself, work, or a friend).
              </p>
            ) : (
              <div className="space-y-2">
                {addresses.map((addr) => (
                  <div
                    key={addr.id}
                    className={`p-3 rounded-2xl border flex items-start justify-between gap-3 transition ${
                      addr.is_default
                        ? 'border-orange-300 bg-orange-50/60'
                        : 'border-stone-200 bg-white hover:border-stone-300'
                    }`}
                  >
                    <button
                      type="button"
                      disabled={busy || addr.is_default}
                      onClick={() => handleSelect(addr.id)}
                      className="text-left flex-1 min-w-0"
                    >
                      <div className="flex items-center gap-1.5">
                        <span className="font-semibold text-sm text-stone-900">{addr.label}</span>
                        {addr.is_default && (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-orange-100 text-orange-700 text-[10px] font-semibold">
                            <CheckCircle2 className="w-3 h-3" /> Active
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-stone-600 mt-0.5">
                        {addr.line1 ? `${addr.line1}, ` : ''}
                        {addr.city}
                      </p>
                      {!addr.is_default && (
                        <p className="text-[11px] text-orange-600 mt-1 font-medium">Tap to deliver here</p>
                      )}
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleDelete(addr.id)}
                      className="p-1.5 rounded-lg text-stone-400 hover:bg-red-50 hover:text-red-600 shrink-0"
                      title="Delete address"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Add New Address Form */}
          <form onSubmit={handleAdd} className="space-y-3 pt-4 border-t border-stone-200">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-stone-400 flex items-center gap-1">
              <Plus className="w-3.5 h-3.5" /> Add New Address
            </h3>

            <div className="flex flex-wrap gap-1.5">
              {LABELS.map((l) => (
                <button
                  key={l}
                  type="button"
                  onClick={() => setLabel(l)}
                  className={`px-3 py-1 rounded-full text-xs font-medium border transition ${
                    label === l
                      ? 'bg-orange-600 border-orange-600 text-white'
                      : 'bg-stone-50 border-stone-200 text-stone-600 hover:bg-stone-100'
                  }`}
                >
                  {l}
                </button>
              ))}
            </div>

            <input
              required
              minLength={3}
              value={line1}
              onChange={(e) => setLine1(e.target.value)}
              placeholder="Flat / House No., Building, Street, Landmark"
              className="w-full px-3.5 py-2.5 rounded-xl border border-stone-300 text-sm focus:outline-none focus:ring-2 focus:ring-orange-500"
            />

            <div className="grid grid-cols-2 gap-3 items-center">
              <select
                value={city}
                onChange={(e) => setCity(e.target.value)}
                className="w-full px-3 py-2.5 rounded-xl border border-stone-300 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-orange-500"
              >
                {CITIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
              <label className="flex items-center gap-2 text-xs text-stone-600 cursor-pointer">
                <input
                  type="checkbox"
                  checked={setDefault}
                  onChange={(e) => setSetDefault(e.target.checked)}
                />
                Set as active address
              </label>
            </div>

            {error && <div className="p-2.5 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs">{error}</div>}

            <button
              type="submit"
              disabled={busy}
              className="w-full py-2.5 rounded-xl bg-orange-600 hover:bg-orange-700 disabled:opacity-60 text-white font-semibold text-sm transition"
            >
              {busy ? 'Saving...' : 'Save Delivery Address'}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};

import React, { useEffect, useState } from 'react';
import { Check, UserRound, X } from 'lucide-react';
import { updateProfile } from '../lib/api';
import type { DietType, UserProfile } from '../types';

interface Props {
  open: boolean;
  token: string;
  user: UserProfile;
  onClose: () => void;
  onSaved: (updated: UserProfile) => void;
}

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Pune', 'Chennai'];
const ALLERGENS = ['peanuts', 'tree_nuts', 'dairy', 'gluten', 'soy', 'egg', 'shellfish', 'fish', 'sesame'];

export const ProfileModal: React.FC<Props> = ({ open, token, user, onClose, onSaved }) => {
  const [diet, setDiet] = useState<DietType>(user.diet);
  const [city, setCity] = useState(user.city || 'Bengaluru');
  const [budget, setBudget] = useState(user.default_budget);
  const [allergens, setAllergens] = useState<string[]>(user.allergens);
  const [spicePreference, setSpicePreference] = useState(user.spice_preference || '');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedMsg, setSavedMsg] = useState(false);

  useEffect(() => {
    if (open) {
      setDiet(user.diet);
      setCity(user.city || 'Bengaluru');
      setBudget(user.default_budget);
      setAllergens(user.allergens);
      setSpicePreference(user.spice_preference || '');
      setError(null);
      setSavedMsg(false);
    }
  }, [open, user]);

  if (!open) return null;

  const toggleAllergen = (a: string) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]));
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setSavedMsg(false);
    try {
      const updated = await updateProfile(token, {
        diet,
        city,
        default_budget: budget,
        allergens,
        spice_preference: spicePreference || null,
      });
      onSaved(updated);
      setSavedMsg(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update profile');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <div
        className="w-full max-w-md bg-white rounded-3xl shadow-2xl border border-stone-200 overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-5 py-4 border-b border-stone-200 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <UserRound className="w-5 h-5 text-orange-600" />
            <h2 className="font-bold text-base text-stone-900">Your Profile</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-stone-500 hover:bg-stone-100"
            aria-label="Close profile"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSave} className="p-5 space-y-4">
          <div className="p-3 rounded-2xl bg-stone-50 border border-stone-200 text-xs space-y-0.5">
            <p className="font-semibold text-stone-900 text-sm">{user.name}</p>
            {user.email && <p className="text-stone-500">{user.email}</p>}
            {user.preferred_cuisines.length > 0 && (
              <p className="text-stone-500 pt-1">
                Recent favourites: <span className="text-stone-800">{user.preferred_cuisines.join(', ')}</span>
              </p>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">Diet Preference</label>
              <select
                value={diet}
                onChange={(e) => setDiet(e.target.value as DietType)}
                className="w-full px-3 py-2 rounded-xl border border-stone-300 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-orange-500"
              >
                <option value="veg">Vegetarian</option>
                <option value="jain">Jain</option>
                <option value="eggetarian">Eggetarian</option>
                <option value="nonveg">Non-Veg</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">City</label>
              <select
                value={city}
                onChange={(e) => setCity(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-stone-300 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-orange-500"
              >
                {CITIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">Default Budget (₹)</label>
              <input
                type="number"
                min={100}
                max={25000}
                step={50}
                value={budget}
                onChange={(e) => setBudget(Number(e.target.value))}
                className="w-full px-3 py-2 rounded-xl border border-stone-300 text-sm focus:outline-none focus:ring-2 focus:ring-orange-500"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">Spice Preference</label>
              <select
                value={spicePreference}
                onChange={(e) => setSpicePreference(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-stone-300 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-orange-500"
              >
                <option value="">No preference</option>
                <option value="mild">Mild</option>
                <option value="medium">Medium</option>
                <option value="spicy">Spicy</option>
              </select>
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-stone-600 mb-1.5">Allergens to Avoid</label>
            <div className="flex flex-wrap gap-1.5">
              {ALLERGENS.map((a) => {
                const active = allergens.includes(a);
                return (
                  <button
                    key={a}
                    type="button"
                    onClick={() => toggleAllergen(a)}
                    className={`px-2.5 py-1 rounded-full text-xs font-medium border transition ${
                      active
                        ? 'bg-red-50 border-red-300 text-red-700'
                        : 'bg-stone-50 border-stone-200 text-stone-600 hover:bg-stone-100'
                    }`}
                  >
                    {active ? '✕ ' : ''}
                    {a.replace('_', ' ')}
                  </button>
                );
              })}
            </div>
          </div>

          {error && <div className="p-2.5 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs">{error}</div>}
          {savedMsg && (
            <div className="p-2.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-700 text-xs flex items-center gap-1.5">
              <Check className="w-4 h-4" /> Profile saved! Recommendations and safety checks will use your updated settings.
            </div>
          )}

          <div className="flex gap-2 pt-1">
            <button
              type="submit"
              disabled={saving}
              className="flex-1 py-2.5 rounded-xl bg-orange-600 hover:bg-orange-700 disabled:opacity-60 text-white font-semibold text-sm transition"
            >
              {saving ? 'Saving...' : 'Save Changes'}
            </button>
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2.5 rounded-xl border border-stone-300 text-stone-700 text-sm font-medium hover:bg-stone-50"
            >
              Close
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};

import React, { useState } from 'react';
import { ShieldCheck, Sparkles, UtensilsCrossed } from 'lucide-react';
import { createEvalSession, fetchProfile, login, signup } from '../lib/api';
import type { DietType, UserProfile } from '../types';

interface Props {
  onAuthenticated: (token: string, user: UserProfile) => void;
}

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Pune', 'Chennai'];
const ALLERGENS = ['peanuts', 'tree_nuts', 'dairy', 'gluten', 'soy', 'egg', 'shellfish', 'fish', 'sesame'];

export const AuthView: React.FC<Props> = ({ onAuthenticated }) => {
  const [mode, setMode] = useState<'eval' | 'login' | 'signup'>('eval');
  const [email, setEmail] = useState('');
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [diet, setDiet] = useState<DietType>('veg');
  const [city, setCity] = useState('Bengaluru');
  const [budget, setBudget] = useState(500);
  const [allergens, setAllergens] = useState<string[]>(['peanuts']);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const toggleAllergen = (a: string) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      if (mode === 'eval') {
        const { token } = await createEvalSession({ diet, allergens, city, budget });
        const user = await fetchProfile(token);
        onAuthenticated(token, user);
      } else if (mode === 'login') {
        const { token, user } = await login({ email, password });
        onAuthenticated(token, user);
      } else {
        const { token, user } = await signup({ email, name, password, diet, allergens, city, budget });
        onAuthenticated(token, user);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-orange-50 via-stone-50 to-amber-50 flex items-center justify-center p-4">
      <div className="w-full max-w-lg bg-white rounded-3xl shadow-xl border border-stone-200 overflow-hidden">
        <div className="bg-gradient-to-r from-orange-600 to-amber-500 p-6 text-white">
          <div className="flex items-center gap-2.5 mb-2">
            <div className="bg-white/20 p-2 rounded-xl">
              <UtensilsCrossed className="w-5 h-5" />
            </div>
            <h1 className="text-xl font-bold tracking-tight">Twiggy Genie</h1>
          </div>
          <p className="text-orange-50 text-sm">
            AI food ordering over remote Streamable HTTP MCP — with code-enforced diet, allergen, and confirmation guardrails.
          </p>
        </div>

        <div className="p-6">
          <div className="flex rounded-xl bg-stone-100 p-1 mb-5 text-sm font-medium">
            {([
              ['eval', 'Quick Profile'],
              ['login', 'Log In'],
              ['signup', 'Sign Up'],
            ] as const).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => {
                  setMode(key);
                  setError(null);
                }}
                className={`flex-1 py-2 rounded-lg transition ${
                  mode === key ? 'bg-white text-orange-600 shadow-sm' : 'text-stone-600 hover:text-stone-900'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode !== 'eval' && (
              <>
                {mode === 'signup' && (
                  <div>
                    <label className="block text-xs font-medium text-stone-600 mb-1">Name</label>
                    <input
                      required
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="Aarav Sharma"
                      className="w-full px-3.5 py-2.5 rounded-xl border border-stone-300 text-sm focus:outline-none focus:ring-2 focus:ring-orange-500"
                    />
                  </div>
                )}
                <div>
                  <label className="block text-xs font-medium text-stone-600 mb-1">Email</label>
                  <input
                    required
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    className="w-full px-3.5 py-2.5 rounded-xl border border-stone-300 text-sm focus:outline-none focus:ring-2 focus:ring-orange-500"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-stone-600 mb-1">Password</label>
                  <input
                    required
                    type="password"
                    minLength={mode === 'signup' ? 8 : 1}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Minimum 8 characters"
                    className="w-full px-3.5 py-2.5 rounded-xl border border-stone-300 text-sm focus:outline-none focus:ring-2 focus:ring-orange-500"
                  />
                </div>
              </>
            )}

            {mode !== 'login' && (
              <>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-medium text-stone-600 mb-1">Diet</label>
                    <select
                      value={diet}
                      onChange={(e) => setDiet(e.target.value as DietType)}
                      className="w-full px-3 py-2.5 rounded-xl border border-stone-300 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-orange-500"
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
                      className="w-full px-3 py-2.5 rounded-xl border border-stone-300 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-orange-500"
                    >
                      {CITIES.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-medium text-stone-600 mb-1">Default Budget (₹)</label>
                  <input
                    type="number"
                    min={100}
                    max={25000}
                    step={50}
                    value={budget}
                    onChange={(e) => setBudget(Number(e.target.value))}
                    className="w-full px-3.5 py-2.5 rounded-xl border border-stone-300 text-sm focus:outline-none focus:ring-2 focus:ring-orange-500"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-stone-600 mb-1.5">
                    Allergens to strictly exclude (enforced server-side)
                  </label>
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
              </>
            )}

            {error && (
              <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs">{error}</div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="w-full py-3 rounded-xl bg-orange-600 hover:bg-orange-700 disabled:opacity-60 text-white font-semibold text-sm flex items-center justify-center gap-2 transition shadow-sm"
            >
              <Sparkles className="w-4 h-4" />
              {loading
                ? 'Starting session...'
                : mode === 'eval'
                ? 'Start Instant Session (/api/eval/token)'
                : mode === 'login'
                ? 'Log In'
                : 'Create Account'}
            </button>
          </form>

          <div className="mt-4 flex items-center gap-2 text-[11px] text-stone-500">
            <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />
            <span>Every cart, confirmation ID, and order is isolated per authenticated Bearer token.</span>
          </div>
        </div>
      </div>
    </div>
  );
};

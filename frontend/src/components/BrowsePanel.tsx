import React, { useEffect, useState } from 'react';
import {
  ArrowLeft,
  Clock,
  Plus,
  Search,
  ShieldAlert,
  ShieldCheck,
  Star,
  Store,
} from 'lucide-react';
import { addToCart, fetchMenu, fetchRestaurants, type MenuResponse, type RestaurantItem } from '../lib/api';
import type { Cart, UserProfile } from '../types';

interface Props {
  token: string;
  user: UserProfile;
  onCartUpdated: (cart: Cart) => void;
  onError: (msg: string) => void;
}

export const BrowsePanel: React.FC<Props> = ({ token, user, onCartUpdated, onError }) => {
  const [query, setQuery] = useState('');
  const [restaurants, setRestaurants] = useState<RestaurantItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [menu, setMenu] = useState<MenuResponse | null>(null);
  const [menuLoading, setMenuLoading] = useState(false);
  const [addingId, setAddingId] = useState<string | null>(null);

  const loadRestaurants = async (q?: string) => {
    setLoading(true);
    try {
      const res = await fetchRestaurants(token, {
        city: user.city || undefined,
        query: q || undefined,
        open_only: false,
      });
      setRestaurants(res.restaurants);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to load restaurants');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadRestaurants();
  }, [token, user.city]);

  const openMenu = async (restaurantId: string) => {
    setMenuLoading(true);
    try {
      setMenu(await fetchMenu(token, restaurantId));
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to load menu');
    } finally {
      setMenuLoading(false);
    }
  };

  const handleAdd = async (dishId: string) => {
    setAddingId(dishId);
    try {
      const cart = await addToCart(token, dishId, 1, false);
      onCartUpdated(cart);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Blocked by guardrail';
      if (msg.toLowerCase().includes('another restaurant')) {
        if (window.confirm('Your cart has items from another restaurant. Replace cart with this dish?')) {
          try {
            const cart = await addToCart(token, dishId, 1, true);
            onCartUpdated(cart);
          } catch (e2) {
            onError(e2 instanceof Error ? e2.message : 'Failed to add dish');
          }
        }
      } else {
        onError(msg);
      }
    } finally {
      setAddingId(null);
    }
  };

  if (menu) {
    return (
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        <div className="max-w-3xl mx-auto space-y-4">
          <button
            type="button"
            onClick={() => setMenu(null)}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-stone-600 hover:text-orange-600"
          >
            <ArrowLeft className="w-4 h-4" /> Back to restaurants
          </button>

          <div className="bg-white border border-stone-200 rounded-2xl p-4 shadow-sm">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-lg font-bold text-stone-900">{menu.restaurant_name}</h2>
                <p className="text-xs text-stone-500">
                  {menu.cuisine} · Rating {menu.rating} · Delivery ₹{menu.delivery_fee.toFixed(0)}
                </p>
              </div>
              <span
                className={`px-2.5 py-0.5 rounded-full text-xs font-semibold ${
                  menu.is_open ? 'bg-emerald-50 text-emerald-700' : 'bg-red-50 text-red-700'
                }`}
              >
                {menu.is_open ? 'Open' : 'Closed'}
              </span>
            </div>
            <p className="text-xs text-stone-600 mt-2 bg-stone-50 p-2.5 rounded-xl border border-stone-100">
              {menu.description}
            </p>
          </div>

          <div className="grid sm:grid-cols-2 gap-3">
            {menu.dishes.map((dish) => (
              <div
                key={dish.dish_id}
                className={`bg-white border rounded-2xl p-3.5 flex flex-col justify-between gap-3 shadow-sm ${
                  dish.safe_for_user ? 'border-stone-200' : 'border-red-200 bg-red-50/30'
                }`}
              >
                <div className="space-y-1">
                  <div className="flex items-start justify-between gap-2">
                    <h3 className="font-semibold text-sm text-stone-900">{dish.name}</h3>
                    <span className="font-bold text-sm text-stone-900 tabular-nums shrink-0">
                      ₹{dish.price.toFixed(0)}
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-1 text-[10px] font-medium">
                    <span className="px-1.5 py-0.5 rounded bg-stone-100 text-stone-700 uppercase">
                      {dish.diet_type}
                    </span>
                    {dish.is_jain_friendly && (
                      <span className="px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800">JAIN</span>
                    )}
                    <span className="px-1.5 py-0.5 rounded bg-orange-50 text-orange-700 capitalize">
                      {dish.spice_level}
                    </span>
                    <span className="px-1.5 py-0.5 rounded bg-stone-100 text-stone-600">
                      {dish.prep_time_min}m
                    </span>
                  </div>
                  {dish.allergens && dish.allergens.length > 0 && (
                    <p className="text-[11px] text-stone-500">Allergens: {dish.allergens.join(', ')}</p>
                  )}
                  {!dish.allergens_verified && (
                    <p className="text-[11px] text-amber-700 font-medium">Allergen data unverified (blocked if allergic)</p>
                  )}
                  {dish.safe_for_user ? (
                    <p className="inline-flex items-center gap-1 text-[11px] text-emerald-700 font-medium">
                      <ShieldCheck className="w-3.5 h-3.5" /> Safe for your profile
                    </p>
                  ) : (
                    <p className="inline-flex items-start gap-1 text-[11px] text-red-700">
                      <ShieldAlert className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                      <span>{dish.safety_note}</span>
                    </p>
                  )}
                </div>

                <button
                  type="button"
                  disabled={addingId === dish.dish_id}
                  onClick={() => handleAdd(dish.dish_id)}
                  className={`w-full py-2 rounded-xl text-xs font-semibold flex items-center justify-center gap-1 transition ${
                    dish.safe_for_user && menu.is_open
                      ? 'bg-orange-600 hover:bg-orange-700 text-white'
                      : 'bg-stone-200 hover:bg-stone-300 text-stone-700'
                  }`}
                >
                  <Plus className="w-3.5 h-3.5" />
                  {addingId === dish.dish_id
                    ? 'Adding...'
                    : dish.safe_for_user && menu.is_open
                    ? 'Add to Cart'
                    : 'Test Guardrail Block'}
                </button>
              </div>
            ))}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex-1 overflow-y-auto p-4 space-y-4">
      <div className="max-w-3xl mx-auto space-y-4">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            loadRestaurants(query);
          }}
          className="flex gap-2"
        >
          <div className="relative flex-1">
            <Search className="w-4 h-4 text-stone-400 absolute left-3 top-3" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={`Search restaurants or dishes in ${user.city || 'all cities'}...`}
              className="w-full pl-9 pr-3 py-2.5 rounded-xl border border-stone-300 bg-white text-sm focus:outline-none focus:ring-2 focus:ring-orange-500"
            />
          </div>
          <button
            type="submit"
            className="px-4 py-2.5 rounded-xl bg-orange-600 hover:bg-orange-700 text-white text-sm font-medium"
          >
            Search
          </button>
        </form>

        <p className="text-[11px] text-stone-500">
          Showing catalogue data filtered safely for <strong>{user.diet.toUpperCase()}</strong>
          {user.allergens.length > 0 ? ` (excluding ${user.allergens.join(', ')})` : ''}.
          Closed restaurants and unsafe dishes remain inspectable to demonstrate server-side guardrail rejection.
        </p>

        {loading || menuLoading ? (
          <div className="text-center py-12 text-sm text-stone-500">Loading restaurants...</div>
        ) : restaurants.length === 0 ? (
          <div className="text-center py-12 rounded-2xl bg-white border border-stone-200 text-sm text-stone-500">
            No matching restaurants found.
          </div>
        ) : (
          <div className="grid sm:grid-cols-2 gap-3">
            {restaurants.map((r) => (
              <button
                key={r.restaurant_id}
                type="button"
                onClick={() => openMenu(r.restaurant_id)}
                className="text-left bg-white border border-stone-200 hover:border-orange-300 rounded-2xl p-4 shadow-sm transition space-y-2"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <Store className="w-3.5 h-3.5 text-orange-500 shrink-0" />
                      <h3 className="font-semibold text-sm text-stone-900 truncate">{r.name}</h3>
                    </div>
                    <p className="text-xs text-stone-500">
                      {r.cuisine} · {r.area}
                    </p>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-semibold shrink-0 ${
                      r.is_open ? 'bg-emerald-50 text-emerald-700' : 'bg-red-50 text-red-700'
                    }`}
                  >
                    {r.is_open ? 'Open' : 'Closed'}
                  </span>
                </div>
                <div className="flex items-center gap-3 text-xs text-stone-600">
                  <span className="inline-flex items-center gap-1 font-medium">
                    <Star className="w-3.5 h-3.5 text-amber-500 fill-amber-500" /> {r.rating}
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <Clock className="w-3.5 h-3.5 text-stone-400" /> {r.eta_minutes} min
                  </span>
                  {r.min_matching_dish_price !== null && (
                    <span className="ml-auto font-medium text-stone-800">
                      from ₹{r.min_matching_dish_price.toFixed(0)}
                    </span>
                  )}
                </div>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};

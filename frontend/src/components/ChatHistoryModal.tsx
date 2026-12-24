import React from 'react';
import { History, MessageSquarePlus, Trash2, X } from 'lucide-react';
import type { ChatSessionSummary } from '../lib/api';

interface Props {
  open: boolean;
  sessions: ChatSessionSummary[];
  activeSessionId: string | null;
  loading: boolean;
  onClose: () => void;
  onSelectSession: (sessionId: string) => void;
  onNewChat: () => void;
  onDeleteSession: (sessionId: string) => void;
}

export const ChatHistoryModal: React.FC<Props> = ({
  open,
  sessions,
  activeSessionId,
  loading,
  onClose,
  onSelectSession,
  onNewChat,
  onDeleteSession,
}) => {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <div
        className="w-full max-w-md max-h-[82vh] bg-white rounded-3xl shadow-2xl border border-stone-200 flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-5 py-4 border-b border-stone-200 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <History className="w-5 h-5 text-orange-600" />
            <h2 className="font-bold text-base text-stone-900">Chat History</h2>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={onNewChat}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-orange-600 hover:bg-orange-700 text-white text-xs font-semibold transition"
            >
              <MessageSquarePlus className="w-3.5 h-3.5" /> New Chat
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg text-stone-500 hover:bg-stone-100"
              aria-label="Close chat history"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="p-4 overflow-y-auto space-y-2 flex-1 bg-stone-50/60">
          {loading && sessions.length === 0 ? (
            <p className="text-center text-sm text-stone-500 py-10">Loading conversations...</p>
          ) : sessions.length === 0 ? (
            <p className="text-center text-xs text-stone-500 py-10">No saved conversations yet.</p>
          ) : (
            sessions.map((s) => {
              const isActive = s.session_id === activeSessionId;
              const dateStr = s.updated_at ? new Date(s.updated_at).toLocaleString() : '';
              return (
                <div
                  key={s.session_id}
                  className={`p-3 rounded-2xl border flex items-start justify-between gap-2 transition ${
                    isActive
                      ? 'border-orange-300 bg-orange-50/70'
                      : 'border-stone-200 bg-white hover:border-stone-300'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => onSelectSession(s.session_id)}
                    className="flex-1 text-left min-w-0"
                  >
                    <p className="text-sm font-medium text-stone-900 truncate">{s.title}</p>
                    <p className="text-[11px] text-stone-500 mt-0.5">
                      {s.message_count} message{s.message_count === 1 ? '' : 's'}
                      {dateStr ? ` · ${dateStr}` : ''}
                    </p>
                  </button>
                  <button
                    type="button"
                    onClick={() => onDeleteSession(s.session_id)}
                    className="p-1.5 rounded-lg text-stone-400 hover:bg-red-50 hover:text-red-600 shrink-0"
                    title="Delete chat"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
};

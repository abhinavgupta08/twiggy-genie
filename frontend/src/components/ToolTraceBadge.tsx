import React, { useState } from 'react';
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, Loader2, ShieldAlert, Wrench } from 'lucide-react';
import type { ToolTraceItem } from '../types';

interface Props {
  trace: ToolTraceItem;
}

export const ToolTraceBadge: React.FC<Props> = ({ trace }) => {
  const [open, setOpen] = useState(false);

  return (
    <div className="rounded-xl border border-stone-200 bg-stone-50 text-xs overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="w-full px-3 py-1.5 flex items-center gap-2 text-left hover:bg-stone-100 transition"
      >
        {trace.status === 'running' ? (
          <Loader2 className="w-3.5 h-3.5 text-orange-500 animate-spin shrink-0" />
        ) : trace.is_error ? (
          <AlertTriangle className="w-3.5 h-3.5 text-red-500 shrink-0" />
        ) : (
          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
        )}
        <Wrench className="w-3 h-3 text-stone-400 shrink-0" />
        <span className="font-mono font-medium text-stone-800">{trace.tool}</span>
        {trace.injection_detected && (
          <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[10px] font-semibold">
            <ShieldAlert className="w-3 h-3" /> injection neutralized
          </span>
        )}
        <span className="ml-auto text-stone-400 tabular-nums">
          {trace.latency_ms !== undefined ? `${trace.latency_ms}ms` : ''}
        </span>
        {open ? <ChevronDown className="w-3.5 h-3.5 text-stone-400" /> : <ChevronRight className="w-3.5 h-3.5 text-stone-400" />}
      </button>

      {open && (
        <div className="px-3 py-2 border-t border-stone-200 bg-white space-y-2 font-mono text-[11px] overflow-x-auto">
          <div>
            <div className="text-[10px] uppercase tracking-wider text-stone-400 mb-0.5">Arguments</div>
            <pre className="text-stone-700 whitespace-pre-wrap">{JSON.stringify(trace.arguments, null, 2)}</pre>
          </div>
          {trace.result !== undefined && (
            <div>
              <div className="text-[10px] uppercase tracking-wider text-stone-400 mb-0.5">Result</div>
              <pre className="text-stone-600 whitespace-pre-wrap max-h-48 overflow-y-auto">
                {JSON.stringify(trace.result, null, 2)}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

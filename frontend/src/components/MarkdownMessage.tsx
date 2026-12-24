import React from 'react';

/**
 * Lightweight, XSS-safe Markdown renderer for Genie chat bubbles.
 * Handles bold (**text**), italic (*text*), inline code (`code`),
 * headings (###), bullet lists (- / *), numbered lists (1.), and paragraphs
 * without using dangerouslySetInnerHTML or external dependencies.
 */

function renderInline(text: string): React.ReactNode[] {
  const nodes: React.ReactNode[] = [];
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*\n]+\*)/g;
  let lastIdx = 0;
  let match: RegExpExecArray | null;
  let key = 0;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIdx) {
      nodes.push(text.slice(lastIdx, match.index));
    }
    const token = match[0];
    if (token.startsWith('**') && token.endsWith('**')) {
      nodes.push(
        <strong key={`b_${key++}`} className="font-semibold text-stone-900">
          {token.slice(2, -2)}
        </strong>
      );
    } else if (token.startsWith('`') && token.endsWith('`')) {
      nodes.push(
        <code
          key={`c_${key++}`}
          className="px-1.5 py-0.5 rounded bg-stone-100 text-stone-800 font-mono text-[12px]"
        >
          {token.slice(1, -1)}
        </code>
      );
    } else if (token.startsWith('*') && token.endsWith('*')) {
      nodes.push(
        <em key={`i_${key++}`} className="italic">
          {token.slice(1, -1)}
        </em>
      );
    }
    lastIdx = pattern.lastIndex;
  }

  if (lastIdx < text.length) {
    nodes.push(text.slice(lastIdx));
  }
  return nodes;
}

export const MarkdownMessage: React.FC<{ content: string }> = ({ content }) => {
  const lines = content.replace(/\r\n/g, '\n').split('\n');
  const blocks: React.ReactNode[] = [];
  let i = 0;
  let blockKey = 0;

  while (i < lines.length) {
    const raw = lines[i];
    const trimmed = raw.trim();

    if (!trimmed) {
      i++;
      continue;
    }

    // Headings
    const headingMatch = trimmed.match(/^(#{1,3})\s+(.*)$/);
    if (headingMatch) {
      blocks.push(
        <h3 key={`h_${blockKey++}`} className="font-bold text-stone-900 text-sm mt-2 mb-1">
          {renderInline(headingMatch[2])}
        </h3>
      );
      i++;
      continue;
    }

    // Bullet list
    if (/^[-*•]\s+/.test(trimmed)) {
      const items: React.ReactNode[] = [];
      while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
        const itemText = lines[i].trim().replace(/^[-*•]\s+/, '');
        items.push(<li key={`li_${items.length}`}>{renderInline(itemText)}</li>);
        i++;
      }
      blocks.push(
        <ul key={`ul_${blockKey++}`} className="list-disc pl-5 space-y-0.5 text-stone-700 my-1">
          {items}
        </ul>
      );
      continue;
    }

    // Numbered list (handles optional nested bullets under each item gracefully)
    if (/^\d+[.)]\s+/.test(trimmed)) {
      const items: React.ReactNode[] = [];
      while (i < lines.length) {
        const cur = lines[i].trim();
        const numMatch = cur.match(/^\d+[.)]\s+(.*)$/);
        if (numMatch) {
          const itemHead = numMatch[1];
          i++;
          const subBullets: React.ReactNode[] = [];
          while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
            subBullets.push(
              <li key={`sub_${subBullets.length}`}>
                {renderInline(lines[i].trim().replace(/^[-*•]\s+/, ''))}
              </li>
            );
            i++;
          }
          items.push(
            <li key={`ol_${items.length}`} className="space-y-0.5">
              <div>{renderInline(itemHead)}</div>
              {subBullets.length > 0 && (
                <ul className="list-disc pl-4 space-y-0.5 text-stone-600 text-[13px]">{subBullets}</ul>
              )}
            </li>
          );
        } else {
          break;
        }
      }
      blocks.push(
        <ol key={`olb_${blockKey++}`} className="list-decimal pl-5 space-y-2 text-stone-800 my-1.5">
          {items}
        </ol>
      );
      continue;
    }

    // Regular paragraph
    const paraLines: string[] = [];
    while (
      i < lines.length &&
      lines[i].trim() !== '' &&
      !/^(#{1,3})\s+/.test(lines[i].trim()) &&
      !/^[-*•]\s+/.test(lines[i].trim()) &&
      !/^\d+[.)]\s+/.test(lines[i].trim())
    ) {
      paraLines.push(lines[i].trim());
      i++;
    }
    blocks.push(
      <p key={`p_${blockKey++}`} className="text-stone-800 leading-relaxed my-1">
        {renderInline(paraLines.join(' '))}
      </p>
    );
  }

  return <div className="space-y-1 text-sm">{blocks}</div>;
};

import type { ReactNode } from "react";

/**
 * Small, safe markdown for model answers: headings, bold, italics, inline code,
 * bullet and numbered lists (one level of nesting) and paragraphs.
 * It builds React elements only, so model text is never injected as HTML.
 */

type Block =
  | { kind: "heading"; level: number; text: string }
  | { kind: "para"; text: string }
  | { kind: "list"; ordered: boolean; items: ListItem[] };

type ListItem = { text: string; children: string[] };

const HEADING = /^(#{1,6})\s+(.*)$/;
const BULLET = /^(\s*)(?:[-*+•]|\d+[.)])\s+(.*)$/;
const ORDERED = /^\s*\d+[.)]\s+/;
// A line that is only bold text, e.g. "**Near-term risks:**", reads as a heading.
const BOLD_LINE = /^\*\*([^*]+?)\*\*:?\s*$/;

function parse(text: string): Block[] {
  const blocks: Block[] = [];
  let para: string[] = [];
  let list: { ordered: boolean; items: ListItem[]; indent: number } | null = null;

  const flushPara = () => {
    if (para.length) blocks.push({ kind: "para", text: para.join(" ") });
    para = [];
  };
  const flushList = () => {
    if (list) blocks.push({ kind: "list", ordered: list.ordered, items: list.items });
    list = null;
  };

  for (const raw of text.replace(/\r\n/g, "\n").split("\n")) {
    const line = raw.replace(/\s+$/, "");
    if (!line.trim()) {
      flushPara();
      flushList();
      continue;
    }
    const heading = HEADING.exec(line.trim());
    const boldLine = BOLD_LINE.exec(line.trim());
    if (heading || boldLine) {
      flushPara();
      flushList();
      blocks.push(
        heading
          ? { kind: "heading", level: heading[1].length, text: heading[2].replace(/\*\*/g, "") }
          : { kind: "heading", level: 4, text: boldLine![1].replace(/:$/, "") },
      );
      continue;
    }
    const bullet = BULLET.exec(line);
    if (bullet) {
      flushPara();
      const indent = bullet[1].replace(/\t/g, "  ").length;
      if (!list) {
        list = { ordered: ORDERED.test(line), items: [], indent };
      }
      const last = list.items[list.items.length - 1];
      if (indent > list.indent && last) {
        last.children.push(bullet[2]);
      } else {
        list.items.push({ text: bullet[2], children: [] });
      }
      continue;
    }
    if (list) {
      const last = list.items[list.items.length - 1];
      if (last && /^\s+/.test(raw)) {
        last.text = `${last.text} ${line.trim()}`;
        continue;
      }
      flushList();
    }
    para.push(line.trim());
  }
  flushPara();
  flushList();
  return blocks;
}

const INLINE = /(\*\*[^*]+\*\*|__[^_]+__|`[^`]+`|\*[^*\s][^*]*\*)/g;

function inline(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let key = 0;
  for (const match of text.matchAll(INLINE)) {
    const index = match.index ?? 0;
    if (index > last) out.push(text.slice(last, index));
    const token = match[0];
    if (token.startsWith("**") || token.startsWith("__")) {
      out.push(<strong key={key++}>{token.slice(2, -2)}</strong>);
    } else if (token.startsWith("`")) {
      out.push(<code key={key++}>{token.slice(1, -1)}</code>);
    } else {
      out.push(<em key={key++}>{token.slice(1, -1)}</em>);
    }
    last = index + token.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function Markdown({ text, className }: { text: string; className?: string }) {
  const blocks = parse(text || "");
  return (
    <div className={className ? `md ${className}` : "md"}>
      {blocks.map((block, i) => {
        if (block.kind === "heading") {
          // Model headings are always shown small: they sit inside a card.
          return block.level <= 3 ? (
            <h4 key={i} className="md-h">
              {inline(block.text)}
            </h4>
          ) : (
            <h5 key={i} className="md-h md-h-sub">
              {inline(block.text)}
            </h5>
          );
        }
        if (block.kind === "list") {
          const items = block.items.map((item, j) => (
            <li key={j}>
              {inline(item.text)}
              {item.children.length > 0 && (
                <ul>
                  {item.children.map((child, k) => (
                    <li key={k}>{inline(child)}</li>
                  ))}
                </ul>
              )}
            </li>
          ));
          return block.ordered ? <ol key={i}>{items}</ol> : <ul key={i}>{items}</ul>;
        }
        return <p key={i}>{inline(block.text)}</p>;
      })}
    </div>
  );
}

"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { cn } from "@/lib/utils";

const PROSE =
  "prose prose-sm prose-slate dark:prose-invert max-w-none break-words prose-headings:tracking-tight prose-headings:text-foreground prose-p:text-foreground prose-li:text-foreground prose-strong:text-foreground prose-a:text-primary prose-pre:bg-zinc-950 prose-pre:text-zinc-50 prose-hr:my-4 [&_:not(pre)>code]:bg-muted [&_:not(pre)>code]:px-1 [&_:not(pre)>code]:py-0.5 [&_:not(pre)>code]:rounded [&_:not(pre)>code]:before:content-none [&_:not(pre)>code]:after:content-none [&_pre>code]:bg-transparent";

/** User-generated markdown: GFM, raw HTML dropped, links open in a new tab. */
export function Markdown({
  children,
  className,
  muted = false,
}: {
  children: string;
  className?: string;
  /** Muted body text for secondary content such as hints and solutions. */
  muted?: boolean;
}) {
  return (
    <div
      className={cn(
        PROSE,
        muted && "prose-p:text-muted-foreground prose-li:text-muted-foreground",
        className
      )}
    >
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        skipHtml
        components={{
          a: ({ href, children: label }) => (
            <a href={href} target="_blank" rel="noopener noreferrer nofollow">
              {label}
            </a>
          ),
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}

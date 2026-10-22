import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { cn } from "@/lib/utils";
import { isThirdPartyUrl, sanitizeContent } from "@/lib/content-sanitizer";

// Explicit element styles: the app does not load the Tailwind typography plugin, so
// `prose` classes alone leave headings and lists unstyled.
const COMPONENTS: Components = {
  h1: ({ children }) => <h2 className="mt-8 mb-3 text-xl font-bold tracking-tight first:mt-0">{children}</h2>,
  h2: ({ children }) => <h2 className="mt-8 mb-3 text-xl font-bold tracking-tight first:mt-0">{children}</h2>,
  h3: ({ children }) => <h3 className="mt-6 mb-2 text-lg font-semibold tracking-tight first:mt-0">{children}</h3>,
  h4: ({ children }) => <h4 className="mt-5 mb-2 text-base font-semibold first:mt-0">{children}</h4>,
  h5: ({ children }) => <h5 className="mt-4 mb-1.5 text-sm font-semibold first:mt-0">{children}</h5>,
  h6: ({ children }) => <h6 className="mt-4 mb-1.5 text-sm font-semibold first:mt-0">{children}</h6>,
  p: ({ children }) => <p className="my-3 first:mt-0 last:mb-0">{children}</p>,
  ul: ({ children }) => <ul className="my-3 list-disc space-y-1.5 pl-6 marker:text-muted-foreground">{children}</ul>,
  ol: ({ children }) => <ol className="my-3 list-decimal space-y-1.5 pl-6 marker:text-muted-foreground">{children}</ol>,
  li: ({ children }) => <li className="pl-1">{children}</li>,
  strong: ({ children }) => <strong className="font-semibold text-foreground">{children}</strong>,
  em: ({ children }) => <em className="italic">{children}</em>,
  blockquote: ({ children }) => (
    <blockquote className="my-4 border-l-2 border-pathwise-teal/40 pl-4 text-muted-foreground">{children}</blockquote>
  ),
  hr: () => <hr className="my-6 border-border" />,
  a: ({ href, children }) =>
    !href || isThirdPartyUrl(href) ? (
      <span>{children}</span>
    ) : (
      <a href={href} target="_blank" rel="noopener noreferrer" className="text-pathwise-teal underline underline-offset-2">
        {children}
      </a>
    ),
  img: ({ src, alt }) =>
    typeof src === "string" && /^https?:\/\//.test(src) ? (
      // eslint-disable-next-line @next/next/no-img-element -- arbitrary remote hosts in user/vault content
      <img src={src} alt={alt ?? ""} loading="lazy" className="my-4 max-w-full rounded-md border" />
    ) : null,
  pre: ({ children }) => (
    <pre className="my-4 overflow-x-auto rounded-md bg-zinc-950 p-4 text-[13px] leading-6 text-zinc-50 [&>code]:bg-transparent [&>code]:p-0">
      {children}
    </pre>
  ),
  code: ({ children, className }) => (
    <code className={cn("rounded bg-muted px-1 py-0.5 font-mono text-[0.9em]", className)}>{children}</code>
  ),
  table: ({ children }) => (
    <div className="my-4 overflow-x-auto">
      <table className="w-full border-collapse text-sm">{children}</table>
    </div>
  ),
  th: ({ children }) => <th className="border-b px-3 py-2 text-left font-semibold">{children}</th>,
  td: ({ children }) => <td className="border-b border-border/50 px-3 py-2 align-top">{children}</td>,
};

/**
 * Renders prep notes, role guides and discussion posts: cleans scraped text with the shared
 * sanitizer, then renders Markdown (raw HTML is never rendered) at a readable width.
 */
export function MarkdownContent({
  content,
  compact = false,
  className,
}: {
  content: string | null | undefined;
  compact?: boolean;
  className?: string;
}) {
  const markdown = sanitizeContent(content);
  if (!markdown) return null;
  return (
    <div
      className={cn(
        "max-w-[72ch] break-words text-foreground/90",
        compact ? "text-sm leading-6" : "text-[15px] leading-7",
        className,
      )}
    >
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={COMPONENTS}>
        {markdown}
      </ReactMarkdown>
    </div>
  );
}

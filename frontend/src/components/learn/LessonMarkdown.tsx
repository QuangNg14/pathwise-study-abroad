"use client";

import { isValidElement, type ReactElement, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeSlug from "rehype-slug";
import rehypeHighlight from "rehype-highlight";
import rehypeKatex from "rehype-katex";
import { Callout } from "@/components/learn/Callout";
import { CodeBlock } from "@/components/learn/CodeBlock";
import { parseCallout, topHeadingLevel } from "@/lib/markdown";
import { cn } from "@/lib/utils";

type HastNode = { type: string; value?: string; children?: HastNode[] };

function hastText(node: HastNode | undefined): string {
  if (!node) return "";
  if (node.type === "text") return node.value ?? "";
  return (node.children ?? []).map(hastText).join("");
}

const HEADING_STYLES: Record<number, string> = {
  2: "mt-12 mb-4 text-2xl font-semibold tracking-tight",
  3: "mt-9 mb-3 text-xl font-semibold tracking-tight",
  4: "mt-7 mb-2 text-lg font-semibold",
  5: "mt-6 mb-2 text-base font-semibold",
  6: "mt-6 mb-2 text-sm font-semibold uppercase tracking-wide text-muted-foreground",
};

type HeadingTag = "h2" | "h3" | "h4" | "h5" | "h6";

function makeHeading(sourceLevel: number, shift: number) {
  const level = Math.min(6, Math.max(2, sourceLevel - shift));
  const Tag = `h${level}` as HeadingTag;
  function Heading({ id, children }: { id?: string; children?: ReactNode }) {
    return (
      <Tag
        id={id}
        className={cn(
          "group scroll-mt-6 text-foreground first:mt-0",
          HEADING_STYLES[level],
        )}
      >
        <span data-heading-text>{children}</span>
        {id && (
          <a
            href={`#${id}`}
            aria-hidden
            tabIndex={-1}
            className="ml-2 text-muted-foreground/0 no-underline transition-colors group-hover:text-muted-foreground"
          >
            #
          </a>
        )}
      </Tag>
    );
  }
  return Heading;
}

function buildComponents(shift: number): Components {
  return {
    h1: makeHeading(2 + shift, shift),
    h2: makeHeading(2, shift),
    h3: makeHeading(3, shift),
    h4: makeHeading(4, shift),
    h5: makeHeading(5, shift),
    h6: makeHeading(6, shift),
    p: ({ children }) => <p className="my-4 leading-7">{children}</p>,
    ul: ({ children }) => (
      <ul className="my-4 list-disc space-y-1.5 pl-6 marker:text-muted-foreground [&_ul]:list-[circle]">
        {children}
      </ul>
    ),
    ol: ({ children, start }) => (
      <ol start={start} className="my-4 list-decimal space-y-1.5 pl-6 marker:text-muted-foreground">
        {children}
      </ol>
    ),
    li: ({ children }) => (
      <li className="pl-1 leading-7 [&>ol]:my-1.5 [&>p]:my-1 [&>ul]:my-1.5">{children}</li>
    ),
    strong: ({ children }) => <strong className="font-semibold text-foreground">{children}</strong>,
    em: ({ children }) => <em className="italic">{children}</em>,
    hr: () => <hr className="my-10 border-border" />,
    a: ({ href, children }) => {
      const external = !!href && /^https?:\/\//.test(href);
      return (
        <a
          href={href}
          {...(external ? { target: "_blank", rel: "noopener noreferrer" } : {})}
          className="font-medium text-primary underline decoration-primary/30 underline-offset-4 hover:decoration-primary"
        >
          {children}
        </a>
      );
    },
    code: ({ children, className }) => (
      <code
        className={cn(
          "rounded-sm border border-border bg-muted px-1.5 py-0.5 font-mono text-[0.875em] text-foreground",
          className,
        )}
      >
        {children}
      </code>
    ),
    pre: ({ node, children }) => {
      const codeNode = (node as HastNode | undefined)?.children?.[0];
      const codeEl = isValidElement(children)
        ? (children as ReactElement<{ className?: string; children?: ReactNode }>)
        : null;
      const className = codeEl?.props.className;
      const language = /language-([\w+-]+)/.exec(className ?? "")?.[1];
      return (
        <CodeBlock language={language} value={hastText(codeNode).replace(/\s+$/, "")}>
          <code className={cn("hljs", className)}>{codeEl ? codeEl.props.children : children}</code>
        </CodeBlock>
      );
    },
    blockquote: ({ children }) => {
      const childrenArray = (Array.isArray(children) ? children : [children]).filter(
        (child) => child !== "\n",
      );
      const first = childrenArray[0];
      if (isValidElement(first)) {
        const pContent = (first as ReactElement<{ children?: ReactNode }>).props.children;
        const text = Array.isArray(pContent) ? pContent[0] : pContent;
        if (typeof text === "string" && text.startsWith("[!")) {
          const [firstLine, ...bodyLines] = text.split("\n");
          const { type, title } = parseCallout(firstLine);
          const rest = [
            bodyLines.join("\n"),
            ...(Array.isArray(pContent) ? pContent.slice(1) : []),
          ].filter((part) => part !== "");
          return (
            <Callout type={type} title={title}>
              {rest.length > 0 && <p>{rest}</p>}
              {childrenArray.slice(1)}
            </Callout>
          );
        }
      }
      return (
        <blockquote className="my-6 rounded-r-md border-l-4 border-primary/40 bg-muted/40 px-4 py-1 text-foreground/90">
          {children}
        </blockquote>
      );
    },
    table: ({ children }) => (
      <div className="my-6 overflow-x-auto rounded-md border">
        <table className="w-full border-collapse text-sm [&_tbody_tr:last-child>td]:border-b-0">{children}</table>
      </div>
    ),
    thead: ({ children }) => <thead className="bg-muted/60">{children}</thead>,
    th: ({ children, style }) => (
      <th style={style} className="border-b px-3 py-2 text-left font-semibold text-foreground">
        {children}
      </th>
    ),
    td: ({ children, style }) => (
      <td style={style} className="border-b border-border/70 px-3 py-2 align-top">
        {children}
      </td>
    ),
    img: ({ src, alt }) =>
      typeof src === "string" && /^(https?:\/\/|\/)/.test(src) ? (
        <span className="my-6 block">
          {/* eslint-disable-next-line @next/next/no-img-element -- remote lesson assets on arbitrary hosts */}
          <img src={src} alt={alt ?? ""} loading="lazy" className="mx-auto max-w-full rounded-md border" />
          {alt && alt !== "Illustration" && (
            <span className="mt-2 block text-center text-xs text-muted-foreground">{alt}</span>
          )}
        </span>
      ) : null,
  };
}

const COMPONENTS_BY_SHIFT = new Map<number, Components>();

function componentsFor(shift: number): Components {
  let components = COMPONENTS_BY_SHIFT.get(shift);
  if (!components) {
    components = buildComponents(shift);
    COMPONENTS_BY_SHIFT.set(shift, components);
  }
  return components;
}

/** Lesson body renderer with explicit element styles (the typography plugin is not loaded). */
export function LessonMarkdown({ content }: { content: string }) {
  // Many lessons start their sections at ###; render the shallowest level as the section heading.
  const components = componentsFor(topHeadingLevel(content) - 2);
  return (
    <div className="text-[16px] leading-7 text-foreground/90 break-words">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[rehypeSlug, rehypeHighlight, rehypeKatex]}
        components={components}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}

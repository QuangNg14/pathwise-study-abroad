"use client";

import { useState } from "react";
import { Check, Copy } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/i18n";

interface CodeBlockProps {
  language?: string;
  filename?: string;
  value: string;
  children: React.ReactNode;
}

export function CodeBlock({ language, filename, value, children }: CodeBlockProps) {
  const { t } = useI18n();
  const [copied, setCopying] = useState(false);

  const copyToClipboard = () => {
    navigator.clipboard.writeText(value);
    setCopying(true);
    setTimeout(() => setCopying(false), 2000);
  };

  return (
    <div className="my-6 overflow-hidden rounded-md border border-zinc-800 bg-zinc-950">
      <div className="flex items-center justify-between border-b border-zinc-800 bg-zinc-900 py-1 pl-4 pr-1.5">
        <span className="font-mono text-[11px] lowercase text-zinc-400">
          {filename || language || "code"}
        </span>
        <Button
          variant="ghost"
          size="icon"
          className="h-7 w-7 rounded-sm text-zinc-400 hover:bg-zinc-800 hover:text-zinc-50"
          onClick={copyToClipboard}
          aria-label={copied ? t("learn.copied") : t("learn.copyCode")}
        >
          {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
        </Button>
      </div>
      <pre className="overflow-x-auto p-4 font-mono text-[13px] leading-6 text-zinc-100 [&>code]:bg-transparent! [&>code]:p-0!">
        {children}
      </pre>
    </div>
  );
}

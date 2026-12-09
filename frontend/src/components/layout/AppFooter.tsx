import { ExternalLink } from "lucide-react";
import { siGithub } from "simple-icons";
import { DOCS_URL, REPO_URL, WEBSITE_URL } from "@/lib/links";

export function AppFooter() {
  return (
    <footer className="flex shrink-0 items-center justify-between border-t border-border bg-background/80 px-6 py-3 text-xs text-muted-foreground backdrop-blur">
      <span>
        <span className="font-medium text-foreground">
          <span className="text-brand-600">C</span>iaren
        </span>
        {" — "}open-core local-first data and ML workflow builder
      </span>
      <div className="flex items-center gap-4">
        <a
          href={WEBSITE_URL}
          target="_blank"
          rel="noopener noreferrer"
          className="flex items-center gap-1 transition-colors hover:text-foreground"
        >
          <ExternalLink className="h-3.5 w-3.5" /> Website
        </a>
        <a
          href={REPO_URL}
          target="_blank"
          rel="noopener noreferrer"
          className="flex items-center gap-1 transition-colors hover:text-foreground"
        >
          <svg
            viewBox="0 0 24 24"
            className="h-3.5 w-3.5 fill-current"
            aria-hidden="true"
          >
            <path d={siGithub.path} />
          </svg>{" "}
          GitHub
        </a>
        <a
          href={DOCS_URL}
          target="_blank"
          rel="noopener noreferrer"
          className="transition-colors hover:text-foreground"
        >
          Docs
        </a>
        <a
          href={`${REPO_URL}/issues`}
          target="_blank"
          rel="noopener noreferrer"
          className="transition-colors hover:text-foreground"
        >
          Report issue
        </a>
      </div>
    </footer>
  );
}

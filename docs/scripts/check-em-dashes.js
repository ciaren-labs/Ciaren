#!/usr/bin/env node

/**
 * Fails when an em dash (U+2014) appears in user-facing documentation:
 * docs/**\/*.md (except agent-runs/, node_modules/ and hidden folders) plus the
 * repository's README.md, CONTRIBUTING.md and client/README.md.
 *
 * Fenced code blocks and inline code spans are skipped because they may
 * reproduce real program output. In guide/changelog.md only the [Unreleased]
 * section and the latest release are checked; older releases are history.
 *
 * Usage: node scripts/check-em-dashes.js [docsDir] [repoRoot]
 */

import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DOCS_DIR = path.resolve(process.argv[2] ?? path.join(__dirname, '..'));
const REPO_ROOT = path.resolve(process.argv[3] ?? path.join(DOCS_DIR, '..'));
const SKIPPED_DIRS = new Set(['node_modules', 'agent-runs']);
const ROOT_FILES = ['README.md', 'CONTRIBUTING.md', path.join('client', 'README.md')];
const EM_DASH = '—';

const markdownFiles = (dir) =>
  fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      return entry.name.startsWith('.') || SKIPPED_DIRS.has(entry.name)
        ? []
        : markdownFiles(full);
    }
    return entry.name.endsWith('.md') ? [full] : [];
  });

// Returns [lineNumber, text] pairs for lines a reader sees outside code.
function proseLines(file, content) {
  let lines = content.replace(/\r\n/g, '\n').split('\n');
  if (path.relative(DOCS_DIR, file) === path.join('guide', 'changelog.md')) {
    const releases = lines.flatMap((line, i) => (/^## \[/.test(line) ? [i] : []));
    if (releases.length > 2) lines = lines.slice(0, releases[2]);
  }
  const result = [];
  let fence = null;
  lines.forEach((line, i) => {
    const marker = line.match(/^\s*(`{3,}|~{3,})/);
    if (fence) {
      if (marker && marker[1][0] === fence[0] && marker[1].length >= fence.length) fence = null;
      return;
    }
    if (marker) {
      fence = marker[1];
      return;
    }
    result.push([i + 1, line.replace(/(`+)[^`]*?\1/g, '')]);
  });
  return result;
}

const files = [
  ...markdownFiles(DOCS_DIR),
  ...ROOT_FILES.map((name) => path.join(REPO_ROOT, name)).filter((f) => fs.existsSync(f)),
];
const hits = files.flatMap((file) =>
  proseLines(file, fs.readFileSync(file, 'utf8'))
    .filter(([, text]) => text.includes(EM_DASH))
    .map(([line, text]) => `${path.relative(REPO_ROOT, file)}:${line}: ${text.trim()}`),
);

if (hits.length > 0) {
  console.error(`Found ${hits.length} em dash line(s) in user-facing docs:\n`);
  console.error(hits.join('\n'));
  console.error('\nRewrite with a comma, colon, period or parentheses.');
  process.exit(1);
}
console.log(`No em dashes in ${files.length} user-facing Markdown files.`);

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "node:test";

const docs = fileURLToPath(new URL("..", import.meta.url));
const packageJson = JSON.parse(
  fs.readFileSync(path.join(docs, "package.json"), "utf8"),
);

function runInFixture(script, content, relative = "guide/example.md") {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "ciaren-docs-tooling-"));
  try {
    fs.writeFileSync(
      path.join(root, "package.json"),
      JSON.stringify({ scripts: packageJson.scripts }),
    );
    fs.copyFileSync(
      path.join(docs, ".markdownlint.json"),
      path.join(root, ".markdownlint.json"),
    );
    for (const ignored of ["node_modules", ".vitepress", "agent-runs"]) {
      fs.mkdirSync(path.join(root, ignored));
      fs.writeFileSync(
        path.join(root, ignored, "invalid.md"),
        "# Heading\nNo blank line.\n",
      );
    }
    const markdown = path.join(root, relative);
    fs.mkdirSync(path.dirname(markdown), { recursive: true });
    fs.writeFileSync(markdown, content);
    const result = spawnSync(
      process.platform === "win32" ? "npm.cmd" : "npm",
      ["run", script],
      {
        cwd: root,
        shell: process.platform === "win32",
        env: {
          ...process.env,
          PATH: `${path.join(docs, "node_modules", ".bin")}${path.delimiter}${process.env.PATH}`,
        },
        encoding: "utf8",
        timeout: 30000,
      },
    );
    if (result.error) throw result.error;
    return {
      status: result.status,
      output: result.stdout + result.stderr,
      markdown: fs.readFileSync(markdown, "utf8"),
    };
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

for (const relative of [
  "example.md",
  "guide/example.md",
  "guide/nested/example.md",
  "recipes/example.md",
]) {
  test(`the lint command detects a Markdown violation in ${relative}`, () => {
    const result = runInFixture(
      "lint",
      "# Heading\nNo blank line after heading.\n",
      relative,
    );
    assert.notEqual(result.status, 0, result.output);
    assert.match(result.output, /MD022/);
  });
}

test("the lint command accepts valid Markdown and ignores dependency/build/run files", () => {
  const result = runInFixture("lint", "# Heading\n\nA valid paragraph.\n");
  assert.equal(result.status, 0, result.output);
});

function runEmDashGuard(files) {
  const repo = fs.mkdtempSync(path.join(os.tmpdir(), "ciaren-docs-dashes-"));
  try {
    fs.mkdirSync(path.join(repo, "docs"));
    for (const [relative, content] of Object.entries(files)) {
      const file = path.join(repo, relative);
      fs.mkdirSync(path.dirname(file), { recursive: true });
      fs.writeFileSync(file, content);
    }
    const result = spawnSync(
      process.execPath,
      [path.join(docs, "scripts", "check-em-dashes.js"), path.join(repo, "docs"), repo],
      { encoding: "utf8", timeout: 30000 },
    );
    if (result.error) throw result.error;
    return { status: result.status, output: result.stdout + result.stderr };
  } finally {
    fs.rmSync(repo, { recursive: true, force: true });
  }
}

const changelog = (latest) =>
  `---\ntitle: Changelog\n---\n\n## [Unreleased]\n\n## [0.2.0]\n\n${latest}\n\n## [0.1.0]\n\nOld release — history.\n`;

for (const [where, files] of [
  ["a docs page", { "docs/guide/page.md": "# Page\n\nA flow — a graph.\n" }],
  ["frontmatter", { "docs/page.md": "---\ntitle: A — B\n---\n\n# Page\n" }],
  ["the root README", { "README.md": "# Ciaren\n\nLocal — first.\n" }],
  ["CONTRIBUTING", { "CONTRIBUTING.md": "# Contributing\n\nTests — always.\n" }],
  ["the latest changelog release", { "docs/guide/changelog.md": changelog("- Fixed — a bug.") }],
]) {
  test(`the em dash guard rejects an em dash in ${where}`, () => {
    const result = runEmDashGuard(files);
    assert.equal(result.status, 1, result.output);
    assert.match(result.output, /Found 1 em dash line/);
  });
}

test("the em dash guard ignores code, agent runs and released changelog history", () => {
  const result = runEmDashGuard({
    "docs/guide/page.md": "# Page\n\nRun `ciaren — x`.\n\n```text\nstatus — ok\n```\n\n~~~\n— tilde fence\n~~~\n",
    "docs/agent-runs/run.md": "# Run\n\nInternal — notes.\n",
    "docs/guide/changelog.md": changelog("- Fixed a bug."),
    "README.md": "# Ciaren\n\nLocal-first.\n",
  });
  assert.equal(result.status, 0, result.output);
});

test("the format command formats a nested Markdown page", () => {
  const result = runInFixture(
    "format",
    "# Heading\n\n-   First\n-    Second\n",
  );
  assert.equal(result.status, 0, result.output);
  assert.equal(result.markdown, "# Heading\n\n- First\n- Second\n");
});

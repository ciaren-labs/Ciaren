/** Public Ciaren URLs shown in the app. Docs point at the newest release, not main. */
export const WEBSITE_URL = "https://www.ciaren.com";
export const REPO_URL = "https://github.com/ciaren-labs/Ciaren";
export const DOCS_URL = "https://ciaren.com/docs/stable";

/** A page of the released docs, e.g. `docsPage("guide/flow-assistant")`. */
export const docsPage = (path: string) => `${DOCS_URL}/${path}`;

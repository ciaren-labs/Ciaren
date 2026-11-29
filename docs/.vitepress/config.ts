import { defineConfig } from 'vitepress'

const gaMeasurementId = process.env.VITEPRESS_GA_ID
// Published docs root: ciaren.com serves the current docs under /docs/latest/.
const docsOrigin = 'https://ciaren.com/docs/latest'
const socialImage = `${docsOrigin}/og-image.png`

// Set by CI to build a pinned version snapshot at /v/<tag>/ instead of the
// root site. DOCS_VERSIONS_JSON is the full list of stable releases that
// have a snapshot, shared across every build in a deploy so the "Versions"
// nav item is identical whether this is the root build or a snapshot build.
const docsBasePath = process.env.DOCS_BASE_PATH || '/'
const stableVersions: string[] = (() => {
  try {
    return JSON.parse(process.env.DOCS_VERSIONS_JSON || '[]')
  } catch {
    return []
  }
})()

function pageUrl(page: string) {
  const path = page
    .replace(/\\/g, '/')
    .replace(/(^|\/)index\.md$/, '$1')
    .replace(/\.md$/, '')
    .replace(/^\/+/, '')

  return path ? `${docsOrigin}/${path}` : `${docsOrigin}/`
}

// Sidebar for the user guide. Each page is listed once, in the order a new
// user reads it: install, first flow (with the AI assistant, then by hand),
// day-to-day features, then reference and project pages. Contributor-only pages
// sit in the last group.
//
// Declared before `nav` on purpose: the ciaren.com docs sync derives each
// folder's page order from the first `link: '/<folder>/<page>'` it finds in
// this file (see PUBLISHING.md > Navigation and page order), so a nav-bar
// link placed earlier would pull its page to the top of the published list.
const guideSidebar = [
  {
    text: 'Getting Started',
    items: [
      { text: 'Introduction', link: '/guide/getting-started' },
      { text: 'Installation', link: '/guide/installation' },
      { text: 'Install from Source', link: '/guide/install-from-source' },
    ],
  },
  {
    text: 'AI Flow Assistant',
    items: [
      { text: 'AI Quick Start', link: '/guide/flow-assistant-quick-start' },
      { text: 'Prompt Examples', link: '/guide/flow-assistant-examples' },
      { text: 'Assistant Overview', link: '/guide/flow-assistant' },
      { text: 'Build, Review & Apply', link: '/guide/flow-assistant-build' },
      { text: 'What It Can Build', link: '/guide/flow-assistant-capabilities' },
      { text: 'Walkthroughs', link: '/guide/flow-assistant-walkthroughs' },
      { text: 'Guides, Diagnose & Canvas Tools', link: '/guide/flow-assistant-diagnose' },
      { text: 'Activity & Reversal', link: '/guide/flow-assistant-activity' },
      { text: 'What Is Sent to the Provider', link: '/guide/flow-assistant-privacy' },
      { text: 'Providers, Models & API Keys', link: '/guide/flow-assistant-providers' },
      { text: 'Run It on a Server', link: '/guide/flow-assistant-server' },
      { text: 'Connect Your Own Agent', link: '/guide/external-agent' },
    ],
  },
  {
    text: 'Build by Hand',
    items: [
      { text: 'Manual Quick Start (5 min)', link: '/guide/quick-start' },
      { text: 'Demo Project & Tutorials', link: '/guide/demo-project' },
      { text: 'Interface Tour', link: '/guide/interface' },
    ],
  },
  {
    text: 'Data Engineering',
    items: [
      { text: 'Projects & Runs', link: '/guide/projects-and-runs' },
      { text: 'Database Connections', link: '/guide/connections' },
      { text: 'Connection Secrets', link: '/guide/connection-secrets' },
      { text: 'REST API Connections', link: '/guide/rest-api-connections' },
      { text: 'Engines (polars / pandas)', link: '/guide/engines' },
      { text: 'Flow Parameters', link: '/guide/parameters' },
      { text: 'Scheduling', link: '/guide/scheduling' },
      { text: 'Webhook Trigger', link: '/guide/webhook' },
      { text: 'Python SDK', link: '/guide/sdk' },
      { text: 'CLI Reference', link: '/guide/cli' },
    ],
  },
  {
    text: 'Machine Learning',
    items: [
      { text: 'ML Quick Start', link: '/guide/ml-quickstart' },
      { text: 'MLflow & Models Page', link: '/guide/ml-mlflow' },
      { text: 'Visualizations', link: '/guide/visualizations' },
    ],
  },
  {
    text: 'Deployment',
    collapsed: true,
    items: [
      { text: 'Docker', link: '/guide/docker' },
      { text: 'Advanced Setup', link: '/guide/advanced-setup' },
      { text: 'Configuration Reference', link: '/guide/configuration-reference' },
      { text: 'Database & Data Directory', link: '/guide/database-setup' },
      { text: 'Execution Tuning', link: '/guide/execution-tuning' },
      { text: 'Production Deployment', link: '/guide/production-deployment' },
    ],
  },
  {
    text: 'Help',
    collapsed: true,
    items: [
      { text: 'Troubleshooting', link: '/guide/troubleshooting' },
      { text: 'Troubleshoot the Assistant', link: '/guide/troubleshooting-assistant' },
      { text: 'FAQ', link: '/faq' },
    ],
  },
  {
    text: 'About the Project',
    collapsed: true,
    items: [
      { text: 'How Ciaren Compares', link: '/guide/comparison' },
      { text: 'Roadmap', link: '/guide/roadmap' },
      { text: 'Changelog', link: '/guide/changelog' },
    ],
  },
  {
    text: 'For Contributors',
    collapsed: true,
    items: [
      { text: 'Design System', link: '/guide/design-system' },
    ],
  },
]

// Shared sidebar for the developer-facing extensibility docs (plugins + the
// public .flow / manifest schemas). Reused across /plugins/, /specs/, /security/.
// Plugins are a first-class concept in Ciaren, so this sidebar leads with the
// overview (the extension-points map) before the how-to and reference pages.
const extendingSidebar = [
  {
    text: 'Plugins & Extensibility',
    items: [
      { text: 'Overview', link: '/plugins/overview' },
      { text: 'Installing & Managing Plugins', link: '/plugins/managing-plugins' },
      { text: 'Build Your First Plugin', link: '/plugins/first-plugin' },
      { text: 'Writing a Plugin', link: '/plugins/writing-a-plugin' },
      { text: 'ML Model Plugins', link: '/plugins/ml-model-plugins' },
      { text: 'Connector Plugins', link: '/plugins/connector-plugins' },
      { text: 'Packaging & Distribution', link: '/plugins/packaging-and-distribution' },
      { text: 'Build an Advanced Plugin (scikit-learn)', link: '/plugins/advanced-plugin-sklearn' },
    ],
  },
  {
    text: 'Reference',
    items: [
      { text: 'Plugin API Reference', link: '/plugins/api-reference' },
      { text: 'Plugin CLI Reference', link: '/plugins/cli-reference' },
      { text: '.flow Document Format', link: '/specs/flow-format' },
      { text: 'Plugin Manifest', link: '/specs/plugin-manifest' },
    ],
  },
  {
    text: 'Security & Trust',
    items: [
      { text: 'Plugin Security & Permissions', link: '/security/plugin-security' },
      { text: 'Local-First Trust Model', link: '/security/local-first-trust-model' },
    ],
  },
]

export default defineConfig({
  title: 'Ciaren',
  description:
    'Open-source, local-first platform for building Data Engineering and Machine Learning workflows. Describe a pipeline to the AI flow assistant or build it on a canvas, then export clean, portable pandas/polars Python. Plugin-first, no lock-in.',
  lang: 'en-US',
  base: docsBasePath,
  srcExclude: ['README.md', 'PUBLISHING.md', 'agent-runs/**'],

  head: [
    ['meta', { name: 'theme-color', content: '#7c3aed' }],
    ['link', { rel: 'icon', href: '/favicon.svg', type: 'image/svg+xml' }],
    ['link', { rel: 'alternate icon', href: '/favicon.ico' }],
    ['link', { rel: 'apple-touch-icon', href: '/apple-touch-icon-180.png' }],
    // Consent-gated Google Analytics: nothing loads and no cookies are set
    // until the visitor accepts the banner (theme/components/CookieConsent.vue).
    // A previous "granted" choice in localStorage re-enables it immediately on
    // return visits, before hydration.
    ...(gaMeasurementId
      ? [
          [
            'script',
            {},
            `;(function () {
  var id = ${JSON.stringify(gaMeasurementId)};
  window.__ciarenLoadAnalytics = function () {
    if (window.__ciarenAnalyticsLoaded) return;
    window.__ciarenAnalyticsLoaded = true;
    window.dataLayer = window.dataLayer || [];
    window.gtag = function () { window.dataLayer.push(arguments); };
    window.gtag('js', new Date());
    window.gtag('config', id, { anonymize_ip: true });
    var s = document.createElement('script');
    s.async = true;
    s.src = 'https://www.googletagmanager.com/gtag/js?id=' + encodeURIComponent(id);
    document.head.appendChild(s);
  };
  try {
    if (localStorage.getItem('ciaren-analytics-consent') === 'granted') {
      window.__ciarenLoadAnalytics();
    }
  } catch (e) { /* storage unavailable: stay opted out */ }
})();`,
          ],
        ]
      : []),
    // Open Graph — controls how links render on GitHub, Reddit, HN, Slack, etc.
    // Per-page title/description/url tags are added in transformHead below.
    ['meta', { property: 'og:type', content: 'website' }],
    ['meta', { property: 'og:locale', content: 'en' }],
    ['meta', { property: 'og:site_name', content: 'Ciaren' }],
    ['meta', { property: 'og:image', content: socialImage }],
    ['meta', { property: 'og:image:width', content: '1280' }],
    ['meta', { property: 'og:image:height', content: '640' }],
    ['meta', { property: 'og:image:alt', content: 'Ciaren: visual ETL and data pipelines that export clean pandas and Polars Python' }],
    // Twitter / X card
    ['meta', { name: 'twitter:card', content: 'summary_large_image' }],
    ['meta', { name: 'twitter:image', content: socialImage }],
  ],

  sitemap: {
    // Trailing slash: page paths resolve relative to the hostname URL, so
    // without it the /latest segment would be dropped.
    hostname: `${docsOrigin}/`,
  },

  // `title` is the rendered <title> (frontmatter title + template) and
  // `description` is the frontmatter description, falling back to the site one.
  transformHead({ page, title, description }) {
    const url = pageUrl(page)

    return [
      ['link', { rel: 'canonical', href: url }],
      ['meta', { property: 'og:url', content: url }],
      ['meta', { property: 'og:title', content: title }],
      ['meta', { property: 'og:description', content: description }],
      ['meta', { name: 'twitter:title', content: title }],
      ['meta', { name: 'twitter:description', content: description }],
    ]
  },

  lastUpdated: true,
  cleanUrls: true,

  // Internal dead links fail the build. Only local dev-server URLs from the
  // install/run instructions (localhost / 127.0.0.1) are exempt.
  ignoreDeadLinks: [/^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?(\/|$)/],

  markdown: {
    lineNumbers: true,
    math: false,
  },

  themeConfig: {
    logo: '/logo.svg',
    // Wordmark treatment (brand-assets/wordmark-*): purple C, text-color rest.
    // VitePress renders siteTitle with v-html; .ciaren-c is styled in custom.css.
    siteTitle: '<span class="ciaren-c">C</span>iaren',

    // Flat links only: the website keeps top-level links and drops dropdowns.
    // Machine learning and the FAQ live in the Guide sidebar.
    nav: [
      {
        text: 'Guide',
        link: '/guide/getting-started',
        activeMatch: '/(guide/(?!flow-assistant|external-agent)|faq)',
      },
      {
        text: 'AI Assistant',
        link: '/guide/flow-assistant-quick-start',
        activeMatch: '/guide/(flow-assistant|external-agent)',
      },
      {
        text: 'Nodes',
        link: '/transformations/overview',
        activeMatch: '/transformations/',
      },
      {
        text: 'Examples',
        link: '/examples/sales-analysis',
        activeMatch: '/examples/',
      },
      {
        text: 'Recipes',
        link: '/recipes/overview',
        activeMatch: '/recipes/',
      },
      {
        text: 'Plugins',
        link: '/plugins/overview',
        activeMatch: '/(plugins|specs|security)/',
      },
      {
        text: 'API',
        link: '/api/rest-api',
        activeMatch: '/api/',
      },
      // Root-relative nav links get prefixed with *this build's* `base`, so a
      // /v/0.1.0/ snapshot build would turn '/v/0.2.0/' into
      // '/v/0.1.0/v/0.2.0/'. Fully-qualified docsOrigin links sidestep that
      // and resolve the same way from every snapshot.
      ...(stableVersions.length > 0
        ? [
            {
              text: 'Versions',
              items: [
                { text: 'latest', link: `${docsOrigin}/` },
                ...[...stableVersions].reverse().map((v) => ({ text: v, link: `${docsOrigin}/v/${v}/` })),
              ],
            },
          ]
        : []),
    ],

    sidebar: {
      '/guide/': guideSidebar,

      '/transformations/': [
        {
          text: 'Reference',
          items: [{ text: 'All Transformations', link: '/transformations/overview' }],
        },
        {
          text: 'Input & Output',
          items: [
            { text: 'File input (CSV/Excel/Parquet)', link: '/transformations/file-input' },
            { text: 'File output (CSV/Excel/Parquet)', link: '/transformations/file-output' },
            { text: 'SQL input', link: '/transformations/sql-input' },
            { text: 'SQL output', link: '/transformations/sql-output' },
            { text: 'Storage input (S3/GCS/Azure)', link: '/transformations/storage-input' },
            { text: 'Storage output (S3/GCS/Azure)', link: '/transformations/storage-output' },
          ],
        },
        {
          text: 'Columns',
          items: [
            { text: 'Drop columns', link: '/transformations/drop-columns' },
            { text: 'Rename columns', link: '/transformations/rename-columns' },
            { text: 'Select columns', link: '/transformations/select-columns' },
            { text: 'Change types', link: '/transformations/cast-types' },
            { text: 'Combine columns', link: '/transformations/combine-columns' },
            { text: 'Coalesce columns', link: '/transformations/coalesce-columns' },
          ],
        },
        {
          text: 'Nulls',
          items: [
            { text: 'Drop nulls', link: '/transformations/drop-nulls' },
            { text: 'Fill nulls', link: '/transformations/fill-nulls' },
          ],
        },
        {
          text: 'Rows',
          items: [
            { text: 'Filter rows', link: '/transformations/filter-rows' },
            { text: 'Filter by expression', link: '/transformations/filter-expression' },
            { text: 'Sort rows', link: '/transformations/sort-rows' },
            { text: 'Limit rows', link: '/transformations/limit-rows' },
            { text: 'Sample rows', link: '/transformations/sample-rows' },
            { text: 'Remove duplicates', link: '/transformations/remove-duplicates' },
          ],
        },
        {
          text: 'Text',
          collapsed: true,
          items: [
            { text: 'Replace values', link: '/transformations/replace-values' },
            { text: 'String transform', link: '/transformations/string-transform' },
            { text: 'Split column', link: '/transformations/split-column' },
            { text: 'Map values', link: '/transformations/map-values' },
          ],
        },
        {
          text: 'Numeric',
          collapsed: true,
          items: [
            { text: 'Round numbers', link: '/transformations/round-numbers' },
            { text: 'Remove outliers', link: '/transformations/remove-outliers' },
            { text: 'Bin column', link: '/transformations/bin-column' },
          ],
        },
        {
          text: 'Reshape & combine',
          collapsed: true,
          items: [
            { text: 'Calculated column', link: '/transformations/calculated-column' },
            { text: 'Group by + aggregate', link: '/transformations/group-by-aggregate' },
            { text: 'Join', link: '/transformations/join' },
            { text: 'Union / Concat', link: '/transformations/union-concat' },
            { text: 'Pivot', link: '/transformations/pivot' },
            { text: 'Unpivot', link: '/transformations/unpivot' },
            { text: 'Extract date parts', link: '/transformations/extract-date-parts' },
            { text: 'Parse dates', link: '/transformations/parse-dates' },
            { text: 'Split to rows', link: '/transformations/split-to-rows' },
          ],
        },
        {
          text: 'Analytics',
          collapsed: true,
          items: [
            { text: 'Window function', link: '/transformations/window-function' },
            { text: 'Conditional column', link: '/transformations/conditional-column' },
            { text: 'Rolling aggregate', link: '/transformations/rolling-aggregate' },
            { text: 'Row difference', link: '/transformations/row-difference' },
            { text: 'Date difference', link: '/transformations/date-difference' },
          ],
        },
        {
          text: 'Data Quality',
          collapsed: true,
          items: [
            { text: 'Assert not null', link: '/transformations/assert-not-null' },
            { text: 'Assert unique', link: '/transformations/assert-unique' },
            { text: 'Assert value range', link: '/transformations/assert-value-range' },
            { text: 'Assert expression', link: '/transformations/assert-expression' },
            { text: 'Assert row count', link: '/transformations/assert-row-count' },
            { text: 'Assert values in set', link: '/transformations/assert-values-in-set' },
          ],
        },
        {
          text: 'Charts',
          collapsed: true,
          items: [
            { text: 'Chart nodes', link: '/transformations/charts' },
          ],
        },
        {
          text: 'Advanced',
          collapsed: true,
          items: [
            { text: 'Python transform', link: '/transformations/python-transform' },
          ],
        },
        {
          text: 'Machine Learning',
          collapsed: true,
          items: [
            { text: 'ML nodes', link: '/transformations/machine-learning' },
            { text: 'Train / Test Split', link: '/transformations/train-test-split' },
            { text: 'Scale Features', link: '/transformations/scale-features' },
            { text: 'Encode Categories', link: '/transformations/encode-categories' },
            { text: 'Select Features', link: '/transformations/select-features' },
            { text: 'Reduce Dimensions', link: '/transformations/reduce-dimensions' },
            { text: 'Classifier Model', link: '/transformations/classifier-model' },
            { text: 'Regressor Model', link: '/transformations/regressor-model' },
            { text: 'Cross-Validate', link: '/transformations/cross-validate' },
            { text: 'Train Classifier', link: '/transformations/train-classifier' },
            { text: 'Train Regressor', link: '/transformations/train-regressor' },
            { text: 'Train Clustering', link: '/transformations/train-clustering' },
            { text: 'Train Forecaster', link: '/transformations/train-forecaster' },
            { text: 'Train Dim. Reduction', link: '/transformations/train-dim-reduction' },
            { text: 'Predict', link: '/transformations/predict' },
            { text: 'Evaluate', link: '/transformations/evaluate' },
            { text: 'Feature Importance', link: '/transformations/feature-importance' },
          ],
        },
      ],

      '/examples/': [
        {
          text: 'Data Engineering',
          items: [
            { text: 'Sales Analysis', link: '/examples/sales-analysis' },
            { text: 'Customer Segmentation', link: '/examples/customer-segmentation' },
            { text: 'Time Series', link: '/examples/time-series' },
            { text: 'Data Quality Checks', link: '/examples/data-quality' },
            { text: 'DuckDB Analytics', link: '/examples/duckdb-analytics' },
          ],
        },
        {
          text: 'Machine Learning',
          items: [
            { text: 'Customer Churn Classification', link: '/examples/ml-classification' },
            { text: 'Feature Engineering', link: '/examples/feature-engineering' },
          ],
        },
      ],

      '/recipes/': [
        {
          text: 'Recipes',
          items: [
            { text: 'Overview', link: '/recipes/overview' },
            { text: 'Convert Excel to Parquet', link: '/recipes/convert-excel-to-parquet' },
            { text: 'Remove Duplicate Rows', link: '/recipes/remove-duplicate-rows' },
            { text: 'Fill Missing Values', link: '/recipes/fill-missing-values' },
            { text: 'Clean Messy Text', link: '/recipes/clean-messy-text' },
            { text: 'Combine Fallback Values', link: '/recipes/coalesce-fallback-values' },
            { text: 'Filter Paid Orders', link: '/recipes/filter-paid-orders' },
            { text: 'Split a Column', link: '/recipes/split-a-column' },
            { text: 'One Row per Tag', link: '/recipes/one-row-per-tag' },
            { text: 'Pivot a Table', link: '/recipes/pivot-a-table' },
          ],
        },
      ],

      '/api/': [
        {
          text: 'API Reference',
          items: [
            { text: 'Overview', link: '/api/rest-api' },
          ],
        },
        {
          text: 'Resources',
          items: [
            { text: 'Projects', link: '/api/projects' },
            { text: 'Datasets', link: '/api/datasets' },
            { text: 'Flows', link: '/api/flows' },
            { text: 'Runs', link: '/api/runs' },
            { text: 'Transformations', link: '/api/transformations' },
            { text: 'Catalog & Plugins', link: '/api/catalog' },
            { text: 'Schedules', link: '/api/schedules' },
            { text: 'Connections', link: '/api/connections' },
            { text: 'Settings', link: '/api/settings' },
          ],
        },
      ],

      '/plugins/': extendingSidebar,
      '/specs/': extendingSidebar,
      '/security/': extendingSidebar,
    },

    socialLinks: [
      { icon: 'github', link: 'https://github.com/ciaren-labs/Ciaren' },
    ],

    search: {
      provider: 'local',
    },

    editLink: {
      pattern: 'https://github.com/ciaren-labs/Ciaren/edit/main/docs/:path',
      text: 'Edit this page on GitHub',
    },

    footer: {
      message:
        '<a href="https://github.com/ciaren-labs/Ciaren" target="_blank" rel="noreferrer">GitHub</a> · ' +
        '<a href="https://github.com/ciaren-labs/Ciaren/discussions" target="_blank" rel="noreferrer">Discussions</a> · ' +
        '<a href="https://github.com/ciaren-labs/Ciaren/issues" target="_blank" rel="noreferrer">Issues</a> · ' +
        '<a href="https://github.com/ciaren-labs/Ciaren/blob/main/CONTRIBUTING.md" target="_blank" rel="noreferrer">Contributing</a> · ' +
        // Fully-qualified docsOrigin links so legal pages resolve correctly
        // from versioned snapshot builds too (see the Versions nav comment).
        `<a href="${docsOrigin}/legal/terms">Terms of Use</a> · ` +
        `<a href="${docsOrigin}/legal/privacy">Privacy</a><br>` +
        'Released under the <a href="https://github.com/ciaren-labs/Ciaren/blob/main/LICENSE" target="_blank" rel="noreferrer">AGPL-3.0 license</a> ' +
        '(public Plugin API under <a href="https://github.com/ciaren-labs/Ciaren/blob/main/LICENSES/Apache-2.0.txt" target="_blank" rel="noreferrer">Apache-2.0</a>). ' +
        'No warranty: provided “as is”. Created by ' +
        '<a href="https://www.rodrigo-arenas.com/" target="_blank" rel="noreferrer">Rodrigo Arenas</a> ' +
        '(<a href="https://github.com/rodrigo-arenas" target="_blank" rel="noreferrer">GitHub</a>).',
      copyright:
        'Copyright © 2026 <a href="https://www.rodrigo-arenas.com/" target="_blank" rel="noreferrer">Rodrigo Arenas</a>',
    },
  },
})

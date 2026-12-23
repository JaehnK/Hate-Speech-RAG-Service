// After `vite build`: write dist/_pages/<route>.html for each indexable route with its own
// title, description, canonical and Open Graph tags; nginx serves them before the SPA fallback.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import ts from "typescript";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const source = readFileSync(join(root, "src/seo.ts"), "utf8");
const js = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const { LLMS_TXT, ROUTES, SITE_ORIGIN } = await import(`data:text/javascript;base64,${Buffer.from(js).toString("base64")}`);

const dist = join(root, "dist");
const template = readFileSync(join(dist, "index.html"), "utf8");
const escape = (value) => value.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");

function page(path, { title, description, body, jsonLd }) {
  const url = `${SITE_ORIGIN}${path}`;
  const swaps = [
    [/<title>[^<]*<\/title>/, `<title>${escape(title)}</title>`],
    [/(<meta name="description" content=")[^"]*/, `$1${escape(description)}`],
    [/(<link rel="canonical" href=")[^"]*/, `$1${url}`],
    [/(<meta property="og:url" content=")[^"]*/, `$1${url}`],
    [/(<meta property="og:title" content=")[^"]*/, `$1${escape(title)}`],
    [/(<meta property="og:description" content=")[^"]*/, `$1${escape(description)}`],
    [/(<meta name="twitter:title" content=")[^"]*/, `$1${escape(title)}`],
    [/(<meta name="twitter:description" content=")[^"]*/, `$1${escape(description)}`],
    // Text for crawlers that skip JavaScript; React replaces #root's content when it starts.
    [/<div id="root"><\/div>/, `<div id="root">${body ? `<main class="hs-prerender">${body}</main>` : ""}</div>`],
  ];
  if (jsonLd) {
    // A data block, not a script: the CSP's script-src does not apply to it.
    const data = JSON.stringify({ "@context": "https://schema.org", ...jsonLd }).replace(/</g, "\\u003c");
    swaps.push([/<\/head>/, `<script type="application/ld+json">${data}</script></head>`]);
  }
  return swaps.reduce((html, [pattern, value]) => {
    if (!pattern.test(html)) throw new Error(`index.html has no match for ${pattern}`);
    return html.replace(pattern, value);
  }, template);
}

// index.html is the fallback for every route, so it keeps the home metadata but no page text.
writeFileSync(join(dist, "index.html"), page("/", { ...ROUTES["/"], body: undefined, jsonLd: undefined }));
for (const [path, meta] of Object.entries(ROUTES)) {
  const file = join(dist, "_pages", path === "/" ? "index.html" : `${path}.html`);
  mkdirSync(dirname(file), { recursive: true });
  writeFileSync(file, page(path, meta));
}

const today = new Date().toISOString().slice(0, 10);
const urls = Object.keys(ROUTES).map((path) => `  <url><loc>${SITE_ORIGIN}${path}</loc><lastmod>${today}</lastmod></url>`).join("\n");
writeFileSync(join(dist, "sitemap.xml"), `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls}\n</urlset>\n`);
writeFileSync(join(dist, "robots.txt"), `User-agent: *\nDisallow: /api/\nDisallow: /history\nDisallow: /settings\nDisallow: /jobs/\nDisallow: /auth/\n\nSitemap: ${SITE_ORIGIN}/sitemap.xml\n`);
writeFileSync(join(dist, "llms.txt"), LLMS_TXT);
console.log(`seo: ${Object.keys(ROUTES).length} routes, sitemap.xml, robots.txt, llms.txt`);

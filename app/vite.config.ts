import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

const REACT_PACKAGES = new Set(["react", "react-dom", "scheduler"]);
const MARKDOWN_EXACT_PACKAGES = new Set([
  "react-markdown",
  "unified",
  "vfile",
  "vfile-message",
  "lowlight",
  "highlight.js",
  "@ungap/structured-clone",
  "debug",
  "ms",
  "bail",
  "ccount",
  "character-entities",
  "character-entities-html4",
  "character-entities-legacy",
  "character-reference-invalid",
  "comma-separated-tokens",
  "decode-named-character-reference",
  "dequal",
  "devlop",
  "escape-string-regexp",
  "estree-util-is-identifier-name",
  "extend",
  "html-url-attributes",
  "inline-style-parser",
  "is-alphabetical",
  "is-alphanumerical",
  "is-decimal",
  "is-hexadecimal",
  "is-plain-obj",
  "longest-streak",
  "markdown-table",
  "parse-entities",
  "property-information",
  "space-separated-tokens",
  "stringify-entities",
  "style-to-object",
  "trim-lines",
  "trough",
  "zwitch",
]);
const MARKDOWN_PREFIXES = ["remark-", "rehype-", "mdast-", "hast-", "micromark", "unist-"];

function getNodeModulePackage(id: string): string | null {
  const cleanId = id.split("?", 1)[0].replace(/\\/g, "/");
  const idx = cleanId.lastIndexOf("/node_modules/");
  if (idx === -1) return null;
  const parts = cleanId.slice(idx + "/node_modules/".length).split("/");
  if (!parts[0]) return null;
  return parts[0].startsWith("@") && parts[1] ? `${parts[0]}/${parts[1]}` : parts[0];
}

function manualChunks(id: string): string | undefined {
  const pkg = getNodeModulePackage(id);
  if (!pkg) return undefined;
  if (REACT_PACKAGES.has(pkg)) return "react-vendor";
  if (
    MARKDOWN_EXACT_PACKAGES.has(pkg) ||
    MARKDOWN_PREFIXES.some((prefix) => pkg.startsWith(prefix))
  ) {
    return "markdown";
  }
  return undefined;
}

export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: "./",
  build: {
    rollupOptions: {
      output: {
        manualChunks,
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:4010",
        changeOrigin: true,
      },
    },
  },
});

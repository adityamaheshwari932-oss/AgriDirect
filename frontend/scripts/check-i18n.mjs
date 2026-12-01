import fs from "node:fs";
import path from "node:path";

const localesRoot = path.resolve(process.cwd(), "src", "i18n", "locales");
const srcRoot = path.resolve(process.cwd(), "src");

function flatten(obj, prefix = "") {
  const out = {};
  for (const [k, v] of Object.entries(obj)) {
    const nk = prefix ? `${prefix}.${k}` : k;
    if (v && typeof v === "object") {
      Object.assign(out, flatten(v, nk));
    } else {
      out[nk] = String(v);
    }
  }
  return out;
}

function walkFiles(dir) {
  const files = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (["i18n", "__tests__", "e2e", "test"].includes(entry.name)) continue;
      files.push(...walkFiles(full));
    } else if (
      (entry.name.endsWith(".ts") || entry.name.endsWith(".tsx")) &&
      !entry.name.includes(".test.")
    ) {
      files.push(full);
    }
  }
  return files;
}

const enDir = path.join(localesRoot, "en");
const enFlat = {};
for (const file of fs.readdirSync(enDir)) {
  if (!file.endsWith(".json")) continue;
  const ns = file.replace(/\.json$/, "");
  enFlat[ns] = flatten(JSON.parse(fs.readFileSync(path.join(enDir, file), "utf8")));
}

const tCallRegex = /\bt\(\s*(["'])([^"']+?)\1/g;
const nsRegex = /useTranslation\(\s*(?:\[([^\]]+)\]|["']([^"']+)["'])/;

const missing = [];
for (const filePath of walkFiles(srcRoot)) {
  const content = fs.readFileSync(filePath, "utf8");
  const nsMatch = nsRegex.exec(content);
  let defaultNs = "common";
  if (nsMatch) {
    if (nsMatch[2]) defaultNs = nsMatch[2];
    else if (nsMatch[1]) {
      const firstNs = /["']([^"']+)["']/.exec(nsMatch[1]);
      if (firstNs) defaultNs = firstNs[1];
    }
  }

  let match;
  while ((match = tCallRegex.exec(content)) !== null) {
    const rawKey = match[2];
    if (rawKey.includes("${") || rawKey.endsWith(".")) continue;
    const [ns, key] = rawKey.includes(":")
      ? rawKey.split(":", 2)
      : [defaultNs, rawKey];
    if (!enFlat[ns] || !(key in enFlat[ns])) {
      missing.push(`${path.relative(srcRoot, filePath)} -> ${ns}:${key}`);
    }
  }
}

if (missing.length > 0) {
  console.error(`Found ${missing.length} missing translation keys in English locale files:`);
  for (const item of missing.slice(0, 25)) {
    console.error(`  - ${item}`);
  }
  process.exit(1);
}

console.log(`i18n key check passed: 0 missing keys across ${Object.keys(enFlat).length} namespaces.`);

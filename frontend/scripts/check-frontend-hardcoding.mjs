import fs from "node:fs";
import path from "node:path";

const SRC_DIR = path.resolve(process.cwd(), "src");
const EXCLUDED_FILES = new Set([
  path.normalize("src/lib/config.ts"),
  path.normalize("src/components/MarkdownText.tsx"),
]);

const HARDCODE_RULES = [
  { name: "BARE_URL_LITERAL", regex: /["'`]https?:\/\/[^"'`\s]+["'`]/ },
  { name: "HARDCODED_GROQ_MODEL", regex: /llama-3\.3-70b|llama-3\.1|mixtral/i },
  { name: "HARDCODED_GEMINI_MODEL", regex: /gemini-2\.5-flash|gemini-embedding-001/i },
  { name: "SECRET_PREFIX", regex: /\b(?:gsk_[A-Za-z0-9_-]{12,}|tvly-[A-Za-z0-9_-]{12,}|AIza[A-Za-z0-9_-]{20,})\b/ },
];

function walkSrc(dir) {
  const out = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === "test") continue;
      out.push(...walkSrc(full));
    } else if (entry.isFile() && /\.(ts|tsx)$/.test(entry.name)) {
      out.push(full);
    }
  }
  return out;
}

const files = walkSrc(SRC_DIR);
const violations = [];

for (const file of files) {
  const rel = path.normalize(path.relative(process.cwd(), file));
  if (EXCLUDED_FILES.has(rel)) continue;
  const lines = fs.readFileSync(file, "utf8").split(/\r?\n/);
  lines.forEach((line, idx) => {
    if (line.includes("rule0-allow:")) return;
    for (const rule of HARDCODE_RULES) {
      if (rule.regex.test(line)) {
        violations.push(`${rel}:${idx + 1}: ${rule.name}`);
      }
    }
  });
}

if (violations.length > 0) {
  console.error("Frontend Rule-0 hardcoding violations detected:");
  for (const v of violations) {
    console.error(`  - ${v}`);
  }
  process.exit(1);
}

console.log(`Frontend Rule-0 hardcoding check passed across ${files.length} source files.`);

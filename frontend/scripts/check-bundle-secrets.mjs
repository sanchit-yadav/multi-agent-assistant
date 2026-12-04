import fs from "node:fs";
import path from "node:path";

const STATIC_DIR = path.resolve(process.cwd(), ".next", "static");

const FORBIDDEN_PATTERNS = [
  { name: "SUPABASE_SERVICE_ROLE_KEY", regex: /SUPABASE_SERVICE_ROLE_KEY/ },
  { name: "SUPABASE_JWT_SECRET", regex: /SUPABASE_JWT_SECRET/ },
  { name: "SERVICE_ROLE_CLAIM", regex: /"role"\s*:\s*"service_role"/ },
  { name: "APP_SECRET_KEY", regex: /APP_SECRET_KEY/ },
  { name: "GROQ_API_KEY", regex: /GROQ_API_KEY/ },
  { name: "GEMINI_API_KEY", regex: /GEMINI_API_KEY/ },
  { name: "TAVILY_API_KEY", regex: /TAVILY_API_KEY/ },
  { name: "DATABASE_URL", regex: /DATABASE_URL/ },
  { name: "REDIS_PASSWORD", regex: /REDIS_PASSWORD/ },
  { name: "QDRANT_API_KEY", regex: /QDRANT_API_KEY/ },
  { name: "TURNSTILE_SECRET_KEY", regex: /TURNSTILE_SECRET_KEY/ },
  { name: "API_INTERNAL_URL", regex: /API_INTERNAL_URL/ },
  { name: "GROQ_KEY_LITERAL", regex: /\bgsk_[A-Za-z0-9_-]{12,}/ },
  { name: "TAVILY_KEY_LITERAL", regex: /\btvly-[A-Za-z0-9_-]{12,}/ },
  { name: "GEMINI_KEY_LITERAL", regex: /\bAIza[A-Za-z0-9_-]{20,}/ },
  { name: "DB_DSN_LITERAL", regex: /\b(?:postgresql\+asyncpg|postgres|rediss?):\/\/[^\s"'`]+/ },
];

function walkFiles(dir) {
  if (!fs.existsSync(dir)) return [];
  const results = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...walkFiles(full));
    } else if (entry.isFile() && /\.(js|mjs|css|map|txt|json)$/.test(entry.name)) {
      results.push(full);
    }
  }
  return results;
}

if (!fs.existsSync(STATIC_DIR)) {
  console.error(`Built bundle directory not found at ${STATIC_DIR}. Run "npm run build" first.`);
  process.exit(1);
}

const files = walkFiles(STATIC_DIR);
const findings = [];

for (const file of files) {
  const content = fs.readFileSync(file, "utf8");
  for (const rule of FORBIDDEN_PATTERNS) {
    if (rule.regex.test(content)) {
      findings.push(`${path.relative(process.cwd(), file)}: matched forbidden secret pattern "${rule.name}"`);
    }
  }
}

if (findings.length > 0) {
  console.error("Bundle secret check FAILED! Forbidden secrets or server-only env names found in client bundle:");
  for (const f of findings) {
    console.error(`  - ${f}`);
  }
  process.exit(1);
}

console.log(`Bundle secret check passed across ${files.length} built static files (0 secrets leaked).`);

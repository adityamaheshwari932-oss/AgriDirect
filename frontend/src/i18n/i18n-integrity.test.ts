import { describe, it, expect, beforeEach, afterEach } from "vitest";
import i18n, {
  NAMESPACES,
  resources,
  setLanguage,
  SUPPORTED_LANGUAGES,
  getInitialLanguage,
} from "./index";
import auditStatus from "./localization-audit-status.json";

const EXPECTED_SCRIPT: Record<string, string> = {
  en: "Latn",
  hi: "Deva",
  mr: "Deva",
  sa: "Deva",
  ne: "Deva",
  kok: "Deva",
  mai: "Deva",
  doi: "Deva",
  brx: "Deva",
  bn: "Beng",
  as: "Beng",
  gu: "Gujr",
  pa: "Guru",
  or: "Orya",
  ta: "Taml",
  te: "Telu",
  kn: "Knda",
  ml: "Mlym",
  mni: "Mtei",
  sat: "Olck",
  sd: "Arab",
  ur: "Arab",
  ks: "Arab",
};

function flattenStrings(obj: unknown, prefix = ""): Record<string, string> {
  const result: Record<string, string> = {};
  if (!obj || typeof obj !== "object") {
    return result;
  }
  for (const [key, value] of Object.entries(obj as Record<string, unknown>)) {
    const nextKey = prefix ? `${prefix}.${key}` : key;
    if (value && typeof value === "object") {
      Object.assign(result, flattenStrings(value, nextKey));
    } else {
      result[nextKey] = String(value ?? "");
    }
  }
  return result;
}

function extractPlaceholders(text: string): string[] {
  const matches = text.match(/\{\{(\w+)\}\}/g) || [];
  return [...new Set(matches)].sort();
}

function detectDisallowedNonLatinScripts(text: string, expectedScript: string): string[] {
  const found = new Set<string>();
  for (const ch of text) {
    const cp = ch.codePointAt(0) ?? 0;
    let sc = "Other";
    if (cp >= 0x0900 && cp <= 0x097f) sc = "Deva";
    else if (cp >= 0x0980 && cp <= 0x09ff) sc = "Beng";
    else if (cp >= 0x0a00 && cp <= 0x0a7f) sc = "Guru";
    else if (cp >= 0x0a80 && cp <= 0x0aff) sc = "Gujr";
    else if (cp >= 0x0b00 && cp <= 0x0b7f) sc = "Orya";
    else if (cp >= 0x0b80 && cp <= 0x0bff) sc = "Taml";
    else if (cp >= 0x0c00 && cp <= 0x0c7f) sc = "Telu";
    else if (cp >= 0x0c80 && cp <= 0x0cff) sc = "Knda";
    else if (cp >= 0x0d00 && cp <= 0x0d7f) sc = "Mlym";
    else if (
      (cp >= 0x0600 && cp <= 0x06ff) ||
      (cp >= 0x0750 && cp <= 0x077f) ||
      (cp >= 0x08a0 && cp <= 0x08ff)
    ) {
      sc = "Arab";
    } else if (cp >= 0xabc0 && cp <= 0xabff) sc = "Mtei";
    else if (cp >= 0x1c50 && cp <= 0x1c7f) sc = "Olck";

    if (sc !== "Other" && sc !== expectedScript) {
      found.add(sc);
    }
  }
  return [...found];
}

describe("I18N-001 Resource Parity, Script Integrity & Persistence", () => {
  beforeEach(async () => {
    localStorage.clear();
    await setLanguage("en");
  });

  afterEach(async () => {
    await setLanguage("en");
  });

  it("maintains full 21-namespace key parity, placeholder parity, and non-empty values across all 23 locales", () => {
    const enBundle = resources.en as Record<string, unknown>;
    let totalEnKeys = 0;

    for (const ns of NAMESPACES) {
      const enFlat = flattenStrings(enBundle[ns]);
      const enKeys = Object.keys(enFlat);
      expect(enKeys.length).toBeGreaterThan(0);
      totalEnKeys += enKeys.length;

      for (const langConfig of SUPPORTED_LANGUAGES) {
        if (langConfig.code === "en") continue;
        const langBundle = resources[langConfig.code] as Record<string, unknown>;
        const langFlat = flattenStrings(langBundle[ns]);

        expect(Object.keys(langFlat)).toEqual(enKeys);

        for (const key of enKeys) {
          const val = langFlat[key];
          expect(val.trim().length, `${langConfig.code}/${ns}:${key} must be non-empty`).toBeGreaterThan(0);
          expect(
            extractPlaceholders(val),
            `${langConfig.code}/${ns}:${key} placeholder mismatch`
          ).toEqual(extractPlaceholders(enFlat[key]));
        }
      }
    }

    expect(totalEnKeys).toBe(auditStatus.english_total_keys);
  });

  it("contains zero cross-script contamination across all 22 Indian locales", () => {
    for (const langConfig of SUPPORTED_LANGUAGES) {
      const code = langConfig.code;
      const expected = EXPECTED_SCRIPT[code];
      expect(expected).toBeDefined();

      const bundle = resources[code] as Record<string, unknown>;
      for (const ns of NAMESPACES) {
        const flat = flattenStrings(bundle[ns]);
        for (const [key, val] of Object.entries(flat)) {
          // Intentional multilingual prompt in language_selector labels ("... / भाषा")
          if (ns === "common" && key.startsWith("language_selector.")) {
            continue;
          }
          const disallowed = detectDisallowedNonLatinScripts(val, expected);
          expect(
            disallowed,
            `${code}/${ns}:${key} contains unexpected scripts ${disallowed.join(",")} in "${val}"`
          ).toEqual([]);
        }
      }
    }
  });

  it("explicitly tracks incomplete/fallback locales requiring human linguistic review", () => {
    expect(auditStatus.english_namespaces).toBe(21);
    expect(auditStatus.ui_keys_newly_added_to_english).toBeGreaterThan(1000);
    const locales = auditStatus.locales as Record<
      string,
      { requires_human_linguistic_review: boolean; english_fallback_pending_translation: number }
    >;

    for (const langConfig of SUPPORTED_LANGUAGES) {
      if (langConfig.code === "en") continue;
      const entry = locales[langConfig.code];
      expect(entry).toBeDefined();
      expect(entry.requires_human_linguistic_review).toBe(true);
      expect(entry.english_fallback_pending_translation).toBeGreaterThan(0);
    }
  });

  it("resolves nested messaging and dynamic offer keys cleanly and persists RTL selection", async () => {
    expect(i18n.t("messaging:general_inquiry")).toBe("General Inquiry");
    expect(i18n.t("offers:empty_filtered_title", { status: "pending" })).toBe(
      "No pending offers found"
    );

    await setLanguage("ur");
    expect(getInitialLanguage()).toBe("ur");
    expect(document.documentElement.dir).toBe("rtl");
    expect(i18n.t("common:actions.submit")).toBeTruthy();
  });
});

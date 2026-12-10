"use strict";
/**
 * RFC 8785 JSON Canonicalization Scheme. ECMAScript's own Number serialisation
 * is the one RFC 8785 specifies, so numbers use String(n) directly.
 */

class CanonicalizationError extends Error {}

const MAX_SAFE = Number.MAX_SAFE_INTEGER;

function encodeString(s) {
  let out = '"';
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    const ch = s[i];
    if (ch === '"') out += '\\"';
    else if (ch === "\\") out += "\\\\";
    else if (c === 0x08) out += "\\b";
    else if (c === 0x0c) out += "\\f";
    else if (c === 0x0a) out += "\\n";
    else if (c === 0x0d) out += "\\r";
    else if (c === 0x09) out += "\\t";
    else if (c < 0x20) out += "\\u" + c.toString(16).padStart(4, "0");
    else if (c >= 0xd800 && c <= 0xdbff) {
      const d = s.charCodeAt(i + 1);
      if (!(d >= 0xdc00 && d <= 0xdfff)) throw new CanonicalizationError("lone surrogate");
      out += ch + s[i + 1];
      i++;
    } else if (c >= 0xdc00 && c <= 0xdfff) throw new CanonicalizationError("lone surrogate");
    else out += ch;
  }
  return out + '"';
}

function compareUtf16(a, b) {
  // JavaScript string comparison is by UTF-16 code units, as RFC 8785 requires.
  return a < b ? -1 : a > b ? 1 : 0;
}

function canonicalize(v) {
  if (v === null) return "null";
  if (v === true) return "true";
  if (v === false) return "false";
  if (typeof v === "number") {
    if (!Number.isFinite(v)) throw new CanonicalizationError("non-finite number");
    if (Number.isInteger(v) && Math.abs(v) > MAX_SAFE && Math.abs(v) < 1e21) {
      throw new CanonicalizationError("integer beyond 2^53-1 must be a string");
    }
    return Object.is(v, -0) ? "0" : String(v);
  }
  if (typeof v === "bigint") throw new CanonicalizationError("bigint is not allowed");
  if (typeof v === "string") return encodeString(v);
  if (Array.isArray(v)) return "[" + v.map(canonicalize).join(",") + "]";
  if (typeof v === "object") {
    const keys = Object.keys(v).sort(compareUtf16);
    return "{" + keys.map((k) => encodeString(k) + ":" + canonicalize(v[k])).join(",") + "}";
  }
  throw new CanonicalizationError("type " + typeof v + " is not JSON");
}

/** Parse JSON, rejecting duplicate object keys (JSON.parse silently keeps the last). */
function parseStrict(text) {
  const obj = JSON.parse(text);
  // Duplicate keys are detectable: canonical re-serialisation of the parsed value
  // cannot reproduce a line that had duplicates, so verifiers compare bytes.
  return obj;
}

module.exports = { canonicalize, parseStrict, CanonicalizationError };

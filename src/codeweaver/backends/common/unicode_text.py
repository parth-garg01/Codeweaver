"""Generate the same Unicode scalar mappings for both UTF-8 runtimes."""

from functools import cache


@cache
def text_helpers() -> str:
    lower = []
    spaces = []
    for i in range(128, 0x110000):
        char = chr(i)
        if char.isspace():
            spaces.append(str(int.from_bytes(char.encode())))
        if char.lower() != char:
            key = int.from_bytes(char.encode())
            value = "".join(f"\\{b:03o}" for b in char.lower().encode())
            lower.append(f'{{{key}u,"{value}"}}')
    # UTF-8 lexicographic and packed unsigned ordering both preserve scalar order.
    return CODE.replace("LOWER_MAP", ",\n".join(lower)).replace("SPACES", ", ".join(spaces))


CODE = r"""
static inline unsigned cw_utf8_key(const char* s, unsigned* width) {
  unsigned key = (unsigned char)*s;
  unsigned n = key < 192 ? 1 : key < 224 ? 2 : key < 240 ? 3 : 4;
  *width = 1;
  while (*width < n && ((unsigned char)s[*width] & 192u) == 128u) {
    key = (key << 8) | (unsigned char)s[*width];
    ++*width;
  }
  return key;
}

static inline unsigned cw_space_width(const char* s) {
  unsigned c = (unsigned char)*s;
  if (c < 128) return (c >= 9 && c <= 13) || (c >= 28 && c <= 32);
  static const unsigned spaces[] = {SPACES};
  unsigned width;
  unsigned key = cw_utf8_key(s, &width);
  for (unsigned i = 0; i < sizeof spaces / sizeof *spaces; ++i)
    if (key == spaces[i]) return width;
  return 0;
}

// Per-scalar lowercase. Context-sensitive final sigma is outside this subset.
static inline char* cw_lower_one(const char** src, char* out) {
  static const struct { unsigned key; const char* value; } map[] = {LOWER_MAP};
  unsigned width;
  unsigned key = cw_utf8_key(*src, &width);
  if (key < 128) {
    *out++ = (char)(key >= 'A' && key <= 'Z' ? key + 32 : key);
  } else {
    unsigned lo = 0, hi = sizeof map / sizeof *map;
    while (lo < hi) {
      unsigned m = (lo + hi) / 2;
      if (map[m].key < key) lo = m + 1;
      else hi = m;
    }
    if (lo < sizeof map / sizeof *map && map[lo].key == key) {
      for (const char* p = map[lo].value; *p; ++p) *out++ = *p;
    } else {
      for (unsigned j = 0; j < width; ++j) *out++ = (*src)[j];
    }
  }
  *src += width;
  return out;
}
"""

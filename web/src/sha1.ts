// SHA-1 and HMAC-SHA1 for the web login file (api.ts, setWebLogin). The
// board serves plain HTTP, where browsers don't offer crypto.subtle.

function sha1(data: Uint8Array): Uint8Array {
  const len = data.length;
  const blocks = ((len + 8) >> 6) + 1;
  const w = new Uint32Array(blocks * 16);
  for (let i = 0; i < len; i++) w[i >> 2] |= data[i] << (24 - (i & 3) * 8);
  w[len >> 2] |= 0x80 << (24 - (len & 3) * 8);
  w[blocks * 16 - 1] = len * 8;
  let [a, b, c, d, e] = [0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476, 0xc3d2e1f0];
  const x = new Uint32Array(80);
  const rol = (v: number, n: number) => (v << n) | (v >>> (32 - n));
  for (let blk = 0; blk < blocks * 16; blk += 16) {
    for (let t = 0; t < 80; t++) x[t] = t < 16 ? w[blk + t] : rol(x[t - 3] ^ x[t - 8] ^ x[t - 14] ^ x[t - 16], 1);
    let [aa, bb, cc, dd, ee] = [a, b, c, d, e];
    for (let t = 0; t < 80; t++) {
      const f =
        t < 20 ? ((bb & cc) | (~bb & dd)) + 0x5a827999
        : t < 40 ? (bb ^ cc ^ dd) + 0x6ed9eba1
        : t < 60 ? ((bb & cc) | (bb & dd) | (cc & dd)) + 0x8f1bbcdc
        : (bb ^ cc ^ dd) + 0xca62c1d6;
      const tmp = (rol(aa, 5) + f + ee + x[t]) | 0;
      [ee, dd, cc, bb, aa] = [dd, cc, rol(bb, 30), aa, tmp];
    }
    [a, b, c, d, e] = [(a + aa) | 0, (b + bb) | 0, (c + cc) | 0, (d + dd) | 0, (e + ee) | 0];
  }
  const out = new Uint8Array(20);
  [a, b, c, d, e].forEach((v, i) => new DataView(out.buffer).setUint32(i * 4, v));
  return out;
}

/** HMAC-SHA1 (RFC 2104), as the ESP's ROM hmac_sha1 computes it. */
export function hmacSha1(key: Uint8Array, msg: Uint8Array): Uint8Array {
  if (key.length > 64) key = sha1(key);
  const pad = (v: number) => Uint8Array.from({ length: 64 }, (_, i) => (key[i] ?? 0) ^ v);
  const inner = sha1(new Uint8Array([...pad(0x36), ...msg]));
  return sha1(new Uint8Array([...pad(0x5c), ...inner]));
}

export const hex = (b: Uint8Array) => Array.from(b, (v) => v.toString(16).padStart(2, '0')).join('');

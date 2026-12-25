/** Puts files in one .zip, unpacked inside, because sound is already packed as FLAC. */
const TABLE = Uint32Array.from({ length: 256 }, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1; return n >>> 0 })
const crc = (b: Uint8Array) => { let c = ~0; for (const x of b) c = TABLE[(c ^ x) & 255] ^ (c >>> 8); return ~c >>> 0 }

export function zip(files: { name: string; data: Uint8Array<ArrayBuffer> }[]): Blob {
  const parts: Uint8Array<ArrayBuffer>[] = [], list: Uint8Array<ArrayBuffer>[] = []
  let at = 0, listed = 0
  const row = (start: number[], rest: number[], name: Uint8Array) => {     // 2-byte and 4-byte numbers, then the name
    const out = new Uint8Array(4 + start.length * 2 + 12 + rest.length * 2 + name.length), v = new DataView(out.buffer)
    return { out, v }
  }
  for (const f of files) {
    const name = new TextEncoder().encode(f.name), sum = crc(f.data), n = f.data.length
    const head = row([20, 0x800, 0, 0, 0x21], [name.length, 0], name), entry = row([20, 20, 0x800, 0, 0, 0x21], [name.length, 0, 0, 0, 0, 0, 0, 0, 0], name)
    const fill = ({ out, v }: ReturnType<typeof row>, mark: number, start: number[], rest: number[]) => {
      v.setUint32(0, mark, true); let i = 4
      for (const x of start) { v.setUint16(i, x, true); i += 2 }
      for (const x of [sum, n, n]) { v.setUint32(i, x, true); i += 4 }
      for (const x of rest) { v.setUint16(i, x, true); i += 2 }
      out.set(name, i); return out
    }
    fill(head, 0x04034b50, [20, 0x800, 0, 0, 0x21], [name.length, 0])
    fill(entry, 0x02014b50, [20, 20, 0x800, 0, 0, 0x21], [name.length, 0, 0, 0, 0, 0, 0, at & 0xffff, at >>> 16])
    parts.push(head.out, f.data); list.push(entry.out)
    at += head.out.length + n; listed += entry.out.length
  }
  const end = new Uint8Array(22), v = new DataView(end.buffer)
  v.setUint32(0, 0x06054b50, true); v.setUint16(8, files.length, true); v.setUint16(10, files.length, true); v.setUint32(12, listed, true); v.setUint32(16, at, true)
  return new Blob([...parts, ...list, end], { type: 'application/zip' })
}

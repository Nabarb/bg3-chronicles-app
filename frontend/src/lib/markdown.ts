// A small reader of the journal's Markdown (M2-11), one block per line of the note so that a
// block keeps the line number the sources validator gives its claims. It builds data, never
// HTML: the page renders it, so nothing in a draft can inject markup.

export type Inline = { kind: 'text' | 'bold' | 'italic' | 'link' | 'ref' | 'note'; text: string }
export type BlockKind = 'front' | 'h1' | 'h2' | 'h3' | 'item' | 'quote' | 'rule' | 'blank' | 'row' | 'foot' | 'para'
export type Block = { line: number; kind: BlockKind; depth: number; inline: Inline[]; raw: string }

// **bold**, *italic*, [[wikilink]] or [[target|label]], a footnote's [^1], and source ids
// such as L0123 or F07
const TOKEN = /(\*\*[^*]+\*\*|\*[^*\s][^*]*?\*|\[\[[^\]]+\]\]|\[\^[^\]\s]+\]|\b[LFE]\d{2,}\b)/g

export function inline(text: string): Inline[] {
  const out: Inline[] = []
  let last = 0
  for (const m of text.matchAll(TOKEN)) {
    const at = m.index ?? 0
    if (at > last) out.push({ kind: 'text', text: text.slice(last, at) })
    const tok = m[0]
    if (tok.startsWith('**')) out.push({ kind: 'bold', text: tok.slice(2, -2) })
    else if (tok.startsWith('[[')) out.push({ kind: 'link', text: tok.slice(2, -2).split('|').pop() ?? '' })
    else if (tok.startsWith('[^')) out.push({ kind: 'note', text: tok.slice(2, -1) })
    else if (tok.startsWith('*')) out.push({ kind: 'italic', text: tok.slice(1, -1) })
    else out.push({ kind: 'ref', text: tok })
    last = at + tok.length
  }
  if (last < text.length) out.push({ kind: 'text', text: text.slice(last) })
  return out
}

export function blocks(text: string): Block[] {
  const lines = text.split('\n')
  let front = 0 // lines of the frontmatter, rules included
  if (lines[0]?.trim() === '---') {
    const end = lines.findIndex((l, i) => i > 0 && l.trim() === '---')
    front = end > 0 ? end + 1 : 0
  }
  let code = false
  return lines.map((raw, i): Block => {
    const line = i + 1
    const s = raw.trim()
    const block = (kind: BlockKind, body: string, depth = 0): Block => ({ line, kind, depth, inline: inline(body), raw })
    if (i < front) return { line, kind: 'front', depth: 0, inline: [], raw }
    if (s.startsWith('```')) code = !code
    if (code || s.startsWith('```')) return { line, kind: 'para', depth: 0, inline: [{ kind: 'text', text: raw }], raw }
    if (!s) return block('blank', '')
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(s)) return block('rule', '')
    const head = s.match(/^(#{1,6})\s+(.*)$/)
    if (head) return block(head[1].length === 1 ? 'h1' : head[1].length === 2 ? 'h2' : 'h3', head[2])
    if (s.startsWith('>')) return block('quote', s.replace(/^>\s?/, ''))
    if (s.startsWith('|')) return block('row', s)
    const foot = s.match(/^(\[\^[^\]\s]+\]):\s*(.*)$/)
    if (foot) return block('foot', `${foot[1]} ${foot[2]}`)
    const item = raw.match(/^(\s*)(?:[-*+]|\d+[.)])\s+(.*)$/)
    if (item) return block('item', item[2], Math.floor(item[1].replace(/\t/g, '  ').length / 2))
    return block('para', s)
  })
}

/** The number of a source id, to compare `L123` with `L0123`. */
export function refKey(ref: string): string {
  const m = ref.match(/^([LFE])0*(\d+)$/)
  return m ? `${m[1]}${m[2]}` : ref
}

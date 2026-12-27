function inline(text) {
  return String(text || '')
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
    .replace(/\*\*(.+?)\*\*/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/<[^>]+>/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function isSeparator(line) {
  return /^\|?[\s:|-]+\|?$/.test(line) && line.indexOf('-') >= 0;
}

function tableCells(line) {
  let text = line.trim();
  if (text.charAt(0) === '|') text = text.slice(1);
  if (text.charAt(text.length - 1) === '|') text = text.slice(0, -1);
  return text.split('|').map((c) => inline(c));
}

function startsBlock(line) {
  return /^#{1,6}\s/.test(line)
    || /^[-*]\s+/.test(line)
    || /^\d+\.\s+/.test(line)
    || /^>\s?/.test(line)
    || /^---+$/.test(line)
    || (/^\|.*\|$/.test(line));
}

function parse(source) {
  const lines = String(source || '').split('\n');
  const blocks = [];
  let i = 0;
  while (i < lines.length) {
    let line = lines[i].trim();
    if (!line) {
      i += 1;
      continue;
    }
    const heading = line.match(/^(#{1,6})\s+(.*)$/);
    if (heading) {
      blocks.push({
        type: 'heading',
        level: Math.min(3, heading[1].length),
        text: inline(heading[2])
      });
      i += 1;
      continue;
    }
    if (/^---+$/.test(line)) {
      blocks.push({ type: 'divider' });
      i += 1;
      continue;
    }
    if (/^[-*]\s+/.test(line)) {
      const items = [];
      while (i < lines.length) {
        const item = lines[i].trim().match(/^[-*]\s+(.*)$/);
        if (!item) break;
        items.push(inline(item[1]));
        i += 1;
      }
      blocks.push({ type: 'list', ordered: false, items });
      continue;
    }
    if (/^\d+\.\s+/.test(line)) {
      const items = [];
      while (i < lines.length) {
        const item = lines[i].trim().match(/^\d+\.\s+(.*)$/);
        if (!item) break;
        items.push(inline(item[1]));
        i += 1;
      }
      blocks.push({ type: 'list', ordered: true, items });
      continue;
    }
    if (/^>\s?/.test(line)) {
      const parts = [];
      while (i < lines.length) {
        const quote = lines[i].trim().match(/^>\s?(.*)$/);
        if (!quote) break;
        parts.push(inline(quote[1]));
        i += 1;
      }
      blocks.push({ type: 'quote', text: parts.join(' ') });
      continue;
    }
    if (/^\|.*\|$/.test(line) && i + 1 < lines.length
      && isSeparator(lines[i + 1].trim())) {
      const headers = tableCells(line);
      i += 2;
      const rows = [];
      while (i < lines.length && /^\|.*\|$/.test(lines[i].trim())) {
        rows.push(tableCells(lines[i]));
        i += 1;
      }
      blocks.push({ type: 'table', headers, rows });
      continue;
    }
    const parts = [line];
    i += 1;
    while (i < lines.length) {
      const next = lines[i].trim();
      if (!next || startsBlock(next)) break;
      parts.push(next);
      i += 1;
    }
    blocks.push({ type: 'paragraph', text: inline(parts.join(' ')) });
  }
  return blocks;
}

function preview(blocks, total) {
  const out = [];
  for (let i = 0; i < blocks.length; i += 1) {
    const b = blocks[i];
    if (b.type === 'heading') continue;
    if (b.text) out.push(b.text);
    if (b.items && b.items.length) out.push(b.items.slice(0, 2).join('；'));
    if (out.join('').length >= (total || 90)) break;
  }
  return out.join(' ').slice(0, total || 90);
}

module.exports = { parse, inline, preview };

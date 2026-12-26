function clean(text) {
  const source = String(text || '');
  const lines = source.split('\n');
  const out = [];
  for (let i = 0; i < lines.length; i += 1) {
    let line = lines[i].trim();
    if (!line) {
      out.push('');
      continue;
    }
    if (/^\|?[\s:|-]+\|?$/.test(line) && line.indexOf('-') >= 0) {
      continue;
    }
    if (line.charAt(0) === '|' && line.charAt(line.length - 1) === '|') {
      const cols = line.split('|').slice(1, -1).map((c) => c.trim());
      out.push('· ' + cols.join('  '));
      continue;
    }
    line = line
      .replace(/^#{1,6}\s*/, '')
      .replace(/\*\*(.+?)\*\*/g, '$1')
      .replace(/`([^`]+)`/g, '$1')
      .replace(/^[-*]\s+/, '• ')
      .replace(/^\d+\.\s+/, (m) => m);
    out.push(line);
  }
  return out.join('\n').replace(/\n{3,}/g, '\n\n').trim();
}

module.exports = { clean };

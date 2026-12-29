// 마크다운 → 안전한 HTML. 받은 글은 맨 끝에서 모두 글자로 바꾸므로 HTML 이 살아서 들어갈 길이 없다.
const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ESC[c]);

export function safeUrl(u) {
  u = String(u || '').trim();
  if (/^https?:\/\/[^\s]+$/i.test(u) || /^mailto:[^\s]+$/i.test(u)) return u;
  if (/^\/media\/[^\s]*$/.test(u)) return u;
  return '';
}

const INLINE = /(`+)([^`]|[^`][\s\S]*?[^`])\1(?!`)|\\([\\`*_{}[\]()#+\-.!|~<>])|(!?)\[((?:[^[\]\\]|\\.|\[[^[\]]*\])*)\]\(\s*((?:[^\s()]|\([^\s()]*\))+)(?:\s+["'][^"'\n]*["'])?\s*\)|(https?:\/\/[A-Za-z0-9\-._~:/?#[\]@!$&'()*+,;=%]+)|\*\*(?=\S)([\s\S]*?\S)\*\*(?!\*)|(?<![A-Za-z0-9_])__(?=\S)([\s\S]*?\S)__(?![A-Za-z0-9_])|~~(?=\S)([\s\S]*?\S)~~|(?<![A-Za-z0-9*])\*(?=[^\s*])([^*\n]*[^\s*])\*(?!\*)|(?<![A-Za-z0-9_])_(?=[^\s_])([^_\n]*[^\s_])_(?![A-Za-z0-9_])|<br\s*\/?>/g;

function link(url, inner) {
  const u = safeUrl(url);
  return u ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${inner}</a>` : inner;
}

export function inline(src, depth = 0) {
  if (depth > 6) return esc(src);
  let out = '', last = 0;
  const re = new RegExp(INLINE.source, 'g');
  for (let m; (m = re.exec(src));) {
    out += esc(src.slice(last, m.index));
    last = re.lastIndex;
    if (m[1]) out += `<code>${esc(m[2].replace(/\n/g, ' ').replace(/^ (.*\S.*) $/, '$1'))}</code>`;
    else if (m[3]) out += esc(m[3]);
    else if (m[6] !== undefined) {
      if (m[4] && /^\/media\//.test(m[6])) out += `<img src="${esc(m[6])}" alt="${esc(m[5])}" data-zoom loading="lazy">`;
      else out += link(m[6], inline(m[5] || m[6], depth + 1));
    } else if (m[7]) {
      let u = m[7], tail = '';
      const t = u.match(/[.,:;!?'*]+$/); if (t) { tail = t[0]; u = u.slice(0, -tail.length); }
      while (u.endsWith(')') && u.split(')').length > u.split('(').length) { u = u.slice(0, -1); tail = ')' + tail; }
      out += link(u, esc(u)) + esc(tail);
    } else if (m[8] !== undefined) out += `<strong>${inline(m[8], depth + 1)}</strong>`;
    else if (m[9] !== undefined) out += `<strong>${inline(m[9], depth + 1)}</strong>`;
    else if (m[10] !== undefined) out += `<del>${inline(m[10], depth + 1)}</del>`;
    else if (m[11] !== undefined) out += `<em>${inline(m[11], depth + 1)}</em>`;
    else if (m[12] !== undefined) out += `<em>${inline(m[12], depth + 1)}</em>`;
    else out += '<br>';
  }
  return out + esc(src.slice(last));
}

const KW = new Set(('and as assert async await break case catch class const continue def default del do elif else enum except export extends false finally fn for from func function if import in interface is lambda let match new nil none not null or package pass private public raise return self static struct super switch this throw true try type typeof undefined var void while with yield int float bool string select from where insert into values update set create table join on order by group limit echo fi then done param foreach begin end process').split(' '));
export function paint(code, lang) {
  lang = (lang || '').toLowerCase();
  if (code.length > 24000 || /^(text|txt|plain|md|markdown|)$/.test(lang)) return esc(code);
  const hash = !/^(js|jsx|ts|tsx|javascript|typescript|json|java|c|cpp|c\+\+|cs|csharp|go|rust|rs|css|scss|php|swift|kotlin|html|xml|sql)$/.test(lang);
  const com = hash ? '#[^\\n]*|<#[\\s\\S]*?#>' : '\\/\\/[^\\n]*|\\/\\*[\\s\\S]*?(?:\\*\\/|$)|<!--[\\s\\S]*?(?:-->|$)' + (lang === 'sql' ? '|--[^\\n]*' : '');
  const re = new RegExp(`(${com})|("""[\\s\\S]*?(?:"""|$)|'''[\\s\\S]*?(?:'''|$)|"(?:[^"\\\\\\n]|\\\\.)*"?|'(?:[^'\\\\\\n]|\\\\.)*'?|\`(?:[^\`\\\\]|\\\\.)*\`?)|(\\b\\d[\\w.]*)|([A-Za-z_][\\w]*)(?=(\\s*\\()?)`, 'g');
  let out = '', last = 0;
  for (let m; (m = re.exec(code));) {
    out += esc(code.slice(last, m.index)); last = re.lastIndex;
    const t = esc(m[0]);
    if (m[1]) out += `<i class="c">${t}</i>`;
    else if (m[2]) out += `<i class="s">${t}</i>`;
    else if (m[3]) out += `<i class="n">${t}</i>`;
    else if (KW.has(lang === 'sql' ? m[4].toLowerCase() : m[4]) || /^(None|True|False)$/.test(m[4])) out += `<i class="k">${t}</i>`;
    else if (m[5]) out += `<i class="f">${t}</i>`;
    else out += t;
  }
  return out + esc(code.slice(last));
}

const RE = {
  fence: /^(\s{0,3})(`{3,}|~{3,})\s*([^`\s]*)[^`]*$/,
  head: /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/,
  hr: /^\s{0,3}([-*_])(?:\s*\1){2,}\s*$/,
  quote: /^\s{0,3}>\s?/,
  item: /^(\s*)([-*+•]|\d{1,9}[.)])\s+(.*)$/,
  row: /\|/,
  sep: /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/
};
const width = s => s.replace(/\t/g, '    ').length;

function cells(line) {
  let s = line.trim(); if (s.startsWith('|')) s = s.slice(1);
  if (s.endsWith('|') && !s.endsWith('\\|')) s = s.slice(0, -1);
  const out = []; let cur = '', tick = false;
  for (let i = 0; i < s.length; i++) {
    if (s[i] === '\\' && s[i + 1] === '|') { cur += '|'; i++; continue; }
    if (s[i] === '`') tick = !tick;
    if (s[i] === '|' && !tick) { out.push(cur.trim()); cur = ''; } else cur += s[i];
  }
  out.push(cur.trim()); return out;
}

function codeBlock(code, lang) {
  return `<figure class="code"><figcaption><span>${esc(lang || '코드')}</span><button type="button" class="copy" data-copy>복사</button></figcaption><pre tabindex="0"><code>${paint(code, lang)}</code></pre></figure>`;
}

function list(lines, depth) {
  const first = lines[0].match(RE.item), base = width(first[1]);
  const num = /\d/.test(first[2]); const items = []; let loose = false;
  for (const ln of lines) {
    const m = ln.match(RE.item);
    if (m && width(m[1]) <= base + 1) items.push({ pad: width(m[1]) + m[2].length + 1, rows: [m[3]] });
    else { if (!ln.trim()) loose = true; const it = items[items.length - 1]; const lead = ln.match(/^\s*/)[0].length; it.rows.push(ln.slice(Math.min(lead, it.pad))); }
  }
  const tag = num ? 'ol' : 'ul', start = num ? parseInt(first[2], 10) : 1;
  const html = items.map(it => {
    const task = it.rows[0].match(/^\[([ xX])\]\s+(.*)$/); let box = '';
    if (task) { it.rows[0] = task[2]; box = `<span class="box${task[1] === ' ' ? '' : ' on'}" role="img" aria-label="${task[1] === ' ' ? '남음' : '끝남'}"></span>`; }
    while (it.rows.length > 1 && !it.rows[it.rows.length - 1].trim()) it.rows.pop();
    const inner = blocks(it.rows.join('\n'), depth + 1).map(h => h.replace(/^<p>([\s\S]*)<\/p>$/, '<span class="p">$1</span>')).join('');
    return `<li${task ? ' class="task"' : ''}>${box}${task ? `<div>${inner}</div>` : inner}</li>`;
  }).join('');
  return `<${tag}${num && start !== 1 ? ` start="${start}"` : ''}${loose ? ' class="loose"' : ''}>${html}</${tag}>`;
}

// 토막마다 따로 돌려준다. 화면은 바뀐 토막만 갈아 끼운다.
export function blocks(src, depth = 0) {
  if (depth > 8) return [`<p>${esc(src)}</p>`];
  const L = String(src || '').replace(/\r\n?/g, '\n').split('\n'), out = [];
  let i = 0;
  while (i < L.length) {
    const ln = L[i]; let m;
    if (!ln.trim()) { i++; continue; }
    if ((m = ln.match(RE.fence))) {
      const pad = m[1].length, end = new RegExp(`^\\s{0,3}\\${m[2][0]}{${m[2].length},}\\s*$`), buf = []; i++;
      while (i < L.length && !end.test(L[i])) buf.push(L[i++].replace(new RegExp(`^\\s{0,${pad}}`), ''));
      i++; out.push(codeBlock(buf.join('\n'), m[3])); continue;
    }
    if ((m = ln.match(RE.head))) { const n = Math.min(m[1].length + 1, 5); out.push(`<h${n}>${inline(m[2])}</h${n}>`); i++; continue; }
    if (RE.hr.test(ln)) { out.push('<hr>'); i++; continue; }
    if (RE.quote.test(ln)) {
      const buf = []; while (i < L.length && L[i].trim() && (RE.quote.test(L[i]) || !RE.item.test(L[i]))) buf.push(L[i++].replace(RE.quote, ''));
      out.push(`<blockquote>${blocks(buf.join('\n'), depth + 1).join('')}</blockquote>`); continue;
    }
    if (RE.row.test(ln) && i + 1 < L.length && L[i + 1].includes('-') && RE.sep.test(L[i + 1]) && cells(ln).length === cells(L[i + 1]).length) {
      const al = cells(L[i + 1]).map(c => /^:-*:$/.test(c) ? 'mid' : /-:$/.test(c) ? 'end' : ''), head = cells(ln), rows = []; i += 2;
      while (i < L.length && L[i].trim() && RE.row.test(L[i])) rows.push(cells(L[i++]));
      const td = (t, c, k) => `<${t}${al[k] ? ` class="${al[k]}"` : ''}>${inline(c || '')}</${t}>`;
      out.push(`<div class="table" tabindex="0"><table><thead><tr>${head.map((c, k) => td('th', c, k)).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${head.map((_, k) => td('td', r[k], k)).join('')}</tr>`).join('')}</tbody></table></div>`);
      continue;
    }
    if ((m = ln.match(RE.item))) {
      const base = width(m[1]), num = /\d/.test(m[2]), buf = [];
      while (i < L.length) {
        const c = L[i], k = c.match(RE.item);
        if (!c.trim()) {
          let j = i; while (j < L.length && !L[j].trim()) j++;
          if (j >= L.length) break;
          const n = L[j].match(RE.item);
          if (!((n && (width(n[1]) > base + 1 || /\d/.test(n[2]) === num)) || width(L[j].match(/^\s*/)[0]) > base + 1)) break;
          buf.push(c); i++; continue;
        }
        if (k && width(k[1]) <= base + 1 && /\d/.test(k[2]) !== num) break;
        if (!k && width(c.match(/^\s*/)[0]) <= base && buf.length && (RE.head.test(c) || RE.fence.test(c) || RE.hr.test(c) || !L[i - 1].trim())) break;
        buf.push(c); i++;
      }
      out.push(list(buf, depth)); continue;
    }
    const buf = [];
    while (i < L.length && L[i].trim() && !(buf.length && (RE.fence.test(L[i]) || RE.head.test(L[i]) || RE.hr.test(L[i]) || RE.quote.test(L[i]) || RE.item.test(L[i]) || (RE.row.test(L[i]) && L[i + 1] && RE.sep.test(L[i + 1]) && L[i + 1].includes('|'))))) buf.push(L[i++]);
    out.push(`<p>${inline(buf.map(s => s.trim()).join('\n')).replace(/\n/g, '<br>')}</p>`);
  }
  return out;
}

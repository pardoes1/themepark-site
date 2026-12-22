// Laadt api/update.json: nieuwste versie + downloadlink + parkberichten (dezelfde bron die de mod leest).
(async function () {
  try {
    const res = await fetch('api/update.json', { cache: 'no-cache' });
    if (!res.ok) throw new Error(res.status);
    const data = await res.json();

    const latest = document.getElementById('latest');
    if (latest && data.latest) latest.textContent = data.latest;

    const btn = document.getElementById('download-btn');
    if (btn && data.url) btn.href = data.url;

    const badge = document.getElementById('badge-notes');
    if (badge && data.notes) { badge.hidden = false; badge.textContent = data.notes; }

    const wrap = document.getElementById('news');
    if (wrap && Array.isArray(data.messages) && data.messages.length) {
      wrap.innerHTML = '';
      for (const m of data.messages) {
        const d = document.createElement('div');
        d.className = 'newsitem';
        const h = document.createElement('h3');
        h.textContent = '\u2605 ' + (m.title || 'Bericht');
        const date = document.createElement('p');
        date.className = 'date';
        date.textContent = m.date || '';
        const p = document.createElement('p');
        p.textContent = m.text || '';
        d.append(h, date, p);
        wrap.appendChild(d);
      }
    }
  } catch (e) {
    // geen netwerk (bijv. voorvertoning zonder server): fallback-inhoud blijft staan
    console.warn('update.json niet beschikbaar:', e);
  }
})();

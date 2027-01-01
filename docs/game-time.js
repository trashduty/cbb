// Shared kickoff parser: prefer a full Odds API UTC timestamp; old CSVs
// can still use the ET display label, with rollover-safe year inference.
(function (root) {
  const eastFormatter = new Intl.DateTimeFormat('en-US', {
    timeZone: 'America/New_York', year: 'numeric', month: '2-digit',
    day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
  });
  function eastParts(timestamp) {
    return Object.fromEntries(eastFormatter.formatToParts(new Date(timestamp))
      .filter(part => part.type !== 'literal')
      .map(part => [part.type, Number(part.value)]));
  }
  function parseCbbGameTime(display, timestamp, now = Date.now()) {
    if (timestamp && /^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:?\d{2})$/i.test(String(timestamp))) {
      const exact = Date.parse(timestamp);
      if (Number.isFinite(exact)) return new Date(exact);
    }
    const m = String(display || '').trim().match(/^([A-Za-z]{3})\s+(\d{1,2})\s+(\d{1,2}):(\d{2})(AM|PM)\s+ET$/i);
    if (!m) return null;
    const month = ['jan','feb','mar','apr','may','jun','jul','aug','sep','oct','nov','dec'].indexOf(m[1].toLowerCase()) + 1;
    const day = +m[2], hour = (+m[3] % 12) + (m[5].toUpperCase() === 'PM' ? 12 : 0), minute = +m[4];
    if (!month || day < 1 || day > 31 || +m[3] < 1 || +m[3] > 12 || minute > 59) return null;
    const currentYear = eastParts(now).year;
    const candidates = [];
    for (const year of [currentYear - 1, currentYear, currentYear + 1]) {
      const wall = Date.UTC(year, month - 1, day, hour, minute);
      let stamp = wall;
      // Resolve the Eastern offset on the game date (including DST).
      for (let i = 0; i < 3; i++) {
        const p = eastParts(stamp);
        stamp += wall - Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute);
      }
      const p = eastParts(stamp);
      if (p.year === year && p.month === month && p.day === day && p.hour === hour && p.minute === minute) candidates.push(stamp);
    }
    if (!candidates.length) return null;
    candidates.sort((a, b) => Math.abs(a - now) - Math.abs(b - now));
    return new Date(candidates[0]);
  }
  root.parseCbbGameTime = parseCbbGameTime;
  if (typeof module !== 'undefined' && module.exports) module.exports = parseCbbGameTime;
})(typeof window !== 'undefined' ? window : globalThis);

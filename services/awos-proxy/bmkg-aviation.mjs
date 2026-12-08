export const BMKG_AIRPORT_URL = 'https://api.bmkg.go.id/cuaca-bandara?icao=WAWP';
export const BMKG_CACHE_SECONDS = 300;
const hour = 3600000;
const utc = time => new Date(time).toISOString();

export function normalizeAirport(payload, now) {
    if (payload?.icao_id !== 'WAWP') throw new Error('station');
    const rawTaf = payload.last_forecast;
    const taf = typeof rawTaf === 'string' && rawTaf.length <= 4000 &&
        !/[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]/.test(rawTaf) &&
        /^TAF\s+(?:(?:AMD|COR)\s+)?WAWP\s+\d{6}Z(?:\s|\|)/i.test(rawTaf.trim()) ? rawTaf.trim() : null;
    const rawReport = payload.last_observation;
    const report = typeof rawReport === 'string' && rawReport.length <= 400 && !/[\x00-\x1F\x7F]/.test(rawReport) ?
        /^(?:METAR|SPECI)(?: COR)? WAWP (\d{2})(\d{2})(\d{2})Z(?:\s|\|)/.exec(rawReport.trim()) : null;
    const dates = new Set();
    if (report && !/\bNIL\b/.test(rawReport) && Array.isArray(payload.data)) {
        for (const row of payload.data) {
            const local = row?.datetime;
            if (row?.time_zone !== 'WITA' || typeof local !== 'string' || !/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/.test(local)) continue;
            const at = Date.parse(local.replace(' ', 'T') + '+08:00');
            if (!Number.isFinite(at) || utc(at + 8 * hour).slice(0, 19).replace('T', ' ') !== local ||
                at > now || now - at > hour || at % 60000 !== 0) continue;
            const stamp = utc(at);
            if (stamp.slice(8, 10) === report[1] && stamp.slice(11, 13) === report[2] && stamp.slice(14, 16) === report[3]) dates.add(stamp);
        }
    }
    return {
        schema: 'titan-bmkg-aviation-v1', station: 'WAWP', checked_at_utc: utc(now), taf,
        observation: dates.size === 1 ? { raw: rawReport.trim(), observed_at_utc: [...dates][0] } : null
    };
}

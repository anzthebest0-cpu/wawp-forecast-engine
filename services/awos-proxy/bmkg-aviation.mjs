export const BMKG_AIRPORT_URL = 'https://api.bmkg.go.id/cuaca-bandara?icao=WAWP';
export const BMKG_CACHE_SECONDS = 300;
const hour = 3600000;
const utc = time => new Date(time).toISOString();

function recentObservation(raw, now) {
    if (typeof raw !== 'string' || raw.length > 400 || /[\x00-\x1F\x7F]|\bNIL\b/.test(raw)) return null;
    const report = /^(?:METAR|SPECI)(?: COR)? WAWP (\d{2})(\d{2})(\d{2})Z(?:\s|\|)/.exec(raw.trim());
    if (!report || +report[2] > 23 || +report[3] > 59) return null;
    // last_observation is TAC. The dated data rows can describe the forecast.
    for (const offset of [0, 24 * hour]) {
        const date = new Date(now - offset);
        if (date.getUTCDate() !== +report[1]) continue;
        const at = date.setUTCHours(+report[2], +report[3], 0, 0);
        if (at <= now && now - at <= hour) return { raw: raw.trim(), observed_at_utc: utc(at) };
    }
    return null;
}

export function normalizeAirport(payload, now) {
    if (payload?.icao_id !== 'WAWP') throw new Error('station');
    const rawTaf = payload.last_forecast;
    const taf = typeof rawTaf === 'string' && rawTaf.length <= 4000 &&
        !/[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]/.test(rawTaf) &&
        /^TAF\s+(?:(?:AMD|COR)\s+)?WAWP\s+\d{6}Z(?:\s|\|)/i.test(rawTaf.trim()) ? rawTaf.trim() : null;
    return {
        schema: 'titan-bmkg-aviation-v1', station: 'WAWP', checked_at_utc: utc(now), taf,
        observation: recentObservation(payload.last_observation, now)
    };
}

// `spec` is embedded per request by tools/generate.py; no external script loader.
const enabled = key => String(pm.environment.get(key)).toLowerCase() === 'true';
const missing = (spec.requires || []).filter(key => !pm.environment.get(key));
if ((spec.flag && !enabled(spec.flag)) || missing.length) {
    console.warn('SKIPPED ' + pm.info.requestName + ': ' + (missing.join(', ') || spec.flag));
    pm.execution.skipRequest();
} else {
    const base = pm.environment.get('base_url');
    if (!base) throw new Error('Select the generated Compose.local Postman environment.');
    const actor = spec.actor || 'owner';
    pm.variables.set('_actor', actor);
    pm.request.headers.remove('Cookie');
    pm.request.headers.remove('Authorization');
    pm.request.headers.remove('X-CSRFToken');
    pm.request.headers.upsert({key: 'Origin', value: spec.origin || base});
    pm.request.headers.upsert({key: 'Referer', value: base + '/'});
    // copyCookies adopts another actor's jar (used to replay revoked credentials)
    // BEFORE cookies and the CSRF header are built, so the CSRF cookie travels
    // with the request and a rejection is about the token, not the header.
    const jar = spec.copyCookies
        ? JSON.parse(pm.environment.get('_cookies_' + spec.copyCookies) || '{}')
        : JSON.parse(pm.environment.get('_cookies_' + actor) || '{}');
    if (spec.copyCookies) pm.environment.set('_cookies_' + actor, JSON.stringify(jar));
    const path = pm.variables.replaceIn(pm.request.url.toString()).replace(base, '').split('?')[0];
    const pairs = Object.keys(jar).filter(key => path.startsWith(jar[key].path || '/'))
        .map(key => key + '=' + jar[key].value);
    if (spec.sessionFixture) pairs.push(pm.environment.get('session_cookie_name') + '=' + pm.environment.get('owner_session_cookie'));
    if (pairs.length) pm.request.headers.upsert({key: 'Cookie', value: pairs.join('; ')});
    if (spec.csrf !== false && !['GET','HEAD','OPTIONS'].includes(pm.request.method) && jar.csrftoken) {
        pm.request.headers.upsert({key: 'X-CSRFToken', value: jar.csrftoken.value});
    }
    if (spec.bearer) pm.request.headers.upsert({key: 'Authorization', value: pm.variables.replaceIn(spec.bearer)});
    if (spec.totp) {
        const compute = () => {
        const CryptoJS = require('crypto-js');
        const secret = pm.environment.get('totp_secret');
        const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
        let bits = '', hex = '';
        for (const c of secret.replace(/=+$/, '').toUpperCase()) {
            bits += alphabet.indexOf(c).toString(2).padStart(5, '0');
        }
        for (let i=0; i+8<=bits.length; i+=8) hex += parseInt(bits.slice(i,i+8),2).toString(16).padStart(2,'0');
        // The library rejects a repeated TOTP value, so `freshTotp` requests derive the
        // next step. `valid_window=1` on the server accepts it immediately.
        const step = spec.freshTotp ? 1 : 0;
        const counter = (Math.floor(Date.now()/30000) + step).toString(16).padStart(16,'0');
        const hash = CryptoJS.HmacSHA1(CryptoJS.enc.Hex.parse(counter), CryptoJS.enc.Hex.parse(hex)).toString();
        const offset = parseInt(hash.slice(-1),16);
        const code = (parseInt(hash.slice(offset*2,offset*2+8),16) & 0x7fffffff) % 1000000;
        pm.variables.set('totp_code', String(code).padStart(6,'0'));
        };
        compute();
    }
    if (spec.init) {
        pm.environment.set('run_tag', String(Date.now()));
        ['owner','attacker','other','mfa','reset','pending','recovery','recovery_stale',
         'guest','session_guest','session_owner'].forEach(
            name => pm.environment.unset('_cookies_' + name));
        pm.environment.unset('_last_totp');
        pm.environment.unset('_export_polls');
    }
}

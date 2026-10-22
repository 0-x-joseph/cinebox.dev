const actor = spec.actor || 'owner';
const jar = JSON.parse(pm.environment.get('_cookies_' + actor) || '{}');
pm.response.headers.all().filter(h => h.key.toLowerCase() === 'set-cookie').forEach(h => {
    const parts = h.value.split(';').map(part => part.trim());
    const separator = parts[0].indexOf('=');
    const name = parts[0].slice(0, separator), value = parts[0].slice(separator+1);
    const path = parts.find(part => /^path=/i.test(part));
    if (!value || parts.some(part => /^max-age=0$/i.test(part))) delete jar[name];
    else jar[name] = {value, path: path ? path.slice(5) : '/'};
});
pm.environment.set('_cookies_' + actor, JSON.stringify(jar));
pm.test('Expected HTTP status ' + spec.status.join('/'), () => {
    pm.expect(pm.response.code).to.be.oneOf(spec.status);
});
pm.test('Bounded response time', () => {
    pm.expect(pm.response.responseTime).to.be.below(Number(pm.environment.get('max_response_ms') || 60000));
});
let json = null;
if (spec.type !== 'html' && spec.type !== 'binary' && spec.type !== 'text' && ![204,301,302,303,307,308].includes(pm.response.code)) {
    pm.test('JSON response', () => {
        pm.expect(pm.response.headers.get('Content-Type') || '').to.include('json');
        json = pm.response.json();
    });
    if (json && spec.envelope !== false) pm.test('Standard API response envelope', () => {
        pm.expect(json).to.have.keys('success','status_code','message','data','errors','meta');
        pm.expect(json.status_code).to.eql(pm.response.code);
        pm.expect(json.success).to.eql(pm.response.code < 400);
        pm.expect(json.meta.request_id).to.be.a('string').and.not.empty;
    });
}
if (spec.status.includes(pm.response.code)) {
    function read(path) { return path.split('.').reduce((item,key) => item == null ? undefined : item[key], json); }
    for (const [key,path] of Object.entries(spec.capture || {})) {
        const value = read(path);
        pm.test('Capture ' + key, () => pm.expect(value, path).to.not.equal(undefined));
        if (value !== undefined) pm.environment.set(key, typeof value === 'object' ? JSON.stringify(value) : String(value));
    }
    for (const [path, value] of Object.entries(spec.equals || {})) pm.test('Value at ' + path, () => {
        const expected = typeof value === 'string' ? pm.variables.replaceIn(value) : value;
        pm.expect(read(path)).to.eql(expected);
    });
    for (const path of spec.nonempty || []) pm.test('Non-empty ' + path, () => pm.expect(read(path)).to.not.be.empty);
    for (const text of spec.absent || []) pm.test('No protected marker: ' + text, () => {
        pm.expect(pm.response.text()).to.not.include(pm.variables.replaceIn(text));
    });
    if (spec.binary) pm.test('Private download headers', () => {
        pm.expect(pm.response.headers.get('Content-Disposition')).to.include('attachment');
        pm.expect(pm.response.headers.get('Cache-Control')).to.include('no-store');
        pm.expect(pm.response.responseSize).to.be.above(0);
    });
    if (spec.login) pm.test('HttpOnly authentication cookies, no JSON tokens', () => {
        pm.expect(jar['access-token']).to.exist;
        pm.expect(jar['refresh-token']).to.exist;
        pm.expect(json.data).to.not.have.property('access');
        pm.expect(json.data).to.not.have.property('refresh');
        const cookie = pm.response.headers.all().find(h => h.key.toLowerCase()==='set-cookie' && h.value.startsWith('access-token='));
        pm.expect(cookie.value.toLowerCase()).to.include('httponly');
    });
    if (spec.fixture) pm.test('Prepared Compose credentials are loaded', () => {
        ['owner_username','owner_password','attacker_id'].forEach(key => pm.expect(pm.environment.get(key), key).to.be.a('string').and.not.empty);
    });
    if (spec.rememberAccess && jar['access-token']) pm.environment.set(spec.rememberAccess, jar['access-token'].value);
    if (spec.pollExport && json && json.data.status !== 'ready') {
        const count = Number(pm.environment.get('_export_polls') || 0) + 1;
        pm.environment.set('_export_polls', count);
        pm.test('Export did not fail and finished within 30 polls', () => {
            pm.expect(json.data.status).to.not.equal('failed');
            pm.expect(count).to.be.at.most(30);
        });
        if (json.data.status === 'pending' && count < 30) {
            setTimeout(() => pm.execution.setNextRequest(pm.info.requestId), 1000);
        }
    }
}

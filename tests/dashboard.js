// Run the same browser script as the kiosk, with a minimal in-memory DOM and API.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const file = name => fs.readFileSync(path.join(__dirname, '..', name), 'utf8');
const html = file('templates/index.html');
const script = new vm.Script(file('static/dashboard.js'));

class Node {
    children = [];
    get textContent() { return this.children.map(n => n.textContent ?? n).join(' '); }
    set textContent(text) { this.replaceChildren(String(text)); }
    set innerHTML(_) { assert.fail('Dashboard data must use text nodes'); }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = children; }
    setAttribute(key, value) { this[key] = value; }
    removeAttribute(key) { delete this[key]; }
    addEventListener(event, handler) { this[event] = handler; }
    focus() { this.focused = true; }
    showModal() { this.open = true; }
    close() { this.open = false; }
}

async function dashboard(storage = new Map()) {
    const nodes = Object.fromEntries([...html.matchAll(/\bid="([^"]+)"/g)].map(m => [m[1], new Node()]));
    const root = new Node();
    const posts = [];
    const actions = {};
    const blobs = new Map();
    nodes['test-hostname'].value = 'example.com';
    nodes['ping-target'].value = nodes['trace-target'].value = '';
    const api = {
        health: {status: 'ok', version: '0.7', link: 'up', active: false, generation: 1, now: 200, network_manager: 'ok',
                 listeners: {lldp: 'running', cdp: 'running', mdns: 'running'}},
        ping_gateway: '192.0.2.1',
        session: {age_seconds: 124, rx_errors: null, tx_errors: 0, rx_dropped: 0, tx_dropped: 1,
                  samples: [{rx_bps: 1, tx_bps: 2}, {rx_bps: null, tx_bps: 8}, {rx_bps: 0, tx_bps: 1}]},
        ip: {dhcp_enabled: null, ip: '192.0.2.10'},
        interface: {rx_errors_total: null, tx_errors_total: 0, rx_bps: 0, tx_bps: null},
        neighbours: [{protocol: 'LLDP', system_name: 'AV <West> & Co', port_id: 'Gi1/1',
                      port_description: 'Office', age_seconds: 5}],
        mdns: [{friendly: 'Speaker', type: '_airplay._tcp', age_seconds: 6},
               {friendly: 'Speaker', type: '_raop._tcp', age_seconds: 6}],
        dhcp: {status: 'passive', options: []}
    };
    script.runInNewContext({
        document: {
            documentElement: root,
            getElementById: id => nodes[id],
            createElement: tag => { assert.notEqual(tag, 'a'); return new Node(); },
            createElementNS: (ns, tag) => { assert.ok(['svg', 'path'].includes(tag)); return new Node(); },
            createDocumentFragment: () => new Node()
        },
        fetch: async (url, options) => {
            if (options.method === 'POST') {
                posts.push({url, body: JSON.parse(options.body), options});
                const result = await actions[url]();
                return {ok: result.error == null, json: () => result};
            }
            assert.equal(url, '/api/snapshot');
            return {ok: api.health != null, json: () => structuredClone(api)};
        },
        localStorage: {getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value)},
        Blob, URL: {
            createObjectURL(blob) { blobs.set('blob:report', blob); return 'blob:report'; },
            revokeObjectURL(url) { blobs.delete(url); }
        },
        AbortController, setTimeout, clearTimeout, setInterval: () => {}
    });
    await new Promise(resolve => setImmediate(resolve));
    const show = name => {
        nodes['tab-' + name].click();
        return nodes[name === 'interface' ? 'interface-readings' : name].textContent;
    };
    return {api, nodes, show, refresh: nodes.refresh.click, root, posts, actions, blobs};
}

test('uses only local assets and renders captured values as text', async () => {
    assert.doesNotMatch(html + file('static/dashboard.css'), /https?:\/\//);
    assert.match(html, /src="\/static\/dashboard.js"/);
    assert.match(html, /href="\/static\/dashboard.css"/);
    const {nodes, show} = await dashboard();
    assert.match(nodes.link.textContent, /Link up/);
    assert.equal(nodes.mode.textContent, 'Passive');
    assert.match(show('neighbours'), /AV <West> & Co Port Gi1\/1 Port label Office.*Last seen 5s ago/);
    assert.equal(nodes['tab-neighbours']['aria-pressed'], 'true');
    assert.match(show('mdns'), /2 services/);
    assert.equal(nodes.neighbours.hidden, true);
});

test('missing readings never imply a static lease, zero errors or no throughput', async () => {
    const {show} = await dashboard();
    assert.match(show('ip'), /Addressing Unknown/);
    assert.match(show('interface'), /RX 0 bps.*TX Unknown.*This connection RX errors Unknown TX errors 0/);
    assert.match(show('interface'), /TX dropped 1.*Interface totals.*TX dropped Unknown/);
});

test('passive lease options differ from active DHCP query states', async () => {
    const {api, refresh, show, nodes} = await dashboard();
    assert.match(show('dhcp'), /No Ethernet lease options/);
    api.dhcp.options = [{option: 6, label: 'DNS', value: '192.0.2.8, 192.0.2.9'}];
    await refresh();
    assert.match(show('dhcp'), /Lease options.*192.0.2.8, 192.0.2.9/);
    api.health.active = true;
    api.dhcp.fetched_at = 193;
    for (const [status, text] of [['probing', /Waiting for a DHCP offer/], ['timeout', /No DHCP offer/],
                                  ['error', /query failed/], ['offer', /DHCP offer Received 7s ago/]]) {
        api.dhcp.status = status;
        await refresh();
        assert.equal(nodes.mode.textContent, 'Active');
        assert.match(show('dhcp'), text);
    }
});

test('a new snapshot replaces the port, counters and history on a cable move', async () => {
    const {api, refresh, show, nodes} = await dashboard();
    assert.match(show('ip'), /Gi1\/1.*AV <West> & Co/);
    assert.match(show('ip'), /Peak 8 bps/);
    assert.equal(nodes['count-neighbours'].textContent, '1');
    api.neighbours = [];
    api.health.generation++;
    api.health.link = 'down';
    api.ip = {};
    api.session = {age_seconds: null, samples: []};
    await refresh();
    assert.doesNotMatch(show('ip'), /192\.0\.2|Gi1\/1|Peak 8/);
    assert.equal(nodes['count-neighbours'].textContent, '');
    assert.match(show('mdns'), /Waiting for Ethernet/);
    assert.equal(nodes['count-mdns'].textContent, '');
    assert.equal(nodes.link.textContent, 'Link down');
});

test('listener faults, failed endpoints and service loss have distinct recoverable states', async () => {
    const {api, refresh, show, nodes} = await dashboard();
    api.health.listeners.lldp = 'error';
    api.health.network_manager = 'error';
    api.dhcp.status = 'error';
    api.neighbours = [];
    api.mdns = null;
    await refresh();
    assert.match(nodes.notice.textContent, /LLDP error/);
    assert.match(nodes.notice.textContent, /NetworkManager unavailable/);
    assert.match(show('dhcp'), /Unable to read the Ethernet lease/);
    assert.match(show('neighbours'), /Listening for CDP/);
    assert.match(show('mdns'), /Readings unavailable/);
    const health = api.health;
    api.health = null;
    await refresh();
    assert.equal(nodes.link.textContent, 'Offline');
    assert.match(show('ip'), /PiNT unreachable/);
    api.health = health;
    await refresh();
    assert.match(nodes.ip.textContent, /192\.0\.2\.10/);
});

test('settings remain open during polling and themes are local to the browser', async () => {
    const saved = new Map();
    const {nodes, root, refresh, posts} = await dashboard(saved);
    assert.equal(root['data-theme'], 'dark');
    nodes.settings.click();
    nodes['theme-light'].click();
    nodes['settings-dialog'].scrollTop = 250;
    await refresh();
    assert.equal(root['data-theme'], 'light');
    assert.equal(nodes['theme-light']['aria-pressed'], 'true');
    assert.equal(nodes['theme-dark']['aria-pressed'], 'false');
    assert.equal(nodes['settings-dialog'].scrollTop, 250);
    assert.equal(nodes['settings-dialog'].open, true);
    assert.deepEqual(posts, []);
    nodes['close-settings'].click();
    assert.equal(nodes['settings-dialog'].open, false);
    const reload = await dashboard(saved);
    assert.equal(reload.root['data-theme'], 'light');
    reload.nodes['theme-contrast'].click();
    assert.equal((await dashboard(saved)).root['data-theme'], 'contrast');
    assert.equal((await dashboard()).root['data-theme'], 'dark');
    const blocked = await dashboard(null);
    blocked.nodes['theme-light'].click();
    assert.equal(blocked.root['data-theme'], 'light');
    assert.match(blocked.nodes['theme-status'].textContent, /cannot save/);
});

test('the public dashboard explains private changes without accepting passwords or installing software', () => {
    assert.doesNotMatch(html, /type="password"/i);
    assert.match(html, /ssh -t -o ExitOnForwardFailure=yes -L 127\.0\.0\.1:8765:127\.0\.0\.1:8765 admin@pint\.local sudo pint-hotspot/);
    for (const cmd of ['check', 'install', 'rollback']) assert.ok(html.includes('sudo pint-update ' + cmd));
});

test('checking for updates is explicit and an error cannot leave an old version visible', async () => {
    const {nodes, actions, posts} = await dashboard();
    actions['/api/updates'] = () => ({current: '0.6', latest: '0.7', available: true});
    await nodes['check-updates'].click();
    assert.match(nodes['update-status'].textContent, /0\.7 is available.*0\.6/);
    actions['/api/updates'] = () => ({current: '0.6', latest: '0.6', available: false});
    await nodes['check-updates'].click();
    assert.match(nodes['update-status'].textContent, /No newer/);
    actions['/api/updates'] = () => ({error: 'Please wait <30 seconds>'});
    await nodes['check-updates'].click();
    assert.equal(nodes['update-status'].textContent, 'Please wait <30 seconds>');
    assert.equal(nodes['check-updates'].disabled, false);
    assert.equal(posts.length, 3);
    assert.deepEqual(posts[0].body, {});
});

test('support downloads the exact preview as text and invalidates it on failure', async () => {
    const {nodes, actions, blobs, refresh} = await dashboard();
    const report = 'PiNT v0.6\nMonitor <ready>\n';
    actions['/api/support'] = () => ({report});
    await nodes['create-report'].click();
    await refresh();
    const download = nodes['download-report'];
    assert.equal(nodes['report-preview'].textContent, report);
    assert.equal(download.hidden, false);
    assert.equal(blobs.get(download.href).type, 'text/plain;charset=utf-8');
    assert.equal(await blobs.get(download.href).text(), report);
    actions['/api/support'] = () => ({error: 'Report unavailable'});
    await nodes['create-report'].click();
    assert.equal(download.hidden, true);
    assert.equal(nodes['report-preview'].textContent, '');
    assert.equal(blobs.size, 0);
    assert.equal(nodes['report-status'].textContent, 'Report unavailable');
});

const result = {
    hostname: 'studio.example',
    gateway: {status: 'partial', sent: 3, received: 2, loss_percent: 33.3, latency_ms: 2.8},
    dns: {status: 'ok', latency_ms: 8.9, addresses: ['192.0.2.5', '192.0.2.6']}
};

test('Ping uses the wired gateway by default and preserves edits until the network changes', async () => {
    const {api, nodes, actions, posts, show, refresh} = await dashboard();
    show('interface');
    const input = nodes['ping-target'];
    assert.equal(input.value, '192.0.2.1');
    assert.equal(nodes['fill-gateway'].disabled, true);
    input.value = '192.0.2.7';
    input.input();
    await refresh();
    assert.equal(input.value, '192.0.2.7');
    assert.equal(nodes['fill-gateway'].disabled, false);
    assert.deepEqual(posts, []);
    actions['/api/connectivity'] = () => ({mode: 'ping', target: '192.0.2.7', ping: result.gateway});
    await nodes['run-test'].click();
    assert.deepEqual(posts[0].body, {mode: 'ping', target: '192.0.2.7', generation: 1, expected_gateway: '192.0.2.1'});
    assert.match(nodes['test-results'].textContent, /Ping · 192.0.2.7.*Partial loss.*2 of 3/);
    assert.doesNotMatch(nodes['test-results'].textContent, /DNS/);
    nodes['fill-gateway'].click();
    assert.equal(input.value, '192.0.2.1');
    assert.equal(nodes['test-results'].textContent, '');
    api.ping_gateway = '192.0.2.254';
    await refresh();
    assert.equal(input.value, '192.0.2.254');
    api.health.generation++;
    api.ping_gateway = null;
    await refresh();
    assert.equal(input.value, '');
    await nodes['run-test'].click();
    assert.equal(posts.length, 1);
    assert.match(nodes['test-status'].textContent, /IPv4/);
    input.value = '192.0.2.7';
    await nodes['run-test'].click();
    assert.equal(posts[1].body.expected_gateway, null);
});

test('Traceroute distinguishes silent hops, limits and destinations, and NSlookup only requests DNS', async () => {
    const {nodes, actions, posts} = await dashboard();
    nodes['tool-trace'].click();
    assert.equal(nodes['trace-target'].hidden, false);
    assert.equal(nodes['ping-target'].hidden, true);
    const target = '203.0.113.1';
    nodes['trace-target'].value = target;
    const trace = {status: 'limit', hops: [
        {ttl: 1, address: '192.0.2.1', status: 'hop'}, {ttl: 2, address: null, status: 'timeout'}
    ]};
    actions['/api/connectivity'] = () => ({mode: 'trace', target, trace});
    await nodes['run-test'].click();
    assert.equal(posts[0].body.mode, 'trace');
    assert.equal(posts[0].body.target, target);
    assert.match(nodes['test-results'].textContent, /Trace limit reached.*192.0.2.1.*No reply/);
    trace.status = 'reached';
    trace.hops.push({ttl: 3, address: target, status: 'reached', latency_ms: 5.2});
    await nodes['run-test'].click();
    assert.match(nodes['test-results'].textContent, /Destination reached.*3 203.0.113.1 5.2 ms/);
    nodes['tool-nslookup'].click();
    assert.equal(nodes['test-results'].textContent, '');
    assert.equal(nodes['test-hostname'].hidden, false);
    actions['/api/connectivity'] = () => ({target: 'example.com', server: '192.0.2.8', dns: result.dns});
    await nodes['run-test'].click();
    assert.deepEqual(posts[2].body, {mode: 'nslookup', target: 'example.com', generation: 1, expected_gateway: '192.0.2.1'});
    assert.match(nodes['test-results'].textContent, /Server 192.0.2.8.*Resolved.*192.0.2.5, 192.0.2.6/);
    assert.doesNotMatch(nodes['test-results'].textContent, /Gateway|Ping/);
});

test('a changed gateway discards an in-flight result even within a single cable session', async () => {
    const {nodes, api, posts, actions, refresh} = await dashboard();
    let complete;
    actions['/api/connectivity'] = () => new Promise(resolve => { complete = resolve; });
    const running = nodes['run-test'].click();
    assert.equal(nodes['tool-trace'].disabled, true);
    api.ping_gateway = '192.0.2.2';
    await refresh();
    assert.equal(posts[0].options.signal.aborted, true);
    complete({mode: 'ping', target: '192.0.2.1', ping: result.gateway});
    await running;
    assert.equal(nodes['test-results'].textContent, '');
    assert.equal(nodes['ping-target'].value, '192.0.2.2');
    assert.equal(nodes['run-test'].disabled, false);
});

test('network tests run only on request and clear results on a new connection', async () => {
    const {api, nodes, actions, posts, show, refresh} = await dashboard();
    show('interface');
    nodes['tool-combined'].click();
    nodes['test-hostname'].value = ' studio.example ';
    await refresh();
    assert.equal(nodes['test-hostname'].value, ' studio.example ');
    assert.deepEqual(posts, []);
    actions['/api/connectivity'] = () => result;
    await nodes['run-test'].click();
    const [{url, body, options}] = posts;
    assert.equal(url, '/api/connectivity');
    assert.deepEqual(body, {hostname: 'studio.example'});
    assert.equal(options.headers['X-PiNT-Action'], '1');
    assert.equal(options.headers['Content-Type'], 'application/json');
    assert.equal(options.mode, 'same-origin');
    assert.equal(options.redirect, 'error');
    await refresh();
    assert.match(nodes['test-results'].textContent, /Partial loss.*2 of 3.*33.3%.*2.8 ms.*studio.example.*8.9 ms.*192.0.2.5, 192.0.2.6/);
    api.health.generation++;
    await refresh();
    assert.equal(nodes['test-results'].textContent, '');
    api.health.link = 'down';
    await refresh();
    await nodes['run-test'].click();
    assert.equal(posts.length, 1);
    assert.equal(nodes['run-test'].disabled, true);
    assert.match(nodes['test-status'].textContent, /Connect Ethernet/);
});

test('late results after a cable change cannot replace current results', async () => {
    const {nodes, actions, posts, refresh, api} = await dashboard();
    nodes['tool-combined'].click();
    let complete;
    actions['/api/connectivity'] = () => new Promise(resolve => { complete = resolve; });
    const running = nodes['run-test'].click();
    await nodes['run-test'].click();
    assert.equal(posts.length, 1);
    api.health.generation++;
    await refresh();
    assert.equal(posts[0].options.signal.aborted, true);
    actions['/api/connectivity'] = () => ({...result, dns: {...result.dns, addresses: []}});
    await nodes['run-test'].click();
    complete(result);
    await running;
    assert.match(nodes['test-results'].textContent, /No IPv4 records/);
    assert.doesNotMatch(nodes['test-results'].textContent, /192\.0\.2/);
});

test('invalid DNS input, timeouts and absent data never become positive results', async () => {
    const {nodes, actions, posts} = await dashboard();
    nodes['tool-combined'].click();
    nodes['test-hostname'].value = ' ';
    await nodes['run-test'].click();
    assert.equal(posts.length, 0);
    nodes['test-hostname'].value = 'example.com';
    actions['/api/connectivity'] = () => ({
        hostname: 'example.com', gateway: {status: 'timeout', sent: 3, received: 0, loss_percent: 100, latency_ms: null},
        dns: {status: 'nxdomain', latency_ms: 2.5, addresses: []}
    });
    await nodes['run-test'].click();
    assert.match(nodes['test-results'].textContent, /No reply.*100%.*Mean latency Unknown.*Name not found/);
    actions['/api/connectivity'] = () => ({error: 'Ethernet changed'});
    await nodes['run-test'].click();
    assert.equal(nodes['test-results'].textContent, '');
    assert.equal(nodes['test-status'].textContent, 'Ethernet changed');
});

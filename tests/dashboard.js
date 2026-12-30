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

async function dashboard(storage = new Map(), kiosk = false) {
    const nodes = Object.fromEntries([...html.matchAll(/\bid="([^"]+)"/g)].map(m => [m[1], new Node()]));
    const root = new Node();
    const posts = [];
    const reads = [];
    const actions = {};
    const blobs = new Map();
    const selection = {
        removeAllRanges() { this.selected = null; },
        addRange(range) { this.selected = range.node; }
    };
    nodes['test-hostname'].value = 'example.com';
    nodes['ping-target'].value = nodes['trace-target'].value = '';
    if (kiosk) {
        Object.assign(nodes.content, {scrollTop: 0, clientHeight: 320, scrollHeight: 900});
        nodes.content.append(nodes.ip, nodes.interface, nodes.neighbours, nodes.mdns, nodes.dhcp);
        Object.assign(nodes['settings-content'], {scrollTop: 0, clientHeight: 365, scrollHeight: 830});
    }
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
            body: {dataset: kiosk ? {kiosk: 'true'} : {}},
            documentElement: root,
            getElementById: id => nodes[id],
            createRange: () => ({selectNodeContents(node) { this.node = node; }}),
            createElement: tag => { assert.notEqual(tag, 'a'); return new Node(); },
            createElementNS: (ns, tag) => { assert.ok(['svg', 'path'].includes(tag)); return new Node(); },
            createDocumentFragment: () => new Node()
        },
        window: {getSelection: () => selection},
        ResizeObserver: class {
            constructor(callback) { this.callback = callback; }
            observe(node) { node.resize = this.callback; }
        },
        fetch: async (url, options) => {
            if (options.method === 'POST') {
                posts.push({url, body: JSON.parse(options.body), options});
                const result = await actions[url]();
                return {ok: result.error == null, json: () => result};
            }
            reads.push(url);
            if (url === '/api/display') {
                const info = await actions[url]?.();
                return {ok: Boolean(info), json: () => info};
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
    return {api, nodes, show, refresh: nodes.refresh.click, root, posts, reads, actions, blobs, selection};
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

test('only the kiosk binds page controls and each tap leaves one fifth of a screen in view', async () => {
    const phone = await dashboard();
    assert.equal(phone.nodes['page-down'].click, undefined);
    assert.equal(phone.nodes['settings-page-down'].click, undefined);

    const {nodes, refresh} = await dashboard(undefined, true);
    const up = nodes['page-up'];
    const down = nodes['page-down'];
    assert.equal(up.disabled, true);
    assert.equal(down.disabled, false);
    down.click();
    assert.equal(nodes.content.scrollTop, 256);
    assert.equal(up.disabled, false);
    await refresh();
    assert.equal(nodes.content.scrollTop, 256);
    down.click();
    down.click();
    assert.equal(nodes.content.scrollTop, 580);
    assert.equal(down.disabled, true);
    nodes.content.scrollHeight += 160;
    nodes.ip.resize();
    assert.equal(down.disabled, false);
    nodes.content.scrollTop = 40;
    nodes.content.scroll();
    up.click();
    assert.equal(nodes.content.scrollTop, 0);
    assert.equal(up.disabled, true);
    nodes.content.scrollHeight = nodes.content.clientHeight;
    nodes.ip.resize();
    assert.equal(down.disabled, true);
});

test('Settings pages independently of the readings and adjusts to a resized viewport', async () => {
    const {nodes} = await dashboard(undefined, true);
    nodes['page-down'].click();
    await nodes.settings.click();
    const area = nodes['settings-content'];
    const down = nodes['settings-page-down'];
    const up = nodes['settings-page-up'];
    down.click();
    assert.equal(area.scrollTop, 292);
    area.clientHeight = 250;
    area.resize();
    down.click();
    assert.equal(area.scrollTop, 492);
    down.click();
    assert.equal(area.scrollTop, 580);
    assert.equal(down.disabled, true);
    up.click();
    assert.equal(area.scrollTop, 380);
    assert.equal(down.disabled, false);
    nodes['close-settings'].click();
    assert.equal(nodes.content.scrollTop, 256);
});

test('traffic labels count samples even when the monitor misses a reading', async () => {
    const {api, refresh, show} = await dashboard();
    assert.match(show('ip'), /Traffic 3 samples/);
    api.session.samples.length = 1;
    await refresh();
    assert.match(show('interface'), /Traffic 1 sample /);
    api.session.samples = [];
    await refresh();
    assert.doesNotMatch(show('ip'), /Traffic 0/);
});

test('missing readings never imply a static lease, zero errors or no throughput', async () => {
    const {show} = await dashboard();
    assert.match(show('ip'), /Addressing Unknown/);
    assert.match(show('interface'), /RX 0 bps.*TX Unknown.*This connection RX errors Unknown TX errors 0/);
    assert.match(show('interface'), /TX dropped 1.*Interface totals.*TX dropped Unknown/);
});

test('Flow stays read-only on Link and reports only the engine state', async () => {
    const {api, show, refresh, nodes, posts, reads} = await dashboard();
    show('interface');
    assert.equal(nodes.flow.hidden, true);
    api.interface.rx_bps = 990000000;
    api.flow = {mode: 'standard', address: '192.0.2.10', port: 5201, updated: 200};
    for (const [state, text] of Object.entries({
        off: 'Off', 'no-link': 'No wired link', waiting: 'Waiting for address', missing: 'Engine missing',
        incompatible: 'Incompatible version', ready: 'Ready to start', starting: 'Starting',
        stopping: 'Stopping', expired: 'Expired', interrupted: 'Interrupted', failed: 'Failed'
    })) {
        api.flow.state = state;
        await refresh();
        assert.equal(nodes['flow-state'].textContent, text);
        assert.equal(nodes['flow-start'].textContent.includes('sudo pint-flow start --address 192.0.2.10'), state === 'ready');
        assert.equal(nodes['flow-target'].textContent, '');
        assert.equal(nodes['flow-clients'].hidden, true);
    }
    assert.doesNotMatch(html.match(/<article id="flow"[^]*?<\/article>/)[0], /<(button|input|form|a)\b/);
    assert.deepEqual(posts, []);
    assert.deepEqual([...new Set(reads)], ['/api/snapshot']);
});

test('Flow shows a verified target, directions and deadline, clearing stale instructions on refresh', async () => {
    const {api, show, refresh, nodes, posts} = await dashboard(undefined, true);
    api.flow = {mode: 'standard', state: 'listening', address: '192.0.2.10', port: 5201, one_off: true,
        updated: 200, expires: 260, remaining: 60, warning: 'Low voltage now'};
    api.interface.speed_mbps = 1000;
    show('interface');
    nodes['flow-guide'].open = true;
    await refresh();
    assert.equal(nodes['flow-guide'].open, true);
    assert.equal(nodes['flow-role'].textContent, 'Flow · Standard iPerf3');
    assert.equal(nodes['flow-state'].textContent, 'Listening');
    assert.equal(nodes['flow-target'].textContent, '192.0.2.10:5201');
    assert.equal(nodes['flow-warning'].textContent, 'Low voltage now');
    assert.equal(nodes['flow-stop'].hidden, false);
    assert.match(nodes['flow-lease'].textContent, /1 Gbps.*One-off.*60s.*00:04:20/);
    assert.match(nodes['flow-updated'].textContent, /00:03:20 UTC/);
    assert.equal(nodes['flow-upload'].textContent, 'iperf3 -c 192.0.2.10 -p 5201 -b 10M -t 5');
    assert.equal(nodes['flow-download'].textContent, nodes['flow-upload'].textContent + ' -R');
    api.health.now += 9;
    await refresh();
    assert.equal(nodes['flow-state'].textContent, 'Status stale');
    assert.equal(nodes['flow-target'].textContent, '');
    assert.equal(nodes['flow-upload'].textContent, '');
    assert.equal(nodes['flow-stop'].hidden, false);
    api.flow.updated = api.health.now;
    api.flow.address = '192.0.2.10 && whoami';
    await refresh();
    assert.equal(nodes['flow-download'].textContent, '');
    Object.assign(api.flow, {state: 'active', mode: 'managed', address: '192.0.2.10'});
    await refresh();
    assert.equal(nodes['flow-role'].textContent, 'Flow · Managed Flow');
    assert.equal(nodes['flow-state'].textContent, 'Test active');
    assert.equal(nodes['flow-standard'].hidden, true);
    assert.equal(nodes['flow-upload'].textContent, '');
    api.health = null;
    await refresh();
    assert.equal(nodes.flow.hidden, true);
    assert.deepEqual(posts, []);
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
    assert.match(html, /ssh -t -o ExitOnForwardFailure=yes -L 127\.0\.0\.1:8765:127\.0\.0\.1:8765 admin@pint\.local sudo pint-display/);
    assert.doesNotMatch(html, /name="mode"|admin-display\.js/);
    assert.match(html, /full installer over wired SSH/);
    for (const cmd of ['check', 'install', 'rollback']) assert.ok(html.includes('sudo pint-update ' + cmd));
});

test('Settings reads display mode once per opening and selects the right SSH command', async () => {
    const {nodes, actions, reads, posts, refresh, selection} = await dashboard();
    assert.deepEqual(reads, ['/api/snapshot']);
    actions['/api/display'] = () => ({mode: 'headless', detected: false});
    await nodes.settings.click();
    await refresh();
    assert.deepEqual(reads, ['/api/snapshot', '/api/display', '/api/snapshot']);
    assert.equal(nodes['display-mode'].textContent, 'Headless (phone only)');
    assert.match(nodes['display-drivers'].textContent, /reboot/);
    nodes['select-display-command'].click();
    assert.equal(selection.selected, nodes['display-command']);
    nodes['select-command'].click();
    assert.equal(selection.selected, nodes['hotspot-command']);
    for (const [mode, expected] of [['kiosk', /Kiosk \+ phone/], ['starting', /starting/],
                                    ['error', /Display error/], ['unknown', /unknown/]]) {
        nodes['close-settings'].click();
        actions['/api/display'] = () => ({mode, detected: true});
        await nodes.settings.click();
        assert.match(nodes['display-mode'].textContent, expected);
        assert.match(nodes['display-drivers'].textContent, /drivers detected/);
    }
    nodes['close-settings'].click();
    actions['/api/display'] = () => null;
    await nodes.settings.click();
    assert.match(nodes['display-mode'].textContent, /unavailable/);
    assert.equal(nodes['display-drivers'].textContent, '');
    assert.deepEqual(posts, []);
});

test('an old display status cannot replace a later Settings request', async () => {
    const {nodes, actions} = await dashboard();
    let finish;
    actions['/api/display'] = () => new Promise(resolve => { finish = resolve; });
    const pending = nodes.settings.click();
    nodes['close-settings'].click();
    actions['/api/display'] = () => ({mode: 'kiosk', detected: true});
    await nodes.settings.click();
    finish({mode: 'headless', detected: false});
    await pending;
    assert.equal(nodes['display-mode'].textContent, 'Kiosk + phone');
});

function displayForm(status, authorised = true) {
    const page = file('installer/admin-display.html');
    const nodes = Object.fromEntries([...page.matchAll(/\bid="([^"]+)"/g)].map(m => [m[1], new Node()]));
    const submissions = [];
    const mode = {value: ''};
    nodes.apply.disabled = true;
    nodes.change.elements = {mode};
    nodes.change.reset = () => { mode.value = ''; };
    let path;
    new vm.Script(file('installer/admin-display.js')).runInNewContext({
        document: {getElementById: id => nodes[id]},
        location: {hash: authorised ? '#test-only' : ''},
        history: {replaceState: (data, title, next) => { path = next; }},
        fetch: async (url, options) => {
            submissions.push({url, ...options});
            if (!status) throw new Error('Closed');
            return {status};
        }
    });
    assert.equal(path, '/');
    return {nodes, submissions, select(value) { mode.value = value; nodes.change.change(); },
        submit() { return nodes.change.submit({preventDefault() {}}); }};
}

test('the private display form requires a session, explicit choice and one submission', async () => {
    const page = file('installer/admin-display.html');
    assert.match(page, /src="\/admin-display\.js"/);
    assert.match(page, /href="\/admin\.css"/);
    assert.doesNotMatch(page, / checked/);
    const blocked = displayForm(200, false);
    assert.equal(blocked.nodes.change.hidden, true);
    blocked.select('kiosk');
    await blocked.submit();
    assert.deepEqual(blocked.submissions, []);
    const {select, submit, submissions, nodes} = displayForm(202);
    await submit();
    select('other');
    await submit();
    select('kiosk');
    assert.equal(nodes.apply.disabled, false);
    assert.deepEqual(submissions, []);
    const applying = submit();
    assert.equal(nodes.apply.disabled, true);
    assert.equal(nodes['display-modes'].disabled, true);
    await submit();
    await applying;
    assert.equal(submissions.length, 1);
    const [request] = submissions;
    assert.equal(request.url, '/display');
    assert.equal(request.method, 'POST');
    assert.equal(request.body, 'kiosk');
    assert.equal(request.headers['Content-Type'], 'text/plain');
    assert.equal(request.headers['X-PiNT-Session'], 'test-only');
    assert.equal(request.credentials, 'omit');
    assert.equal(request.redirect, 'error');
    assert.equal(nodes.change.hidden, true);
    assert.match(nodes.status.textContent, /Reboot the Pi when ready/);
});

test('the private display form distinguishes completion, busy, expiry and failure', async () => {
    for (const [code, expected] of [[200, /Headless.*applied/], [409, /busy/],
                                  [410, /expired/], [500, /unsuccessful/], [null, /closed/]]) {
        const {nodes, submissions, select, submit} = displayForm(code);
        select('headless');
        await submit();
        assert.equal(submissions[0].body, 'headless');
        assert.match(nodes.status.textContent, expected);
        assert.equal(nodes.change.hidden, true);
    }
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

test('one failed poll keeps a running test, but a different session after it does not', async () => {
    const {api, nodes, actions, posts, refresh} = await dashboard();
    nodes['tool-trace'].click();
    nodes['trace-target'].value = '198.51.100.7';
    let complete;
    actions['/api/connectivity'] = () => new Promise(resolve => { complete = resolve; });
    const health = api.health;
    const miss = async () => {
        api.health = null;
        await refresh();
        assert.equal(nodes['run-test'].disabled, true);
        api.health = health;
    };
    let running = nodes['run-test'].click();
    await miss();
    await refresh();
    assert.equal(posts[0].options.signal.aborted, false);
    complete({mode: 'trace', target: '198.51.100.7', trace: {status: 'reached', hops: []}});
    await running;
    assert.match(nodes['test-results'].textContent, /Destination reached/);
    assert.equal(nodes['trace-target'].value, '198.51.100.7');
    assert.equal(nodes['run-test'].disabled, false);
    await miss();
    await refresh();
    assert.equal(nodes['run-test'].disabled, false);
    assert.match(nodes['test-results'].textContent, /Destination reached/);

    // The Pi restarted while the phone could not reach it. Generations can match.
    running = nodes['run-test'].click();
    await miss();
    health.instance = 'restarted';
    await refresh();
    assert.equal(posts[1].options.signal.aborted, true);
    assert.equal(nodes['test-results'].textContent, '');
    assert.equal(nodes['trace-target'].value, '');
    complete({});
    await running;
});

test('a brief monitor fault on the same cable keeps targets, results and a running test', async () => {
    const faults = {
        listener: api => { api.health.listeners.mdns = 'error'; },
        address: api => { Object.assign(api.ip, {ip: 'Unknown', dns: []}); api.health.network_manager = 'error'; }
    };
    for (const [name, fault] of Object.entries(faults)) {
        const {api, nodes, actions, posts, refresh} = await dashboard();
        api.ip.dns = ['192.0.2.8'];
        await refresh();
        const good = structuredClone(api);
        const fail = async () => {
            fault(api);
            api.health.status = 'degraded';
            api.ping_gateway = null;
            await refresh();
            assert.equal(nodes['run-test'].disabled, true, name);
        };
        const recover = async (changes = {}) => {
            Object.assign(api, structuredClone(good));
            Object.assign(api.health, changes.health);
            Object.assign(api.ip, changes.ip);
            await refresh();
        };
        const typed = () => [nodes['ping-target'].value, nodes['trace-target'].value];
        const type = () => { nodes['ping-target'].value = '203.0.113.7'; nodes['trace-target'].value = '198.51.100.7'; };
        nodes['tool-trace'].click();
        type();
        let complete;
        actions['/api/connectivity'] = () => new Promise(resolve => { complete = resolve; });
        const running = nodes['run-test'].click();
        await fail();
        assert.match(nodes['test-status'].textContent, /Tracing/);
        await recover();
        assert.equal(posts[0].options.signal.aborted, false, name);
        complete({mode: 'trace', target: '198.51.100.7', trace: {status: 'reached', hops: []}});
        await running;
        assert.match(nodes['test-results'].textContent, /Destination reached/);

        // With no test running, say why the button is off and keep the last result.
        await fail();
        assert.match(nodes['test-status'].textContent, /Waiting for Ethernet readings/);
        assert.match(nodes['test-results'].textContent, /Destination reached/);
        await recover();
        assert.equal(nodes['test-status'].textContent, '');
        assert.equal(nodes['run-test'].disabled, false);
        assert.match(nodes['test-results'].textContent, /Destination reached/);
        assert.deepEqual(typed(), ['203.0.113.7', '198.51.100.7'], name);

        // A fault must not hide a real change that happens during it.
        await fail();
        await recover({ip: {ip: '192.0.2.77'}});
        assert.deepEqual(typed(), ['192.0.2.1', ''], name);
        assert.equal(nodes['test-results'].textContent, '');
        await recover();
        type();
        await fail();
        await recover({health: {generation: 2}});
        assert.deepEqual(typed(), ['192.0.2.1', ''], name);
    }
});

test('targets typed while unplugged survive until the next port, then clear when it goes', async () => {
    const {api, nodes, refresh} = await dashboard();
    const unplug = async () => {
        Object.assign(api.health, {link: 'down', network_manager: 'no-link', generation: api.health.generation + 1});
        api.ip.ip = 'Unknown';
        api.ping_gateway = null;
        await refresh();
    };
    const connect = async () => {
        Object.assign(api.health, {link: 'up', network_manager: 'starting', generation: api.health.generation + 1});
        await refresh();
        api.health.network_manager = 'ok';
        api.ip.ip = '198.51.100.20';
        api.ping_gateway = '198.51.100.1';
        await refresh();
    };
    await unplug();
    assert.equal(nodes['ping-target'].value, '');
    for (const id of ['ping-target', 'trace-target']) {
        nodes[id].value = '203.0.113.7';
        nodes[id].input();
    }
    await refresh();
    await connect();
    for (const id of ['ping-target', 'trace-target']) assert.equal(nodes[id].value, '203.0.113.7');
    await unplug();
    for (const id of ['ping-target', 'trace-target']) assert.equal(nodes[id].value, '');
    await connect();
    assert.equal(nodes['ping-target'].value, '198.51.100.1');
});

test('a port without an address cannot pass its Ping or Trace targets to another port', async () => {
    for (const transition of ['unplug', 'fast move', 'restart', 'same port']) {
        const {api, nodes, refresh, posts} = await dashboard();
        api.ip.ip = 'Unknown';
        api.ping_gateway = null;
        api.health.generation++;
        await refresh();
        for (const id of ['ping-target', 'trace-target']) {
            nodes[id].value = '192.0.2.50';
            nodes[id].input();
        }
        await refresh();
        if (transition === 'unplug') {
            api.health.link = 'down';
            api.health.generation++;
            await refresh();
            assert.equal(nodes['ping-target'].value, '');
            assert.equal(nodes['trace-target'].value, '');
            api.health.link = 'up';
        }
        if (transition === 'restart') api.health.instance = 'restarted';
        if (transition === 'fast move' || transition === 'unplug') api.health.generation++;
        api.ip.ip = '198.51.100.20';
        api.ping_gateway = '198.51.100.1';
        await refresh();
        const same = transition === 'same port';
        assert.equal(nodes['ping-target'].value, same ? '192.0.2.50' : api.ping_gateway, transition);
        assert.equal(nodes['trace-target'].value, same ? '192.0.2.50' : '', transition);
        assert.deepEqual(posts, []);
    }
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

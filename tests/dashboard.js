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
    addEventListener(event, handler) { this[event] = handler; }
}

async function dashboard() {
    const nodes = Object.fromEntries([...html.matchAll(/\bid="([^"]+)"/g)].map(m => [m[1], new Node()]));
    const api = {
        health: {status: 'ok', version: '0.5', link: 'up', active: false, generation: 1, now: 200,
                 listeners: {lldp: 'running', cdp: 'running', mdns: 'running'}},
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
            getElementById: id => nodes[id],
            createElement: tag => { assert.notEqual(tag, 'a'); return new Node(); },
            createElementNS: (ns, tag) => { assert.ok(['svg', 'path'].includes(tag)); return new Node(); },
            createDocumentFragment: () => new Node()
        },
        fetch: async url => {
            assert.equal(url, '/api/snapshot');
            return {ok: api.health != null, json: () => structuredClone(api)};
        },
        AbortController, setTimeout, clearTimeout, setInterval: () => {}
    });
    await new Promise(resolve => setImmediate(resolve));
    const show = name => {
        nodes['tab-' + name].click();
        return nodes[name].textContent;
    };
    return {api, nodes, show, refresh: nodes.refresh.click};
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

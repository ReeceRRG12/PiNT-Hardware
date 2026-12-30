'use strict';

const byId = id => document.getElementById(id);
const panels = {ip: overview, interface: linkHealth, neighbours, mdns, dhcp};
let selected = 'ip';
let snapshot = null;
let pending = 'Loading…';

// Captured names, descriptions and options must only ever become plain text.
function element(tag, className, text) {
    const node = document.createElement(tag);
    node.className = className;
    if (text != null) node.textContent = text;
    return node;
}

function field(label, value, colour = '') {
    const row = element('div', 'field');
    const missing = value == null || value === '' || value === 'Unknown';
    row.append(element('span', 'label dim', label),
               element('span', 'value ' + (missing ? 'dim' : colour), missing ? 'Unknown' : value));
    return row;
}

const heading = title => element('h2', '', title);
const message = text => element('p', 'message dim', text);
function card(panel, title, css = '') {
    const box = element('article', css);
    if (title) box.append(heading(title));
    panel.append(box);
    return box;
}
function reading(label, value, colour = '') {
    const item = element('div', '');
    item.append(element('small', '', label), element('strong', colour, value ?? 'Unknown'));
    return item;
}

function duration(seconds) {
    if (!Number.isFinite(seconds)) return 'Unknown';
    if (seconds < 60) return Math.floor(seconds) + 's';
    if (seconds < 3600) return Math.floor(seconds / 60) + 'm ' + Math.floor(seconds % 60) + 's';
    return Math.floor(seconds / 3600) + 'h ' + Math.floor(seconds / 60) % 60 + 'm';
}

function overview(panel, d, health) {
    const summary = card(panel, '', 'summary');
    const {neighbours, session, interface: iface} = snapshot;
    const up = health.link === 'up';
    const first = up && (neighbours?.find(n => n.protocol === 'LLDP') ?? neighbours?.[0]);
    const head = element('div', 'card-head');
    head.append(heading(first ? 'Switch port' : 'Ethernet · eth0'));
    if (first) head.append(element('span', 'badge green', first.protocol));
    summary.append(head);
    if (first) {
        summary.append(element('div', 'port green', first.port_id || 'Unknown port'),
            element('div', 'switch-name', first.system_name || first.chassis_id));
        if (neighbours.length > 1) {
            summary.append(element('small', '', '+' + (neighbours.length - 1) + ' more in Switch'));
        }
    } else {
        const listening = ['lldp', 'cdp'].some(key => health.listeners[key] === 'running');
        const title = up ? 'Link up' : health.link === 'down' ? 'No link' : 'Link unknown';
        summary.append(element('div', 'port', title), element('p', 'switch-name',
            up ? (listening ? 'Waiting for a switch announcement' : 'No switch listeners available')
               : 'Check the Ethernet connection.'));
    }
    const stats = element('div', 'readings');
    stats.append(reading('VLAN', first?.vlan_id), reading('Link speed', speed(iface.speed_mbps)),
        reading('Session', duration(session.age_seconds)));
    summary.append(stats);
    traffic(panel, iface, session);
    device(card(panel, '', 'device'), d, health);
    const listeners = card(panel, 'Diagnostics');
    for (const [name, state] of Object.entries(health.listeners)) {
        listeners.append(field(name === 'mdns' ? 'mDNS' : name.toUpperCase(), state, state === 'running' ? 'green' : 'amber'));
    }
    listeners.append(field('NetworkManager', health.network_manager === 'no-link' ? 'No link' : health.network_manager),
        field('mDNS services', up ? snapshot.mdns?.length : null),
        field('Discovery', health.active ? 'Active' : 'Passive'));
    if (health.status === 'degraded') listeners.append(element('p', 'hint', 'Run pint-check over SSH for local diagnostics.'));
}

function speed(mbps) {
    return mbps > 0 ? (mbps >= 1000 ? mbps / 1000 + ' Gbps' : mbps + ' Mbps') : null;
}

function traffic(panel, d, session) {
    const box = card(panel, '', 'traffic');
    const samples = session.samples;
    const head = element('div', 'card-head');
    // Sampling can pause. The snapshot has no timestamps for individual readings.
    const count = samples.length === 1 ? '1 sample' : samples.length + ' samples';
    head.append(heading('Traffic'), element('small', '', samples.length ? count : ''));
    const values = element('div', 'readings');
    values.append(reading('↓ RX', rate(d.rx_bps), 'green'), reading('↑ TX', rate(d.tx_bps), 'blue'));
    box.append(head, values);
    if (samples.length < 2 || !samples.some(s => Number.isFinite(s.rx_bps) || Number.isFinite(s.tx_bps))) {
        box.append(element('p', 'hint', snapshot.health.link === 'up' ? 'Waiting for rate samples…' : 'Waiting for Ethernet.'));
        return;
    }
    const svg = tag => document.createElementNS('http://www.w3.org/2000/svg', tag);
    const chart = svg('svg');
    chart.setAttribute('class', 'graph');
    chart.setAttribute('viewBox', '0 0 360 96');
    chart.setAttribute('preserveAspectRatio', 'none');
    chart.setAttribute('role', 'img');
    const peak = Math.max(0, ...samples.flatMap(s => [s.rx_bps ?? 0, s.tx_bps ?? 0]));
    chart.setAttribute('aria-label', 'Receive and transmit rates. Peak ' + rate(peak));
    for (const [key, colour] of [['rx_bps', 'green'], ['tx_bps', 'blue']]) {
        const path = svg('path');
        let move = true;
        let points = '';
        samples.forEach((sample, i) => {
            if (!Number.isFinite(sample[key])) { move = true; return; }
            const x = (i * 360 / (samples.length - 1)).toFixed(1);
            const y = (94 - sample[key] / Math.max(1, peak) * 90).toFixed(1);
            points += (move ? 'M' : 'L') + x + ' ' + y;
            move = false;
        });
        path.setAttribute('class', colour);
        path.setAttribute('d', points);
        chart.append(path);
    }
    box.append(chart, element('small', '', 'Peak ' + rate(peak)));
}

function device(panel, d, health) {
    panel.append(heading('This device · eth0'), field('Hostname', d.hostname),
        field('IP', d.ip), field('Subnet', d.subnet), field('Gateway', d.gateway),
        field('DNS', d.dns?.join(', ')));
    if (d.domain && d.domain !== 'Unknown') panel.append(field('Domain', d.domain));
    panel.append(field('MAC', d.mac),
        field('Addressing', d.dhcp_enabled == null ? null : d.dhcp_enabled ? 'DHCP' : 'Static'));
    if (d.dhcp_server && d.dhcp_server !== 'Unknown') panel.append(field('DHCP server', d.dhcp_server));
    panel.append(field('PiNT version', health.version));
}

function rate(bps) {
    if (!Number.isFinite(bps) || bps < 0) return null;
    if (bps >= 1e9) return (bps / 1e9).toFixed(1) + ' Gbps';
    if (bps >= 1e6) return (bps / 1e6).toFixed(1) + ' Mbps';
    if (bps >= 1e3) return (bps / 1e3).toFixed(1) + ' kbps';
    return bps + ' bps';
}

const flowStates = {
    off: 'Off', 'no-link': 'No wired link', waiting: 'Waiting for address', missing: 'Engine missing',
    incompatible: 'Incompatible version', ready: 'Ready to start', starting: 'Starting',
    listening: 'Listening', active: 'Test active', stopping: 'Stopping', expired: 'Expired',
    interrupted: 'Interrupted', failed: 'Failed'
};

// Keep the guide mounted so polling leaves it open and commands can be selected.
function flowStatus(flow, health, iface) {
    const panel = byId('flow');
    panel.hidden = !flow;
    if (!flow) return;
    const running = ['listening', 'active'].includes(flow.state);
    const pendingStop = running || ['starting', 'stopping'].includes(flow.state);
    const standard = flow.mode === 'standard';
    const utc = seconds => new Date(seconds * 1000).toLocaleTimeString('en-GB', {timeZone: 'UTC'});
    const stale = running && (health.link !== 'up' || !Number.isFinite(flow.updated) ||
        Math.abs(health.now - flow.updated) > 8 || !(flow.remaining > 0));
    const live = running && !stale;
    const label = byId('flow-state');
    panel.className = pendingStop ? 'wide summary' : 'wide';
    const role = standard ? 'Standard iPerf3' : flow.mode === 'managed' ? 'Managed Flow' : 'Wired server';
    byId('flow-role').textContent = 'Flow · ' + role;
    label.className = live ? 'green' : ['off', 'ready'].includes(flow.state) ? 'dim' : 'amber';
    const state = stale ? 'Status stale' : flowStates[flow.state] ?? 'Unknown';
    if (label.textContent !== state) label.textContent = state;
    byId('flow-updated').textContent = Number.isFinite(flow.updated)
        ? 'Updated ' + utc(flow.updated) + ' UTC' : 'Update time unknown';
    byId('flow-stop').hidden = !pendingStop;
    byId('flow-warning').textContent = flow.warning || '';

    // Only put a literal dotted quad and a bounded numeric port in copyable commands.
    const address = typeof flow.address === 'string' && flow.address.split('.').length === 4 &&
        flow.address.split('.').every(s => /^(0|[1-9]\d{0,2})$/.test(s) && Number(s) <= 255);
    const target = live && address && Number.isInteger(flow.port) && flow.port >= 5201 && flow.port <= 5204;
    byId('flow-target').textContent = target ? flow.address + ':' + flow.port : '';
    const lease = byId('flow-lease');
    lease.replaceChildren();
    if (live) lease.append(reading('Link', speed(iface?.speed_mbps)),
        reading(flow.one_off ? 'One-off · left' : 'Time left', flow.remaining + 's'),
        reading('Expiry UTC', Number.isFinite(flow.expires) ? utc(flow.expires) : null));

    byId('flow-standard').hidden = !standard;
    byId('flow-start').textContent = standard && flow.state === 'ready' && address
        ? 'Over authorised SSH, run sudo pint-flow start --address ' + flow.address + ' and confirm the details.' : '';
    const command = standard && target ? 'iperf3 -c ' + flow.address + ' -p ' + flow.port + ' -b 10M -t 5' : '';
    byId('flow-clients').hidden = !command;
    if (byId('flow-upload').textContent !== command) {
        byId('flow-upload').textContent = command;
        byId('flow-download').textContent = command ? command + ' -R' : '';
    }
}

function linkHealth(panel, d, health) {
    const {session} = snapshot;
    traffic(panel, d, session);
    const link = card(panel, 'Link health · eth0');
    link.append(field('Link', health.link), field('Speed', speed(d.speed_mbps)),
        field('Duplex', d.duplex), field('Session', duration(session.age_seconds)));
    for (const current of [true, false]) {
        const box = card(panel, current ? 'This connection' : 'Interface totals');
        for (const key of (current ? ['errors', 'dropped'] : ['errors', 'dropped', 'packets'])) {
            for (const dir of ['rx', 'tx']) {
                const name = dir + '_' + key;
                const count = current ? session[name] : d[name + '_total'];
                const colour = key === 'packets' ? '' : count === 0 ? 'green' : 'amber';
                box.append(field(dir.toUpperCase() + ' ' + key, count?.toLocaleString('en-GB'), colour));
            }
        }
        if (current) box.append(element('p', 'hint', 'Starts again when the cable moves or PiNT restarts.'));
    }
}

// Use the Pi's clock or monotonic age. A phone and an offline Pi may disagree.
function age(seconds) {
    if (!Number.isFinite(seconds) || seconds < 0) return 'Unknown';
    if (seconds < 60) return Math.floor(seconds) + 's ago';
    if (seconds < 3600) return Math.floor(seconds / 60) + 'm ago';
    return Math.floor(seconds / 3600) + 'h ago';
}

function neighbours(panel, records, health) {
    if (!records.length) {
        const live = ['lldp', 'cdp'].filter(key => health.listeners[key] === 'running');
        panel.append(message(live.length ? 'Listening for ' + live.join(' / ').toUpperCase() + '…'
                                          : 'No active neighbour listeners.'));
        return;
    }

    for (const n of records) {
        const card = element('article', 'neighbour');
        const title = element('h3', 'neighbour-title');
        title.append(element('span', n.protocol === 'CDP' ? 'badge blue' : 'badge green', n.protocol),
                     element('span', '', n.system_name || n.chassis_id || 'Unknown'));
        card.append(title, field('Port', n.port_id, 'green'));
        if (n.port_description) card.append(field('Port label', n.port_description));
        if (n.vlan_id != null) card.append(field('VLAN', n.vlan_id));
        card.append(field('Mgmt IP', n.mgmt_ip), field('Chassis', n.chassis_id));
        if (n.model) card.append(field('Model', n.model));
        if (n.system_description) card.append(field('Description', n.system_description));
        if (n.ttl != null) card.append(field('TTL', n.ttl + 's'));
        card.append(field('Last seen', age(n.age_seconds ?? (health.now - n.last_seen))));
        panel.append(card);
    }
}

function mdns(panel, services, health) {
    if (!services.length) {
        panel.append(message(health.listeners.mdns === 'running' ? 'Listening for mDNS…'
                                                                : 'mDNS listener unavailable.'));
        return;
    }
    panel = card(panel, '', 'wide');
    panel.append(heading(services.length + (services.length === 1 ? ' service' : ' services')));
    const known = d => Boolean(d.ip && d.ip !== 'Unknown');
    services.sort((a, b) => known(b) - known(a) || (a.friendly || '').localeCompare(b.friendly || ''));
    for (const d of services) {
        const row = element('div', 'service');
        const name = element('div', '', d.friendly || d.instance || 'Unknown');
        name.append(element('small', 'dim', d.type));
        const ip = element('div', known(d) ? 'value blue' : 'value dim', d.ip || 'Unknown');
        ip.append(element('small', 'dim', age(d.age_seconds ?? (health.now - d.last_seen))));
        row.append(name, ip);
        panel.append(row);
    }
}

function dhcp(panel, d, health) {
    panel = card(panel, '', 'wide');
    const notices = {
        'no-link': 'Waiting for Ethernet.',
        waiting: 'Waiting to query DHCP…',
        probing: 'Waiting for a DHCP offer…',
        timeout: 'No DHCP offer received before timeout.',
        error: health.active ? 'DHCP query failed. Check the PiNT service log.'
                             : 'Unable to read the Ethernet lease from NetworkManager.'
    };
    const passive = d.status === 'passive';
    if (!passive && d.status !== 'offer') {
        panel.append(message(notices[d.status] || 'DHCP information unavailable.'));
        return;
    }
    panel.append(heading(passive ? 'Lease options · passive' : 'DHCP offer'));
    if (!d.options?.length) {
        panel.append(message(passive ? 'No Ethernet lease options available. No probe sent.'
                                     : 'Offer received without options.'));
        return;
    }
    if (!passive && d.fetched_at) panel.append(field('Received', age(health.now - d.fetched_at)));
    for (const option of d.options) {
        const colour = option.flag === 'notable' ? 'amber' : '';
        panel.append(field('[' + option.option + '] ' + option.label, option.value, colour));
    }
}

function draw() {
    // Leave the Link controls mounted while fresh readings arrive.
    const panel = byId(selected === 'interface' ? 'interface-readings' : selected);
    const health = snapshot?.health;
    if (selected === 'interface') flowStatus(snapshot?.flow, health, snapshot?.interface);
    const data = snapshot?.[selected];
    const content = document.createDocumentFragment();
    if (!health) {
        content.append(message(pending));
    } else if (health.link !== 'up' && ['neighbours', 'mdns', 'dhcp'].includes(selected)) {
        content.append(message(health.link === 'down' ? 'Waiting for Ethernet.' : 'Ethernet state unknown.'));
    } else if (data == null) {
        content.append(message('Readings unavailable. Retrying…'));
    } else {
        panels[selected](content, data, health);
    }
    panel.replaceChildren(content);
}

function status(health) {
    const link = byId('link');
    link.className = health?.link === 'up' ? 'green' : health?.link === 'down' ? 'red' : 'amber';
    const linkText = health ? 'Link ' + health.link : 'Offline';
    if (link.textContent !== linkText) link.textContent = linkText;
    byId('mode').textContent = health ? (health.active ? 'Active' : 'Passive') : '';
    const faults = Object.entries(health?.listeners || {}).filter(([, state]) => state !== 'running')
        .map(([name, state]) => name.toUpperCase() + ' ' + state);
    if (health?.network_manager === 'error') faults.push('NetworkManager unavailable');
    const notice = faults.join(' · ') ||
        (health?.status === 'degraded' ? 'PiNT service degraded' : health?.status === 'starting' ? 'Starting…' : '');
    if (byId('notice').textContent !== notice) byId('notice').textContent = notice;
    byId('version').textContent = health ? 'v' + health.version : '';
    for (const key of ['neighbours', 'mdns']) {
        const count = health?.link === 'up' && snapshot?.[key]?.length;
        byId('count-' + key).textContent = count ? (count > 99 ? '99+' : String(count)) : '';
    }
}

async function read(name, signal) {
    try {
        const response = await fetch('/api/' + name, {signal, cache: 'no-store'});
        return response.ok ? await response.json() : null;
    } catch {
        return null;
    }
}

// Manual actions never run as part of polling or when a tab opens.
async function action(name, body, controller = new AbortController()) {
    const timeout = setTimeout(() => controller.abort(), 20000);
    let response, data;
    try {
        response = await fetch('/api/' + name, {
            method: 'POST', cache: 'no-store', mode: 'same-origin', redirect: 'error',
            headers: {'Content-Type': 'application/json', 'X-PiNT-Action': '1'},
            signal: controller.signal, body: JSON.stringify(body)
        });
        data = await response.json();
    } catch {
        throw new Error(controller.signal.aborted ? 'Request timed out. Try again.' : 'Cannot reach PiNT. Try again.');
    } finally {
        clearTimeout(timeout);
    }
    if (!response.ok) throw new Error(data?.error || 'Request failed. Try again.');
    return data;
}

function feedback(id, text, state = '') {
    const target = byId(id);
    target.setAttribute('data-state', state);
    if (target.textContent !== text) target.textContent = text;
}

const tools = {
    ping: {input: 'ping-target', label: 'Ping', hint: 'Send up to three pings.', progress: 'Pinging…'},
    trace: {input: 'trace-target', label: 'Trace', hint: 'Trace up to 12 hops.', progress: 'Tracing the route… Allow up to 15 seconds.'},
    nslookup: {input: 'test-hostname', label: 'Look up', hint: 'Look up IPv4 records using wired DNS.', progress: 'Looking up the name…'},
    combined: {input: 'test-hostname', label: 'Run test', hint: 'Ping the gateway and look up a DNS name.', progress: 'Checking the gateway and DNS…'}
};
const targets = ['ping-target', 'trace-target', 'test-hostname'];
let testMode = 'ping';
let testController = null;
const waiting = 'Waiting for Ethernet readings…';

function unavailable(data) {
    if (data?.health.link !== 'up') return 'Connect Ethernet to run a test.';
    if (data.health.status !== 'ok' || data.health.network_manager !== 'ok' ||
        !data.ip?.ip || data.ip.ip === 'Unknown') return waiting;
    return '';
}

function testControls(data) {
    const busy = testController !== null;
    byId('run-test').disabled = busy || Boolean(unavailable(data));
    for (const mode of Object.keys(tools)) byId('tool-' + mode).disabled = busy;
    for (const id of targets) byId(id).readOnly = busy;
    const fill = byId('fill-gateway');
    const gateway = data?.ping_gateway;
    const usingGateway = gateway && byId('ping-target').value === gateway;
    fill.hidden = testMode !== 'ping';
    fill.disabled = busy || !gateway || usingGateway;
    fill.textContent = !gateway ? 'No gateway' : usingGateway ? 'Using gateway' : 'Use gateway';
}

function clearTest(data) {
    byId('test-results').replaceChildren();
    feedback('test-status', unavailable(data));
    testControls(data);
}

// The last readings received, kept while PiNT is unreachable.
let lastReadings = null;

function syncTest(next) {
    const last = lastReadings;
    const newSession = next && last && (next.health.link !== last.health.link ||
        next.health.instance !== last.health.instance ||
        next.health.generation !== last.health.generation ||
        next.session.age_seconds < last.session.age_seconds);
    // A failed poll or a monitor fault says nothing about the cable. Compare again when readings return.
    if (!next || (last && !newSession && next.health.status === 'degraded')) {
        testControls(next);
        if (next && !testController) feedback('test-status', unavailable(next));
        return;
    }
    lastReadings = next;
    const wasReady = Boolean(last) && !unavailable(last);
    const ready = !unavailable(next);
    const changed = !last || ready !== wasReady || newSession ||
        next.ip.ip !== last.ip.ip || next.ping_gateway !== last.ping_gateway;
    if (!changed && next.ip.dns?.join() === last.ip.dns?.join()) {
        testControls(next);
        // Clear the note left by a fault. The last result still belongs to this port.
        if (!testController && byId('test-status').textContent === waiting) feedback('test-status', '');
        return;
    }
    testController?.abort();
    testController = null;
    if (changed) {
        const ping = byId('ping-target');
        // A connected port owns its targets even while waiting for DHCP.
        // Targets typed while unplugged still belong to the next port.
        if (wasReady || (newSession && last.health.link === 'up')) {
            ping.value = byId('trace-target').value = '';
        }
        ping.value ||= next.ping_gateway || '';
    }
    clearTest(next);
}

for (const [mode, tool] of Object.entries(tools)) {
    byId('tool-' + mode).addEventListener('click', () => {
        if (testController || mode === testMode) return;
        byId('tool-' + testMode).setAttribute('aria-pressed', 'false');
        testMode = mode;
        byId('tool-' + mode).setAttribute('aria-pressed', 'true');
        byId('test-explain').textContent = tool.hint + ' Only test authorised networks.';
        byId('test-label').setAttribute('for', tool.input);
        byId('test-label').textContent = tool.input === 'test-hostname' ? 'DNS name' : 'IPv4 address';
        for (const id of targets) byId(id).hidden = id !== tool.input;
        byId('run-test').textContent = tool.label;
        clearTest(snapshot);
    });
}

byId('fill-gateway').addEventListener('click', () => {
    if (testController || !snapshot?.ping_gateway) return;
    byId('ping-target').value = snapshot.ping_gateway;
    clearTest(snapshot);
});
for (const id of targets) {
    byId(id).addEventListener('input', () => clearTest(snapshot));
    byId(id).addEventListener('keydown', event => {
        if (event.key === 'Enter' && !event.isComposing) byId('run-test').click();
    });
}

const latency = ms => Number.isFinite(ms) ? ms.toFixed(1) + ' ms' : null;

function pingPanel(title, ping) {
    const panel = element('div', '');
    const statuses = {ok: 'Reachable', partial: 'Partial loss', timeout: 'No reply',
                      unavailable: 'Unavailable', error: 'Test failed'};
    panel.append(element('h3', '', title),
        field('Status', statuses[ping.status], ping.status === 'ok' ? 'green' : 'amber'));
    if (ping.sent > 0) {
        panel.append(field('Replies', ping.received + ' of ' + ping.sent),
            field('Packet loss', Number.isFinite(ping.loss_percent) ? ping.loss_percent + '%' : null),
            field('Mean latency', latency(ping.latency_ms)));
    }
    return panel;
}

function dnsPanel(hostname, dns, server) {
    const panel = element('div', '');
    const statuses = {ok: dns.addresses.length ? 'Resolved' : 'No IPv4 records',
                      nxdomain: 'Name not found', timeout: 'No reply',
                      unavailable: server === null ? 'No wired DNS server' : 'Unavailable', error: 'Lookup failed'};
    panel.append(element('h3', '', server === undefined ? 'DNS' : 'NSlookup'), field('Name', hostname));
    if (server) panel.append(field('Server', server));
    panel.append(field('Status', statuses[dns.status], dns.status === 'ok' && dns.addresses.length ? 'green' : 'amber'),
        field('Lookup time', latency(dns.latency_ms)));
    if (dns.addresses.length) panel.append(field('IPv4', dns.addresses.join(', ')));
    return panel;
}

function tracePanel(target, trace) {
    const panel = element('div', '');
    const statuses = {reached: 'Destination reached', limit: 'Trace limit reached',
                      unreachable: 'Unreachable', error: 'Trace failed'};
    panel.append(element('h3', '', 'Traceroute · ' + target),
        field('Status', statuses[trace.status], trace.status === 'reached' ? 'green' : 'amber'));
    for (const hop of trace.hops) {
        const row = element('div', 'hop');
        const detail = {timeout: 'No reply', unreachable: 'Unreachable', hop: 'Router',
                        reached: latency(hop.latency_ms) || 'Reached'};
        row.append(element('span', 'dim', hop.ttl), element('span', '', hop.address || '·'),
            element('span', hop.status === 'reached' ? 'green' : 'dim', detail[hop.status]));
        panel.append(row);
    }
    return panel;
}

function testResults(result) {
    const panels = [];
    if (result.ping) panels.push(pingPanel('Ping · ' + result.target, result.ping));
    if (result.trace) panels.push(tracePanel(result.target, result.trace));
    if (result.gateway) panels.push(pingPanel('Gateway', result.gateway));
    if (result.dns) panels.push(dnsPanel(result.target || result.hostname, result.dns, result.server));
    byId('test-results').replaceChildren(...panels);
}

byId('run-test').addEventListener('click', async () => {
    if (testController || unavailable(snapshot)) return;
    const tool = tools[testMode];
    const input = byId(tool.input);
    const target = input.value.trim();
    byId('test-results').replaceChildren();
    if (!target) {
        feedback('test-status', tool.input === 'test-hostname' ? 'Enter a DNS name to test.' : 'Enter an IPv4 address.', 'error');
        input.focus();
        return;
    }
    const body = testMode === 'combined' ? {hostname: target} : {
        mode: testMode, target, generation: snapshot.health.generation, expected_gateway: snapshot.ping_gateway
    };
    const current = new AbortController();
    testController = current;
    testControls(snapshot);
    feedback('test-status', tool.progress);
    try {
        const result = await action('connectivity', body, current);
        if (current !== testController) return;
        testResults(result);
        feedback('test-status', 'Test completed at ' + new Date().toLocaleTimeString('en-GB'));
    } catch (e) {
        if (current === testController) feedback('test-status', e.message, 'error');
    } finally {
        if (current === testController) {
            testController = null;
            testControls(snapshot);
        }
    }
});

// The resistive screen handles taps more reliably than drag gestures.
function bindPager(prefix) {
    const area = byId(prefix + 'content');
    const up = byId(prefix + 'page-up');
    const down = byId(prefix + 'page-down');
    const limit = () => Math.max(0, area.scrollHeight - area.clientHeight);
    function update() {
        up.disabled = area.scrollTop <= 0.5;
        down.disabled = area.scrollTop >= limit() - 0.5;
    }
    function move(direction) {
        const step = Math.round(area.clientHeight * 0.8);
        area.scrollTop = Math.max(0, Math.min(limit(), area.scrollTop + direction * step));
        update();
    }
    up.addEventListener('click', () => move(-1));
    down.addEventListener('click', () => move(1));
    area.addEventListener('scroll', update, {passive: true});
    // The viewport stays fixed when readings refresh or a Settings card expands.
    const observer = new ResizeObserver(update);
    observer.observe(area);
    for (const panel of area.children) observer.observe(panel);
    update();
}
if (document.body?.dataset?.kiosk === 'true') {
    bindPager('');
    bindPager('settings-');
}

const settings = byId('settings-dialog');
const displayModes = {
    headless: 'Headless (phone only)',
    kiosk: 'Kiosk + phone',
    starting: 'Kiosk starting…',
    error: 'Display error. Run pint-check on the Pi.',
    unknown: 'Display mode unknown'
};
let displayRequest;
byId('settings').addEventListener('click', async () => {
    settings.showModal();
    displayRequest?.abort();
    const request = new AbortController();
    displayRequest = request;
    feedback('display-mode', 'Checking display…');
    byId('display-drivers').textContent = '';
    const timeout = setTimeout(() => request.abort(), 4500);
    const data = await read('display', request.signal);
    clearTimeout(timeout);
    if (request !== displayRequest || !settings.open) return;
    if (!data || !Object.hasOwn(displayModes, data.mode)) {
        feedback('display-mode', 'Display status unavailable. Reopen Settings to retry.', 'error');
        return;
    }
    feedback('display-mode', displayModes[data.mode], data.mode === 'error' ? 'error' : '');
    if (typeof data.detected === 'boolean') {
        byId('display-drivers').textContent = data.detected
            ? 'Display and touch drivers detected.'
            : 'The Pi hasn’t detected both drivers. First-time kiosk setup may need a reboot.';
    }
});
byId('close-settings').addEventListener('click', () => settings.close());
function selectCommand(id) {
    // The hotspot runs over HTTP. Native selection works without clipboard privileges.
    const range = document.createRange();
    range.selectNodeContents(byId(id));
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
}
byId('select-command').addEventListener('click', () => selectCommand('hotspot-command'));
byId('select-display-command').addEventListener('click', () => selectCommand('display-command'));
const themes = ['dark', 'light', 'contrast'];
function applyTheme(value) {
    const active = themes.includes(value) ? value : 'dark';
    document.documentElement.setAttribute('data-theme', active);
    for (const theme of themes) {
        byId('theme-' + theme).setAttribute('aria-pressed', String(theme === active));
    }
}
function restoreTheme() {
    try { return localStorage.getItem('pint.theme'); }
    catch { return 'dark'; }
}
applyTheme(restoreTheme());
for (const theme of themes) {
    byId('theme-' + theme).addEventListener('click', () => {
        applyTheme(theme);
        try { localStorage.setItem('pint.theme', theme); }
        catch { byId('theme-status').textContent = 'This browser cannot save the theme after reload.'; }
    });
}

byId('check-updates').addEventListener('click', async () => {
    const button = byId('check-updates');
    if (button.disabled) return;
    button.disabled = true;
    feedback('update-status', 'Checking GitHub…');
    try {
        const {current, latest, available} = await action('updates', {});
        const info = available ? 'v' + latest + ' is available. Installed v' + current + '.'
                               : 'Running v' + current + '. No newer release available.';
        feedback('update-status', info, 'ok');
    } catch (e) {
        feedback('update-status', e.message, 'error');
    } finally {
        button.disabled = false;
    }
});

byId('create-report').addEventListener('click', async () => {
    const button = byId('create-report');
    if (button.disabled) return;
    button.disabled = true;
    const link = byId('download-report');
    const preview = byId('report-preview');
    if (link.href) URL.revokeObjectURL(link.href);
    link.removeAttribute('href');
    link.hidden = preview.hidden = true;
    preview.textContent = '';
    feedback('report-status', 'Preparing report…');
    try {
        const {report} = await action('support', {});
        if (typeof report !== 'string' || !report.trim()) throw new Error('No report available.');
        preview.textContent = report;
        preview.hidden = false;
        link.href = URL.createObjectURL(new Blob([report], {type: 'text/plain;charset=utf-8'}));
        link.hidden = false;
        feedback('report-status', 'Report ready for review.', 'ok');
    } catch (e) {
        feedback('report-status', e.message, 'error');
    } finally {
        button.disabled = false;
    }
});

async function refresh() {
    const button = byId('refresh');
    if (button.disabled) return;
    button.disabled = true;
    const request = new AbortController();
    const timeout = setTimeout(() => request.abort(), 4500);
    try {
        // The server builds all panels under one lock for a single cable session.
        const next = await read('snapshot', request.signal);
        syncTest(next?.health && next.session ? next : null);
        if (!next?.health || !next.session) {
            snapshot = null;
            pending = 'PiNT unreachable. Retrying…';
        } else {
            if (next.health.generation !== snapshot?.health.generation) byId('content').scrollTop = 0;
            snapshot = next;
        }
        status(snapshot?.health);
        draw();
    } finally {
        clearTimeout(timeout);
        button.disabled = false;
    }
}

for (const key of Object.keys(panels)) {
    byId('tab-' + key).addEventListener('click', () => {
        byId('tab-' + selected).setAttribute('aria-pressed', 'false');
        byId(selected).hidden = true;
        selected = key;
        byId('tab-' + key).setAttribute('aria-pressed', 'true');
        byId(key).hidden = false;
        draw();
        byId('content').scrollTop = 0;
    });
}
function tickClock() {
    byId('clock').textContent = new Date().toLocaleTimeString('en-GB', {hour12: false});
}
tickClock();
setInterval(tickClock, 1000);
byId('refresh').addEventListener('click', refresh);
refresh();
setInterval(refresh, 3000);

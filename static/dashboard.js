'use strict';

const byId = id => document.getElementById(id);
const panels = {ip: device, interface: linkHealth, neighbours, mdns, dhcp};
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

function linkHealth(panel, d, health) {
    panel.append(heading('Link health · eth0'), field('Link', health.link),
        field('Speed', d.speed_mbps > 0 ? d.speed_mbps + ' Mbps' : null),
        field('Duplex', d.duplex), field('RX rate', rate(d.rx_bps)), field('TX rate', rate(d.tx_bps)));
    panel.append(heading('Interface totals'));
    for (const key of ['errors', 'dropped', 'packets']) {
        for (const dir of ['rx', 'tx']) {
            const total = d[dir + '_' + key + '_total'];
            const colour = key === 'packets' ? '' : total === 0 ? 'green' : 'amber';
            panel.append(field(dir.toUpperCase() + ' ' + key, total?.toLocaleString('en-GB'), colour));
        }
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
    panel.append(heading(records.length + (records.length === 1 ? ' neighbour' : ' neighbours')));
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
    const panel = byId(selected);
    const health = snapshot?.health;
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
    for (const [key, label] of [['neighbours', 'L2'], ['mdns', 'mDNS']]) {
        const count = health?.link === 'up' && snapshot?.[key]?.length;
        byId('tab-' + key).textContent = count ? label + '(' + (count > 99 ? '99+' : count) + ')' : label;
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

async function refresh() {
    const button = byId('refresh');
    if (button.disabled) return;
    button.disabled = true;
    const request = new AbortController();
    const timeout = setTimeout(() => request.abort(), 4500);
    try {
        // Never combine observations from opposite sides of a cable change.
        const before = await read('health', request.signal);
        const next = {};
        if (before) {
            await Promise.all(Object.keys(panels).map(async name => {
                next[name] = await read(name, request.signal);
            }));
        }
        const after = before && await read('health', request.signal);
        if (!after) {
            snapshot = null;
            pending = 'PiNT unreachable. Retrying…';
        } else if (before.generation !== after.generation || before.link !== after.link) {
            snapshot = null;
            pending = 'Ethernet changed. Refreshing…';
        } else {
            snapshot = {...next, health: after};
        }
        status(after);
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
setInterval(refresh, 5000);

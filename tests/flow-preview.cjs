// Optional offline Chrome check. Use PYTHON for the project venv and Playwright for Node.
const {chromium} = require('playwright');
const {execFileSync} = require('node:child_process');
const assert = require('node:assert/strict');

// Flask renders both templates and serves simulated readings without a listening socket.
const fixtures = JSON.parse(execFileSync(process.env.PYTHON || '.venv/bin/python', ['-B', '-c', `
import json, sys
sys.path.insert(0, 'tests')
from preview import preview, SCENES, app
def forbidden(*args):
    raise AssertionError("Live endpoint read")
app.flow.status = app.flow.environment = forbidden
server = preview()
server.testing = True
client = server.test_client()
assert client.get('/api/flow-context').status_code == 404
assert client.get('/api/health').status_code == 200
for action in ('start', 'stop'):
    assert client.post('/api/' + action).status_code == 404
pages = {path: client.get(path).get_data(as_text=True) for path in ('/', '/kiosk')}
for scene in SCENES:
    server.config['FLOW_DEMO'] = scene
    pages[scene] = client.get('/api/snapshot').get_json()
print(json.dumps(pages))
`]));

async function check(browser, width, height, path) {
    const page = await browser.newPage({viewport: {width, height}, serviceWorkers: 'block'});
    let scene = 'off';
    const origin = 'http://127.0.0.1';
    await page.route('**/*', route => {
        const url = new URL(route.request().url());
        if (url.origin !== origin) return route.abort();
        if (url.pathname === path) return route.fulfill({contentType: 'text/html', body: fixtures[path]});
        if (url.pathname === '/api/snapshot') return route.fulfill({json: fixtures[scene]});
        if (url.pathname.startsWith('/static/')) return route.fulfill({path: '.' + url.pathname});
        return route.abort();
    });
    await page.goto(origin + path);
    await page.click('#tab-interface');
    for (const [key, label] of Object.entries({off: 'Off', 'no-link': 'No wired link', busy: 'Failed',
                                               expired: 'Expired', listening: 'Listening', power: 'Listening'})) {
        scene = key;
        await page.click('#refresh');
        await page.waitForSelector('#refresh:enabled');
        assert.equal(await page.textContent('#flow-state'), label);
        const live = label === 'Listening';
        assert.equal(await page.textContent('#flow-target'), live ? '192.0.2.14:5201' : '');
        if (key === 'power') assert.match(await page.textContent('#flow-warning'), /Low voltage now/);
        const area = await page.locator('#content').boundingBox();
        const panel = await page.locator('#flow').boundingBox();
        assert.ok(panel.height <= area.height && (!live || panel.y + panel.height <= area.y + area.height));
        assert.ok(await page.locator('#content').evaluate(n => n.scrollWidth === n.clientWidth));
        console.log(width, key, 'card height', panel.height, 'available', area.height);
    }
    await page.click('#flow-guide summary');
    assert.ok(await page.isVisible('#flow-download'));
    assert.ok(await page.locator('#content').evaluate(n => n.scrollWidth === n.clientWidth));
    await page.close();
}

(async () => {
    const browser = await chromium.launch({channel: 'chrome'});
    try {
        await check(browser, 390, 844, '/');
        await check(browser, 320, 480, '/kiosk');
    } finally {
        await browser.close();
    }
})();

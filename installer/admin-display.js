'use strict';

const $ = id => document.getElementById(id);
let key = location.hash.slice(1);
history.replaceState(null, '', '/');
const form = $('change');
const apply = $('apply');
const report = message => { $('status').textContent = message; };
const mode = () => form.elements.mode.value;
const valid = () => mode() === 'kiosk' || mode() === 'headless';

function closeForm(message) {
    key = '';
    form.hidden = true;
    form.reset();
    report(message);
}

if (!key) closeForm('Use the private link printed by the SSH command in Settings.');
form.addEventListener('change', () => {
    apply.disabled = !key || !valid();
});
form.addEventListener('submit', async event => {
    event.preventDefault();
    if (!key || apply.disabled || !valid()) return;
    const value = mode();
    const label = value === 'kiosk' ? 'Kiosk + phone' : 'Headless (phone only)';
    apply.disabled = true;
    $('display-modes').disabled = true;
    report('Applying display settings. Keep SSH open until this finishes.');
    try {
        const response = await fetch('/display', {
            method: 'POST', headers: {'X-PiNT-Session': key, 'Content-Type': 'text/plain'},
            body: value, cache: 'no-store', mode: 'same-origin', credentials: 'omit', redirect: 'error'
        });
        if (response.status === 200) closeForm(label + ' applied. You can close this window.');
        else if (response.status === 202) closeForm(label + ' saved. Reboot the Pi when ready to finish setup.');
        else if (response.status === 409) closeForm('PiNT is busy. Start a new SSH session when the other change finishes.');
        else if (response.status === 403 || response.status === 410) closeForm('Session invalid or expired. Start a new SSH session.');
        else closeForm('Display change unsuccessful. Check the SSH window and start a new session.');
    } catch {
        closeForm('Session closed or expired. Check the SSH window to confirm the result.');
    }
});

'use strict';
const $ = id => document.getElementById(id);
let key = location.hash.slice(1);
history.replaceState(null, '', '/');
const report = message => { $('status').textContent = message; };
const closeForm = message => {
    key = '';
    $('change').reset();
    $('change').hidden = true;
    report(message);
};
if (!key) closeForm('Use the private link printed by the SSH command in Settings.');
else $('apply').disabled = false;
$('show').addEventListener('change', () => {
    $('password').type = $('confirm').type = $('show').checked ? 'text' : 'password';
});
$('change').addEventListener('submit', async event => {
    event.preventDefault();
    if (!key || $('apply').disabled) return;
    const value = $('password').value;
    if (!/^[A-Za-z0-9 ._!@+=?-]{12,63}$/.test(value) || value.trim() !== value || value.includes('  ')) {
        report('Check the permitted characters. Use one space between words and none at either end.');
        return;
    }
    if (value !== $('confirm').value) {
        report('The two passwords do not match.');
        return;
    }
    $('apply').disabled = true;
    report('Applying Wi-Fi settings. Keep the SSH window open.');
    try {
        const response = await fetch('/password', {
            method:'POST', headers:{'X-PiNT-Session':key,'Content-Type':'text/plain'},
            body:value, cache:'no-store', credentials:'omit', redirect:'error'
        });
        if (response.status === 200) closeForm('Password changed. Rejoin PiNT with the new password.');
        else if (response.status === 204) closeForm('This was already the current password. Nothing changed.');
        else if (response.status === 409) closeForm('Another installation is running. Try again later.');
        else closeForm('Change unsuccessful. Check the SSH window and start a new session.');
    } catch {
        closeForm('Connection closed. Check the SSH window to confirm the result.');
    }
});

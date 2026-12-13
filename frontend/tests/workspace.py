"""Playwright against a real local API. Only run through check.sh browser."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, 'services/internal/api')
import acceptance as api

assert __debug__ and os.environ['PGHOST'] == '127.0.0.1'
assert api.sql('SELECT marker FROM t04_test_cluster') == 't'
errors = []


def login(browser, actor, page=None):
    if page is None:
        page = browser.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(url)
    page.get_by_label('Access grant').fill(api.keys[actor])
    page.get_by_role('button', name='Sign in').click()
    page.get_by_text('Sign out', exact=True).wait_for()
    saved = page.evaluate('JSON.stringify([localStorage,sessionStorage,document.cookie,location.href])')
    assert api.keys[actor] not in saved and 'token' not in saved
    return page


def snapshot(page, name):
    folder = os.environ.get('NUSA_TEST_SHOTS')
    if folder:
        page.screenshot(path=str(Path(folder) / (name + '.png')), full_page=True)
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def check(browser):
    admin = login(browser, 'admin')
    admin.get_by_label('Project name').fill('Procurement')
    admin.get_by_text('Create project', exact=True).click()
    admin.get_by_text('Procurement', exact=True).wait_for()
    admin.close()
    api.sql(f"INSERT INTO identities VALUES('{api.project}','buyer','human',true);"
            f"INSERT INTO policy_versions VALUES('{api.project}','policy-1',sha256('fake'));")
    page = browser.new_page(viewport={'width': 1280, 'height': 900})
    page.set_default_timeout(12000)
    page.on('pageerror', lambda e: errors.append(str(e)))
    cursors = []
    page.on('request', lambda r: cursors.append(r.headers.get('last-event-id')) if r.url.endswith('/events') else None)
    page.goto(url)
    page.get_by_label('Access grant').wait_for()
    snapshot(page, 'login')
    login(browser, 'owner-a', page)
    expect(page.get_by_text('Approvals', exact=True)).to_have_count(0)
    page.get_by_label('Goal').fill('Buy 20 black chairs')
    page.get_by_label('Domain pack').fill('customer_ops')
    page.get_by_label('Resource IDs').fill('store-a')
    page.get_by_label('File references').fill('quote-7')
    page.get_by_label('Success criteria').fill('Check amount and quantity')
    page.get_by_label('Risk').select_option('consequential')
    page.get_by_label('Business limit').fill('90000')
    snapshot(page, 'intake')

    # Commit the first POST but lose its response, then retry the same intent.
    def lose_response(route):
        assert route.fetch().status == 202
        route.abort()
    page.route('**/api/v1/runs', lose_response, times=1)
    page.get_by_text('Submit case').click()
    expect(page.get_by_role('alert')).to_contain_text('Connection lost')
    page.get_by_text('Submit case').click()
    page.get_by_text('QUEUED', exact=True).wait_for()
    run = page.url.split('#')[1]
    assert api.sql("SELECT count(*) FROM runs") == '1'
    assert api.worker(run) == 1
    api.graph(run)
    api.seed('hold', run)
    page.get_by_text('WAITING_APPROVAL', exact=True).wait_for()
    expect(page.locator('.graph .node')).to_have_count(3)
    expect(page.locator('.graph path[marker-end]')).to_have_count(1)
    expect(page.locator('.audit')).to_have_count(3)
    page.get_by_text('Refresh', exact=True).click()
    for _ in range(60):
        if '3' in cursors:
            break
        page.wait_for_timeout(100)
    assert '3' in cursors, cursors
    # T04 closes streams at 20 seconds. Verify automatic resume without a button.
    for _ in range(270):
        if cursors.count('3') >= 2:
            break
        page.wait_for_timeout(100)
    assert cursors.count('3') >= 2, cursors
    expect(page.locator('.audit')).to_have_count(3)
    snapshot(page, 'monitor')
    page.set_viewport_size({'width': 390, 'height': 844})
    snapshot(page, 'mobile')
    page.reload()
    login(browser, 'owner-a', page)
    page.get_by_text('WAITING_APPROVAL', exact=True).wait_for()
    wrong = login(browser, 'wrong')
    wrong.get_by_text('No pending approvals.').wait_for()
    wrong.close()
    human = login(browser, 'human')
    action = api.call('human', 'GET', 'approvals')[0]['action_id']
    payload = api.call('human', 'GET', f'runs/{run}/approvals/{action}')
    human.get_by_text('Review →').click()
    assert json.loads(human.locator('pre').inner_text()) == payload['request']
    snapshot(human, 'approval')
    human.get_by_text('Approve', exact=True).click()
    human.get_by_text('APPROVED', exact=True).wait_for()
    api.seed('result', run, action)
    page.get_by_text('COMPLETED', exact=True).wait_for()
    expect(page.locator('.audit')).to_have_count(7)
    page.get_by_text('Inspect artifact').click()
    expect(page.locator('section').last.locator('pre')).to_contain_text('VERIFIED')
    with page.expect_download() as event:
        page.get_by_text('Download JSON').click()
    assert json.loads(event.value.path().read_text())['amount_cents'] == 80000
    snapshot(page, 'evidence')
    other = login(browser, 'other')
    other.goto(url + '#' + run)
    expect(other.get_by_role('alert')).to_contain_text('Access denied')
    expect(other.get_by_text('Download JSON')).to_have_count(0)
    other.close()

    denied = api.create('deny')
    api.worker(denied)
    api.seed('hold', denied)
    human.get_by_text('Refresh').click()
    human.get_by_text('Review →').click()
    human.get_by_text('Deny', exact=True).click()
    human.get_by_text('DENIED', exact=True).wait_for()
    assert api.call('owner-a', 'GET', 'runs/' + denied)['status'] == 'FAILED'
    human.close()
    cancel = api.create('cancel')
    page.get_by_text('Recent runs').click()
    page.get_by_text(cancel, exact=True).click()
    page.get_by_text('Cancel run').click()
    page.get_by_text('STOPPING', exact=True).wait_for()
    assert api.call('owner-a', 'GET', 'runs/' + cancel)['status'] == 'STOPPING'
    page.get_by_text('Sign out').click()
    page.get_by_label('Access grant').wait_for()
    calls = []
    page.on('request', lambda req: calls.append(req.url) if '/api/v1/' in req.url else None)
    page.get_by_text('Explore Preview').click()
    page.get_by_text('Preview', exact=True).wait_for()
    assert not calls and not errors, (calls, errors)
    print('PASS Playwright intake, duplicate retry, DAG, SSE resume, reload, roles, approve, deny, download, cancel, preview')


with api.launch(), sync_playwright() as pw:
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    url = f'http://127.0.0.1:{port}/'
    web = subprocess.Popen(['node_modules/.bin/vite', '--host', '127.0.0.1', '--port', str(port), '--strictPort'],
                           cwd='frontend', env={'PATH': os.environ['PATH'], 'HOME': str(api.root),
                           'NUSA_DEV_API_URL': f'http://127.0.0.1:{api.port}'})
    try:
        for _ in range(150):
            try:
                with urlopen(url + 'api/ready', timeout=2) as response:
                    assert json.load(response) == {'status': 'ok'}
                break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError('Vite proxy unavailable')
        browser = pw.chromium.launch(executable_path=os.environ.get("NUSA_TEST_CHROMIUM"), env={'PATH': os.environ['PATH'], 'HOME': str(api.root)})
        try:
            check(browser)
        finally:
            browser.close()
    finally:
        web.terminate()
        web.wait(timeout=10)

"""Check the published links and exercise the click handler without opening them."""
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urljoin, urlsplit

SOURCE = Path(__file__).resolve().parents[1]
SITE = SOURCE.parent
sys.path.insert(0, str(SOURCE))

from build import ORIGIN  # noqa: E402
from page_rules import Document  # noqa: E402
from pages import PLAYER_PATHS, TEAM_CHECKER_SLUG  # noqa: E402


def test_download_and_buy_click_events():
    for path in ['index.html', 'streak-checker/index.html', f'{TEAM_CHECKER_SLUG}/index.html', PLAYER_PATHS[1]]:
        doc = Document((SITE / path).read_text()).root
        script, = [node for node in doc.all('script') if node.attrs.get('src') == '/home.js']
        assert 'defer' in script.attrs, path

    home = Document((SITE / 'index.html').read_text()).root
    cases = [
        ({'href': '/dl'}, 'Download', 'Download', 'Download'),
        ({'href': '/dl/bookbreaker'}, 'Download', 'Download', 'Download'),
        ({'href': '/dl/mac?source=home'}, ' Get   the app ', 'Download', 'Get the app'),
        ({'href': '/buy'}, 'Buy', 'Buy', 'Buy'),
        ({'href': '/buy?plan=x'}, 'Buy', 'Buy', 'Buy'),
        ({'href': '/buy/bookbreaker', 'data-track': 'Desktop plan'}, 'Buy now', 'Buy', 'Desktop plan'),
        ({'href': '/buy/bookbreaker?src=app-lock'}, 'Buy', 'Buy', 'Buy'),
        ({'href': 'https://checkout.dodopayments.com/buy-item', 'target': '_blank'}, 'Checkout', 'Buy', 'Checkout'),
        ({'href': '/checkout?plan=desktop'}, 'Checkout', 'Buy', 'Checkout'),
        ({'href': '/checkout/x'}, 'Checkout', 'Buy', 'Checkout'),
        ({'href': '/order/checkout#details'}, 'Checkout', 'Buy', 'Checkout'),
        ({'href': '/support/?next=/buy/bookbreaker'}, 'Support', None, None),
        ({'href': '/support/#/checkout'}, 'Support', None, None),
        ({'href': '/buyer-guide/'}, 'Guide', None, None),
        ({'href': '/downloads/'}, 'Files', None, None),
        ({'href': '/a/dl/b'}, 'Other', None, None),
        ({'href': '/a/buy/b'}, 'Other', None, None),
        ({'href': '/checkout-guide/'}, 'Guide', None, None),
        ({'href': 'mailto:support@example.com'}, 'Email', None, None),
        ({'href': 'https://example.com/'}, 'External', None, None),
    ]
    for link in home.all('a', 'href'):
        url = urlsplit(urljoin(ORIGIN + '/', link.attrs['href'] or ''))
        if url.scheme not in ('http', 'https'):
            continue
        segments = url.path.split('/')
        if segments[1:2] == ['dl']:
            name = 'Download'
        elif segments[1:2] == ['buy'] or 'checkout' in segments or url.hostname == 'checkout.dodopayments.com':
            name = 'Buy'
        else:
            name = None
        label = link.attrs.get('data-track') or ' '.join(link.text().split()) or link.attrs.get('aria-label') or ''
        cases.append((link.attrs, link.text(), name, label))

    source = (SITE / 'home.js').read_text()
    assert "'Download'" in source and "'Buy'" in source
    program = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {source, cases, origin} = JSON.parse(fs.readFileSync(0, 'utf8'));
const location = {pathname: '/', href: origin + '/'};
let clickHandler;
const document = {
  querySelector: () => null,
  addEventListener(name, handler, capture) {
    assert.equal(name, 'click');
    assert.equal(capture, true);
    clickHandler = handler;
  },
};
const events = [];
const collect = (name, options) => events.push({name, ...options});
const window = {plausible: collect};
const timers = new Map();
function setTimeout(callback, delay) {
  assert.ok(delay > 0 && delay <= 600);
  timers.set(callback, delay);
  return callback;
}
vm.runInNewContext(source, {document, window, location, URL, setTimeout, clearTimeout: id => timers.delete(id)});
assert.equal(typeof clickHandler, 'function');

function click(attrs, textContent, changes = {}) {
  events.length = 0;
  const link = {
    href: new URL(attrs.href, origin + location.pathname).href,
    target: attrs.target || '',
    textContent,
    getAttribute: name => attrs[name] ?? null,
    hasAttribute: name => Object.hasOwn(attrs, name),
  };
  const event = {
    target: {closest: selector => selector === 'a[href]' ? link : null},
    button: 0, cancelable: true, defaultPrevented: false,
    preventDefault() { this.defaultPrevented = true; },
    ...changes,
  };
  clickHandler(event);
  return event;
}

for (const [attrs, text, name, button] of cases) {
  const event = click(attrs, text);
  assert.equal(events.length, name ? 1 : 0, attrs.href);
  if (name) {
    assert.equal(events[0].name, name, attrs.href);
    assert.equal(events[0].props.page, '/', attrs.href);
    assert.equal(events[0].props.button, button, attrs.href);
  }
  if (event.defaultPrevented) {
    assert.equal(name, 'Buy', attrs.href);
    assert.equal(timers.size, 1);
    events[0].callback();
    assert.equal(location.href, new URL(attrs.href, origin).href);
    assert.equal(timers.size, 0);
  }
}

const buy = {href: '/buy/bookbreaker'};
location.pathname = '/streak-checker/';
assert.equal(click(buy, 'Buy', {ctrlKey: true}).defaultPrevented, false);
assert.equal(events[0].props.page, '/streak-checker/');
assert.equal(click({...buy, target: '_blank'}, 'Buy').defaultPrevented, false);
assert.equal(timers.size, 0);
assert.equal(click(buy, 'Buy').defaultPrevented, true);
const [fallback] = timers.keys();
fallback();
assert.equal(location.href, origin + buy.href);
location.href = origin + location.pathname;
events[0].callback();
assert.equal(location.href, origin + location.pathname);

for (const plausible of [undefined, () => { throw new Error('blocked'); }]) {
  window.plausible = plausible;
  assert.equal(click(buy, 'Buy').defaultPrevented, false);
  assert.equal(timers.size, 0);
}
"""
    payload = json.dumps({'source': source, 'cases': cases, 'origin': ORIGIN})
    result = subprocess.run(['node', '-e', program], input=payload,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr

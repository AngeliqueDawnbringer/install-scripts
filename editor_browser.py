"""Optional Chromium regression checks for private form submissions. No service is contacted."""
import argparse
import io
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
import test_editor as fixtures


def exercise(browser, origin, width, mode):
    case = fixtures.Review()
    case.setUp()
    app = case.app
    app.origin = origin
    case.current['data']['summary'] = 'An existing summary'
    if mode == 'cover':
        app.dot = dict(id=1113, title=case.current['data']['title'], expected=2, summary='',
                       cover='Illustrate the subject', rationale='Context', alt='A cloud')
    page = browser.new_page(viewport=dict(width=width, height=820), service_workers='block')
    page.set_default_timeout(5000)

    def intercept(route):
        request = route.request
        url = urlparse(request.url)
        if (request.resource_type != 'document' or url.path != '/' or
                (url.scheme, url.netloc) != urlparse(origin)[:2]):
            return route.abort()
        data = request.post_data_buffer or b''
        # Only the authentication challenge is simulated. The browser supplies Origin.
        env = dict(REQUEST_METHOD=request.method, PATH_INFO='/', QUERY_STRING=url.query,
                   HTTP_HOST=url.netloc, HTTP_AUTHORIZATION=fixtures.basic(case.password),
                   HTTP_ORIGIN=request.headers.get('origin', ''),
                   CONTENT_TYPE=request.headers.get('content-type', ''),
                   CONTENT_LENGTH=str(len(data)))
        env['wsgi.input'] = io.BytesIO(data)
        info = []
        output = b''.join(app(env, lambda status, headers: info.extend([status, dict(headers)])))
        route.fulfill(status=int(info[0][:3]), headers=info[1], body=output)

    page.context.route('**/*', intercept)
    try:
        page.goto(origin + '/')
        if mode == 'cover':
            assert not page.locator('form').count()
            page.get_by_text('Edition history').click()
            page.get_by_text('View edition 1').click()
            assert not page.locator('form').count()
            page.get_by_role('link', name='Cover idea').click()
            page.get_by_text('Cover review only').wait_for()
            assert not case.writes
        else:
            draft = 'Revised introduction\nSecond line & symbols < >'
            if mode == 'restore':
                page.get_by_text('Edition history').click()
                page.get_by_text('Review for rollback 1').click()
            else:
                page.locator('#summary').fill(draft)
            page.get_by_text('Preview changes').click()
            if mode == 'edit':
                page.get_by_text('Edit draft').click()
                assert page.locator('#summary').input_value() == draft
                page.locator('#summary').fill('Final reviewed draft')
                page.get_by_text('Preview changes').click()
            else:
                assert not page.get_by_text('Edit draft').count()
            assert not case.writes
            assert page.evaluate('document.documentElement.scrollWidth') == width
            page.get_by_text('Approve and publish edition 3').click()
            page.get_by_text('Edition 3 published').wait_for()
            assert len(case.writes) == 1
            expected = 'Earlier text' if mode == 'restore' else 'Final reviewed draft'
            assert case.writes[0]['data']['summary'] == expected
        print('Fixture passed', mode, width, origin)
    finally:
        page.context.close()


if __name__ == '__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('--chromium', required=True)
    opt = args.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=opt.chromium, chromium_sandbox=True)
        for origin in (fixtures.ed.LOCAL, fixtures.ed.PRIVATE):
            for width in (320, 375, 1280):
                for mode in ('edit', 'cover', 'restore'):
                    exercise(browser, origin, width, mode)
        browser.close()

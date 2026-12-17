"""Use the same local Thai typography for the template picker and production photos."""

from contextlib import contextmanager
from pathlib import Path

import browser


@contextmanager
def canvas():
    with browser.session() as page:
        page.set_viewport_size({"width": 1080, "height": 1080})
        page.goto(Path(__file__).with_suffix(".html").as_uri())
        yield page


def compose(page, source, design, title, cta, grid=False):
    page.evaluate(
        "params => layout(params)",
        dict(url=source.resolve().as_uri(), design=design, title=title, cta=cta, grid=grid),
    )
    return page.screenshot(type="jpeg", quality=95)

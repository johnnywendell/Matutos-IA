from dataclasses import dataclass
from uuid import uuid4

from core.exceptions import ToolError

SELECTOR = "a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=link],[role=searchbox]"
DESCRIBE = r"""e => {
  const a = n => e.getAttribute(n) || '';
  const t = e.tagName.toLowerCase(), type = a('type').toLowerCase();
  const form=e.form, method=(a('formmethod') || form?.method || '').toLowerCase();
  return {tag:t, tipo:type, role:a('role'), placeholder:a('placeholder').slice(0,110), name:a('name').slice(0,80), html_id:a('id').slice(0,80),
    form_role:form?.getAttribute('role') || '', download:e.hasAttribute('download'),
    label:(a('aria-label') || (a('aria-labelledby').split(/\s+/).map(id => e.ownerDocument.getElementById(id)?.innerText || '').join(' ').trim()) || e.labels?.[0]?.innerText || a('placeholder') || '').slice(0,110),
    texto:(e.innerText || '').trim().slice(0,110), href:t==='a' ? e.href : '',
    form_method:form ? method : '', form_action:form ? (e.formAction && a('formaction') ? e.formAction : form.action) : '',
    form_sensitive:!!form?.querySelector('input[type="password"],input[type="file"],[autocomplete^="cc-"],[autocomplete="one-time-code"]'),
    protegido:['password','file','hidden'].includes(type) || /password|one-time-code|cc-|webauthn/i.test(a('autocomplete')),
    disabled:!!e.disabled, checked:['checkbox','radio'].includes(type) ? e.checked : null};
}"""


def is_search(data):
    import re

    return (data["tag"] == "input" and not data["disabled"] and not data["form_sensitive"]
            and (data["tipo"] == "search" or data["role"] == "searchbox" or data["form_role"] == "search"
                 or bool(re.search(r"pesquis|busc|search|procur", data["label"] + " " + data["placeholder"], re.I))))


@dataclass
class Element:
    page: object
    frame: object
    url: str
    handle: object
    data: dict


class ElementRegistry:
    def __init__(self):
        self.items = {}
        self.generation = 0
        self.more = False

    def invalidate(self):
        self.items.clear()
        self.generation += 1

    def inspect(self, page, offset=0, term=None, kind=None):
        self.invalidate()
        self.more = False
        prefix = uuid4().hex[:8]
        visible = []
        eligible = 0
        for frame in (page.main_frame,):
            query = {"search": "input:not([type=hidden]),textarea,[role=searchbox]",
                     "results": "#content .list-recent-events h3 a[href], #content .list-recent-events h4 a[href], .search-results li h3 a[href], .mw-search-result-heading a[href], ytd-video-renderer a#video-title[href]"}
            selectors = frame.locator(query.get(kind, SELECTOR))
            for index in range(min(selectors.count(), 320 if term else 160)):
                locator = selectors.nth(index)
                if not locator.is_visible():
                    continue
                handle = locator.element_handle(timeout=500)
                if handle is None:
                    continue
                data = handle.evaluate(DESCRIBE)
                if data["protegido"] or (kind == "search" and not is_search(data)):
                    continue
                if term and term.casefold() not in " ".join(str(data[key]) for key in ("label", "texto", "href", "placeholder", "name")).casefold():
                    continue
                eligible += 1
                if eligible <= offset:
                    continue
                if len(visible) >= 8:
                    self.more = True
                    return visible
                identifier = f"{prefix}-{len(visible) + 1}"
                self.items[identifier] = Element(page, frame, frame.url, handle, data)
                visible.append({"id": identifier, "tag": data["tag"],
                                **{key: value for key, value in data.items() if key in {"tipo", "role", "label", "texto", "checked", "href", "placeholder", "name", "html_id", "form_action", "form_method", "disabled"} and value is not None and value != ""},
                                **({"frame": True} if frame != page.main_frame else {})})
        return visible

    def get(self, page, identifier):
        item = self.items.get(identifier)
        if item is None or item.page != page or item.frame.url != item.url:
            raise ToolError("Elemento obsoleto. Inspecione a página novamente.")
        data = item.handle.evaluate(DESCRIBE)
        if data != item.data or not item.handle.evaluate("e => e.isConnected") or not item.handle.is_visible():
            raise ToolError("Elemento mudou ou deixou de estar visível.")
        return item

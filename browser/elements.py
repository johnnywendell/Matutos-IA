import re
from urllib.parse import urlsplit
from dataclasses import dataclass
from uuid import uuid4

from core.exceptions import ToolError

SELECTOR = "a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=link],[role=searchbox],[role=textbox],[contenteditable]:not([contenteditable=false])"
RESULT_LINKS = ":is(h2,h3,h4,[role=heading]) a[href], a[href]:has(:is(h2,h3,h4,[role=heading])), :is(h2,h3,h4,[role=heading]) [role=link]"
PAGINATION = 'a[rel~=next], a[rel~=prev], [aria-current=page], :is(nav,[role=navigation]) :is(a[href],button,[role=link],[role=button]), a[aria-label], button[aria-label]'
MEDIA = 'button, [role=button], input[type=button]'
DESCRIBE = r"""e => {
  const a = n => e.getAttribute(n) || '';
  const t = e.tagName.toLowerCase(), type = a('type').toLowerCase();
  const form=e.form, method=(a('formmethod') || form?.method || '').toLowerCase();
  return {tag:t, tipo:type, role:a('role'), placeholder:a('placeholder').slice(0,110), name:a('name').slice(0,80), html_id:a('id').slice(0,80),
    editavel:e.isContentEditable, search_region:!!e.closest("[role=search],search"),
    form_role:form?.getAttribute('role') || '', download:e.hasAttribute('download'),
    label:(a('aria-label') || (a('aria-labelledby').split(/\s+/).map(id => e.ownerDocument.getElementById(id)?.innerText || '').join(' ').trim()) || e.labels?.[0]?.innerText || a('placeholder') || a('title') || '').slice(0,110),
    texto:(e.innerText || '').trim().slice(0,110), href:t==='a' ? e.href : '',
    rel:a('rel').split(/\s+/).find(value => value === 'next' || value === 'prev') || '', atual:a('aria-current') === 'page',
    form_method:form ? method : '', form_action:form ? (e.formAction && a('formaction') ? e.formAction : form.action) : '',
    form_sensitive:Array.from(form?.elements || []).some(x => !x.disabled &&
        (x.type === 'file' ? !!x.files?.length || !!x.name && x.checkVisibility() :
         x.matches('input[type="password"],[autocomplete^="cc-"],[autocomplete="one-time-code"]'))),
    protegido:['password','file','hidden'].includes(type) || /password|one-time-code|cc-|webauthn/i.test(a('autocomplete')),
    disabled:!!(e.matches(":disabled") || e.closest('[aria-disabled=true]') || e.readOnly), checked:['checkbox','radio'].includes(type) ? e.checked : null};
}"""


MEDIA_WORDS = re.compile(r"\b(?:play|paus\w*|reprodu[çz]\w*|continuar|resume|mute|unmute|audio|áudio|volume)\b", re.I)
SEARCH_WORDS = re.compile(r"pesquis|busc|search|procur|buscar|encontr", re.I)


def is_search_opener(data):
    return (data["tag"] in {"button", "summary", "a"} or data["role"] == "button") and bool(SEARCH_WORDS.search(
        " ".join(data[key] for key in ("label", "texto", "name", "html_id"))))


def is_search(data):
    if data["disabled"] or data["protegido"]:
        return False
    editable = (data["tag"] == "input" and data["tipo"] in {"", "text", "search"}
                or data["tag"] == "textarea" or data["editavel"])
    if not editable:
        return False
    semantic = (data["tipo"] == "search" or data["role"] == "searchbox" or data["search_region"]
                or SEARCH_WORDS.search(data["label"] + " " + data["placeholder"]))
    path = urlsplit(data["form_action"]).path
    form = data["form_method"] == "get" and bool(SEARCH_WORDS.search(path))
    return bool(semantic or form and (data["name"] in {"q", "query", "s", "term"}
                                     or SEARCH_WORDS.search(data["name"] + " " + data["html_id"])))


@dataclass
class Element:
    page: object
    frame: object
    url: str
    handle: object
    data: dict


class StaleElementError(ToolError):
    pass


class SearchControlMissing(ToolError):
    pass


class ElementRegistry:
    def __init__(self):
        self.items = {}
        self.generation = 0
        self.more = False

    def invalidate(self, page=None, frame=None):
        if page is None:
            self.items.clear()
        else:
            self.items = {key: item for key, item in self.items.items()
                          if item.page != page or frame is not None and item.frame != frame}
        self.generation += 1

    def inspect(self, page, offset=0, term=None, kind=None, role=None, validate_frame=None):
        self.more = False
        prefix = uuid4().hex[:8]
        visible = []
        eligible = 0
        result_urls = set()
        for frame in page.frames:
            if validate_frame and frame != page.main_frame:
                try:
                    validate_frame(frame.url)
                except ToolError:
                    continue
            selectors = frame.locator({"results": RESULT_LINKS, "pagination": PAGINATION, "media": MEDIA}.get(kind, SELECTOR))
            if role:
                selectors = selectors.and_(frame.get_by_role(role))
            descriptions = selectors.evaluate_all(
                """(nodes) => nodes.slice(0, 2000).map((element) =>
                    element.getClientRects().length && element.checkVisibility({visibilityProperty: true, checkVisibilityCSS: true}) ? (""" + DESCRIBE + """)(element) : null)""")
            for index, data in enumerate(descriptions):
                if data is None:
                    continue
                search = is_search(data)
                if kind == "search_controls" and not (search or is_search_opener(data)):
                    continue
                if data["protegido"] or (kind == "search" and not search):
                    continue
                label = (data["label"] or data["texto"]).strip()
                if kind == "pagination" and not (data["rel"] or data["atual"] or re.fullmatch(
                        r"(?:p[aá]gina |page )?\d+|pr[oó]xim[oa]|seguinte|anterior|next|previous|[›»‹«]", label, re.I)):
                    continue
                if kind == "media" and not (term or MEDIA_WORDS.search(label)):
                    continue
                if kind == "results" and (not label or data["href"] in result_urls):
                    continue
                if kind == "results":
                    eligible += 1
                    if data["href"]:
                        result_urls.add(data["href"])
                if term and term.casefold() not in " ".join(str(data[key]) for key in ("label", "texto", "href", "placeholder", "name", "html_id", "role", "tipo")).casefold():
                    continue
                if kind != "results":
                    eligible += 1
                if eligible <= offset:
                    continue
                if len(visible) >= 8:
                    self.more = True
                    return visible
                locator = selectors.nth(index)
                handle = locator.element_handle(timeout=500)
                if handle is None or not handle.is_visible() or handle.evaluate(DESCRIBE) != data:
                    continue
                identifier = f"{prefix}-{len(visible) + 1}"
                self.items[identifier] = Element(page, frame, frame.url, handle, data)
                if len(self.items) > 256:
                    self.items.pop(next(iter(self.items)))
                editable = (data["tag"] == "textarea" or data["editavel"]
                            or data["tag"] == "input" and data["tipo"] in {"", "text", "search", "email", "tel", "url", "number"})
                visible.append({"id": identifier, "tag": data["tag"], "ordem": eligible,
                                **({"atual": True} if data["atual"] else {}),
                                **({"editavel": locator.is_editable()} if editable else {}),
                                **{key: value for key, value in data.items() if key in {"tipo", "role", "label", "texto", "checked", "href", "placeholder", "name", "html_id", "form_action", "form_method", "disabled", "rel"} and value is not None and value != ""},
                                **({"frame": True} if frame != page.main_frame else {})})
        return visible

    def get(self, page, identifier):
        from playwright.sync_api import Error

        item = self.items.get(identifier)
        if item is None or item.page != page or item.frame.url != item.url:
            raise StaleElementError("Elemento obsoleto. Inspecione a página novamente.")
        try:
            valid = (item.handle.evaluate("e => e.isConnected && e.ownerDocument === document")
                     and item.handle.is_visible() and item.handle.evaluate(DESCRIBE) == item.data)
        except Error:
            valid = False
        if not valid:
            self.items.pop(identifier, None)
            raise StaleElementError("Elemento mudou ou deixou de estar visível.")
        return item

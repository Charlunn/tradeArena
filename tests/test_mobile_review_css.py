"""Project-specific cascade checks, not a browser or accessibility audit."""
from html.parser import HTMLParser
from pathlib import Path
import re
import unittest


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.styles = []
        self.select_all = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "link" and attrs.get("href", "").endswith(".css"):
            self.styles.append(attrs["href"])
        if attrs.get("id") == "select-all-members":
            self.select_all.append(attrs)


def blocks(css, width):
    """Read this project's nested width-media blocks in source order."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    cursor = 0
    while (opening := css.find("{", cursor)) >= 0:
        heading = css[cursor:opening].strip()
        depth, end = 1, opening + 1
        while depth:
            depth += (css[end] == "{") - (css[end] == "}")
            end += 1
        body = css[opening + 1:end - 1]
        cursor = end
        if heading.startswith("@media"):
            limits = re.findall(r"(min|max)-width\s*:\s*(\d+)px", heading)
            if all(width >= int(n) if kind == "min" else width <= int(n) for kind, n in limits):
                yield from blocks(body, width)
        elif not heading.startswith("@"):
            yield heading, body


def selectors(group):
    return re.split(r",(?![^()]*\))", group)


def specificity(selector):
    # :is and :not take the strongest argument, without an extra pseudo-class.
    selector = re.sub(r":(?:is|not)\(([^()]*)\)",
                      lambda m: max(selectors(m[1]), key=specificity), selector)
    ids = len(re.findall(r"#[\w-]+", selector))
    classes = len(re.findall(r"\.[\w-]+|:(?!:)[\w-]+", selector))
    elements = len(re.findall(r"(?:^|\s)([a-z][\w-]*)", selector))
    return ids, classes, elements


def header_matches(selector, index):
    """Only member-table header selectors; other project surfaces are excluded."""
    selector = selector.strip()
    if "::" in selector or ":after" in selector or ":before" in selector:
        return False
    if selector == "th":
        return True
    if not selector.startswith(".member-table "):
        return False
    selector = selector.replace(":is(th,td)", "th")
    if not re.search(r"\bth\b", selector):
        return False
    if ":not(:first-child)" in selector:
        if index == 1:
            return False
        selector = selector.replace(":not(:first-child)", "")
    if ":first-child" in selector and index != 1 or ":last-child" in selector and index != 7:
        return False
    nth = re.search(r":nth-child\((\d+)\)", selector)
    return not nth or index == int(nth[1])


def header_style(page, width, index):
    winners = {}
    for path in page.styles:
        for group, body in blocks(Path("." + path).read_text(encoding="utf-8"), width):
            for selector in selectors(group):
                if not header_matches(selector, index):
                    continue
                for declaration in body.split(";"):
                    if ":" not in declaration:
                        continue
                    key, value = declaration.split(":", 1)
                    priority = ("!important" in value, specificity(selector))
                    if key.strip() not in winners or priority >= winners[key.strip()][0]:
                        winners[key.strip()] = priority, value.replace("!important", "").strip()
    return {key: value for key, (_, value) in winners.items()}


class MobileReviewCSSTests(unittest.TestCase):
    def setUp(self):
        self.page = Page()
        self.page.feed(Path("static/manage.html").read_text(encoding="utf-8"))

    def test_loaded_css_order_does_not_reconstrain_mobile_select_all_header(self):
        self.assertLess(self.page.styles.index("/static/manage.css"), self.page.styles.index("/static/manage-bulk.css"))
        mobile = header_style(self.page, 390, 1)
        self.assertEqual((mobile["width"], mobile["max-width"], mobile["white-space"]), ("auto", "none", "nowrap"))
        self.assertEqual(mobile["display"], "flex")
        self.assertEqual(header_style(self.page, 1188, 1)["max-width"], "none")
        self.assertEqual(header_style(self.page, 1800, 1)["max-width"], "42px")
        self.assertEqual(len(self.page.select_all), 1)
        self.assertEqual(self.page.select_all[0]["aria-label"], "全选未分配成员")

    def test_mobile_field_headers_are_visually_clipped_instead_of_removed(self):
        for index in range(2, 8):
            header = header_style(self.page, 390, index)
            self.assertNotEqual(header["display"], "none")
            self.assertEqual((header["position"], header["width"], header["height"], header["clip-path"]), ("absolute", "1px", "1px", "inset(50%)"))

    def test_desktop_statement_time_identity_stays_compact_and_scoped(self):
        css = dict(blocks(Path("static/room-reference.css").read_text(encoding="utf-8"), 1188))
        rule = css[".statement-points .query-table :is(th,td):first-child"]
        values = dict(part.split(":", 1) for part in rule.split(";") if ":" in part)
        self.assertEqual((values["position"], values["left"], values["width"], values["min-width"], values["max-width"]), ("sticky", "0", "64px", "64px", "64px"))
        self.assertLess(int(values["width"].removesuffix("px")), 390 // 5)

    def test_mobile_point_identity_cannot_overlay_or_clip_amount_values(self):
        css = dict(blocks(Path("static/room-reference.css").read_text(encoding="utf-8"), 390))
        first = dict(part.split(":", 1) for part in css[".statement-points .query-table td:first-child"].split(";") if ":" in part)
        self.assertEqual((first["position"], first["left"], first["width"], first["max-width"]), ("static", "auto", "auto", "none"))
        value = dict(part.split(":", 1) for part in css[".statement-points .point-value"].split(";") if ":" in part)
        self.assertEqual((value["white-space"], value["overflow"]), ("nowrap", "visible"))
        self.assertIn("content:attr(data-label)", css[".statement-points .query-table td:before"])

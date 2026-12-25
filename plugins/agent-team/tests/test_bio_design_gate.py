import contextlib
import importlib.util
import io
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT_PATH = (
    Path(__file__).resolve().parent.parent
    / "skills"
    / "design-intelligence"
    / "scripts"
    / "bio_design_gate.py"
)
spec = importlib.util.spec_from_file_location("bio_design_gate", SCRIPT_PATH)
bio_design_gate = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(bio_design_gate)

STATES = ("populated", "loading", "empty", "error")
NODE = shutil.which("node")
PLACEHOLDER_RE = re.compile(r"<p [^>]*data-scaffold-placeholder[^>]*>.*?</p>")

# Just enough DOM for the scaffold's toggle script: a tree, attribute selectors and clicks.
STUB_DOM = """
class El {
  constructor(tag, attrs = {}, ...children) {
    Object.assign(this, { tag, attrs, children, hidden: false, parentElement: null, clicks: [] });
    children.forEach((child) => { child.parentElement = this; });
  }
  getAttribute(name) { return name in this.attrs ? this.attrs[name] : null; }
  setAttribute(name, value) { this.attrs[name] = value; }
  addEventListener(_, listener) { this.clicks.push(listener); }
  click() { this.clicks.forEach((listener) => listener()); }
  matches(compound) {
    return compound.match(/\\[[^\\]]+\\]|^[a-z]+/g).every((part) =>
      part[0] === '[' ? this.getAttribute(part.slice(1, -1)) !== null : this.tag === part);
  }
  closest(selector) {
    for (let node = this; node; node = node.parentElement) {
      if (node.matches(selector)) return node;
    }
    return null;
  }
  all() { return this.children.flatMap((child) => [child, ...child.all()]); }
  contains(node) { return node === this || this.all().includes(node); }
  querySelectorAll(selector) {
    const parts = selector.split(' ');
    const fits = (node, i) => {
      if (!node || !node.matches(parts[i])) return false;
      if (i === 0) return true;
      if (parts[i - 1] === '>') return fits(node.parentElement, i - 2);
      for (let up = node.parentElement; up; up = up.parentElement) {
        if (fits(up, i - 1)) return true;
      }
      return false;
    };
    return this.all().filter((node) => fits(node, parts.length - 1));
  }
}
const views = {};
const view = (id, attrs, ...children) => (views[id] = new El('div', attrs, ...children));
const button = (kind, value) => view(kind + ':' + value, { ['data-set-' + kind]: value });
const direction = (name, ...children) => view(name, { 'data-direction': name }, ...children);
const state = (id, value, ...children) => view(id, { 'data-state': value }, ...children);
const document = new El('body', {},
  new El('header', {}, button('direction', 'a'), button('direction', 'b'),
    button('state', 'populated'), button('state', 'error')),
  new El('main', {}, view('outer', {},
    direction('a', view('shell', {},
      state('popA', 'populated', view('card', {}, state('field', 'error'))),
      state('errA', 'error'), state('own', 'open'))),
    direction('b', state('popB', 'populated'), state('errB', 'error'),
      view('widget', { 'data-direction': 'left' })))));
"""


def run_gate(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = bio_design_gate.main([str(a) for a in argv])
    return rc, out.getvalue(), err.getvalue()


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def token_scope(html, direction):
    match = re.search(r'\[data-direction="%s"\]\s*\{([^}]*)\}' % direction, html)
    assert match, f"no token scope for direction {direction!r}"
    return match.group(1)


def palette(**roles):
    """A tokens document with every colour role, `text_muted="#000000"` overriding one."""
    colors = dict(bio_design_gate.DEFAULT_TOKENS["color"])
    colors.update({name.replace("_", "-"): value for name, value in roles.items()})
    return {"color": colors}


class GateCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name)
        self.proto = self.ws / "docs" / "prototype.html"
        self.tokens = self.ws / "docs" / "tokens.json"

    def scaffold(self, *extra):
        rc, _, err = run_gate(self.ws, "--init-prototype", self.proto, *extra)
        self.assertEqual(rc, 0, err)
        return self.proto.read_text(encoding="utf-8")

    def designed(self, *extra):
        """The scaffold with every placeholder replaced by minimal real content."""
        html, count = PLACEHOLDER_RE.subn("<p>designed</p>", self.scaffold(*extra))
        self.assertGreater(count, 0)
        write(self.proto, html)
        return html

    def report(self, *extra):
        rc, out, _ = run_gate(self.ws, "--json", *extra)
        return rc, json.loads(out)


class TestScaffold(GateCase):
    def test_a_designed_scaffold_passes_gate(self):
        self.designed("--title", "Screen")

        rc, report = self.report("--require-prototype")

        self.assertEqual(rc, 0)
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["blocking_count"], 0)
        self.assertEqual(report["advisory_count"], 0)

    def undesigned(self, *extra):
        rc, report = self.report(*extra)
        self.assertEqual(rc, 1, report)
        for finding in report["findings"]:
            self.assertEqual(
                (finding["kind"], finding["severity"]), ("prototype_state_not_designed", "blocking")
            )
            self.assertIn(f"'{finding['direction']}'", finding["message"])
            self.assertIn(f"'{finding['state']}'", finding["message"])
        return [(f["direction"], f["state"]) for f in report["findings"]]

    def test_an_untouched_scaffold_does_not_pass(self):
        self.scaffold()

        found = self.undesigned("--require-prototype")

        self.assertEqual(found, [(d, s) for d in "abc" for s in STATES])

    def test_each_placeholder_left_names_its_direction_and_state(self):
        clean = self.scaffold()
        start = clean.index('<section data-direction="b"')
        end = clean.index("</section>", start)
        section, count = PLACEHOLDER_RE.subn("<p>designed</p>", clean[start:end])
        self.assertEqual(count, 4)
        write(self.proto, clean[:start] + section + clean[end:])

        found = self.undesigned()

        self.assertEqual(found, [(d, s) for d in "ac" for s in STATES])

    def test_scaffold_fixes_no_layout_copy_or_metrics(self):
        html = self.scaffold()

        for banned in (
            "grid-template-columns",
            "7fr",
            "98.4%",
            "14ms",
            "share-joy",
            "Fresh Canvas",
            "data-set-env",
        ):
            self.assertNotIn(banned, html)
        self.assertNotIn("#faf8f5", html.lower())
        for hex_value in re.findall(r"#[0-9a-fA-F]{6}\b", html):
            r, g, b = bio_design_gate.parse_hex(hex_value)
            self.assertTrue(r == g == b, f"non-neutral default {hex_value}")

    def test_scaffold_carries_project_tokens(self):
        write(
            self.tokens,
            json.dumps(
                {
                    **palette(accent="#123abc"),
                    "font": {"sans": '"Fraunces Test", serif'},
                    "type": {"base": {"size": 19, "line": 27, "weight": 450}},
                    "space": [0, 5],
                    "radius": {"sm": 13},
                    "shadow": {"card": "0 2px 7px rgba(1,2,3,.4)"},
                    "motion": {"base": "230ms"},
                }
            ),
        )

        html = self.scaffold()

        scope = token_scope(html, "a")
        for declaration in (
            "--color-accent: #123abc;",
            '--font-sans: "Fraunces Test", serif;',
            "--type-base-size: 19px;",
            "--type-base-line: 27px;",
            "--type-base-weight: 450;",
            "--space-1: 5px;",
            "--radius-sm: 13px;",
            "--shadow-card: 0 2px 7px rgba(1,2,3,.4);",
            "--motion-base: 230ms;",
        ):
            self.assertIn(declaration, scope)
        # keys the project leaves out still resolve to something neutral
        self.assertIn("--type-lg-size:", scope)

    def test_direction_flag(self):
        write(self.tokens, json.dumps(palette(accent="#111aaa")))
        other = write(self.ws / "other.json", json.dumps(palette(accent="#222bbb")))

        default = self.scaffold()

        self.assertEqual(
            re.findall(r'data-set-direction="([^"]+)"', default), ["a", "b", "c"]
        )
        for name in ("a", "b", "c"):
            self.assertIn("#111aaa", token_scope(default, name))
        for state in STATES:
            self.assertEqual(default.count(f'data-set-state="{state}"'), 1)
            self.assertEqual(default.count(f'data-state="{state}"'), 3)

        named = self.scaffold(
            "--force", "--direction", "current", "--direction", f"poster={other}"
        )

        self.assertEqual(
            re.findall(r'data-set-direction="([^"]+)"', named), ["current", "poster"]
        )
        self.assertEqual(
            re.findall(r'<section data-direction="([^"]+)"', named),
            ["current", "poster"],
        )
        self.assertIn("#111aaa", token_scope(named, "current"))
        self.assertIn("#222bbb", token_scope(named, "poster"))
        self.assertNotIn("#111aaa", token_scope(named, "poster"))

    def assert_rejected(self, *extra):
        rc, _, err = run_gate(self.ws, "--init-prototype", self.proto, *extra)
        self.assertEqual(rc, 2, extra)
        self.assertEqual(len(err.strip().splitlines()), 1, err)
        self.assertFalse(self.proto.exists())
        return err

    def test_partial_palette_is_not_filled_from_the_light_defaults(self):
        dark = write(self.ws / "dark.json", '{"color": {"bg": "#000000", "text": "#ffffff"}}')

        err = self.assert_rejected("--direction", "day", "--direction", f"night={dark}")

        self.assertIn("'night'", err)
        self.assertIn("surface, border, border-input, text-muted, accent, on-accent", err)
        write(self.tokens, '{"color": {"accent": "#123abc"}}')
        self.assertIn("'a'", self.assert_rejected())

    def test_tokens_without_a_color_group_get_the_neutral_palette(self):
        write(self.tokens, '{"radius": {"sm": 13}}')

        scope = token_scope(self.scaffold(), "a")

        for role, value in bio_design_gate.DEFAULT_TOKENS["color"].items():
            self.assertIn(f"--color-{role}: {value};", scope)

    def test_bad_tokens_exit_2(self):
        self.assert_rejected("--tokens", self.ws / "nope.json")
        self.assert_rejected("--direction", f"x={self.ws / 'nope.json'}")
        for bad in ("{not json", "[1, 2]", json.dumps(palette(bg="</style><script>"))):
            with self.subTest(bad=bad):
                write(self.tokens, bad)
                self.assert_rejected()

    def test_bad_direction_name_exit_2(self):
        for bad in ("bad name", "<b>", "", 'a"b'):
            with self.subTest(bad=bad):
                self.assert_rejected("--direction", bad)
        self.assert_rejected("--direction", "a", "--direction", "a")

    def test_title_and_names_are_escaped(self):
        html = self.scaffold("--title", '<script>alert(1)</script> "q" & co')

        self.assertNotIn("<script>alert(1)", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt; &quot;q&quot; &amp; co", html)
        with self.assertRaises(ValueError):
            bio_design_gate.generate_prototype_html("t", directions=[("<i>", None)])


class TestSeverity(GateCase):
    def test_taste_findings_do_not_change_exit_code(self):
        write(self.tokens, '{"motion": {"ease": "linear"}}')
        write(
            self.ws / "styles.css",
            ".hero { background: linear-gradient(90deg, #6366f1, #a855f7); }\n"
            ".x { transition: all 0.3s linear; }\n"
            ".card:hover { transform: translateY(-4px); }\n"
            ".btn-card:hover { transform: translateY(-2px); /* allow-hover-lift */ }\n"
            ".g { grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); }\n"
            ".p { grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); /* allow-uniform-grid */ }\n",
        )

        rc, report = self.report()

        self.assertEqual(rc, 0)
        self.assertEqual(report["blocking_count"], 0)
        self.assertEqual(report["advisory_count"], 5)
        self.assertEqual(
            sorted(f["kind"] for f in report["findings"]),
            sorted(bio_design_gate.ADVISORY_KINDS),
        )
        self.assertEqual({f["severity"] for f in report["findings"]}, {"advisory"})
        self.assertNotIn("7fr", " ".join(f["message"] for f in report["findings"]))

        rc, out, _ = run_gate(self.ws)

        lines = out.strip().splitlines()
        self.assertEqual(rc, 0)
        self.assertEqual(lines[-1], "Design gate: 0 blocking, 5 advisory.")
        self.assertEqual(len([x for x in lines if x.startswith("~ advisory")]), 5)

    def assert_single_blocking(self, kind):
        rc, report = self.report("--require-prototype")
        self.assertEqual(rc, 1, report)
        self.assertEqual([f["kind"] for f in report["findings"]], [kind])
        self.assertEqual(report["findings"][0]["severity"], "blocking")
        self.assertEqual(report["blocking_count"], 1)

    def test_floor_findings_exit_1(self):
        clean = self.designed()
        no_focus_style = clean.replace("focus-visible", "focus")
        broken = {
            "missing_vestibular_guard": clean.replace("prefers-reduced-motion", "x"),
            "missing_prototype_state": clean.replace('<div data-state="empty"', "<div", 1),
            "hostile_error_copy": clean.replace("</body>", "<h1>FATAL ERROR</h1></body>"),
            "missing_viewport_meta": clean.replace('name="viewport"', 'name="x"'),
            "focus_outline_removed": no_focus_style.replace(
                "</style>", "a { outline: none; }</style>"
            ),
        }
        for kind, html in broken.items():
            with self.subTest(kind=kind):
                write(self.proto, html)
                self.assert_single_blocking(kind)

        with self.subTest(kind="focus_outline_removed", form="outline: 0"):
            write(
                self.proto,
                no_focus_style.replace("</style>", "a{outline:0}</style>"),
            )
            self.assert_single_blocking("focus_outline_removed")

        write(self.proto, clean)
        for kind, tokens in (
            ("wcag_aa_failure", '{"color": {"text": "#777777", "bg": "#888888"}}'),
            ("token_parse_error", "{not json"),
        ):
            with self.subTest(kind=kind):
                write(self.tokens, tokens)
                self.assert_single_blocking(kind)
        self.tokens.unlink()

        with self.subTest(kind="missing_interactive_prototype"):
            self.proto.unlink()
            self.assert_single_blocking("missing_interactive_prototype")

    def test_outline_removal_allowed_cases(self):
        clean = self.designed()
        no_focus_style = clean.replace("focus-visible", "focus")
        allowed = {
            "replacement in the same focus block": clean.replace(
                "</style>",
                "a:focus{outline:none;box-shadow:0 0 0 3px #000}</style>",
            ),
            "marker": no_focus_style.replace(
                "</style>", "a { outline: none; } /* allow-outline-none */</style>"
            ),
            "not a removal": no_focus_style.replace(
                "</style>", "a { outline: 0.2em solid; outline-offset: 0; }</style>"
            ),
        }
        # outside the prototype file the check does not apply
        write(self.ws / "styles.css", "a { outline: none; }\n")
        for label, html in allowed.items():
            with self.subTest(label):
                write(self.proto, html)
                rc, report = self.report()
                self.assertEqual((rc, report["findings"]), (0, []))

    def test_no_ceiling_env_or_joy_requirement(self):
        write(self.tokens, '{"color": {"text": "#000000", "bg": "#ffffff"}}')
        write(
            self.proto,
            '<meta name="viewport" content="width=device-width">'
            "<style>@media (prefers-reduced-motion: reduce) {}</style>"
            + "".join(f'<div data-state="{s}"></div>' for s in STATES),
        )

        rc, report = self.report("--require-prototype")

        self.assertEqual((rc, report["findings"]), (0, []))


class TestFocusOutline(GateCase):
    def outline_findings(self, css, body=""):
        clean = self.designed() if not self.proto.exists() else self.clean
        self.clean = clean
        page = clean.replace("</style>", css + "\n</style>")
        write(self.proto, page.replace("</main>", body + "</main>"))
        rc, report = self.report()
        self.assertEqual({f["kind"] for f in report["findings"]} - {"focus_outline_removed"}, set())
        self.assertEqual(rc, 1 if report["findings"] else 0)
        return report["findings"]

    def blocked_declarations(self, css, body=""):
        findings = self.outline_findings(css, body)
        lines = self.proto.read_text(encoding="utf-8").splitlines()
        return [lines[f["line"] - 1].strip() for f in findings]

    def test_a_marker_exempts_only_its_own_rule(self):
        second = "*{outline:none!important}"
        for css in (
            "main:focus{outline:none} /* allow-outline-none */\n" + second,
            "main:focus{outline:none /* allow-outline-none */}\n" + second,
            "main:focus {\n  /* allow-outline-none: ring is on the wrapper */\n"
            "  outline: none;\n}\n" + second,
            "main:focus {\n  outline: none;\n  /* allow-outline-none */\n}\n" + second,
            "main:focus {\n  outline: none; /* allow-outline-none */\n}\n" + second,
            "/* allow-outline-none */ main:focus{outline:none}\n" + second,
        ):
            with self.subTest(css=css):
                self.assertEqual(self.blocked_declarations(css), [second])

    def test_a_marker_between_two_rules_on_one_line_covers_only_the_one_it_trails(self):
        css = "main:focus{outline:none} /* allow-outline-none */ *{outline:0}"

        self.assertEqual(len(self.outline_findings(css)), 1)

    def test_a_marker_outside_the_rule_exempts_nothing(self):
        rule = "a{outline:none}"
        for label, css, body in (
            ("body text", rule, "<p>allow-outline-none</p>"),
            ("html comment", rule, "<!-- allow-outline-none -->"),
            ("comment on its own line above", "/* allow-outline-none */\n" + rule, ""),
            ("comment on its own line below", rule + "\n/* allow-outline-none */", ""),
            ("comment in another rule", "b{/* allow-outline-none */ color:red}\n" + rule, ""),
            ("comment after a later rule", rule + " b{color:red} /* allow-outline-none */", ""),
            ("selector, not a comment", ".allow-outline-none{color:red}\n" + rule, ""),
            ("string, not a comment", "a{content:'/* allow-outline-none */';outline:none}", ""),
        ):
            with self.subTest(label):
                self.assertEqual(len(self.outline_findings(css, body)), 1)

    def test_a_marker_in_the_element_tag_exempts_that_style_attribute(self):
        plain = '<a href="#" style="outline: none">y</a>'
        for marked in (
            '<a href="#" style="outline: none /* allow-outline-none */">x</a>',
            '<a href="#" data-note="allow-outline-none" style="outline: none">x</a>',
            '<a href="#" style="outline: none" title="a > b, allow-outline-none">x</a>',
        ):
            with self.subTest(marked):
                self.assertEqual(len(self.outline_findings("", marked + plain)), 1)
        with self.subTest("text next to the tag"):
            body = plain.replace(">y<", ">allow-outline-none<")
            self.assertEqual(len(self.outline_findings("", body)), 1)

    def test_removals_are_blocking_on_a_designed_scaffold(self):
        for css in (
            ".btn{outline:none}",
            "button:focus{outline:none}",
            ".btn:focus-visible{outline:none}",
            "a{outline:0}",
            "a{outline:0rem}",
            "a{outline:0px !important}",
            "a:focus{outline:transparent}",
            "a:focus{outline-width:0}",
            "a:focus{outline-width:0em}",
            "a:focus{outline-style:none}",
            "a:focus{outline:2px solid transparent}",
            "a:focus{box-shadow:0 0 0 3px #000}\na:focus{outline:none}",
            "a:focus{outline:none;box-shadow:none}",
            "a:focus{outline:none;border:0}",
            "a:focus{outline:2px solid;outline:none}",
            "a:focus, .b{outline:none;box-shadow:0 0 0 3px #000}",
            ".b{outline:none;box-shadow:0 0 0 3px #000}",
            "@media (min-width: 1px) { .btn { outline: none } }",
            ".btn{color:red;&:focus{outline:none}}",
        ):
            with self.subTest(css=css):
                findings = self.outline_findings(css)
                self.assertEqual(len(findings), 1, findings)
                self.assertEqual(findings[0]["severity"], "blocking")
                self.assertIn("allow-outline-none", findings[0]["message"])

    def test_finding_carries_the_line_of_the_declaration(self):
        clean = self.designed()
        html = clean.replace("</style>", "/* a\n { */\n.btn {\n  outline: none;\n}\n</style>")
        write(self.proto, html)

        _, report = self.report()

        lines = html.splitlines()
        self.assertEqual([lines[f["line"] - 1].strip() for f in report["findings"]], ["outline: none;"])

    def test_inline_style_removal_is_blocking(self):
        clean = self.designed()
        write(self.proto, clean.replace("</main>", '<a href="#" style="outline: none">x</a></main>'))

        _, report = self.report()

        self.assertEqual([f["kind"] for f in report["findings"]], ["focus_outline_removed"])

    def test_replaced_outlines_pass(self):
        for css in (
            "a:focus{outline:none;box-shadow:0 0 0 3px #000}",
            "a:focus-visible{outline:none;border:2px solid #000}",
            ".field:focus-within{outline:0;border-color:#000}",
            "input:focus{outline:none;border-bottom:2px solid #000}",
            "a:focus{outline:none;outline:3px solid currentColor}",
            "a:focus{outline-style:none;outline:3px solid rgb(0 0 0)}",
            ":focus:not(:focus-visible){outline:none}",
            ".btn:focus:not(:focus-visible){outline:none}\n.btn:focus-visible{box-shadow:0 0 0 3px #000}",
            ".btn:focus:not(:focus-visible){outline:none}",  # the scaffold's global ring applies
            ".btn{color:red;&:focus{outline:none;box-shadow:0 0 0 3px #000}}",
            ".a{outline:2px solid rgb(0 0 0);outline-offset:0}",
            ".a::after{content:'{ outline: none }'}",
            "/* .btn { outline: none } */",
        ):
            with self.subTest(css=css):
                self.assertEqual(self.outline_findings(css), [])

    def test_a_ring_scoped_to_another_element_does_not_cover_a_removal(self):
        clean = self.designed()
        no_global_ring = clean.replace("    :focus-visible {", "    .other:focus-visible {")
        css = ".btn:focus:not(:focus-visible){outline:none}"
        write(self.proto, no_global_ring.replace("</style>", css + "\n</style>"))

        _, report = self.report()

        self.assertEqual([f["kind"] for f in report["findings"]], ["focus_outline_removed"])


class TestStatesPerDirection(GateCase):
    def missing(self, html):
        write(self.proto, html)
        rc, report = self.report()
        self.assertEqual(rc, 1 if report["findings"] else 0)
        for finding in report["findings"]:
            self.assertEqual(finding["kind"], "missing_prototype_state")
            self.assertIn(f"'{finding['direction']}'", finding["message"])
        return [(f["direction"], f["state"]) for f in report["findings"]]

    def test_each_direction_needs_every_state(self):
        clean = self.designed()
        start = clean.index('<section data-direction="b"')
        broken = clean[:start] + clean[start:].replace('<div data-state="error"', "<div", 1)

        self.assertEqual(self.missing(broken), [("b", "error")])

    def test_a_state_inside_another_state_does_not_count(self):
        clean = self.designed()
        start = clean.index('<section data-direction="b"')
        head, tail = clean[:start], clean[start:].replace('<div data-state="error"', "<div", 1)
        nested = '<div data-state="populated"><p data-state="error">bad input</p>'
        broken = head + tail.replace('<div data-state="populated">', nested, 1)

        self.assertEqual(self.missing(broken), [("b", "error")])

    def test_states_inside_a_shared_shell_count(self):
        clean = self.designed()
        wrapped = re.sub(
            r'(<section data-direction="[^"]+"[^>]*>)(.*?)(</section>)',
            r'\1<div class="shell"><p>unclosed<br>\2</div>\3',
            clean,
            flags=re.DOTALL,
        )

        self.assertEqual(self.missing(wrapped), [])

    def test_a_data_direction_widget_inside_a_direction_is_not_a_direction(self):
        clean = self.designed()

        widget = clean.replace("</section>", '<div data-direction="left"></div></section>', 1)

        self.assertEqual(self.missing(widget), [])


class TestContrastPerDirection(GateCase):
    def recoloured(self, **roles):
        """The scaffold with direction b's colour properties replaced; None drops one."""
        clean = self.designed("--force")
        scope = re.search(r'\[data-direction="b"\]\s*\{([^}]*)\}', clean)
        changed = scope[1]
        for role, value in roles.items():
            name = "--color-" + role.replace("_", "-")
            declaration = "" if value is None else f"{name}: {value};"
            changed, count = re.subn(rf"{name}:[^;]*;", declaration, changed)
            self.assertEqual(count, 1, name)
        return clean[: scope.start(1)] + changed + clean[scope.end(1) :]

    def failing_pairs(self, html):
        write(self.proto, html)
        rc, report = self.report()
        self.assertEqual(rc, 1 if report["findings"] else 0)
        for finding in report["findings"]:
            self.assertEqual((finding["kind"], finding["severity"]), ("wcag_aa_failure", "blocking"))
            self.assertIn("'b'", finding["message"])
        return [re.findall(r"--color-[a-z-]+", f["message"]) for f in report["findings"]]

    def test_unreadable_text_names_the_direction_and_the_pair(self):
        for role in ("text", "text_muted"):
            name = "--color-" + role.replace("_", "-")
            with self.subTest(role=role):
                pairs = self.failing_pairs(self.recoloured(bg="#ffffff", **{role: "#eeeeee"}))
                self.assertEqual(pairs, [[name, "--color-bg"], [name, "--color-surface"]])

    def test_neutral_scaffold_passes(self):
        self.assertEqual(self.failing_pairs(self.designed()), [])

    def test_non_hex_and_missing_colours_are_skipped(self):
        for roles in (
            {"text": "rgb(0 0 0)"},
            {"text": "#eeeeee", "bg": None, "surface": "var(--paper)", "text_muted": None},
        ):
            with self.subTest(roles=roles):
                self.assertEqual(self.failing_pairs(self.recoloured(**roles)), [])

    def test_a_media_block_is_not_mixed_with_the_base_colours(self):
        dark = (
            "@media (prefers-color-scheme: dark) {"
            ' [data-direction="b"] { --color-bg: #000000; --color-text: #eeeeee; } }'
        )

        html = self.designed().replace("</style>", dark + "\n</style>")

        self.assertEqual(self.failing_pairs(html), [])


class TestOverwrite(GateCase):
    def test_existing_file_is_not_overwritten_without_force(self):
        write(self.proto, "designed work")

        rc, _, err = run_gate(self.ws, "--init-prototype", self.proto)

        self.assertEqual(rc, 2)
        self.assertEqual(len(err.strip().splitlines()), 1, err)
        self.assertIn("--force", err)
        self.assertEqual(self.proto.read_text(encoding="utf-8"), "designed work")

    def test_force_overwrites(self):
        write(self.proto, "designed work")

        self.assertIn("<!DOCTYPE html>", self.scaffold("--force"))


class TestToggleScript(GateCase):
    @unittest.skipUnless(NODE, "node is not installed")
    def test_states_inside_a_shared_shell_still_toggle(self):
        script = re.search(r"<script>(.*?)</script>", self.scaffold(), re.DOTALL)[1]
        program = STUB_DOM + script + """
            views['state:error'].click();
            views['direction:b'].click();
            const names = 'a b shell popA card field errA own popB errB widget'.split(' ');
            const hidden = () => names.filter((name) => views[name].hidden);
            const onError = hidden();
            views['state:populated'].click();
            console.log(JSON.stringify([onError, hidden()]));
        """

        run = subprocess.run(
            [NODE, "-"], input=program, capture_output=True, text=True, timeout=30
        )

        self.assertEqual(run.returncode, 0, run.stderr)
        # `field` is the design's own widget inside a state view: never toggled.
        self.assertEqual(json.loads(run.stdout), [["a", "popA", "popB"], ["a", "errA", "errB"]])

    def test_the_script_does_not_satisfy_the_state_check_by_itself(self):
        bare = self.scaffold()
        bare = bare[: bare.index("<main>")] + bare[bare.index("</main>") :]
        bare = re.sub(r"<header.*?</header>", "", bare, flags=re.DOTALL)
        write(self.proto, bare)

        _, report = self.report()

        self.assertEqual([f["state"] for f in report["findings"]], list(STATES))


if __name__ == "__main__":
    unittest.main()

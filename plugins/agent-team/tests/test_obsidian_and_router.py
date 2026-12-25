import os
import subprocess
import sys
import tempfile
import unittest

from _load import ROOT, load


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class TestObsidianDistill(unittest.TestCase):
    def setUp(self):
        self.mod = load(os.path.join("skills", "obsidian-second-brain", "scripts"), "obsidian_distill")
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = os.path.join(self.tmp.name, "vault")

    def tearDown(self):
        self.tmp.cleanup()

    def test_distill_creates_note_and_updates_moc(self):
        note_path = self.mod.distill_note(
            vault_dir=self.vault,
            note_type="rca",
            title="Stripe Webhook Idempotency Race",
            domain="fintech",
            summary="Concurrent retries caused duplicate ledger entries without unique constraint.",
            details="Use `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING` before posting ledger lines.",
            confidence="observed",
            verified_by="pytest tests/test_webhooks.py",
            links=["[[domain-fintech-ledger]]"],
            tags=["fintech", "stripe", "idempotency"],
        )
        self.assertTrue(os.path.isfile(note_path))
        with open(note_path, encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn("id: rca-stripe-webhook-idempotency-race", content)
        self.assertIn("type: rca", content)
        self.assertIn("domain: fintech", content)
        self.assertIn("confidence: observed", content)
        self.assertIn("verified_by: \"pytest tests/test_webhooks.py\"", content)
        self.assertIn("> [!abstract] Essence", content)
        self.assertIn("[[domain-fintech-ledger]]", content)

        moc_path = os.path.join(self.vault, "00-MOC.md")
        self.assertTrue(os.path.isfile(moc_path))
        with open(moc_path, encoding="utf-8") as fh:
            moc = fh.read()
        self.assertIn("[[rca-stripe-webhook-idempotency-race|Stripe Webhook Idempotency Race]]", moc)

    def test_distill_merges_existing_note_without_duplicating_moc(self):
        self.mod.distill_note(
            vault_dir=self.vault,
            note_type="adr",
            title="Single Postgres Queue Over Kafka",
            domain="architecture",
            summary="Use FOR UPDATE SKIP LOCKED at < 1k jobs/sec.",
            details="Initial decision for v1.",
            confidence="observed",
            verified_by="cargo test",
        )
        note_path = self.mod.distill_note(
            vault_dir=self.vault,
            note_type="adr",
            title="Single Postgres Queue Over Kafka",
            domain="architecture",
            summary="Use FOR UPDATE SKIP LOCKED at < 1k jobs/sec.",
            details="Benchmark confirmed p99 < 12ms at 500 jobs/sec.",
            confidence="observed",
            verified_by="cargo bench",
        )
        with open(note_path, encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn("Initial decision for v1.", content)
        self.assertIn("Benchmark confirmed p99 < 12ms at 500 jobs/sec.", content)

        moc_path = os.path.join(self.vault, "00-MOC.md")
        with open(moc_path, encoding="utf-8") as fh:
            moc = fh.read()
        self.assertEqual(moc.count("[[adr-single-postgres-queue-over-kafka|"), 1)

    def test_lint_vault_detects_missing_frontmatter_and_broken_links(self):
        self.mod.distill_note(
            vault_dir=self.vault,
            note_type="domain",
            title="B2B Tenant Isolation",
            domain="saas",
            summary="Every tenant query must filter by tenant_id via RLS.",
            details="Verified with second-tenant isolation test.",
            confidence="observed",
            verified_by="npm test",
        )
        report_clean = self.mod.lint_vault(self.vault)
        self.assertEqual(report_clean["errors"], [])

        # Add a note with broken wikilink and missing frontmatter
        bad_note = os.path.join(self.vault, "broken.md")
        with open(bad_note, "w", encoding="utf-8") as fh:
            fh.write("# No Frontmatter\nLinks to [[non-existent-note]]\n")
        report_bad = self.mod.lint_vault(self.vault)
        self.assertGreaterEqual(len(report_bad["errors"]), 2)

        # Add an orphan note with valid frontmatter but no link in 00-MOC.md or to [[00-MOC]]
        orphan_note = os.path.join(self.vault, "pattern-orphan.md")
        with open(orphan_note, "w", encoding="utf-8") as fh:
            fh.write(
                "---\nid: pattern-orphan\ntitle: \"Orphan\"\ntype: pattern\n"
                "domain: test\nconfidence: observed\nverified_by: \"manual\"\n---\n"
                "# Orphan Note\nNo links here.\n"
            )
        report_orphan = self.mod.lint_vault(self.vault)
        self.assertTrue(any("orphan" in e.lower() for e in report_orphan["errors"]))

    def lesson(self, vault, **over):
        kw = dict(vault_dir=vault, note_type="lesson", title="Retry Storm On Webhook", domain="fintech",
                  summary="Back off with jitter.", outcome="failure", signals=["429 Too Many Requests"],
                  paths=["src/webhook.py"], tried=["Fixed delay: clients still synchronised"],
                  reuse_when="A client retries a shared endpoint", verified_by="pytest tests/test_webhook.py")
        kw.update(over)
        return self.mod.distill_note(**kw)

    def test_lesson_records_outcome_signals_and_attempts(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = read(self.lesson(tmp))
            for want in ("outcome: failure", '  - "429 Too Many Requests"', '  - "src/webhook.py"',
                         "Fixed delay: clients still synchronised", "A client retries a shared endpoint"):
                self.assertIn(want, text)
            self.assertEqual(self.mod.lint_vault(tmp)["errors"], [])
            with self.assertRaises(ValueError):
                self.lesson(tmp, title="No outcome", outcome="")

    def test_merging_a_lesson_adds_new_signals_and_attempts_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.lesson(tmp)
            for _ in range(2):
                path = self.lesson(tmp, signals=["503 Slow Down"], tried=["Queue per client: worked"])
            text = read(path)
            for want in ('"429 Too Many Requests"', '"503 Slow Down"', "Queue per client: worked"):
                self.assertEqual(text.count(want), 1, want)

    def test_secrets_never_enter_a_vault(self):
        with tempfile.TemporaryDirectory() as tmp:
            for leak in ("ghp_" + "a" * 36, "AKIA" + "B" * 16, "password=Hunter2Hunter2",
                         "-----BEGIN RSA PRIVATE KEY-----", "postgres://app:s3cretpw@db/prod"):
                with self.assertRaises(ValueError, msg=leak):
                    self.lesson(tmp, details="seen: " + leak)
            self.assertEqual(os.listdir(tmp), [])
            self.lesson(tmp, details="the password field was empty and the token expired")

    def test_promote_copies_an_approved_note_and_drops_project_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault, shared = os.path.join(tmp, "p"), os.path.join(tmp, "s")
            src = self.lesson(vault, links=["rca-only-here"])
            note_id = os.path.splitext(os.path.basename(src))[0]
            text = read(self.mod.promote_note(vault, note_id, shared, "Kush", "k-coffee"))
            self.assertIn("status: approved", text)
            self.assertIn('approved_by: "Kush"', text)
            self.assertIn('origin: "k-coffee"', text)
            self.assertNotIn("rca-only-here", text)
            self.assertNotIn("status: approved", read(src))
            self.assertEqual(self.mod.lint_vault(shared)["errors"], [])
            with self.assertRaises(ValueError):
                self.mod.promote_note(vault, note_id, shared, "", "k-coffee")
            with self.assertRaises(ValueError):
                self.mod.promote_note(vault, "../../etc/passwd", shared, "Kush", "x")

    def test_promote_refuses_personal_data_and_foreign_collisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault, shared = os.path.join(tmp, "p"), os.path.join(tmp, "s")
            for i, leak in enumerate(("mail an.nguyen@example.com", "call 0912 345 678", "call +84912345678")):
                src = self.lesson(vault, title=f"Leak {i}", details=leak)
                note_id = os.path.splitext(os.path.basename(src))[0]
                with self.assertRaises(ValueError, msg=leak):
                    self.mod.promote_note(vault, note_id, shared, "Kush", "k")
            src = self.lesson(vault, details="cloned git@github.com:org/repo on 2026-12-14, id 1234567890123")
            note_id = os.path.splitext(os.path.basename(src))[0]
            self.mod.promote_note(vault, note_id, shared, "Kush", "k")
            self.mod.promote_note(vault, note_id, shared, "Kush", "k")
            with self.assertRaises(ValueError):
                self.mod.promote_note(vault, note_id, shared, "Kush", "other")

    def test_signals_keep_quotes_and_backslashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = read(self.lesson(tmp, signals=['open "C:\\x" failed']))
            self.assertIn(r'  - "open \"C:\\x\" failed"', text)

    def test_more_secret_shapes_are_refused_and_code_is_not(self):
        secret = lambda t: self.mod.refuse(t, self.mod.SECRETS)
        for leak in ("AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfi" + "CYEXAMPLEKEY",
                     "Authorization: Bearer abcDEF123456" + "7890xyz", "eyJhbGciOiJIUzI1NiJ9." + "eyJzdWIiOiIxIn0.abc",
                     "sk_live_" + "4eC39HqLjWZpwEXAMPLE1", "redis://:s3cretpass" + "@10.0.0.1:6379",
                     "AIzaSyD-" + "a1B2" * 8, '"client_secret": "a8f5f167f44f"'):
            with self.assertRaises(ValueError, msg=leak):
                secret(leak)
        for fine in ("token = sha256sum(x)", "secret: process.env.API_KEY_V2", "password: ${DB_PASS_1}",
                     "git@github.com:org/repo", "http://localhost:8080/a@b", "the token expired after 3600 seconds"):
            secret(fine)

    def test_settings_about_secrets_are_not_secrets(self):
        for fine in ("tokenizer: bert-base-uncased-v2", "token_url: https://auth.example.com/oauth2/token",
                     "password_file=/etc/app2/pw", "secret_name: prod-db-2",
                     "token_" + "1" * 26 + " expired", "secret" * 5000):
            self.mod.refuse(fine, self.mod.SECRETS)
        for leak in ("PASSWORD_ADMIN=abc123def456", "JWT_SECRET_V2=abc123def456", "TOKEN_GITLAB=abc123def456",
                     "SECRET_STRING=abc123def456", "SECRET_KEY_BASE=ab12cd34ef56", "DB_PASSWORD_2: Hunter2Hunter2", "secretKey = \"ab12cd34ef56\""):
            with self.assertRaises(ValueError, msg=leak):
                self.mod.refuse(leak, self.mod.SECRETS)

    def test_a_two_line_summary_is_replaced_whole(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIn("> one\n> two\n", read(self.lesson(tmp, summary="one\ntwo")))
            text = read(self.lesson(tmp, summary="three"))
            self.assertIn("Essence\n> three\n\n", text)
            self.assertNotIn("> two", text)

    def test_personal_data_shapes(self):
        personal = lambda t: self.mod.refuse(t, self.mod.PERSONAL)
        for leak in ("a.b@example.com", "+1 415 555 2671", "415-555-2671", "(415) 555-2671", "0912.345.678", "+84 912 345 678"):
            with self.assertRaises(ValueError, msg=leak):
                personal(leak)
        for fine in ("react@18.2.0", "actions/checkout@v4.1.0", "ratio 0.123456789", "2026-12-14", "id 1234567890123",
                     "git@github.com:o/r", "10.0.0.1:6379", "0123456789abcdef"):
            personal(fine)

    def test_links_tags_and_domain_are_scanned_too(self):
        leak = "ghp_" + "a" * 36
        with tempfile.TemporaryDirectory() as tmp:
            for field in ({"links": [leak]}, {"tags": [leak]}, {"domain": leak}):
                with self.assertRaises(ValueError):
                    self.lesson(tmp, **field)

    def test_frontmatter_cannot_be_injected_through_a_field(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.lesson(tmp, title="A\nstatus: approved", verified_by="x\nstatus: approved")
            self.assertNotRegex(read(path), r"(?m)^status:")

    def test_an_approved_note_changes_only_through_promote(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault, shared = os.path.join(tmp, "p"), os.path.join(tmp, "s")
            note_id = os.path.splitext(os.path.basename(self.lesson(vault)))[0]
            target = self.mod.promote_note(vault, note_id, shared, "Kush", "k")
            before = read(target)
            with self.assertRaises(ValueError):
                self.lesson(shared, details="slipped in")
            self.assertEqual(read(target), before)

    def test_promote_leaves_code_alone(self):
        code = "Use `[[ $# -eq 0 ]]` and [[ -n \"$x\" ]] or [[:space:]]\n\n```bash\n- [[ -f x ]]\n[[ab]]\n```\nsee [[rca-x|the race]] and [[rca-y]]"
        with tempfile.TemporaryDirectory() as tmp:
            vault = os.path.join(tmp, "p")
            note_id = os.path.splitext(os.path.basename(self.lesson(vault, details=code)))[0]
            text = read(self.mod.promote_note(vault, note_id, os.path.join(tmp, "s"), "K", "k"))
            self.assertIn(code.replace("[[rca-x|the race]]", "the race").replace("[[rca-y]]", "rca-y"), text)

    def test_a_new_summary_corrects_the_line_recall_shows(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.lesson(tmp)
            text = read(self.lesson(tmp, summary="Use a queue; jitter was not enough.", outcome="mixed"))
            self.assertIn("> [!abstract] Essence\n> Use a queue; jitter was not enough.\n", text)
            self.assertNotIn("> Back off with jitter.", text)

    def test_init_shared_writes_the_pointer_hooks_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            shared, cfg = os.path.join(tmp, "Brain"), os.path.join(tmp, "cfg")
            self.mod.init_shared(shared, cfg)
            self.assertTrue(os.path.isfile(os.path.join(shared, "00-MOC.md")))
            self.assertEqual(read(os.path.join(cfg, "agent-team-brain")).strip(), os.path.abspath(shared))
            self.assertEqual(self.mod.lint_vault(shared)["errors"], [])

    def test_cli_lint_positional_dir_and_merge_flag(self):
        script_path = os.path.join(ROOT, "skills", "obsidian-second-brain", "scripts", "obsidian_distill.py")
        proc_create = subprocess.run(
            [
                sys.executable, script_path,
                "--vault", self.vault,
                "--type", "pattern",
                "--title", "Parse Dont Validate",
                "--domain", "engineering",
                "--summary", "Parse at the edge.",
                "--merge",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc_create.returncode, 0, proc_create.stderr)

        proc_lint = subprocess.run(
            [sys.executable, script_path, "--lint", self.vault],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc_lint.returncode, 0, proc_lint.stderr)


class TestFastRouterOffline(unittest.TestCase):
    def setUp(self):
        self.router = load("scripts", "fast_router")

    def test_offline_classification_tiers(self):
        d_quick = self.router.classify_offline("Fix typo in login button label")
        self.assertEqual(d_quick.outcome, "QUICK")
        self.assertEqual(d_quick.rule, "R08")

        d_feature = self.router.classify_offline(
            "Add user avatar upload API with S3 storage and an upload dialog in profile settings"
        )
        self.assertEqual(d_feature.outcome, "FEATURE")
        self.assertTrue(d_feature.parallel_safe)

        # Ensure 'comment' or 'color' inside a feature request is not misclassified as QUICK
        d_comment_feat = self.router.classify_offline(
            "Add user comment API endpoint and UI table"
        )
        self.assertEqual(d_comment_feat.outcome, "FEATURE")

        d_project = self.router.classify_offline(
            "Design and build a multi-tenant B2B billing platform from scratch"
        )
        self.assertEqual(d_project.outcome, "PROJECT")

    def test_cli_offline_flag_runs_without_api_key(self):
        script_path = os.path.join(ROOT, "scripts", "fast_router.py")
        env = dict(os.environ)
        env.pop("GEMINI_API_KEY", None)
        env.pop("GOOGLE_API_KEY", None)
        proc = subprocess.run(
            [sys.executable, script_path, "--offline", "--format", "line", "Fix null check in user utils"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("`QUICK`", proc.stdout)
        self.assertIn("[kind/offline:R08; unknown: none]", proc.stdout)


    def test_cli_runs_from_another_directory(self):
        script_path = os.path.join(ROOT, "scripts", "fast_router.py")
        with tempfile.TemporaryDirectory() as cwd:
            # -I keeps the script's folder off sys.path: the script must find its own modules.
            proc = subprocess.run(
                [sys.executable, "-I", script_path, "--offline", "--format", "line", "Fix typo in README"],
                cwd=cwd,
                capture_output=True,
                text=True,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[kind/offline:R08; unknown: none]", proc.stdout)

    def test_router_files_stay_within_the_line_limit(self):
        for name in ("fast_router.py", "fast_router_patterns.py"):
            with self.subTest(file=name):
                with open(os.path.join(ROOT, "scripts", name), encoding="utf-8") as fh:
                    self.assertLessEqual(len(fh.readlines()), 800)

if __name__ == "__main__":
    unittest.main()

"""deploy/modal_projects.py (G-0256), read as source: CI has no `modal` package and no Modal account. Also what holds
for every file under deploy/: which of them may use the network, start a process or name a secret."""
import ast
import pathlib
import re
import unittest

from deploy import container, projects as pj, slicehold

DEPLOY = pathlib.Path(__file__).resolve().parent.parent / "deploy"
SRC = DEPLOY / "modal_projects.py"
TEXT = SRC.read_text(encoding="utf-8")
TREE = ast.parse(TEXT)


def constant(name):
    for node in TREE.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(name)


def code_only(text):
    """The source without its comments and docstrings."""
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and node.body and isinstance(node.body[0], ast.Expr) \
                and isinstance(getattr(node.body[0], "value", None), ast.Constant) and isinstance(node.body[0].value.value, str):
            node.body = node.body[1:] or [ast.Pass()]
    return ast.unparse(tree)


class ModalProjectsTests(unittest.TestCase):
    def test_secrets_are_named_and_never_read(self):
        self.assertEqual(constant("SECRET_NAMES"), ("umwayi-github", "umwayi-ntfy", "umwayi-blocklist", "umwayi-cli-signin"))  # G-0304 PR 4: no helper Secret, no API key
        code = code_only(TEXT)
        self.assertEqual(code.count("Secret.from_name("), 1)
        for word in ("os.environ", "getenv", "Secret.from_dict", "from_dotenv", "print(os", "shell=True"):
            self.assertNotIn(word, code, word)
        self.assertIsNone(re.search(r"(ghp_|github_pat_|sk-ant-|sk-[A-Za-z0-9]{20})", TEXT))

    def test_a_slice_is_shorter_than_its_timeout_and_than_six_hours(self):
        self.assertLess(constant("SLICE_S"), 6 * 3600)
        self.assertIn("TIMEOUT_S = SLICE_S + 1800", TEXT)
        self.assertLessEqual(constant("SLICE_S") + 2 * container.MARGIN_S, constant("SLICE_S") + 1800)

    def test_the_slice_end_hold_and_the_end_steps_fit_inside_the_function_timeout(self):
        """N-17 (G-0421 note 1): the hold ends at the slice end + KILL_SLACK_S (480 s) at the latest, 120 s before the container ends the driver
        (SLICE_S + MARGIN_S). The end steps after it (session store save, sign in refresh, snapshot; 210 s in e49) and the steps before the driver
        start have the rest of TIMEOUT_S. MARGIN_S (600 s) is the margin kept for them: 18000 + 480 + 600 = 19080 of 19800 s."""
        self.assertIn("TIMEOUT_S = SLICE_S + 1800", TEXT)  # 19800 s (TIMEOUT_S is an expression, `constant` reads literals only)
        self.assertLess(slicehold.KILL_SLACK_S, container.MARGIN_S)  # the hold stops before the container's own end of the driver
        self.assertLessEqual(constant("SLICE_S") + slicehold.KILL_SLACK_S + container.MARGIN_S, constant("SLICE_S") + 1800)
        self.assertIn("timeout=TIMEOUT_S", TEXT)  # the one function decorator of a project; no wrapper sets another limit

    def test_only_an_enabled_project_gets_a_schedule_and_only_self_is_enabled(self):
        self.assertIn("modal.Cron(project.schedule) if project.enabled else None", TEXT)
        self.assertEqual([p.id for p in pj.load() if p.enabled], [],
                         "a project is enabled: this guard (tests/test_modal_projects.py) says only the owner enables a "
                         "project, as a deliberate edit of this line and a yes in chat")  # self: 2026-12-18, off again 2026-12-23

    def test_the_helper_is_pinned_to_one_exact_version_or_not_installed(self):
        version = constant("HELPER_VERSION")
        self.assertTrue(version == "" or re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version), version)
        self.assertIn("pin=HELPER_VERSION", TEXT)  # G-0263: the slice start check gets the pin, so an empty one is named
        self.assertIn("{HELPER_PACKAGE}@{HELPER_VERSION}", TEXT)
        self.assertNotIn("@latest", TEXT)

    def test_private_and_state_folders_are_not_shipped(self):
        call = TEXT[TEXT.index("add_local_dir("):]
        call = call[:call.index(")\n")]
        for skipped in (".git", ".umwayi", "memory/private", "node_modules"):
            self.assertIn(skipped, call)

    def test_every_run_is_labelled_cooperative(self):
        self.assertEqual(container.LABEL, "cooperative")
        self.assertNotIn("enforced", code_only(TEXT))


class DeployFolderTests(unittest.TestCase):
    def sources(self):
        return {p.name: code_only(p.read_text(encoding="utf-8")) for p in sorted(DEPLOY.glob("*.py"))}

    def test_only_the_modal_files_import_modal(self):  # modal_web.py, the accounts web app of try 8 part 10, is the third
        users = sorted(name for name, code in self.sources().items() if re.search(r"^\s*import modal\b", code, re.M))
        self.assertEqual(users, ["modal_app.py", "modal_projects.py", "modal_web.py"])

    def test_the_network_is_used_by_the_notifier_only_and_nothing_is_submitted_anywhere(self):
        net = sorted(name for name, code in self.sources().items()
                     if re.search(r"\b(?:import|from)\s+(urllib|http\.client|http|socket|requests|httpx|ftplib|smtplib)\b", code))
        self.assertEqual(net, ["accountwire.py", "bedrockproxy.py", "notify.py"])  # bedrockproxy.py (G-0560, owner stop): the credential proxy, 127.0.0.1 in, bedrock-runtime out, 8 models, a call cap; accountwire.py: the Google key fetch and the tool whoami of the accounts app
        for name, code in self.sources().items():
            if name == "safety.py":  # the guard names these sites and commands in order to refuse them
                continue
            self.assertIsNone(re.search(r"(?i)devpost|linkedin|twitter|x\.com|pypi\.org/legacy|npm publish|gh release", code), name)

    def test_processes_are_started_by_twelve_files_with_fixed_argument_lists(self):
        # storyclip.py (the owner, 2026-12-12) starts vhs, ffmpeg, ffprobe and gh, each with a fixed argument list
        starters = sorted(name for name, code in self.sources().items() if "subprocess" in code)
        self.assertEqual(starters, ["accountwire.py", "bedrock_bench.py", "container.py", "driver.py", "first_goal.py", "ghbatch.py", "modal_app.py", "modal_projects.py", "panelstep.py",
                                    "proof.py", "proxylaunch.py", "prune.py", "safety.py", "shadow.py", "signin_assist.py", "storyclip.py"])  # modal_projects.py (n55): two fixed `git` reads (`rev-parse`, `status`) on the owner's Mac for the Code line. ghbatch.py (Q-1798): one `gh pr list --state open` and one `gh pr view` with fixed argument lists, no shell. prune.py (G-0714e, owner stop): the fixed docker image and builder prune lists, only on a host that has docker; signin_assist.py (G-0596, owner stop): the sign in probes and logins, each a program name and fixed words, no shell. proxylaunch.py (G-0560, owner stop): starts the credential proxy with a fixed argument list; accountwire.py: one fixed list argv, the queue add; bedrock_bench.py (G-0550): the owner's bench, one fixed `aws bedrock-runtime converse` argv list
        for name, code in self.sources().items():
            self.assertNotIn("shell=True", code, name)
            self.assertNotIn("os.system", code, name)

    def test_secret_variables_are_named_in_three_places_and_values_are_never_formatted_into_text(self):
        for name, code in self.sources().items():
            for var in ("GH_TOKEN", "NTFY_TOPIC", "UMWAYI_BLOCKLIST"):
                if var in code:
                    self.assertIn(name, ("container.py", "notify.py", "safety.py"), (name, var))
        self.assertNotIn("topic}", self.sources()["notify.py"].replace("{server}/{topic}", ""))


if __name__ == "__main__":
    unittest.main()

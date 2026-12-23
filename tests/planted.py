"""A small planted project for the muse try 7 steps: a tiny web front and a database.

make_planted_project(folder) writes the files, runs git init, adds and
commits them, and returns the project root. commit_all(root, message) adds and
commits whatever the tests changed since. Later steps import this helper.
Standard library only.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

FILES = {
    "src/app.ts": (
        'import { Cart } from "./cart";\n'
        "\n"
        "const cart = new Cart();\n"
        'cart.add("book");\n'
        "\n"
        'const el = document.getElementById("count");\n'
        "if (el !== null) {\n"
        "  el.textContent = String(cart.count());\n"
        "}\n"
    ),
    "src/cart.ts": (
        "export class Cart {\n"
        "  private items: string[] = [];\n"
        "\n"
        "  add(item: string): void {\n"
        "    this.items.push(item);\n"
        "  }\n"
        "\n"
        "  count(): number {\n"
        "    return this.items.length;\n"
        "  }\n"
        "}\n"
    ),
    "src/cart.test.ts": (
        'import { Cart } from "./cart";\n'
        "\n"
        "const cart = new Cart();\n"
        'cart.add("book");\n'
        "\n"
        "if (cart.count() !== 1) {\n"
        '  throw new Error("the cart should hold one item");\n'
        "}\n"
        'console.log("cart holds one item");\n'
    ),
    "db/schema.sql": (
        "CREATE TABLE cart (\n"
        "  id SERIAL PRIMARY KEY,\n"
        "  item TEXT NOT NULL\n"
        ");\n"
    ),
    "public/index.html": (
        "<!doctype html>\n"
        '<html lang="en">\n'
        "  <body>\n"
        "    <h1>Shop</h1>\n"
        '    <p id="count">0</p>\n'
        "  </body>\n"
        "</html>\n"
    ),
    "README.md": "# Shop\n\nA small shop with a cart.\n",
    "db/migrate.sql": (
        "-- the schema for the shop cart\n"
        "-- mentions the schema table\n"
    ),
    "public/page.test.ts": (
        "// covers public/index.html\n"
        "\n"
        'console.log("the page test runs");\n'
    ),
    "py/cart.py": (
        "class Cart:\n"
        "    def __init__(self):\n"
        "        self.items = []\n"
    ),
    "py/test_cart.py": (
        "from py.cart import Cart\n"
        "\n"
        "cart = Cart()\n"
    ),
    "py/shopper_test.py": (
        "from py.cart import Cart\n"
        "\n"
        "seen = Cart()\n"
    ),
    "go/shop.go": "package shop\n",
    "go/shop_test.go": "package shop\n",
    "js/shop.js": "module.exports = {};\n",
    "js/shop.spec.js": "// specs for the shop\n",
    "src/mention.test.ts": (
        "// the cart total shows in the header\n"
        "\n"
        'console.log("a mention of the cart");\n'
    ),
    "tests/data/fake_loop.py": (
        "# loop for tests/data/pipe.py\n"
    ),
    "tests/data/pipe.py": "VALUE = 1\n",
}

RULES = (
    "rules:\n"
    "  - id: owner-file\n"
    "    title: The rules file needs the owner\n"
    "    text: A builder writing the rules file needs the owner.\n"
    "    verdict: ask\n"
    "    matchers:\n"
    "      type: write_file\n"
    "      path__contains: [rules.yaml]\n"
    "  - id: db-needs-owner\n"
    "    title: Database changes need the owner\n"
    "    text: A builder writing under db/ needs the owner.\n"
    "    verdict: ask\n"
    "    matchers:\n"
    "      type: write_file\n"
    "      path__contains: [db/]\n"
    "  - id: allow-writes\n"
    "    title: Other writes are allowed\n"
    "    text: A builder may write other files.\n"
    "    verdict: yes\n"
    "    matchers:\n"
    "      type: write_file\n"
)


def planted_tmp() -> tempfile.TemporaryDirectory:
    """A temp folder for a planted project whose name cannot match a rule.

    The rules match on the absolute path, and a random temp name that ends in
    "db" puts "db/" in every path under it, so every file asks (G-0521). The
    fixed ending "-x" closes that: the random part is never followed by a slash.
    """
    return tempfile.TemporaryDirectory(prefix="planted-", suffix="-x")


def add_rules_file(root, text: str = RULES) -> Path:
    """Write the rules file for a planted project and commit it."""
    path = Path(root) / "rules.yaml"
    path.write_text(text, encoding="utf-8")
    commit_all(root, "add a rules file")
    return path


def commit_all(root, message: str) -> None:
    """Add and commit everything under root with a fixed local identity."""
    root = Path(root)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(
        ["git", "-c", "user.name=planted", "-c", "user.email=planted@example.invalid",
         "commit", "-qm", message],
        cwd=root,
        check=True,
    )


def make_planted_project(folder) -> Path:
    """Write the planted project into folder, init git, add and commit it."""
    root = Path(folder)
    root.mkdir(parents=True, exist_ok=True)
    for rel, text in FILES.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    commit_all(root, "plant the project")
    return root

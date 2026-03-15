#!/usr/bin/env python3
"""
Claude Session Browser — TUI
Böngészd, szűrd, és folytasd a korábbi Claude Code sessionöket.
"""

import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import (
    DataTable, Footer, Header, Input, Label, Static
)
from textual.reactive import reactive

ARCHIVE_DIR = Path.home() / ".claude" / "session_archive"
PINS_FILE = ARCHIVE_DIR / ".pins.json"
TAGS_FILE = ARCHIVE_DIR / ".tags.json"


def load_sessions() -> list[dict]:
    """Sessionök betöltése az archívumból."""
    sessions = []
    index = ARCHIVE_DIR / "INDEX.md"
    if not index.exists():
        return sessions

    for md_file in ARCHIVE_DIR.glob("*.md"):
        if md_file.name == "INDEX.md":
            continue
        try:
            content = md_file.read_text()
            lines = content.split("\n")

            session_id = md_file.stem
            title = ""
            date_str = ""
            messages = 0

            for line in lines[:10]:
                if line.startswith("# Session:"):
                    title = line.replace("# Session:", "").strip()
                elif line.startswith("**Dátum:**"):
                    date_str = line.replace("**Dátum:**", "").strip()
                elif line.startswith("**Üzenetváltások:**"):
                    try:
                        messages = int(re.search(r'\d+', line).group())
                    except Exception:
                        pass

            sessions.append({
                "id": session_id,
                "title": title[:60] if title else session_id[:20],
                "date": date_str,
                "messages": messages,
                "file": md_file,
                "content": content,
            })
        except Exception:
            pass

    sessions.sort(key=lambda x: x["date"], reverse=True)
    return sessions


def load_pins() -> set:
    if PINS_FILE.exists():
        return set(json.loads(PINS_FILE.read_text()))
    return set()


def save_pins(pins: set):
    PINS_FILE.write_text(json.dumps(list(pins)))


def load_tags() -> dict:
    if TAGS_FILE.exists():
        return json.loads(TAGS_FILE.read_text())
    return {}


def save_tags(tags: dict):
    TAGS_FILE.write_text(json.dumps(tags))


class PreviewPanel(Static):
    """Session előnézet panel."""

    def show(self, session: dict, tags: dict, pins: set):
        sid = session["id"]
        pin_mark = "📌 " if sid in pins else ""
        tag_str = f"  🏷️  {', '.join(tags.get(sid, []))}" if tags.get(sid) else ""

        preview_lines = []
        in_toc = False
        for line in session["content"].split("\n"):
            if "Tartalomjegyzék" in line:
                in_toc = True
            if in_toc:
                preview_lines.append(line)
            if len(preview_lines) > 20:
                break

        preview = "\n".join(preview_lines[:18]) if preview_lines else session["content"][:600]

        self.update(
            f"{pin_mark}[bold]{session['title']}[/bold]{tag_str}\n"
            f"[dim]{session['date']} | {session['messages']} üzenet | {session['id'][:8]}...[/dim]\n\n"
            f"{preview}"
        )


class SessionBrowser(App):
    CSS = """
    Screen {
        layout: horizontal;
    }
    #left {
        width: 50%;
        border-right: solid $primary;
    }
    #search {
        dock: top;
        height: 3;
        margin: 1 1 0 1;
    }
    #table {
        height: 1fr;
        margin: 0 1;
    }
    #right {
        width: 50%;
        padding: 1 2;
        overflow-y: auto;
    }
    #status {
        dock: bottom;
        height: 1;
        background: $primary;
        color: $text;
        padding: 0 1;
    }
    """

    BINDINGS = [
        Binding("enter", "resume", "Folytatás (claude -c)"),
        Binding("p", "toggle_pin", "📌 Pin"),
        Binding("t", "add_tag", "🏷️  Tag"),
        Binding("d", "delete_tag", "Tag törlés"),
        Binding("escape", "clear_search", "Keresés törlés"),
        Binding("q", "quit", "Kilépés"),
    ]

    filter_text = reactive("")

    def __init__(self):
        super().__init__()
        self.all_sessions = load_sessions()
        self.pins = load_pins()
        self.tags = load_tags()
        self.filtered = []
        self.selected_id = None

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Horizontal():
            with Vertical(id="left"):
                yield Input(placeholder="🔍 Keresés (cím, dátum, tag)...", id="search")
                yield DataTable(id="table", cursor_type="row")
            yield PreviewPanel(id="right")
        yield Footer()

    def on_mount(self):
        table = self.query_one(DataTable)
        table.add_columns("", "Dátum", "Téma", "💬", "🏷️")
        self.refresh_table()

    def refresh_table(self):
        q = self.filter_text.lower()
        self.filtered = []

        pinned = []
        rest = []
        for s in self.all_sessions:
            tag_str = " ".join(self.tags.get(s["id"], []))
            if q and q not in s["title"].lower() and q not in s["date"].lower() and q not in tag_str.lower():
                continue
            if s["id"] in self.pins:
                pinned.append(s)
            else:
                rest.append(s)

        self.filtered = pinned + rest

        table = self.query_one(DataTable)
        table.clear()
        for s in self.filtered:
            pin = "📌" if s["id"] in self.pins else " "
            tag = ", ".join(self.tags.get(s["id"], []))[:15]
            date = s["date"][:10] if s["date"] else "?"
            title = s["title"][:40]
            table.add_row(pin, date, title, str(s["messages"]), tag, key=s["id"])

        status = self.query_one("#status", Static) if self.query("#status") else None

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted):
        if event.row_key and event.row_key.value:
            self.selected_id = event.row_key.value
            session = next((s for s in self.filtered if s["id"] == self.selected_id), None)
            if session:
                self.query_one(PreviewPanel).show(session, self.tags, self.pins)

    def on_input_changed(self, event: Input.Changed):
        self.filter_text = event.value
        self.refresh_table()

    def action_resume(self):
        if self.selected_id:
            self.exit(result=self.selected_id)

    def action_toggle_pin(self):
        if not self.selected_id:
            return
        if self.selected_id in self.pins:
            self.pins.discard(self.selected_id)
        else:
            self.pins.add(self.selected_id)
        save_pins(self.pins)
        self.refresh_table()

    def action_add_tag(self):
        if not self.selected_id:
            return
        search = self.query_one(Input)
        search.placeholder = "Írj tag-et és nyomj Entert (pl: bridge, fontos)"
        search.focus()
        self._tagging = True

    def action_delete_tag(self):
        if self.selected_id and self.selected_id in self.tags:
            del self.tags[self.selected_id]
            save_tags(self.tags)
            self.refresh_table()

    def action_clear_search(self):
        self.query_one(Input).value = ""
        self.filter_text = ""
        self.refresh_table()

    def on_input_submitted(self, event: Input.Submitted):
        if getattr(self, "_tagging", False) and self.selected_id and event.value:
            existing = self.tags.get(self.selected_id, [])
            tag = event.value.strip()
            if tag and tag not in existing:
                existing.append(tag)
            self.tags[self.selected_id] = existing
            save_tags(self.tags)
            self.query_one(Input).value = ""
            self.query_one(Input).placeholder = "🔍 Keresés (cím, dátum, tag)..."
            self._tagging = False
            self.refresh_table()


def main():
    app = SessionBrowser()
    result = app.run()
    if result:
        print(f"\n▶ Session folytatása: claude -c {result}\n")
        os.execvp("claude", ["claude", "-c", result])


if __name__ == "__main__":
    main()

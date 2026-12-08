"""Terminal presentation for Markdown task titles."""

import os
import re
import shutil
import sys


def styled(value, code):
    if sys.stdout.isatty() and "NO_COLOR" not in os.environ and os.getenv("TERM") != "dumb":
        return f"\033[{code}m{value}\033[0m"
    return value


INLINE = re.compile(r"`([^`]+)`|\*\*(.+?)\*\*|\[([^\]]+)\]\(([^)]+)\)|(?<!\w)\*([^*]+)\*(?!\w)")


def inline(text):
    def render(match):
        code, bold, label, url, emphasis = match.groups()
        if code:
            return styled(code, "36")
        if bold:
            return styled(bold, "1")
        if label:
            return f"{styled(label, '4')} ({url})"
        return styled(emphasis, "3")

    return INLINE.sub(render, text)


def checklist_line(title, checked=False):
    mark = styled("☑", "32") if checked else "☐"
    line = f"  {mark} "
    used = 4
    width = shutil.get_terminal_size().columns
    for word in inline(title).split():
        size = len(re.sub(r"\x1b\[[0-9;]*m", "", word))
        if used > 4 and used + 1 + size > width:
            line += "\n    "
            used = 4
        if used > 4:
            line += " "
            used += 1
        line += word
        used += size
    return line

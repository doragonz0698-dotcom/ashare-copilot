from typing import Any, Dict, Optional

from rich.console import Console
from rich.panel import Panel
from rich.text import Text


EVENT_STYLES = {
    "stop_loss": "bold white on red",
    "below_cost": "bold yellow",
    "near_target": "bold green",
    "planned_buy": "bold cyan",
    "planned_sell": "bold blue",
    "rapid_rise": "bold bright_green",
    "rapid_fall": "bold bright_red",
    "high_volatility": "bold magenta",
}


class ConsoleAlert:
    def __init__(self, console=None):
        # type: (Optional[Console]) -> None
        self.console = console or Console(legacy_windows=False)

    def send(self, event):
        # type: (Dict[str, Any]) -> None
        event_type = str(event.get("event_type", "event"))
        style = EVENT_STYLES.get(event_type, "bold cyan")
        title = "{} {} / {}".format(event.get("code", ""), event.get("name", ""), event_type)

        body = Text()
        body.append(str(event.get("message", "")), style=style)
        body.append("\n")
        body.append("时间: {}\n".format(event.get("timestamp", "")), style="dim")
        body.append("价格: {}".format(event.get("price", "")), style="dim")

        self.console.print(Panel(body, title=title, border_style=style))

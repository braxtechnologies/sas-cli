import datetime
from enum import Enum
from enum import auto

import typer
from rich import print as rich_print
from rich.panel import Panel


class NotificationType(str, Enum):
    @staticmethod
    def _generate_next_value_(name, start, count, last_values):
        return count + 1

    EXCEPTION = auto()
    ERROR = auto()
    WARNING = auto()
    INFO = auto()
    OK = auto()
    DEBUG = auto()

    def __str__(self) -> str:
        return f'{self.name}'


def get_date() -> str:
    current_date = datetime.datetime.now()
    return current_date.strftime('%Y-%m-%d %H:%M:%S')


class Notifier:

    def __init__(self, need_to_print: bool = True) -> None:
        self.message = ''
        self.type = NotificationType.INFO
        self.abort = False
        self.need_to_print = need_to_print

    def warning(self, message: str) -> None:
        self.set_message(message)
        self.set_type(NotificationType.WARNING)
        self.notify()

    def info(self, message: str) -> None:
        self.set_message(message)
        self.set_type(NotificationType.INFO)
        self.notify()

    def ok(self, message: str) -> None:
        self.set_message(message)
        self.set_type(NotificationType.OK)
        self.notify()

    def success(self, message: str) -> None:
        self.set_message(message)
        self.set_type(NotificationType.OK)
        self.notify()

    def debug(self, message: str) -> None:
        self.set_message(message)
        self.set_type(NotificationType.DEBUG)
        self.notify()

    def exception(self, message: str) -> None:
        self.set_message(message)
        self.set_type(NotificationType.EXCEPTION)
        self.set_abort(True)
        self.notify()

    def error(self, message: str) -> None:
        """Display an error message and abort the current command."""
        self.set_message(message)
        self.set_type(NotificationType.ERROR)
        self.set_abort(True)
        self.notify()

    def notify(self) -> str | None:
        self.prepare()

        if self.need_to_print:
            rich_print(Panel(self.message))

        if self.abort:
            raise typer.Abort()

        if not self.need_to_print:
            return self.message

        return None

    def set_type(self, notification_type: NotificationType) -> None:
        self.type = notification_type

    def set_message(self, message: str) -> None:
        self.message = message

    def set_abort(self, abort: bool = False) -> None:
        self.abort = abort

    def prepare(self) -> None:
        self.message = f"[{self.get_type_label()}] [{get_date()}] {self.message}"

        match self.type:
            case NotificationType.INFO:
                self.message = f"[bold dim cyan] {self.message} [/bold dim cyan]"
            case NotificationType.WARNING:
                self.message = f"[bold magenta] {self.message} [/bold magenta]"
            case NotificationType.ERROR:
                self.message = f"[bold bright_red] {self.message} [/bold bright_red]"
            case NotificationType.EXCEPTION:
                self.message = f"[bold red3] {self.message} [/bold red3]"
            case NotificationType.OK:
                self.message = f"[bold green] {self.message} [/bold green]"
            case _:
                self.message = f"[bold grey7] {self.message} [/bold grey7]"

    def get_type_label(self) -> str:
        return str(self.type).upper()

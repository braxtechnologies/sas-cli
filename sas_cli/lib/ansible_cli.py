import shutil
from typing import Any

import ansible_runner

from sas_cli.lib.action import Action
from sas_cli.lib.notifier import Notifier


class PlaybookRunner:
    INVENTORY = {
        "local": {
            "hosts": {
                "manager": {
                    "ansible_host": "127.0.0.1",
                    "ansible_connection": "local",
                    "ansible_python_interpreter": "/usr/local/lib/sas/bin/python3",
                }
            }
        }
    }

    def __init__(self, notifier: Notifier, _: Any) -> None:
        self.action: Action | None = None
        self.notifier = notifier
        self._ = _

    def artifacts_handler(self, artifacts_dir: str) -> None:
        try:
            shutil.rmtree(artifacts_dir)
        except FileNotFoundError:
            self.notifier.info(self._("Directory does not exist"))
        except PermissionError:
            self.notifier.warning(self._("Permission denied"))
        except Exception as e:
            self.notifier.warning(self._("An error occurred: {error}").format(error=str(e)))

    def status_handler(self, data: dict, runner_config: Any) -> None:
        match data['status']:
            case "failed":
                self.notifier.error(self._("This task has been failed. Please review the highlighted errors."))
            case "successful":
                pass
            case _:
                self.notifier.info(
                    self._("Playbook: {playbook}. Status: {status}").format(
                        status=data['status'], playbook=runner_config.playbook
                    )
                )

    def run(self, action: Action) -> bool:
        """
        Run an Ansible playbook
        """
        self.action = action

        ansible_run = ansible_runner.run(
            private_data_dir=self.action.dir,
            playbook=self.action.playbook,
            inventory=self.INVENTORY,
            status_handler=self.status_handler,
            artifacts_handler=self.artifacts_handler
        )

        action.clean_config()

        return ansible_run.rc == 0

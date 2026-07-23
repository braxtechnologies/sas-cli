from rich.markdown import Markdown
from rich.table import Table

startup_table = Table(show_header=False, title="SAS Secure Administration System")
startup_table.add_row(
    "The purpose of the install script is for convenience for quickly installing the latest SAS release "
    "on the supported Linux distros. For more thorough instructions for installing "
    "on the supported Debian distros."
)

MARKDOWN = """
This installer will perform the following:

 * Install all required base software: Docker, Cron, AIDE.
 * Setup basic CIS host security rules.
 * Install several dockerized services like ElasticSearch, HaProxy, Apache2, PHP, MariaDB, etc.
 * Add new system 'sas' user, several system services, separate python environment, and  'sas-cli' tool itself.
"""

md = Markdown(MARKDOWN)
startup_table.add_row(md)

license_table = Table(show_header=False, title="Copyright (C) 2026, SAS Secure Administration System")
license_table.add_row(
    'Licensed under the Apache License, Version 2.0 (the "License");\r\n'
    "you may not use this file except in compliance with the License. \r\n"
    "You may obtain a copy of the License at\r\n"
    "\r\n"
    "http://www.apache.org/licenses/LICENSE-2.0\r\n"
    "\r\n"
    "Unless required by applicable law or agreed to in writing, software "
    'distributed under the License is distributed on an "AS IS" BASIS,'
    "WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied."
    "See the License for the specific language governing permissions and "
    "limitations under the License."
)

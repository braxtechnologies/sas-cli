# braxtechnologies/sas-cli

A command line interface for SAS Server.
The SAS CLI uses [Ansible](https://docs.ansible.com/) from the Python application to install and manage internal SAS components.

## Installation

The quickest way to get started with SAS CLI is via the [SAS CLI installation script](https://github.com/braxtechnologies/sas-cli-install). It will install the latest release of SAS CLI and all dependencies on your server.

## Development requirements
* Python3 >= 3.10
* PIP package manager.
* [Docker](https://get.docker.com) >= 20.10
* [Poetry](https://python-poetry.org/docs/) dependency manager
* [Ansible](https://docs.ansible.com/ansible/latest/installation_guide/intro_installation.html) automation tool

## Build and install

Install all required Python packages: 
```bash
poetry install
```
For building a new package artifact please run build command
```bash
poetry build
```

## Usage and options

Check [USAGE.md](USAGE.md) for more details about sas-cli usage

## Translation strings
* prepare main.po file
```bash
pygettext3 -d main -o sas_cli/resource/locales/en/LC_MESSAGES/main.po sas_cli/main.py sas_cli/lib/ansible_cli.py
```
* prepare main.mo file
```bash
cd sas_cli/resource/locales/en/LC_MESSAGES/ 
msgfmt -o main.mo main
```

## Licensing

braxtechnologies/sas-cli is licensed under the Apache License, Version 2.0. See
[LICENSE](LICENSE) for the full
license text.


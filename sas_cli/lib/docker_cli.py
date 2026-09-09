import base64
import json
import os
import socket
import subprocess
import time
from typing import Any

import docker as docker_client
from basicauth import decode, DecodeError
from docker.errors import APIError, NotFound
from pluck import pluck


def get_registry_password(registry_name: str, user_home_dir: str = "/root") -> str:
    sas_registry_username = ""
    sas_registry_password = ""

    try:
        with open(f"{user_home_dir}/.docker/config.json") as config:
            docker_config = json.load(config)
    except IOError:
        return sas_registry_password

    if docker_config:

        try:
            sas_registry_subscription_key = docker_config["auths"][registry_name]["auth"]
        except KeyError:
            return sas_registry_password

        try:
            basic_sas_registry_subscription_key = (
                    "Basic " + sas_registry_subscription_key
            )
            sas_registry_username, sas_registry_password = decode(
                basic_sas_registry_subscription_key
            )
        except DecodeError:
            pass

    return sas_registry_password


class Docker:
    default_registry_domain = "registry.braxtech.net"
    default_registry_project = "sas"
    socket = "unix:///var/run/docker.sock"

    def __init__(self, tmp_folder: str, config: Any = None) -> None:
        self.tmp_folder = tmp_folder
        self.client: docker_client.DockerClient | None = None
        # Optional ConfigParser. Held rather than read once because callers re-read the
        # instance config between commands, and a free-edition instance resolves
        # registry_project to the public project, which is where its dcs image lives.
        self.config = config

    @property
    def dcs_image(self) -> str:
        """The decrypt-secret helper image, in whichever project this instance uses."""
        domain = self.default_registry_domain
        project = self.default_registry_project

        if self.config is not None:
            domain = self.config.get(
                "Docker-Registry", "registry_domain", fallback=domain
            )
            project = self.config.get(
                "Docker-Registry", "registry_project", fallback=project
            )

        return f"{domain}/{project}/dcs:latest"

    def init_client(self) -> None:
        if self.client is None:
            self.client = docker_client.DockerClient(
                base_url=self.socket
            )

    def close(self) -> None:
        if self.client is not None:
            self.client.close()
            self.client = None

    def __enter__(self) -> "Docker":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def is_service_exists(self, service_name: str) -> bool:
        try:
            self.init_client()
            docker_services = self.client.services.list()
            docker_services_names = pluck(docker_services, "name")
            docker_services_names.index(service_name)
            return True
        except (socket.error, Exception):
            return False

    def get_secret_version(self, service_name: str, pattern: str, default: str = '') -> str:
        self.init_client()
        service = self.client.services.list(filters={"name": service_name})
        if len(service) == 1:
            try:
                secrets = service[0].attrs["Spec"]["TaskTemplate"]["ContainerSpec"]["Secrets"]
                if len(secrets) > 0:
                    secret_names = pluck(secrets, "SecretName");
                    matches = [x for x in secret_names if pattern in str(x)]
                    if len(matches) > 0:
                        return str(matches[0]).replace(f"{pattern}-", '')
            except KeyError:
                pass

        return default

    def get_secret(self, secret_name: str) -> str:
        self.init_client()
        secret = self.client.secrets.list(filters={"name": secret_name})
        if len(secret) == 1:
            try:
                if not os.path.isdir(f"{self.tmp_folder}/tmp/"):
                    os.mkdir(f"{self.tmp_folder}/tmp/")

                secret_file = f"{self.tmp_folder}/tmp/secret"

                if os.path.isfile(secret_file):
                    os.remove(secret_file)

                subprocess.run(
                    [
                        "docker", "service", "create",
                        "-d",
                        f"--secret={secret_name}",
                        f"--env=SOURCE_SECRET=/run/secrets/{secret_name}",
                        "--replicas=1",
                        "--mode=replicated",
                        "--restart-condition=none",
                        "--name=dsc",
                        f"--mount=type=bind,source={self.tmp_folder}/tmp/,destination=/process/",
                        self.dcs_image,
                    ],
                    check=False,
                )

                time_to_wait = 10
                time_counter = 0
                while not os.path.exists(secret_file):
                    time.sleep(1)
                    time_counter += 1
                    if time_counter > time_to_wait:
                        break

                subprocess.run(["docker", "service", "rm", "dsc"], check=False)

                if not os.path.exists(secret_file):
                    return ""

                with open(secret_file) as f:
                    secret = f.read()

                if os.path.isfile(secret_file):
                    os.remove(secret_file)

                if os.path.isdir(f"{self.tmp_folder}/tmp/"):
                    os.rmdir(f"{self.tmp_folder}/tmp/")

                return secret.strip()

            except APIError:
                return ""

        return ""

    def get_proxy_config(self) -> dict | bool:
        self.init_client()
        proxy_service = self.client.services.list(filters={"name": "proxy_proxy"})
        if len(proxy_service) == 1:
            proxy_config_id = proxy_service[0].attrs["Spec"]["TaskTemplate"][
                "ContainerSpec"
            ]["Configs"][0]["ConfigID"]

            try:
                proxy_config = self.client.configs.get(config_id=proxy_config_id)
                return {
                    "name": proxy_config.name,
                    "data": base64.standard_b64decode(
                        proxy_config.attrs["Spec"]["Data"]
                    ).decode("utf-8"),
                }
            except (APIError, NotFound):
                pass

        return False

    def get_service_env(self, service_name: str, env_name: str = "") -> dict:
        self.init_client()
        service = self.client.services.list(filters={"name": service_name})
        if len(service) == 1:

            try:
                docker_envs = {
                    element.split("=")[0]: element.split("=")[1]
                    for (element) in service[0].attrs["Spec"]["TaskTemplate"][
                        "ContainerSpec"
                    ]["Env"]
                }

                if env_name == "":
                    return docker_envs

                return {f"{env_name}": docker_envs[env_name]}
            except KeyError:
                return {}

        return {}

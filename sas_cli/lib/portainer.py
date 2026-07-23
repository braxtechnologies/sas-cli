import json

import requests


class Portainer:
    port = 9000
    agent = "SAS/3.13.0"
    content_type = "application/json"

    def __init__(self, ip: str, user_name: str, user_password: str) -> None:
        self.timeout = 4.0
        self.ip = ip
        self.user_name = user_name
        self.user_password = user_password
        self.jwt = ""
        self.entrypoint: str | int = ""

        self.headers: dict = {"Accept": self.content_type, "User-Agent": self.agent}

        resp = self.request(
            "auth", {"username": self.user_name, "password": self.user_password}, "POST"
        )
        if resp:
            self.jwt = resp["jwt"]
            self.headers["Authorization"] = "Bearer " + self.jwt

            resp = self.request("endpoints", {}, "GET")
            if resp:
                self.entrypoint = resp[0]["Id"]
            else:
                resp = self.request(
                    "endpoints",
                    {"Name": "Primary", "EndpointCreationType": "1"},
                    "POST",
                    True,
                )
                if resp:
                    self.entrypoint = resp["Id"]

    def get_url(self, uri: str) -> str:
        return "http://" + self.ip + ":" + str(self.port) + "/api/" + uri

    def apply_ldap_settings(self, settings: dict, password: str) -> dict:

        settings["AuthenticationMethod"] = 2
        settings["LDAPSettings"]["ReaderDN"] = "cn=admin,dc=Manager,dc=Private"
        settings["LDAPSettings"]["URL"] = self.ip + ":389"
        settings["LDAPSettings"]["URLs"] = [self.ip + ":389"]
        settings["LDAPSettings"]["AutoCreateUsers"] = True
        settings["LDAPSettings"]["AnonymousMode"] = False
        settings["LDAPSettings"]["StartTLS"] = False
        settings["LDAPSettings"]["Password"] = password
        settings["LDAPSettings"]["ServerType"] = 0
        settings["LDAPSettings"]["SearchSettings"] = [
            {
                "BaseDN": "ou=ServiceAccounts,dc=Manager,dc=Private",
                "Filter": "(&(objectClass=inetorgperson)"
                          + "(memberOf=cn=SasAdministrator,ou=Services,dc=Manager,dc=Private))",
                "UserNameAttribute": "mail",
            }
        ]
        settings["LDAPSettings"]["GroupSearchSettings"] = [
            {
                "GroupBaseDN": "ou=Services,dc=Manager,dc=Private",
                "GroupFilter": "(objectClass=groupOfNames)",
                "GroupAttribute": "member",
            }
        ]
        settings["UserSessionTimeout"] = "1h"

        return settings

    def request(
            self, uri: str = "", data: dict | None = None, method: str = "GET", is_form_data: bool = False
    ) -> dict | bool:
        if data is None:
            data = {}

        if not is_form_data:
            self.headers["Content-Type"] = self.content_type
            data = json.dumps(data)
        else:
            self.headers.pop("Content-Type")

        resp = requests.request(
            method=method,
            url=self.get_url(uri),
            headers=self.headers,
            timeout=self.timeout,
            data=data,
        )

        if resp.status_code == requests.codes.ok:
            return resp.json()

        return False

    def is_connected(self) -> bool:
        return self.jwt != "" and self.entrypoint != ""

    def add_ldap(self, password: str) -> bool:

        # create Administrator team
        resp = self.request("teams", {"name": "SasAdministrator"}, "POST")
        if not resp:
            return False
        team_id = resp["Id"]
        # create Primary group
        resp = self.request(
            "endpoint_groups",
            {
                "Name": "Primary",
                "Description": "Admin group",
                "TagIds": [],
                "AssociatedEndpoints": [self.entrypoint],
            },
            "POST",
        )
        if not resp:
            return False
        group_id = resp["Id"]
        # put team Administrator to Primary group
        group_preset = resp
        group_preset["TeamAccessPolicies"] = {team_id: {"RoleId": 0}}

        resp = self.request(f"endpoint_groups/{group_id}", group_preset, "PUT")
        if not resp:
            return False

        # get current Portainer settings
        resp = self.request("settings", None, "GET")

        if not resp:
            return False

        settings = self.apply_ldap_settings(resp, password)

        resp = self.request("settings", settings, "PUT")

        return bool(resp)

    def add_portainer_user(self, user_name: str) -> bool:
        resp = self.request("users", {"username": user_name, "role": 1}, "POST")
        if not resp:
            return False

        return True

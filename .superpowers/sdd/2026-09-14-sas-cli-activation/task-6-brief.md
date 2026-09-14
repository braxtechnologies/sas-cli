### Task 6: The stack changes — port, socket, group

**Files:**
- Modify: `sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml` (mysql `ports`, sas and console `volumes` and `group_add`)
- Modify: `sas_cli/lib/action.py:88` (the environment dict)
- Modify: `sas_cli/resource/sas-cli.conf`
- Modify: `sas_cli/main.py` (generate the password in `init`)
- Test: `tests/test_activation.py`

**Interfaces:**
- Consumes: `main.get_random_password(length)`.
- Produces: `config["Password"]["license_user_password"]`; environment values `LICENSE_USER`, `LICENSE_PASSWORD`, `LICENSE_SERVER_URL`, `SAS_GID`.

- [ ] **Step 1: Write the failing tests**

```python
class TestLicenseCredentials:
    def test_init_generates_a_licence_password(self, monkeypatch):
        parser = configparser.ConfigParser()
        parser.read_dict({"Password": {}})
        monkeypatch.setattr(main, "config", parser)
        main.ensure_license_credentials()
        assert len(parser["Password"]["license_user_password"]) == 24

    def test_an_existing_password_is_not_rotated(self, monkeypatch):
        """Rotating it on re-run would leave /etc/sas/mysql.password and the
        database user disagreeing, and the watcher unable to read seats."""
        parser = configparser.ConfigParser()
        parser.read_dict({"Password": {"license_user_password": "already-set"}})
        monkeypatch.setattr(main, "config", parser)
        main.ensure_license_credentials()
        assert parser["Password"]["license_user_password"] == "already-set"
```

- [ ] **Step 2: Run to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_activation.py -v -k LicenseCredentials`
Expected: FAIL — no attribute `ensure_license_credentials`.

- [ ] **Step 3: Add the helper and call it from `init`**

Beside `resolve_claim` in `main.py`:

```python
LICENSE_DB_USER = "sas_license"


def ensure_license_credentials() -> None:
    """Generate the licence database password once, and never rotate it.

    Rotating on a re-run would leave /etc/sas/mysql.password and the database
    user disagreeing, and the watcher reading no seats at all — which the design
    turns into a gap rather than a zero, so it would fail quietly.
    """
    if not config.has_section("Password"):
        config.add_section("Password")
    if not config.get("Password", "license_user_password", fallback=""):
        # is_strong=False deliberately: this value is interpolated into
        # `IDENTIFIED BY '...'` in license-init.sh, and the strong alphabet adds
        # `#`, `@` and `-`. None of those break single-quoted SQL today, but the
        # moment anyone adds a quote to that alphabet this becomes an injection
        # into the appliance's own database bootstrap. Alphanumeric, 24
        # characters, ~143 bits — there is nothing to buy here.
        config["Password"]["license_user_password"] = get_random_password(24)
```

Call it in `init` beside the other password generation (`sas_cli/main.py:490-495`).

- [ ] **Step 4: Add the environment values**

In `sas_cli/lib/action.py`, inside the `environments` dict after
`"MAIN_CONFIG_FILE"`:

```python
            "LICENSE_USER": "sas_license",
            "LICENSE_SERVER_URL": config.get(
                'General', 'license_server_url', fallback='https://ls.example'
            ),
```

**The password is NOT among them.** It travels as a docker secret — see Step 6b.

- [ ] **Step 5: Add the config keys**

In `sas_cli/resource/sas-cli.conf`, under `[General]`:

```ini
license_server_url = https://ls.example
```

- [ ] **Step 5b: Create the licence password as a docker secret**

Every credential in this stack is a docker secret that arrives as a `*_FILE`
path; none is ever an environment value. `docker service inspect` reads a
service's environment, and the rendered stack file sits on disk. Follow the
existing five exactly.

In `docker-secrets/templates/`, add `licensePassword` beside `userPassword`:

```
{{ LICENSE_PASSWORD }}
```

In `docker-secrets/tasks/main.yml`, add `- licensePassword` to the
`Copy templates to tmp folder` loop, then after the "Create Global Mysql User
Secret" task:

```yaml
- name: Create Licence Database Secret
  community.docker.docker_secret:
    name: "license-password-{{ SECRET_VERSION }}"
    data_src: /opt/sas/deploy/licensePassword
    state: present
  when: "'license-password-' + SECRET_VERSION not in existing_secrets.stdout_lines"
```

In `sas_cli/lib/action.py`, `LICENSE_PASSWORD` IS needed in the environment —
but only so the template above can render it to a file that becomes a secret.
It must not reach the stack template. Add it to the same dict:

```python
            "LICENSE_PASSWORD": config['Password']['license_user_password'],
```

- [ ] **Step 5c: Declare and mount the secret**

In `docker-stack-sas.yml`, add to the top-level `secrets:` block (line 21-31):

```yaml
  license-password-{{ SECRET_VERSION }}:
    external: true
```

In the `mysql` service, add to its `secrets:` list:

```yaml
      - license-password-{{ SECRET_VERSION }}
```

and to its `environment:` list:

```yaml
      - LICENSE_USER=sas_license
      - LICENSE_PASSWORD_FILE=/run/secrets/license-password-{{ SECRET_VERSION }}
```

`license-init.sh` (Task 5) reads the file itself — the entrypoint's `file_env`
helper only expands the MySQL-owned variables, not ours.

- [ ] **Step 5d: Drop the inert mode override**

Task 5 left `mode: 0755` on the `license-init.sh` config entry in the mysql
service. The entrypoint sources the file rather than executing it, so the bit
does nothing, and its sibling `new-backup-user.sh` has no override. Remove the
`mode:` line so the two read the same and nobody infers the file is executed.

- [ ] **Step 6: Publish the database port**

In `docker-stack-sas.yml`, in the `mysql` service after `networks:`:

```yaml
    ports:
      # LONG FORM ONLY. A short-form "127.0.0.1:3306:3306" is published through
      # the swarm ingress mesh, which ignores the bind address and exposes the
      # port on every interface -- silently, and the opposite of the intent.
      - target: 3306
        published: 3306
        protocol: tcp
        mode: host
```

- [ ] **Step 7: Mount the socket into the application containers**

In the `sas` and `console` services, add to `volumes:`:

```yaml
      - type: bind
        source: /opt/sas/socket
        target: /opt/sas/socket
```

and to each service's top level:

```yaml
    group_add:
      - "{{ SAS_GID }}"
```

`SAS_GID` is the host's `sas` group id, read at deploy time rather than pinned,
because the group already exists on installed appliances with whatever id the
system gave it. Add to `docker-stack/tasks/main.yml` before the stack deploy:

```yaml
- name: Read the sas group id
  ansible.builtin.getent:
    database: group
    key: sas

- name: Expose the sas group id to the stack template
  ansible.builtin.set_fact:
    SAS_GID: "{{ getent_group['sas'][1] }}"
```

- [ ] **Step 8: Run the tests**

Run: `.venv/bin/python -m pytest -q`
Expected: PASS.

- [ ] **Step 9: Check the stack template still parses**

Run:
```bash
.venv/bin/python -c "
import re, yaml
t = open('sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml').read()
yaml.safe_load(re.sub(r'{{[^}]*}}', 'x', t)); print('ok')
"
```
Expected: `ok`

- [ ] **Step 10: Commit**

```bash
git add sas_cli/resource sas_cli/lib/action.py sas_cli/main.py tests/test_activation.py
git commit -m "feat(licence): publish the db port, mount the socket, carry the credentials"
```

---


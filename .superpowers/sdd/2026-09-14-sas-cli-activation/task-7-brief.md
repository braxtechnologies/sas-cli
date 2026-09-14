### Task 7: Existing appliances

**Files:**
- Create: `sas_cli/resource/ansible/migrate/3.13.7/playbooks/roles/migrate/tasks/main.yml` (or the next version directory that exists)
- Modify: `sas_cli/main.py` — `migrate` calls `ensure_license_credentials()`

**Interfaces:**
- Consumes: `main.ensure_license_credentials`, the `install-license-watcher` role.
- Produces: nothing new.

- [ ] **Step 1: Check which migrate version directory to use**

Run: `ls sas_cli/resource/ansible/migrate/`
Use the highest existing version if it is unreleased, otherwise create the next.

- [ ] **Step 2: Add the role to the migrate playbook**

In that version's playbook, after the stack redeploy:

```yaml
- name: Install the license watcher
  hosts: local
  vars_files:
    - vars/main.yml
  roles:
    - install-license-watcher
```

The role is reachable from the migrate playbook by a relative `roles_path`; if
it is not, symlink it rather than copying the binary twice:

```bash
ln -s ../../../init/playbooks/roles/install-license-watcher \
  sas_cli/resource/ansible/migrate/<version>/playbooks/roles/install-license-watcher
```

- [ ] **Step 3: Generate the credentials on migrate too**

In `migrate` in `main.py`, beside the existing config reads:

```python
    ensure_license_credentials()
    save_config(MAIN_CONFIG_FILE)
```

- [ ] **Step 4: Note what migrate cannot do**

An existing MariaDB container will not re-run `/docker-entrypoint-initdb.d`, so
the licence user and the procedures do **not** appear on an upgraded appliance
from Task 5. They arrive from the `sas` repository's Yii migration
`m260914_120000`, which the application runs on upgrade. Add this as a comment
above the role entry in the migrate playbook so the next reader does not assume
the init script covers both paths.

- [ ] **Step 5: Verify the YAML parses**

Run: `.venv/bin/python -c "import yaml; yaml.safe_load(open('sas_cli/resource/ansible/migrate/<version>/playbooks/install.yml')); print('ok')"`
Expected: `ok`

- [ ] **Step 6: Commit**

```bash
git add sas_cli/resource/ansible/migrate sas_cli/main.py
git commit -m "feat(licence): install the watcher on upgraded appliances too"
```

---


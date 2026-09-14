### Task 8: Documentation

**Files:**
- Modify: `USAGE.md`
- Modify: `sas_cli/main.py:144` — a comment on `is_licensed`

**Interfaces:**
- Consumes: nothing.
- Produces: nothing.

- [ ] **Step 1: Document the command in `USAGE.md`**

Follow the file's existing command sections:

````markdown
## license

Activate this appliance against the license server, or report its state.

```bash
sas-cli license --action=activate --code ABCD-1234-EFGH-5678-JKMC
sas-cli license --action=activate --key-file /tmp/license.key
sas-cli license --action=activate            # prompts, input hidden
sas-cli license --action=status
```

The domain is taken from this appliance's configuration; it is never typed.
`--force` replaces an existing activation, which re-binds the licence to this
instance and ends the previous binding.

Activation is performed by the license watcher, which holds this appliance's
instance key. If it reports that the license server could not be reached,
nothing was activated and no claim was consumed — retrying is safe.
````

- [ ] **Step 2: Comment the misleading name**

Above `is_licensed` (`sas_cli/main.py:144`), extend the docstring:

```python
def is_licensed() -> bool:
    """True when this instance was deployed with a Subscription Key.

    NOT product entitlement, despite the name. This is about the Docker registry
    and which image project this appliance may pull from. Product licensing lives
    in the license watcher and is reached through `sas-cli license`.

    The stored registry user is the marker: `init` only writes it when a key was
    supplied, and it is what grants access to the private image project.
    """
```

- [ ] **Step 3: Run the whole suite one last time**

Run: `.venv/bin/python -m pytest -q`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add USAGE.md sas_cli/main.py
git commit -m "docs(licence): document the license command"
```

---


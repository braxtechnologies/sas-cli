"""Cross-file invariant: the licence stored-procedure SQL must not drift.

There are, deliberately, two copies of this SQL in two different languages:

- sas_cli/resource/ansible/init/playbooks/roles/docker-configs/templates/sas/
  license-init.sh -- runs once, at first mariadb container start, via
  /docker-entrypoint-initdb.d. This is the fresh-install path.
- sas_cli/resource/ansible/migrate/3.14.0/playbooks/roles/migrate/tasks/
  main.yml -- runs via `docker exec` against an already-running mysql
  container, because an existing container does NOT re-run
  /docker-entrypoint-initdb.d on restart, so license-init.sh never fires on
  an appliance being migrated.

Keeping license-init.sh as the untouched fresh-install path was a deliberate
decision (see the branch's task notes) rather than restructuring it to be
shared code. Two hand-maintained copies of the same SQL is a standing drift
risk, so this test guards it: it fails the build if the CREATE USER / DROP
PROCEDURE / CREATE PROCEDURE / GRANT statement text (the block between
BLOCK_START and BLOCK_END below) diverges between the two files.

This does NOT cover the earlier SAS_DB_PREFIX default-value bug. That bug
was in the shell/YAML variable-assignment plumbing that resolves
SAS_DB_PREFIX before the SQL block runs -- deliberately excluded from the
compared block (see BLOCK_START/BLOCK_END below) because that plumbing
necessarily differs between a docker-entrypoint-initdb.d script and an
Ansible shell task. A future regression in that plumbing (e.g. a dropped
`| default(...)`, a wrong Jinja var) would not be caught by this test; only
a divergence in the SQL statements themselves would be.

This is a deliberate exception to "no tests that assert file contents": it
guards a cross-file invariant that has already caused a real bug, not
something a reviewer could already see by reading one file.
"""
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

LICENSE_INIT_SH = (
    REPO_ROOT
    / "sas_cli/resource/ansible/init/playbooks/roles/docker-configs/templates/sas/license-init.sh"
)
MIGRATE_TASKS_YML = (
    REPO_ROOT
    / "sas_cli/resource/ansible/migrate/3.14.0/playbooks/roles/migrate/tasks/main.yml"
)

# The compared block runs from the CREATE USER statement through the final
# FLUSH PRIVILEGES -- i.e. exactly the SQL fed to the database, not the
# shell/YAML plumbing (docker_process_sql vs. `mariadb` CLI, table-existence
# check, variable assignment) that necessarily differs between the two
# files.
BLOCK_START = "CREATE USER IF NOT EXISTS"
BLOCK_END = "FLUSH PRIVILEGES;"


def _extract_sql_block(text: str) -> str:
    """Find the actual SQL statements, not prose that merely mentions them
    (both files carry a comment naming BLOCK_START/BLOCK_END) -- only a line
    that, once stripped, IS the statement (not a comment referencing it)
    counts."""
    lines = text.splitlines()

    def is_sql_line(line: str) -> bool:
        stripped = line.strip()
        return bool(stripped) and not stripped.startswith("#")

    start = next(
        i for i, line in enumerate(lines)
        if line.strip().startswith(BLOCK_START) and is_sql_line(line)
    )
    end = next(
        i for i, line in enumerate(lines)
        if line.strip() == BLOCK_END and is_sql_line(line)
    )
    assert start < end, "BLOCK_START must precede BLOCK_END"
    return "\n".join(lines[start : end + 1])


def _normalise(sql_block: str) -> str:
    """Strip per-line leading/trailing whitespace introduced by YAML block
    scalar indentation on the migrate side, which license-init.sh (a real
    shell file, indented at column 0) does not have. Content and blank-line
    structure are otherwise preserved -- this must NOT hide a genuine
    difference in the SQL itself."""
    return "\n".join(line.strip() for line in sql_block.splitlines())


class TestLicenseSqlConsistency:
    def test_both_files_exist(self):
        assert LICENSE_INIT_SH.is_file()
        assert MIGRATE_TASKS_YML.is_file()

    def test_procedure_sql_is_identical_across_both_files(self):
        init_sql = _normalise(_extract_sql_block(LICENSE_INIT_SH.read_text()))
        migrate_sql = _normalise(_extract_sql_block(MIGRATE_TASKS_YML.read_text()))

        assert init_sql == migrate_sql, (
            "The licence stored-procedure SQL in license-init.sh and in "
            "migrate/3.14.0's main.yml has drifted apart. Both must define "
            "the same CREATE USER / DROP PROCEDURE / CREATE PROCEDURE / "
            "GRANT statements -- edit both together, or explain in this "
            "test why they must now differ."
        )

    def test_extracted_block_actually_contains_all_three_procedures(self):
        """Guard the guard: if the extraction regressed to match an empty or
        truncated span, the equality check above would trivially pass."""
        init_sql = _extract_sql_block(LICENSE_INIT_SH.read_text())
        for procedure in ("get_usage_snapshot", "set_license_identity", "update_license"):
            assert re.search(rf"CREATE PROCEDURE {procedure}\(", init_sql), (
                f"expected CREATE PROCEDURE {procedure}(...) in the extracted "
                f"license-init.sh block -- extraction bounds may be wrong"
            )

        migrate_sql = _extract_sql_block(MIGRATE_TASKS_YML.read_text())
        for procedure in ("get_usage_snapshot", "set_license_identity", "update_license"):
            assert re.search(rf"CREATE PROCEDURE {procedure}\(", migrate_sql), (
                f"expected CREATE PROCEDURE {procedure}(...) in the extracted "
                f"migrate main.yml block -- extraction bounds may be wrong"
            )

    def test_a_genuine_edit_to_one_copy_is_detected(self):
        """Prove the test is not vacuous: mutate one procedure body as if a
        future editor changed license-init.sh without touching the migrate
        copy, and confirm the comparison actually fails."""
        init_sql = _normalise(_extract_sql_block(LICENSE_INIT_SH.read_text()))
        migrate_sql = _normalise(_extract_sql_block(MIGRATE_TASKS_YML.read_text()))
        assert init_sql == migrate_sql  # sanity precondition for this test

        mutated = init_sql.replace(
            "COALESCE(SUM(\\`lastSyncDate\\` >  DATE_SUB(NOW(), INTERVAL p_window_days DAY)), 0) AS active_in_window,",
            "COALESCE(SUM(\\`lastSyncDate\\` >  DATE_SUB(NOW(), INTERVAL 999 DAY)), 0) AS active_in_window,",
            1,
        )
        assert mutated != init_sql, "the replacement above did not match any text -- fix the test"
        assert mutated != migrate_sql

"""SAS_DB_PREFIX default handling.

Gap: nothing ever set a value for SAS_DB_PREFIX on a fresh install, so
license-init.sh refused to create the licence user at all (see the now-removed
license-init.sh's table-existence check). SAS_DB_PREFIX_DEFAULT and
apply_sas_db_prefix_default() are the fix; both `init()` and `migrate()`
call the helper rather than duplicating this logic.
"""
import configparser

from sas_cli import main


class TestApplySasDbPrefixDefault:
    def test_default_is_applied_when_absent(self):
        config = configparser.ConfigParser()
        main.apply_sas_db_prefix_default(config)
        assert config.get("Additional", "sas_db_prefix") == main.SAS_DB_PREFIX_DEFAULT

    def test_default_is_applied_when_section_absent(self):
        """An appliance upgrading from a pre-activation release may not even
        have the 'Additional' section yet."""
        config = configparser.ConfigParser()
        assert not config.has_section("Additional")
        main.apply_sas_db_prefix_default(config)
        assert config.has_section("Additional")
        assert config.get("Additional", "sas_db_prefix") == main.SAS_DB_PREFIX_DEFAULT

    def test_existing_value_is_not_overwritten(self):
        config = configparser.ConfigParser()
        config.add_section("Additional")
        config.set("Additional", "sas_db_prefix", "custom_")
        main.apply_sas_db_prefix_default(config)
        assert config.get("Additional", "sas_db_prefix") == "custom_"

    def test_existing_value_from_restore_style_flow_is_not_overwritten(self):
        """restore() sets sas_db_prefix to "sp_" itself before this helper
        would ever run; simulate a value that happens to differ (e.g. read
        from an old appliance's running sas_console service) to prove the
        helper defers to whatever is already present rather than special-
        casing "sp_"."""
        config = configparser.ConfigParser()
        config.add_section("Additional")
        config.set("Additional", "sas_db_prefix", "legacy_")
        main.apply_sas_db_prefix_default(config)
        assert config.get("Additional", "sas_db_prefix") == "legacy_"

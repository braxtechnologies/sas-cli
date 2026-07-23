import configparser

import pytest
import yaml

from sas_cli.lib.action import Action


class TestAction:
    def _make_action(self, tmp_path):
        """Create an Action pointed at tmp_path with a pre-created vars/main.yml."""
        vars_dir = tmp_path / "vars"
        vars_dir.mkdir()
        (vars_dir / "main.yml").touch()
        return Action(str(tmp_path))

    def test_write_to_config_writes_string(self, tmp_path):
        action = self._make_action(tmp_path)
        action.write_to_config("KEY: value\n")
        assert (tmp_path / "vars" / "main.yml").read_text() == "KEY: value\n"

    def test_clean_config_empties_file(self, tmp_path):
        action = self._make_action(tmp_path)
        (tmp_path / "vars" / "main.yml").write_text("SECRET: password\n")
        action.clean_config()
        assert (tmp_path / "vars" / "main.yml").read_text() == ""

    def test_set_config_from_dict(self, tmp_path):
        action = self._make_action(tmp_path)
        action.set_config({"DOMAIN": "example.com", "VERSION": "1.0"})
        content = (tmp_path / "vars" / "main.yml").read_text()
        # Round-trip rather than substring-match: yaml.safe_dump may legitimately
        # quote values (e.g. "1.0" would otherwise parse as a YAML float).
        parsed = yaml.safe_load(content)
        assert parsed == {"DOMAIN": "example.com", "VERSION": "1.0"}

    def test_set_config_from_string(self, tmp_path):
        action = self._make_action(tmp_path)
        action.set_config("RAW: content\n")
        assert (tmp_path / "vars" / "main.yml").read_text() == "RAW: content\n"

    def test_set_config_dict_no_extra_keys(self, tmp_path):
        action = self._make_action(tmp_path)
        action.set_config({"ONLY": "this"})
        content = (tmp_path / "vars" / "main.yml").read_text()
        parsed = yaml.safe_load(content)
        assert parsed == {"ONLY": "this"}

    def test_set_config_round_trips_yaml_special_chars(self, tmp_path):
        """Regression: values containing YAML / shell special characters must
        survive a round-trip through set_config + yaml.safe_load. Before the
        fix, leading *, &, !, @, # (and embedded ':') corrupted the vars file
        passed to Ansible."""
        action = self._make_action(tmp_path)
        payload = {
            "PASSWORD_LEADING_STAR": "*xY2",
            "PASSWORD_LEADING_AMP":  "&xY2",
            "PASSWORD_LEADING_AT":   "@xY2",
            "PASSWORD_LEADING_HASH": "#xY2",
            "PASSWORD_LEADING_BANG": "!xY2",
            "PASSWORD_LEADING_DASH": "-xY2",
            "PASSWORD_WITH_COLON":   "a:b c",
            "PASSWORD_WITH_QUOTES":  "a'b\"c",
            "DOMAIN":                "example.com",
            "EMPTY":                 "",
        }
        action.set_config(payload)
        text = (tmp_path / "vars" / "main.yml").read_text()
        parsed = yaml.safe_load(text)
        assert parsed == payload

    def test_set_base_dir_updates_dir(self, tmp_path):
        action = self._make_action(tmp_path)
        other = tmp_path / "other"
        other.mkdir()
        (other / "vars").mkdir()
        (other / "vars" / "main.yml").touch()
        action.set_base_dir(str(other))
        action.write_to_config("MOVED: true\n")
        assert (other / "vars" / "main.yml").read_text() == "MOVED: true\n"


class TestSaveConfig:
    def test_writes_config_content(self, tmp_path, monkeypatch):
        import sas_cli.main as m
        cfg = configparser.ConfigParser()
        cfg["General"] = {"domain": "example.com", "sas_version": "3.14"}
        monkeypatch.setattr(m, "config", cfg)

        target = str(tmp_path / "sas-cli.conf")
        m.save_config(target)

        result = configparser.ConfigParser()
        result.read(target)
        assert result["General"]["domain"] == "example.com"
        assert result["General"]["sas_version"] == "3.14"

    def test_no_tmp_file_left_after_write(self, tmp_path, monkeypatch):
        import sas_cli.main as m
        cfg = configparser.ConfigParser()
        cfg["General"] = {"domain": "example.com"}
        monkeypatch.setattr(m, "config", cfg)

        target = str(tmp_path / "sas-cli.conf")
        m.save_config(target)

        assert not (tmp_path / "sas-cli.conf.tmp").exists()
        assert (tmp_path / "sas-cli.conf").exists()

    def test_overwrites_existing_file(self, tmp_path, monkeypatch):
        import sas_cli.main as m

        target = tmp_path / "sas-cli.conf"
        target.write_text("[old]\nkey = old_value\n")

        cfg = configparser.ConfigParser()
        cfg["new"] = {"key": "new_value"}
        monkeypatch.setattr(m, "config", cfg)

        m.save_config(str(target))

        result = configparser.ConfigParser()
        result.read(str(target))
        assert "new" in result.sections()
        assert "old" not in result.sections()

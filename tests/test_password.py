import string

import pytest

from sas_cli.main import get_random_password, validate_password


class TestValidatePassword:
    def test_valid_password(self):
        assert validate_password("Test1234#") is True

    def test_too_short(self):
        assert validate_password("T1#aAbB") is False

    def test_exactly_8_chars(self):
        assert validate_password("Taaaaa1#") is True

    def test_no_uppercase(self):
        assert validate_password("test1234#") is False

    def test_no_lowercase(self):
        assert validate_password("TEST1234#") is False

    def test_no_digit(self):
        assert validate_password("TestPass#") is False

    def test_no_special_char(self):
        assert validate_password("TestPass1") is False

    def test_empty_string(self):
        assert validate_password("") is False

    @pytest.mark.parametrize("char", list("#@-"))
    def test_each_allowed_special_char(self, char):
        assert validate_password(f"TestPass1{char}") is True

    @pytest.mark.parametrize("char", list("?!&*$^"))
    def test_disallowed_special_chars_rejected(self, char):
        # The deployment-safe set is intentionally narrow; everything else is
        # rejected so the value is safe in unquoted YAML / shell contexts.
        assert validate_password(f"TestPass1{char}") is False

    def test_dollar_sign_not_accepted(self):
        # $ is not in the allowed special char set
        assert validate_password("TestPass1$") is False

    @pytest.mark.parametrize("char", list("#@-"))
    def test_leading_special_char_rejected(self, char):
        # First character must be alphanumeric (otherwise the value would be
        # YAML/shell-special at the start of an Ansible vars value).
        assert validate_password(f"{char}TestPass1#") is False

    def test_leading_alphanumeric_accepted(self):
        for first in ["A", "z", "0"]:
            assert validate_password(f"{first}estPass1#") is True


class TestGetRandomPassword:
    def test_correct_length(self):
        for length in [6, 12, 24, 32]:
            assert len(get_random_password(length)) == length

    def test_weak_uses_only_alphanumeric(self):
        allowed = set(string.ascii_letters + string.digits)
        for _ in range(20):
            pwd = get_random_password(32, is_strong=False)
            assert all(c in allowed for c in pwd), f"Unexpected char in: {pwd}"

    def test_strong_passes_validate_password(self):
        for _ in range(20):
            pwd = get_random_password(16, is_strong=True)
            assert validate_password(pwd), f"Generated password failed validation: {pwd}"

    def test_strong_uses_extended_charset(self):
        special = set("#@-")
        seen_special = set()
        for _ in range(200):
            pwd = get_random_password(24, is_strong=True)
            seen_special.update(set(pwd) & special)
        assert seen_special, "No special characters appeared in 200 strong passwords"

    def test_strong_first_char_is_alphanumeric(self):
        import string
        alphanumeric = set(string.ascii_letters + string.digits)
        for _ in range(200):
            pwd = get_random_password(24, is_strong=True)
            assert pwd[0] in alphanumeric, (
                f"Strong password starts with non-alphanumeric: {pwd!r}"
            )

    def test_returns_string(self):
        assert isinstance(get_random_password(10), str)
        assert isinstance(get_random_password(10, is_strong=True), str)

    def test_uses_secrets_not_random(self):
        # Ensure the 'random' module is not used (it was replaced with secrets)
        import sas_cli.main as m
        import inspect
        source = inspect.getsource(m.get_random_password)
        assert "secrets.choice" in source
        assert "random.choice" not in source

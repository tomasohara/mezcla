#! /usr/bin/env python3
#
# Common code and settings used in tests.
#
# Note:
# - Deprecates certain environment settings involving aliases: for example,
#   SKIP_TBD_TESTS is preferred over TEST_TBD_REASON.
#
## UPDATE 2026-12-03: reword SKIP_EXPECTED_REASON to avoid check_error.perl
## UPDATE 05 Sep 26: Uses textwrap; updates docstring and EX-comment tests.

"""Common test module"""

# Standard modules
import textwrap

# Installed modules
## TODO: import pytest

# Local modules
from mezcla import debug
from mezcla import glue_helpers as gh
from mezcla.my_regex import my_re
from mezcla import system
from mezcla.unittest_wrapper import RUN_SLOW_TESTS, UNDER_RUNNER

# Constants and environment options
# Note: These are just intended for internal options, not for end users.
# It also allows for enabling options in one place.
#
USER = system.USER
HOME = gh.HOME_DIR
## TODO3: remove alias RUN_SLOW_TESTS
SKIP_SLOW_TESTS = system.getenv_bool(
    "SKIP_SLOW_TESTS", (not (UNDER_RUNNER or RUN_SLOW_TESTS)),
    description="Omit tests that can take a while to run")
SKIP_SLOW_REASON="Ignoring slow test"
debug.assertion(debug.xor(SKIP_SLOW_TESTS, RUN_SLOW_TESTS))
#
TEST_UNIMPLEMENTED_TESTS = system.getenv_bool(
    "TEST_UNIMPLEMENTED_TESTS", False,
    description="Run tests not yet implemented")
SKIP_UNIMPLEMENTED_TESTS = system.getenv_bool(
    # Note: used to avoid clutter due to (so many) unimplemented tests, such as
    # when using --runxfail for better test failure diagnostics.
    "SKIP_UNIMPLEMENTED_TESTS", 
    (not (UNDER_RUNNER or TEST_UNIMPLEMENTED_TESTS)),
    description="Skip tests not yet implemented")
SKIP_UNIMPLEMENTED_REASON = "Ignoring unimplemented test"
debug.assertion(debug.xor(TEST_UNIMPLEMENTED_TESTS, SKIP_UNIMPLEMENTED_REASON))
#
## OLD
## TEST_EXPECTED_ERRORS = system.getenv_bool(
##     ## UPDATE: 05/10/26 requires explicit setting to skip expected errors
##     "TEST_EXPECTED_ERRORS", True,
##     description="Alias for not[-]SKIP_EXPECTED_ERRORS--deprecated")
## OLD: SKIP_EXPECTED_REASON = "Skipping cases that should never pass (e.g., intentional error)"
##
## NOTE:
## - Use SKIP_EXPECTED_ERRORS to omit tests with expected errors (e.g., when debugging core module like system.py).
## - This can lead to extraneous check-error reports if line split (e.g., before "error output"):
##    $ SKIP_EXPECTED_ERRORS=1 pytest -vv --capture=no -rA tests/test_glue_helpers.py 2>&1 | check-errors -context=0
##    26   >>> error output (e.g., intentional error or assertion failured)) <<<
##    32   >>> error output (e.g., intentional error or assertion failured)) <<<
## - TODO4: Configure pytest to keep error text on a single line.
##
## NOTE: wording intentional to avoid check_errors.perl triggering
SKIP_EXPECTED_REASON = "Skipping cases that shouldn't pass or involve error output (e.g., intentionally erroneous or assertional)"
SKIP_EXPECTED_ERRORS = system.getenv_bool(
    # Note: this helps filter known errors before running error checking script,
    # (e.g., check_errors.py in companion repo tomasohara/shell-scripts).
    # It is different from xfail in that the tests are not likely to ever pass.
    "SKIP_EXPECTED_ERRORS",
    ## OLD: (not (UNDER_RUNNER or TEST_EXPECTED_ERRORS)),
    False,
    description="Skip cases intentionally causing conversion errors, etc.")
TEST_EXPECTED_ERRORS = system.getenv_bool(
    "TEST_EXPECTED_ERRORS", (not SKIP_EXPECTED_ERRORS),
    description="Alias for not[-]SKIP_EXPECTED_ERRORS--deprecated")
debug.assertion(debug.xor(TEST_EXPECTED_ERRORS, SKIP_EXPECTED_ERRORS))
#
TEST_TBD_TESTS = system.getenv_bool(
    "TEST_TBD_TESTS", False,
    description="Run tests to be designed--deprecated alias for not[-]SKIP_TBD_TESTS")
SKIP_TBD_REASON="Ignoring test to be designed"
SKIP_TBD_TESTS = system.getenv_bool(
    # Note: Enabled under runner by default (unlike SKIP_EXPECTED_ERRORS, etc. above).
    # This works around time out issue with test_text_categorizer.py.
    ## TODO2: not TEST_TBD_TESTS (i.e., strict begative alias)
    "SKIP_TBD_TESTS", (UNDER_RUNNER or not TEST_TBD_TESTS),
    description=SKIP_TBD_REASON)
debug.assertion(debug.xor(TEST_TBD_TESTS, SKIP_TBD_TESTS))
#
SKIP_VERBOSE_TESTS = system.getenv_bool(
    "SKIP_VERBOSE_TESTS", False,
    # Note: added for adhoc testing with reduced trace level to avoid those that increase it intentionally
    description="Skip tests that generate a lot of output (e.g., due to patched trace level)")
SKIP_VERBOSE_REASON="Ignoring tests generating verbose output to stdout or stderr"

# Globals
mezcla_root_dir = None

#-------------------------------------------------------------------------------

def fix_indent(code):
    """Make sure CODE indented proper if it is a string;
    however, list input is returned as is.
    Note: this accounts for code defined with indented triple-quoted strings
    
    >>> fix_indent('''
    ...            print("ok")
    ...            ''')
    '\\nprint("ok")\\n'
    """
    result = code
    ## OLD:
    ## if isinstance(result, str) and my_re.search(r"^\n( +)", result):
    ##     indentation = my_re.group(1)
    ##     result = my_re.sub(fr"^{indentation}", "", result, flags=my_re.MULTILINE)
    
    ## NOTE: Switched to using textwrap.dedent as it natively handles
    ## dedenting triple-quoted strings more robustly than the custom regex.
    if isinstance(result, str):
        result = textwrap.dedent(result)
    debug.trace(8, f"fix_indent({code!r}) => {result!r}")
    return result
#
# EX: fix_indent("\n    pass\n") => "\npass\n"
# EX: fix_indent("\n    if True:\n        pass\n") => "\nif True:\n    pass\n"


def get_mezcla_root_dir():
    """Get the base directory for the mezcla distribution"""
    test_dir = gh.dir_path(__file__)
    root_dir = system.real_path(gh.form_path(test_dir, "..", ".."))
    debug.assertion(system.file_exists(gh.form_path(root_dir, "LICENSE.txt")))
    debug.trace(5, f"get_mezcla_root_dir() => {root_dir!r}")
    return root_dir      


def normalize_text(text):
    """Trim excess whitespace and convert punctuation to <PUNCT>"""
    # EX: normalize_text("   h  e y?! ") => "h e y<PUNCT>"
    result = text.strip()
    result = my_re.sub(r"\s+", " ", result)
    result = my_re.sub(r"[^\w\s]+", "<PUNCT>", result)
    debug.trace(4, f"normalize_text({text}) => {result}")
    return result

#-------------------------------------------------------------------------------

mezcla_root_dir = get_mezcla_root_dir()

#-------------------------------------------------------------------------------

if __name__ == "__main__":
    debug.trace_current_context()
    system.print_stderr(f"Warning: {__file__} is not intended to be run standalone\n")

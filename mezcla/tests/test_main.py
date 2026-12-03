#! /usr/bin/env python3
#
# Test(s) for ../main.py
#
# Notes:
# - This can be run as follows:
#   $ PYTHONPATH=".:$PYTHONPATH" python ./mezcla/tests/test_main.py
# - For tips on pytest monkeypatch, see
#   https://stackoverflow.com/questions/38723140/i-want-to-use-stdin-in-a-pytest-test
#

"""Unit tests for main module"""

# Standard packages
from argparse import ArgumentParser
import io
import re
import sys
from unittest.mock import Mock

# Installed packages
import pytest

# Local packages
from mezcla import debug
from mezcla import system
from mezcla import tpo_common as tpo
from mezcla.unittest_wrapper import TestWrapper, invoke_tests
## OLD: from mezcla.unittest_wrapper import trap_exception
import mezcla.tests.common_module as cm

# Note: Two references are used for the module to be tested:
#    THE_MODULE:            global module object
import mezcla.main as THE_MODULE

class MyArgumentParser(ArgumentParser):
    """Version of ArgumentParser that doesn't exit upon failure"""

    def __init__(self, *args, **kwargs):
        """Constructor (relegating all to parent)"""
        super().__init__(*args, **kwargs)

    def exit(self, status=0, message=None):
        """Version of exit that doesn't really exit"""
        if message:
            self._print_message(message, sys.stderr)


class TestMain(TestWrapper):
    """Class for testcase definition"""
    script_module = TestWrapper.derive_tested_module_name(__file__)
    ## HACK: globals for use in embedded classes (TODO: move into Test class below)
    input_processed = None
    main_step_invoked = None
    process_line_count = -1

    def test_script_options(self):
        """Makes sure script option specifications are parsed OK"""
        debug.trace(4, f"in test_script_options(); self={self}")
        class Test(THE_MODULE.Main):
            """"Dummy test class"""
            argument_parser = MyArgumentParser
            ## TODO: rename as TestMain?; drop MyArgumentParser?

        # note: verbose-mode and file-path used as main supplies --verbose and filename
        FULL_NAME_OPT = "full-name"
        FULL_NAME_UNDER = FULL_NAME_OPT.replace("-", "_")
        VERBOSE_OPT = "verbose-mode"
        VERBOSE_UNDER = VERBOSE_OPT.replace("-", "_")
        FILE_PATH_OPT = "file-path"
        FILE_PATH_UNDER = FILE_PATH_OPT.replace("-", "_")
        JOHN_DOE = "John Doe"
        MY_FILE = "my-file.txt"
        # note: format is ("option", "description", "default"), or just "option"
        app = Test(text_options=[(FULL_NAME_OPT, "Full name", JOHN_DOE)],
                   boolean_options=[(VERBOSE_OPT, "testing verbose option", True)],
                   positional_options=[(FILE_PATH_OPT, "Path for input")],
                   runtime_args=[f"--{VERBOSE_OPT}", MY_FILE],
                   )
        #
        debug.trace_expr(5, app.parsed_args)
        # note: underscores used in argparse hash keys
        self.do_assert(app.parsed_args.get(FULL_NAME_UNDER) == JOHN_DOE)
        self.do_assert(not app.parsed_args.get(FULL_NAME_OPT))
        self.do_assert(app.parsed_args.get(VERBOSE_UNDER))
        self.do_assert(not app.parsed_args.get(VERBOSE_OPT))
        # note: dashes retained in positional args
        self.do_assert(not app.parsed_args.get(FILE_PATH_UNDER))
        self.do_assert(app.parsed_args.get(FILE_PATH_OPT) == MY_FILE)
        #
        # note: dashes converted to underscores by argparse wrappers
        self.do_assert(app.get_parsed_option(FULL_NAME_UNDER, allow_under=True)
                       == JOHN_DOE)
        self.do_assert(app.get_parsed_option(FULL_NAME_OPT) == JOHN_DOE)
        self.do_assert(app.get_parsed_option(VERBOSE_UNDER, allow_under=True))
        self.do_assert(app.get_parsed_option(VERBOSE_OPT))
        self.do_assert(app.get_parsed_argument(FILE_PATH_UNDER, allow_under=True)
                       == MY_FILE)
        self.do_assert(app.get_parsed_argument(FILE_PATH_OPT) == MY_FILE)
        debug.trace(5, "out test_script_options")

    @pytest.mark.skipif(cm.SKIP_EXPECTED_ERRORS, reason=cm.SKIP_EXPECTED_REASON)
    def test_script_without_input(self):
        """Makes sure script class without input doesn't process input and that
        the main step gets invoked"""
        debug.trace(4, f"in test_script_without_input(); self={self}")

        ## OLD
        ## # This avoids flaky stderr due to other tests
        ## tpo.restore_stderr()

        # Create scriptlet checking for input and processing main step
        # TODO: rework with external script as argparse exits upon failure
        class Test(THE_MODULE.Main):
            """"Dummy test class"""
            argument_parser = MyArgumentParser

            def setup(self):
                """Post-argument parsing processing: just displays context"""
                tpo.debug_format("in Test.setup(): self={s}", 5, s=self)
                TestMain.process_line_count = 0
                tpo.trace_current_context(label="Test.setup", 
                                          level=tpo.QUITE_DETAILED)
                tpo.trace_object(self, tpo.QUITE_DETAILED, "Test instance")
            #
            def process_line(self, line):
                """Dummy input processing"""
                tpo.debug_format("in Test.process_line({l}): self={s}", 5,
                                 l=line, s=self)
                TestMain.input_processed = True
                TestMain.process_line_count += 1

            #
            def run_main_step(self):
                """Dummy main step"""
                tpo.debug_format("in Test.run_main_step()): self={s}", 5,
                                 s=self)
                TestMain.main_step_invoked = True

        # Test scriptlet with test script as input w/ and w/o input enabled
        debug.trace(6, "app1")
        TestMain.input_processed = None
        ## TEST: MAIN_SCRIPT = "main.py"         # TOOD3: derive from __file__
        MAIN_SCRIPT = __file__
        app1 = Test(skip_input=False, manual_input=False, runtime_args=[__file__], program=MAIN_SCRIPT)          # avoids pytest if invoked via it
        try:
            app1.run()
        except:
            tpo.print_stderr("Exception during app1.run: {exc}",
                             exc=tpo.to_string(sys.exc_info()))
        self.do_assert(TestMain.input_processed)
        #
        TestMain.input_processed = None
        debug.trace(6, "app2")
        ## NOTE: This produces an extraneous error, but the test class still executes:
        ##   test_main.py: error: unrecognized arguments: tests/test_main.py
        ## Run via `SKIP_EXPECTED_ERRORS=1 test-python-script main.py` To ignore temporarily.
        ## BAD:
        app2 = Test(skip_input=True, manual_input=True, runtime_args=[__file__], program=MAIN_SCRIPT)          # avoids pytest if invoked via it
        ## TODO2: app3 = Test(skip_input=True, manual_input=True, runtime_args=["-", "<", __file__], program=MAIN_SCRIPT)        # avoids pytest if invoked via it
        try:
            app2.run()
        except:
            tpo.print_stderr("Exception during app2.run: {exc}",
                             exc=tpo.to_string(sys.exc_info()))
        self.do_assert(not TestMain.input_processed)

        # Test scriptlet w/ input disabled and without arguments
        # note: auto_help disabled so that no arguments needed
        TestMain.main_step_invoked = None
        debug.trace(6, "app3")
        app3 = Test(skip_input=True, manual_input=True, auto_help=False, runtime_args=[])
        try:
            app3.run()
        except:
            tpo.print_stderr("Exception during app3.run: {exc}",
                             exc=tpo.to_string(sys.exc_info()))
        self.do_assert(not TestMain.input_processed)
        self.do_assert(TestMain.main_step_invoked)
        
        ## TODO2: Test scriptlet w/ all input disabled
        ## # note: auto_help disabled so that no arguments needed
        ## debug.trace(6, "app4")
        ## app4 = Test(skip_input=True, manual_input=True, auto_help=False, runtime_args=[])
        ## ...
        debug.trace(5, "out test_script_without_input")

    @pytest.mark.skipif(cm.SKIP_EXPECTED_ERRORS, reason=cm.SKIP_EXPECTED_REASON)
    def test_perl_arg(self):
        """Make sure perl-style arg can be parsed"""
        # TODO: create generic app-creation helper
        debug.trace(4, f"in test_perl_arg(); self={self}")
        class Test(THE_MODULE.Main):
            """"Dummy test class"""
            argument_parser = MyArgumentParser

        # Test with and without Perl support
        app = Test(boolean_options=[("fubar", "testing fubar option")],
                   runtime_args=["-fubar"], perl_switch_parsing=True)
        debug.trace_expr(5, app.parsed_args)
        #
        self.do_assert(system.to_bool(app.parsed_args.get("fubar")))
        #
        app = Test(boolean_options=[("fubar", "testing fubar option")],
                   runtime_args=["-fubar"], perl_switch_parsing=False)
        debug.trace_expr(5, app.parsed_args)
        # NOTE: this ensures that is None and not 0
        self.do_assert(app.parsed_args.get("fubar") is None)
        debug.trace(5, "out test_perl_arg")


class TestMain2:
    """Another class for testcase definition
    Note: Needed to avoid error with pytest due to inheritance with unittest.TestCase via TestWrapper (e.g., capsys)"""
    ## TODO3: rework using self.capsys via TestWrapper

    def test_input_modes(self, capsys, monkeypatch):
        """Make sure input processed OK with respect to line/para/file mode"""
        debug.trace(4, f"in test_input_modes({capsys}); self={self}")
        contents = "1\n\n2\n\n\n3\n\n\n\n4\n\n\n\n"
        num_lines = len(contents.split("\n"))
        pre_captured = capsys.readouterr()
        # line input
        monkeypatch.setattr('sys.stdin', io.StringIO(contents))
        main = THE_MODULE.Main(skip_args=True, auto_help=False)
        main.run()
        captured = capsys.readouterr()
        ## TODO: assert(TestMain.process_line_count == num_lines)
        assert(num_lines == len(captured.out.split("\n")))
        debug.trace_expr(5, main, num_lines)
        # paragraph input
        monkeypatch.setattr('sys.stdin', io.StringIO(contents))
        main = THE_MODULE.Main(paragraph_mode=True, skip_args=True, auto_help=False)
        main.run()
        captured = capsys.readouterr()
        ## TODO: assert(TestMain.process_line_count == 4)
        assert(num_lines == len(captured.out.split("\n")))
        debug.trace_expr(5, main, num_lines)
        # file input
        monkeypatch.setattr('sys.stdin', io.StringIO(contents))
        main = THE_MODULE.Main(file_input_mode=True, skip_args=True, auto_help=False)
        main.run()
        captured = capsys.readouterr()
        ## TODO: assert(TestMain.process_line_count == 1)
        assert(num_lines == len(captured.out.split("\n")))
        debug.trace_expr(5, main, num_lines, pre_captured)
        debug.trace(5, "out test_input_modes")

    def test_missing_newline(self, capsys, monkeypatch):
        """Make sure file with missing newline at end processed OK"""
        debug.trace(4, f"in test_missing_newline({capsys}); self={self}")
        contents = "1\n2\n3"
        num_lines = len(contents.split("\n"))
        _pre_captured = capsys.readouterr()
        monkeypatch.setattr('sys.stdin', io.StringIO(contents))
        main = THE_MODULE.Main(skip_args=True, auto_help=False)
        main.run()
        captured = capsys.readouterr()
        # note: 1 extra line ('') and 1 extra character (final newline)
        assert((1 + num_lines) == len(captured.out.split("\n")))
        assert((1 + len(contents)) == len(captured.out))
        ## TODO: self.do_assert(TestMain.process_line_count == 3)
        debug.trace_expr(5, main, num_lines)
        debug.trace(5, "out test_missing_newline")

    def test_has_parsed_option_hack(self):
        """Make sure (temporarily hacked) has_parsed_option differs from has_parsed_option_old"""
        debug.trace(4, f"in test_has_parsed_option_hack(); self={self}")
        ok_arg = "ok"
        missing_arg = "missing"
        main = THE_MODULE.Main(skip_args=True, auto_help=False)
        main.parsed_args = {ok_arg: True}
        assert(main.has_parsed_option_old(ok_arg) == main.has_parsed_option(ok_arg))
        assert(main.has_parsed_option_old(missing_arg) != main.has_parsed_option(missing_arg))
        debug.trace(5, "out test_has_parsed_option_hack")

    @pytest.mark.parametrize("allow_under", [None, False, True])
    def test_get_option_name(self, monkeypatch, allow_under):
        """Normalize dashes and check underscore diagnostics unless explicitly allowed."""
        debug.trace(4, f"in test_get_option_name({allow_under=}); self={self}")
        assertion = Mock()
        monkeypatch.setattr(THE_MODULE.debug, "assertion", assertion)
        main = THE_MODULE.Main(skip_args=True, auto_help=False)
        assertion.reset_mock()

        assert main.get_option_name("many-dashed-options", allow_under) == "many_dashed_options"
        assert main.get_option_name("already_under-scored", allow_under) == "already_under_scored"
        if allow_under:
            assertion.assert_not_called()
        else:
            ## OLD:
            ## assert assertion.call_args_list == [
            ##     ((True, "Use dashes not underscores in many-dashed-options"),),
            ##     ((False, "Use dashes not underscores in already_under-scored"),),
            ## ]
            assert assertion.call_count == 2
            valid_args = assertion.call_args_list[0].args
            invalid_args = assertion.call_args_list[1].args
            assert valid_args[0] is True
            assert invalid_args[0] is False
            assert re.search(r"Use dashes.*in many-dashed-options", valid_args[1])
            assert re.search(r"Use dashes.*in already_under-scored", invalid_args[1])

    def test_option_name_warning(self, capsys):
        """Underscore warnings identify the offending label."""
        debug.trace(4, f"in test_option_name_warning(); self={self}")
        main = THE_MODULE.Main(skip_args=True, auto_help=False)
        capsys.readouterr()
        assert main.get_option_name("bad_label") == "bad_label"
        ## OLD: assert "Use dashes not underscores in bad_label" in capsys.readouterr().err
        assert re.search(r"Use dashes.*in bad_label", capsys.readouterr().err)
        assert main.get_option_name("bad_label", allow_under=True) == "bad_label"
        ## OLD: assert "Use dashes not underscores" not in capsys.readouterr().err
        assert not re.search(r"Use dashes.*in bad_label", capsys.readouterr().err)

    def test_option_conversions(self):
        """Convert option specifications and environment-style values."""
        debug.trace(4, f"in test_option_conversions(); self={self}")
        main = THE_MODULE.Main(
            skip_args=True, auto_help=False,
            boolean_options=["enabled"], int_options=[("count", "Count")],
            float_options=["ratio"], text_options=["name"],
            positional_options=[("input-file", "Input")])
        assert main.get_arguments(just_positional=True) == ["input-file"]
        assert set(main.get_arguments(just_optional=True)) == {
            "enabled", "verbose", "count", "ratio", "name"}
        assert main.convert_option("name", "default") == ("--name", "", "default", None)
        assert main.convert_option(("count", "Count", 3)) == ("--count", "Count", 3, None)
        assert main.convert_argument(("input-file", "Input", [], "+")) == (
            "input-file", "Input", [], "+")
        assert main.convert_option_value("enabled", "off") is False
        assert main.convert_option_value("count", "12") == 12
        assert main.convert_option_value("ratio", "1.5") == 1.5
        assert main.convert_option_value("name", "12") == "12"
        with pytest.raises(ValueError):
            main.convert_option_value("count", "not-a-number")

    def test_option_lookup(self, monkeypatch):
        """Resolve parsed and environment defaults without losing false values."""
        debug.trace(4, f"in test_option_lookup(); self={self}")
        monkeypatch.setattr(THE_MODULE, "ENV_OPTION_PREFIX", "TEST_MAIN")
        monkeypatch.setenv("TEST_MAIN_COUNT", "12")
        main = THE_MODULE.Main(
            skip_args=True, auto_help=False, int_options=["count"],
            positional_options=["input-file"])
        main.parsed_args = {"enabled": False, "count": None, "input-file": "data.txt"}
        assert main.has_parsed_option_old("enabled") is True
        assert main.has_parsed_option_old("missing") is False
        assert main.has_parsed_option("enabled") is False
        assert main.get_parsed_option("count") == 12
        assert main.get_parsed_option("count", default=3) == 3
        assert main.get_parsed_argument("input_file", allow_under=True) == "data.txt"
        assert main.get_parsed_option("missing", default="fallback") == "fallback"

    @pytest.mark.skipif(cm.SKIP_EXPECTED_ERRORS, reason=cm.SKIP_EXPECTED_REASON)
    def test_bad_option_lookup(self):
        """Test option lookup with invalid values"""
        debug.trace(4, f"in test_bad_option_lookup(); self={self}")
        ## BAD: main = THE_MODULE.Main(int_options=["count"])
        main = THE_MODULE.Main(skip_args=True, auto_help=False, int_options=["count"])
        main.parsed_args = {}
        assert main.get_parsed_option("count", default=4) == 4

    def test_read_entire_input(self, monkeypatch):
        """Read all input, including a final newline, from the initialized stream."""
        debug.trace(4, f"in test_read_entire_input(); self={self}")
        monkeypatch.setattr(sys, "stdin", io.StringIO("one\ntwo\n"))
        main = THE_MODULE.Main(skip_args=True, auto_help=False)
        assert main.read_entire_input() == "one\ntwo\n"

    def test_base_processing_hooks(self, capsys):
        """The base processing hooks identify missing specializations."""
        debug.trace(4, f"in test_base_processing_hooks(); self={self}")
        main = THE_MODULE.Main(skip_args=True, auto_help=False)
        main.setup()
        main.process_line("first")
        main.process_line("second")
        main.run_main_step()
        main.wrap_up()
        captured = capsys.readouterr()
        assert captured.out == "first\nsecond\n"
        ## OLD:
        ## assert captured.err.count("need to specialize process_line") == 1
        ## assert "specialize run_main_step" in captured.err
        assert len(re.findall(r"(?i)warning:.*process_line", captured.err)) == 1
        assert re.search(r"(?i)error:.*run_main_step", captured.err)

    @pytest.mark.parametrize("manual_input", [False, True])
    def test_run_lifecycle(self, monkeypatch, manual_input):
        """Run the appropriate processing path between setup and cleanup."""
        debug.trace(4, f"in test_run_lifecycle({manual_input=}); self={self}")
        main = THE_MODULE.Main(skip_args=True, auto_help=False, manual_input=manual_input)
        hooks = Mock()
        for name in ("setup", "init_input", "run_main_step", "process_input",
                     "wrap_up", "clean_up"):
            monkeypatch.setattr(main, name, getattr(hooks, name))
        main.run()
        assert [call[0] for call in hooks.mock_calls] == [
            "setup", "init_input", "run_main_step" if manual_input else "process_input",
            "wrap_up", "clean_up"]

    def test_cleanup(self, monkeypatch):
        """Cleanup targets the configured temporary paths, without deleting files."""
        debug.trace(4, f"in test_cleanup(); self={self}")
        main = THE_MODULE.Main(skip_args=True, auto_help=False)
        main.temp_base = "/example/main-base"
        main.temp_file = "/example/main-file"
        run = Mock()
        monkeypatch.setattr(THE_MODULE, "KEEP_TEMP_FILES", False)
        monkeypatch.setattr(THE_MODULE.gh, "run", run)
        main.clean_up()
        assert run.call_args_list[-2:] == [
            (("rm -vf {file}*",), {"file": "/example/main-base"}),
            (("rm -vf {file}*",), {"file": "/example/main-file"}),
        ]
        run.reset_mock()
        monkeypatch.setattr(THE_MODULE, "KEEP_TEMP_FILES", True)
        main.clean_up()
        run.assert_not_called()

    def test_main_entry_point(self, monkeypatch, capsys):
        """The standalone entry point creates and runs a manual-input app."""
        debug.trace(4, f"in test_main_entry_point(); self={self}")
        monkeypatch.setattr(THE_MODULE.Main, "init_input", Mock())
        monkeypatch.setattr(THE_MODULE.Main, "clean_up", Mock())
        monkeypatch.setattr(sys, "argv", ["main.py", "-"])
        THE_MODULE.main()
        ## OLD: assert "No-op main step" in capsys.readouterr().out
        assert re.search(r"No.op.*main.step", capsys.readouterr().out)

#------------------------------------------------------------------------

if __name__ == '__main__':
    debug.trace_current_context()
    invoke_tests(__file__)

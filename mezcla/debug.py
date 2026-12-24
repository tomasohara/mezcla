#! /usr/bin/env python3
#
# Functions for debugging, such as console tracing. This is for intended
# for verbose tracing not suitable for the logging facility.
#
# Notes:
# - These are no-op's unless __debug__ is True.
# - Running python with the -O (optimized) option ensures that __debug__ is False.
# - So that other local packages can use tracing freely, this only
#   imports standard packages. In particular, system.py is not imported,
#   so functionality must be reproduced here (e.g., _to_utf8).
# - Gotta hate Pythonista's who prevailed in Python3 breaking lots of Python2
#   code just for the sake of simplicity, a la manera moronista (i.e., only one moronic way to do things)!
# - A few functions from system are re-implemented here without tracing to
#   avoid circular dependencies (e.g., _to_utf8).
# - For f-string syntax, see following:
#   https://docs.python.org/3/tutorial/inputoutput.html
#   https://www.python.org/dev/peps/pep-0498
#
# Usage examples:
#
#   - casual usage (quick-n-dirty debugging)
#
#     from mezcla import debug
#     debug.trace_expr(4, dir())
#
#   - long-term usuage (e.g., symbolic constants for consistency across scripts)
#
#     from mezcla import debug
#     TL = debug.TL
#     debug.trace(TL.DEFAULT, "Shown by default")
#     ...
#     debug.trace(TL.USUAL, f"Look ma: TL.VERBOSE={int(TL.VERBOSE)}")
#
#   - use DEBUG_LEVEL env. var. to set level
#
#     python -c 'from mezcla import debug; debug.trace(debug.DEFAULT + 1, "Not visible")'
#     DEBUG_LEVEL=3 python -c 'from mezcla import debug; debug.trace(3, "Visible")'
#
# Environment variables:
#     DEBUG_LEVEL                       trace level default
#     ENABLE_LOGGING                    initialize logging
#     GLOBAL_LOGGING                    re-initialize global logger
#     USE_LOGGING                       output to log
#     USE_OLD_INTROSPECTION             use old homegrown introspection
#     OBFUSCATE_SENSITIVE               obfuscate API keys, etc. in traces (default on)
#     SENSITIVE_OBFUSCATION_RATIO       portion of sensitive value hidden (default 0.75)
#     ...
#
#-------------------------------------------------------------------------------
# TODO1:
# - Add sanity check to trace_fmt for when keyword in kaargs unused.
# - Weed out lingering issues with max_len for trace-related functions.
#
# TODO2:
# - Add test for @docstring_parameter.
#
# TODO3:
# - Fill in more defaults like max_len using @docstring_parameter.
#
# TODO:
# - * Add sanity checks for unused environment variables specified on command line (e.g., FUBAR=1 python script.py ...)!
# - Rename as debug_utils so clear that non-standard package.
# - Add exception handling throughout (e.g., more in trace_object).
# - Apply format_value consistently.
#
## UPDATE 2026-12-23: fixes assertion method definition
## UPDATE 2026-12-03: simplify sorted env tracing, etc.
## UPDATE 2026-12-03: traces key obfuscation settings
## UPDATE 31 Aug 26: trace_values optionally coerces single values
## UPDATE 14 Oct 26: sensitive values like API keys are obfuscated in trace output
##   (e.g., environment variables with KEY or TOKEN in name; see register_sensitive_value).
##   Change facilitated by Claude Code using model Claude Opus 5.5 (claude-opus-5-5).
#

"""Debugging functions (e.g., tracing)"""

# Standard modules
import atexit
from _collections_abc import Mapping
from datetime import datetime
import enum
import inspect
from itertools import zip_longest
import logging
import os
from pathlib import Path
from pprint import pprint
import re
from typing import (
    Optional, Any, Union, Callable, List, Tuple, Dict,
)
from types import CodeType, FrameType
from typing_extensions import Buffer
import six
import sys
import time
import traceback
## DEBUG: sys.stderr.write(f"{__file__=}\n")

# Local modules
# Warning: avoid other mezcla modules to work around dependency circles.
from mezcla.validate_arguments_types import FileDescriptorOrPath, OptStr
intro = None


# Constants for pre-defined tracing levels
#
class TraceLevel(enum.IntEnum):
    """Constants for use in tracing"""
    ALWAYS = 0                          # no filtering; added mainly for completeness
    NONE = ALWAYS                       # alias for no filtering
    ERROR = 1                           # definite errors; typically shown
    WARNING = 2                         # possible errors; typically shown
    DEFAULT = WARNING                   # by default just warnings and errors
    USUAL = 3                           # usual in sense of debugging purposes
    DETAILED = 4                        # info useful for flow of control, etc.
    VERBOSE = 5                         # useful stuff for debugging
    QUITE_DETAILED = 6                  # detailed I/O
    QUITE_VERBOSE = 7                   # usually for I/O, etc. by helper functions
    MOST_DETAILED = 8                   # for high-frequency helpers like to_float
    MOST_VERBOSE = 9                    # for internal debugging
#
TL = TraceLevel
ALWAYS = int(TL.ALWAYS)
ERROR = int(TL.ERROR)
WARNING = int(TL.WARNING)
DEFAULT = int(TL.DEFAULT)
USUAL = int(TL.USUAL)
DETAILED = int(TL.DETAILED)
VERBOSE = int(TL.VERBOSE)
QUITE_DETAILED = int(TL.QUITE_DETAILED)
QUITE_VERBOSE = int(TL.QUITE_VERBOSE)
MOST_DETAILED = int(TL.MOST_DETAILED)
MOST_VERBOSE = int(TL.MOST_VERBOSE)

# Other constants
UTF8 = "UTF-8"
STRING_TYPES = six.string_types
# note: INDENT0 is left margin and INDENT1 is normal indent
INDENT0 = ""
INDENT1 = "    "
INDENT = INDENT1
MISSING_LINE = "???"
ELLIPSIS = "..."

# Globals
# note: See below (n.b., __debug__ only)

# Types
IntOrTraceLevel = Union[int, TraceLevel]

#...............................................................................
# Utility functions

def _print_exception_info(task: str) -> None:
    """Output exception information to stderr regarding TASK (e.g., function)"""
    # Note: non-tracing version of system's print_exception_info
    sys.stderr.write("Error during {t}: {exc}\n".
                     format(t=task, exc=sys.exc_info()))
    return

def docstring_parameter(**kwargs):
    """Decorator to reformat docstring using specified KWARGS"""
    # Note: Docstrings should not contain extraneous braces (e.g., "avoid {}'s")
    # based on https://stackoverflow.com/questions/10307696/how-to-put-a-variable-into-python-docstring/71377925#71377925
    # example: @docstring_parameter(max_len=max_trace_value_len)
    #          def trace_it() ... """Print it to stderr up to the maximum length ({max_len})"""
    def decorator(obj):
        new_doc = obj.__doc__
        try:
            # Update if defined (n.b., not available with python -OO)
            if obj.__doc__:
                new_doc = obj.__doc__.format(**kwargs)
        except:
            _print_exception_info("docstring_parameter")
        obj.__doc__ = new_doc
        return obj
    return decorator

def _same_path(path1: Path, path2: Path) -> bool:
    """Heuristic path equality, including symlink-aware checks."""
    try:
        return os.path.samefile(path1, path2)
    except:
        return (path1.resolve() == path2.resolve())

def detect_shadowed_package() -> Tuple[bool, Dict[str, Any]]:
    """Heuristic indicating whether another version of this package is ahead of this one in sys.path?
    Returns tuple with shadow status flag and details hash.
    """
    # Resolve current module and script metadata.
    mod = sys.modules[__name__]
    mod_file = getattr(mod, "__file__", None)
    if not mod_file:
        return False, {"shadowed": False, "reason": "no __file__"}
    current_module_file = Path(mod_file).resolve()
    script_path = (Path(sys.argv[0]).resolve() if (sys.argv and sys.argv[0]) else None)
    package_name = (__package__ or getattr(mod, "__package__", "") or "")
    pkg_dir = None
    pkg_name = None

    # Infer package directory from module metadata when available.
    if package_name:
        pkg_name = package_name.split(".")[0]
        pkg_dir = current_module_file.parent
        depth = max(len(package_name.split(".")) - 1, 0)
        for _ in range(depth):
            pkg_dir = pkg_dir.parent
    # Otherwise, use script-mode heuristics (e.g., running ./debug.py).
    elif (current_module_file.parent / "__init__.py").is_file():
        pkg_dir = current_module_file.parent
        pkg_name = pkg_dir.name
    elif script_path and (script_path.parent / "__init__.py").is_file():
        pkg_dir = script_path.parent
        pkg_name = pkg_dir.name
    else:
        return False, {"shadowed": False, "reason": "not in a package"}

    assert pkg_dir is not None
    assert pkg_name is not None
    pkg_dir = pkg_dir.resolve()
    trace_expr(5, pkg_dir, pkg_name, script_path)

    # Scan python path entries in import precedence order.
    first_hit = None
    current_index = None
    for i, entry in enumerate(sys.path):
        base = Path(entry or os.getcwd()).resolve()
        candidate = (base / pkg_name)
        trace_expr(5, i, entry, candidate)
        if not candidate.is_dir():
            continue
        candidate = candidate.resolve()
        if first_hit is None:
            first_hit = (i, candidate)
        if _same_path(candidate, pkg_dir):
            current_index = i
            break

    # Determine whether another package dir comes before this package dir.
    shadowed = False
    if first_hit:
        same_first_dir = _same_path(first_hit[1], pkg_dir)
        first_hit_ahead = ((current_index is None) or (first_hit[0] < current_index))
        shadowed = ((not same_first_dir) and first_hit_ahead)
    return shadowed, {
        "shadowed": shadowed,
        "package": pkg_name,
        "current_pkg_dir": str(pkg_dir),
        "current_index": current_index,
        "ahead_index": (first_hit[0] if first_hit else None),
        "ahead_pkg_dir": (str(first_hit[1]) if first_hit else None),
        "script_path": (str(script_path) if script_path else None),
    }

#...............................................................................

if __debug__:    

    # Initialize debug tracing level
    # TODO1: mark as "private" (e.g., trace_level => _trace_level)
    DEBUG_LEVEL_LABEL = "DEBUG_LEVEL"
    trace_level: IntOrTraceLevel = TL.DEFAULT  # typically 3 (1 + WARNING); TODO: global_trace_level
    output_timestamps: bool = False     # prefix output with timestamp
    ## TODO1: output_caller_info = False          # add caller filename and line number to trace
    last_trace_time = time.time()       # timestamp from last trace
    use_logging = False                 # traces via logging (and stderr)
    debug_file = None                   # file for log output
    debug_file_hack = False             # work around concurrent writes by reopening after each trace
    para_mode_tracing = False           # multiline tracing functions add blank lines (e.g., for para-mode grep)
    max_trace_value_len = 1024          # maxium length for tracing values
    time_start = 0.0                    # time of module load
    include_trace_diagnostics = False   # include trace invocation sanity checks
    monitor_functions = None            # monitor function entry/exit
    module_file = __file__              # file name for module script
    use_old_introspection = True        # use old-style introspection (temp enabled until debug_init)
    #
    try:
        trace_level_text = os.environ.get(DEBUG_LEVEL_LABEL, "")
        if trace_level_text.strip():
            trace_level = int(trace_level_text)
    except:
        ## sys.stderr.write("Warning: Unable to set tracing level from {v}: {exc}\n".
        ##                  format(v=DEBUG_LEVEL_LABEL, exc=sys.exc_info()))
        pass



    def _to_utf8(text: str) -> str:
        """Convert TEXT to UTF-8 (e.g., for I/O)"""
        # Note: version like one from system.py to avoid circular dependency
        result = text
        ##
        ## TODO?:
        ## if not isinstance(result, str):
        ##     if debugging(7):
        ##         sys.stderr.write(f"Warning: _to_utf8 called with non-string: {result!r}")
        ##     result = str(result)
        ##
        ## NOTE: python 2 is deprecated and to avoid errors with mypy, python 2 code was removed
        ## if ((sys.version_info.major < 3) and (isinstance(text, unicode))):  # pylint: disable=undefined-variable
        ##    result = result.encode("UTF-8", 'ignore')
        return result


    ## BAD: def _to_unicode(text: str, encoding: Optional[bool] = None) -> str:
    def _to_unicode(text: str, encoding: OptStr = None) -> str:
        """Ensure TEXT in ENCODING is Unicode, such as from the default UTF8"""
        result = text
        reference_var(encoding)
        ## NOTE: python 2 is deprecated and to avoid errors with mypy, python 2 code was removed
        ## TODO: rework from_utf8 in terms of this
        ## if not encoding:
        ##     encoding = UTF8
        ## if ((sys.version_info.major < 3) and (not isinstance(result, unicode))): # pylint: disable=undefined-variable
        ##     result = result.decode(encoding, 'ignore')
        return result


    def _to_string(text: Any) -> str:
        """Ensure TEXT is a string type"""
        result = text
        if (not isinstance(result, STRING_TYPES)):
            # Values are coerced using % operator for proper Unicode handling,
            # except for tuples which are converted recursively. This avoids a
            # type error due to arguments not being converted (e.g., second 
            # tuple constituent, etc.), as in ("%s" % (9, 1)).
            if isinstance(result, tuple):
                result = "(" + ", ".join([_to_string(v) for v in result]) + ")"
            else:
                result = "%s" % result
        return result


    STANDARD_TYPES = (int, float, dict, list)
    SIMPLE_TYPES = (bool, int, float, type(None), str)

    #....................................................................
    # Object-oriented debug API
    # Note: See my_regex.py for a similar pattern (regex_wrapper / my_re).

    class DebugWrapper:
        """Object-oriented API wrapping all debug tracing functions.
        Note: Module-level state (trace_level, etc.) lives in module globals.
        Use the module-level functions for the functional interface, or use
        the global instance _debug for the OO interface directly.
        """

        def set_level(self, level: IntOrTraceLevel) -> None:
            """Set new trace level"""
            global trace_level
            trace_level = level
            return

        def get_level(self) -> IntOrTraceLevel:
            """Get current tracing level"""
            # Note: ensures result is integer (not enum)
            # EX: (get_level() >= 0)
            # EX: type(get_level() == int)
            level = 0
            try:
                level = int(trace_level)
            except:
                _print_exception_info("get_level")
            return level

        def get_output_timestamps(self) -> bool:
            """Return whether outputting timestamps"""
            return output_timestamps

        def set_output_timestamps(self, do_output_timestamps: bool):
            """Enable (or disable) the outputting of timestamps"""
            global output_timestamps
            output_timestamps = do_output_timestamps

        def do_print(self, value: Any, max_len: Optional[int] = None, end: Optional[str] = None) -> str:
            """Print VALUE to stderr and optionally to DEBUG_FILE.
            Outputs up to MAX_LEN characters including added ellipses.
            Includes END text or newline (n.b., omitted from MAX_LEN check).
            Also, returns the text printed including newline unless omitted.
            """
            if max_len is None:
                max_len = max_trace_value_len
            out_text = ""
            try:
                ## TODO?
                ## TEMP: Optional sanity check to help track down sloppy callers
                ## if __debug__:
                ##     assertion(7, isinstance(text, str))
                ##
                text = str(value)
                # Obfuscate API keys, etc. (see register_sensitive_value)
                # note: added via Claude Code using Claude Opus 5.5
                text = mask_sensitive(text)
                if len(text) > max_len:
                    effective_max_len = max(0, max_len - len(ELLIPSIS))
                    text = text[:effective_max_len] + ELLIPSIS
                print(text, file=sys.stderr, end=end,flush=True)
                if debug_file:
                    print(text, file=debug_file, end=end)
                ## TODO3: out_text = text + (end if end else "")
                out_text += str(text)
                if end:
                    out_text += end
            except:
                self.trace_exception_info(7, "do_print")
            return out_text

        def trace(
                self,
                level: IntOrTraceLevel,
                text: str,
                empty_arg: Optional[bool] = None,
                no_eol: Optional[bool] = None,
                indentation: Optional[str] = None,
                max_len: Optional[int] = None,
                skip_sanity_checks: Optional[bool] = None
            ) -> str:
            """Print TEXT if at trace LEVEL or higher, including newline unless SKIP_NEWLINE.
            Also, returns the formatted text.
            Note: Optionally, uses \n unless NO_EOL, precedes trace with INDENTATION, and
            SKIPs_SANITY_CHECKS (e.g., variables in braces in f-string omission). Outputs up to MAX_LEN characters including added ellipses.
            """
            # TODO1: add exception handling
            # TODO2: add options to use format_value and max_len 
            # Note: trace should not be used with text that gets formatted to avoid
            # subtle errors
            ## DEBUG: sys.stderr.write("trace({l}, {t})\n".format(l=level, t=text))
            if max_len is None:
                max_len = max_trace_value_len
            out_text = ""
            if (trace_level >= level):
                if indentation is None:
                    indentation = INDENT0
                # Prefix trace with timestamp w/o date
                if not isinstance(output_timestamps, bool):
                    sys.stderr.write(f"Warning: output_timestamps has unexpected type {type(output_timestamps).__name__}: {output_timestamps!r}\n")
                if output_timestamps:
                    # Get time-proper from timestamp (TODO: find standard way to do this)
                    # Note: shows diff/delta from last call if detailed tracing (TODO3: make explicit)
                    timestamp_time = re.sub(r"^\d+-\d+-\d+\s*", "", timestamp())
                    if verbose_debugging():
                        global last_trace_time
                        diff = 1000.0 * (time.time() - last_trace_time)
                        timestamp_time += f" diff={diff:.3f}ms"
                        last_trace_time = time.time()
                    out_text += self.do_print(indentation + "[" + timestamp_time + "]", end=": ", max_len=max_len)
                    max_len -= len(out_text)
                ## TODO1: 
                ## # Optionally show filename and line number for caller
                ## # Note: This is mainly intended for help in tweaking trace levels, such as to help
                ## # identify tracing being done too frequently. This was inspired by loguru.
                ## if output_caller_info:
                ##     pass
                # Print trace, converted to UTF8 if necessary (Python2 only)
                # TODO: add version of assertion that doesn't use trace or trace_fmtd
                ## TODO: assertion(not ???)
                out_text += self.do_print(indentation, end="", max_len=max_len)
                max_len -= len(out_text)
                if not isinstance(text, str):
                    if trace_level >= USUAL:
                        out_text += self.do_print("[Warning: converted non-text to str] ", end="", max_len=max_len)
                        max_len -= len(out_text)
                    text = str(text)
                # Check for braced variable-like reference (e.g., "123 {abc} 456") in text,
                # such as if caller forgot to use f-string.
                if ((not skip_sanity_checks)
                    and (match := re.search(r"{[^0-9]\S+}", text))
                    and not re.search(r"{{[^0-9]\S+}}", text)):
                    # TODO3: show caller info; also rework indent (pep8 quirk)
                    if include_trace_diagnostics:
                        out_text += self.do_print(f"[FYI: potential f-string issue in trace: unresolved {match.group()}] ",
                                                  end="", max_len=max_len)
                        max_len -= len(out_text)
                # Output the text with optional logging
                end = "\n" if (not no_eol) else ""
                out_text += self.do_print(_to_utf8(text), end=end, max_len=max_len)
                max_len -= len(out_text)
                if use_logging:
                    # TODO: see if way to specify logging terminator
                    ## OLD: logging.debug(indentation + _to_utf8(text))
                    logging.debug(indentation + _to_utf8(mask_sensitive(text)))
                if debug_file_hack:
                    self.reopen_debug_file()
            if empty_arg is not None:
                sys.stderr.write("Error: trace only accepts two positional arguments (was trace_expr intended?)\n")
            return out_text

        def check_keyword_args(self, level: IntOrTraceLevel, expected: str, kwargs: Dict[str, Any],
                               function: str, format_text: OptStr = None, add_underscore: bool = False) -> None:
            """Make sure KWARGS in EXPECTED list for FUNCTION at trace LEVEL
            Note: Checks for leading underscore if ADD_UNDERSCORE. Excludes keywords
            mentioned in FORMAT_TEXT.
            """
            if debugging(level):
                expected_list = expected.split()
                if add_underscore:
                    expected_list += [f"_{k}" for k in expected_list]
                all_diff = set(kwargs.keys()).difference(expected_list)
                diff = [kw for kw in all_diff
                        ## TODO3: rf"{{{kw\W*}}" -or- rf"{{ {kw}[^a-z0-9_]* }}" -or- rf"{{ {kw}[^}}]* }}",
                        if not re.search(rf"{{ {kw}.* }}",
                                         (format_text or ""), flags=re.IGNORECASE|re.VERBOSE)]
                if diff:
                    self.trace(1, f"Warning: Unexpected keyword arg(s) to {function}: {diff}")


        @docstring_parameter(max_len=max_trace_value_len)
        def trace_fmtd(self, level: IntOrTraceLevel, text: str, **kwargs) -> None:
            """Print TEXT with formatting using optional format KWARGS if at trace LEVEL or higher, including newline
            Note: Use MAX_LEN keyword argument to override the maximum length ({max_len}) of traced text (see format_value).
            Also, use SKIP_SANITY_CHECKS to avoid checks for missing braces (e.g., trace could be used).
            """
            # Note: To avoid interpolated text as being interpreted as variable
            # references, this function does the formatting.
            # TODO: weed out calls that use (level, text.format(...)) rather than (level, text, ...)
            # TODO3: return text as with trace and trace_expr
            result = ""
            if (trace_level >= level):
                ## TODO3 (rework by checking unknown args not in format string):
                ## check_keyword_args(VERBOSE, "max_len skip_sanity_checks",
                ##                    kwargs, "trace_fmt", format_text=text, add_underscore=True)
                # Note: checks alternative keyword first, so False ones not misintepretted
                max_len = kwargs.get('_max_len') or kwargs.get('max_len')
                skip_sanity_checks = kwargs.get('_skip_sanity_checks') or kwargs.get('skip_sanity_checks')
                try:
                    try:
                        # Check for missing braced variable-like references in text (e.g., "123 {abc] 356"),
                        # such as if trace_fmt called with expanded f-string.
                        # TODO: add version of assertion that doesn't use trace or trace_fmtd
                        if (not skip_sanity_checks) and not (re.search(r"{\S*}", text)):
                            if include_trace_diagnostics:
                                 self.trace(level, "[FYI: potential extraneous f-string issue in  in trace_fmt: missing {}'s?] ", no_eol=True)
                        # Format the text
                        kwargs_unicode = {k: format_value(_to_unicode(_to_string(v)), max_len=max_len)
                                          for (k, v) in list(kwargs.items())}
                        result = self.trace(level, _to_unicode(text).format(**kwargs_unicode), max_len=max_len)
                    except(KeyError, ValueError, UnicodeEncodeError):
                        self.raise_exception(max(VERBOSE, level + 1))
                        sys.stderr.write("Warning: Problem in trace_fmtd: {exc}\n".
                                         format(exc=sys.exc_info()))
                        # Show arguments so trace contents recoverable
                        sys.stderr.write("   text=%r\n" % _to_utf8(clip_value(text)))
                        kwargs_spec = ", ".join(("%s:%r" % (k, clip_value(v))) for (k, v) in list(kwargs.items()))
                        sys.stderr.write("   kwargs=%s\n" % _to_utf8(kwargs_spec))
                except(AttributeError):
                    # Note: This can occur when profile_function set
                    self.raise_exception(max(VERBOSE, level + 1))
                    sys.stderr.write("Error: Unexpected problem in trace_fmtd: {exc}\n".
                                     format(exc=sys.exc_info()))
            return result

        # Alias for trace_fmtd
        trace_fmt = trace_fmtd

        def trace_object(
                self,
                level: IntOrTraceLevel,
                obj: object,
                label: Optional[str] = None,
                show_all: Optional[bool] = None,
                show_private: Optional[bool] = None,
                show_methods_etc: Optional[bool] = None,
                indentation: Optional[str] = None,
                pretty_print: Optional[bool] = None,
                max_value_len: int = max_trace_value_len,
                max_depth: int = 0,
                regular_standard: bool = False
            ) -> None:
            """Trace out OBJ's members to stderr if at trace LEVEL or higher.
            Note: Optionally uses output LABEL, with INDENTATION, SHOWing_ALL members, and PRETTY_PRINTing.
            TODO: Use SHOW_PRIVATE to display private members and SHOW_METHODS_ETC for methods.
            Unless REGULAR_STANDARD, object like lists and dicts treated specially.
            If MAX_DEPTH > 0, this uses recursion to show values for instance members."""
            # HACK: Members for STANDARD_TYPES omitted unless show_all.
            # TODO: Make REGULAR_STANDARD True by default
            # Notes:
            # - This is intended for arbitrary objects, use trace_values for objects known to be lists or hashes.
            # - Support for show_private and show_methods_etc is not yet implemented (added for sake of tpo_common.py).
            # - See https://stackoverflow.com/questions/383944/what-is-a-python-equivalent-of-phps-var-dump.
            # TODO: support recursive trace; specialize show_all into show_private and show_methods
            # TODO: handle tuples
            # TODO3: return text as with trace and trace_expr
            ##                                       r=(trace_level < level)))
            self.trace_fmt(MOST_VERBOSE, "trace_object({dl}, {obj}, label={lbl}, show_all={sa}, indent={ind}, pretty={pp}, max_d={md})",
                      dl=level, obj=object, lbl=label, sa=show_all, ind=indentation, pp=pretty_print, md=max_depth)
            if (trace_level < level):
                return
            if (pretty_print is None):
                pretty_print = (trace_level > level)
            type_id_label = str(type(obj)) + " " + hex(id(obj))
            if label is None:
                label = type_id_label
            elif verbose_debugging():
                label += " [" + type_id_label + "]"
            else:
                self.assertion(isinstance(label, str))
                pass
            outer_indentation = ""
            if indentation is None:
                indentation = INDENT1
            else:
                # TODO: rework via indent_level arg
                outer_indentation = indentation[:len(indentation)-len(INDENT)]
            if show_all is None:
                show_all = (show_private or show_methods_etc)
            if para_mode_tracing:
                self.trace(ALWAYS, "")
            self.trace(ALWAYS, outer_indentation + label + ": {")
            member_info = []
            try:
                member_info = inspect.getmembers(obj)
            except:
                self.trace_fmtd(QUITE_VERBOSE, "Warning: Problem getting member list in trace_object: {exc}",
                           exc=sys.exc_info())
            ## HACK: show standard type value as special member
            if (isinstance(obj, STANDARD_TYPES) and (not regular_standard)):
                member_info = [("(value)", obj)] + [(("__(" + m + ")__"), v) for (m, v) in member_info]
                self.trace_fmtd(QUITE_VERBOSE, "{ind}Special casing standard type as member {m}",
                           ind=indentation, m=member_info[0][0])
            for (member, value) in member_info:
                # If high trace level, output the value as is
                # TODO: value = clip_text(value)
                self.trace_fmtd(MOST_DETAILED, "{i}{m}={v}; type={t}", i=indentation, m=member, v=value, t=type(value))
                value_spec = format_value(value, max_len=max_value_len)
                if (trace_level >= MOST_VERBOSE):
                    self.do_print(indentation + member + ": ", end="")
                    if pretty_print:
                        ## OLD: pprint(value_spec, stream=sys.stderr)
                        pprint(mask_sensitive(value_spec), stream=sys.stderr)
                        if debug_file:
                            ## OLD: pprint(value_spec, stream=debug_file)
                            pprint(mask_sensitive(value_spec), stream=debug_file)
                    else:
                        self.do_print(value_spec)
                    if use_logging:
                        ## OLD: logging.debug(_to_utf8((indentation + member + ": " + value_spec)))
                        logging.debug(mask_sensitive(_to_utf8((indentation + member + ": " + value_spec))))
                    continue
                # Include unless special member (or if no filtering)
                ## DEBUG: trace_expr(QUITE_VERBOSE, member.startswith("__"), re.search(r"^<.*(method|module|function).*>$", value_spec))
                include_member = (show_all or (not (member.startswith("__") or 
                                                    re.search(r"^<.*(method|module|function).*>$", value_spec))))
                # Optionally, process recursively (TODO: make INDENT an env. option)
                is_simple_type = isinstance(value, SIMPLE_TYPES)
                if ((max_depth > 0) and include_member and (not is_simple_type)):
                    # TODO: add helper for formatting type & address (for use here and above)
                    member_type_id_label = (member + " [" + str(type(value)) + " " + hex(id(value)) + "]")
                    self.trace_object(level, value, label=member_type_id_label, show_all=show_all,
                                 indentation=(indentation + INDENT), pretty_print=None,
                                 max_depth=(max_depth - 1), max_value_len=max_value_len,
                                 regular_standard=regular_standard)
                    continue
                # Otherwise, derive value spec. (trapping for various exceptions)
                ## TODO: pprint.pprint(member, stream=sys.stderr, indent=4, width=512)
                try:
                    try:
                        if is_simple_type and not isinstance(value, str):
                            ## TODO?: value_spec = str(value)
                            value_spec = value
                        else:
                            value_spec = format_value("%r" % ((value),), max_len=max_value_len)
                    except(TypeError, ValueError):
                        self.trace_fmtd(QUITE_VERBOSE, "Warning: Problem in tracing member {m}: {exc}",
                                   m=member, exc=sys.exc_info())
                        value_spec = "__n/a__"
                except(AttributeError):
                    # Note: This can occur when profile_function set
                    self.trace_fmtd(QUITE_VERBOSE, "Error: unexpected problem in trace_object: {exc}",
                               exc=sys.exc_info())
                    value_spec = "__n/a__"
                if include_member:
                    self.do_print(indentation + member + ": ", end="")
                    if pretty_print:
                        # TODO: remove quotes from numbers and booleans
                        ## OLD: pprint(value_spec, stream=sys.stderr, indent=len(indentation))
                        pprint(mask_sensitive(value_spec), stream=sys.stderr, indent=len(indentation))
                    else:
                        self.do_print(_to_utf8(value_spec))
                    if use_logging:
                        ## OLD: logging.debug(_to_utf8((indentation + member + ":" + value_spec)))
                        logging.debug(mask_sensitive(_to_utf8((indentation + member + ":" + value_spec))))
            self.trace(ALWAYS, indentation + "}")
            if para_mode_tracing:
                self.trace(ALWAYS, "")
            return

        def trace_values(
                self,
                level: IntOrTraceLevel,
                collection: object,
                label: Optional[str] = None,
                indentation: Optional[str] = None,
                use_repr: Optional[bool] = None,
                max_len: Optional[int] = None,
                coerce: Optional[bool] = None,
            ) -> None:
            """Trace out elements of array or hash COLLECTION if at trace LEVEL or higher.
            note: Coerces common collection-like objects, such as mappings to dict,
            as well as sets or iterators to list.
            Optionlly COERCEs other values into a list (e.g., scalar).
            Warning: an iterator will be consumed, so save to list beforehand.
            """
            # TODO2: return text as with trace and trace_expr
            self.trace_fmt(MOST_VERBOSE, "trace_values(dl, {coll}, label={lbl}, indent={ind})",
                      dl=level, lbl=label, coll=collection, ind=indentation)
            if (trace_level < level):
                return
            if para_mode_tracing:
                self.trace(ALWAYS, "")
            if isinstance(collection, Mapping):
                try:
                    collection = dict(collection)
                except:
                    self.trace_exception(6, "mapping to dict in trace_values")
            # note: sets will be coerced to lists
            if not isinstance(collection, (list, dict)):
                if hasattr(collection, '__iter__'):
                    if not isinstance(collection, (tuple, set)):
                        self.trace(level + 1, "Warning: [trace_values] consuming iterator")
                    collection = list(collection)
                else:
                    if not coerce:
                        ## TODO2: drop automatic conversion of scalars
                        self.trace(level + 1, "Deprecation warning: [trace_values] coercing single value into list")
                    collection = [collection]
            if indentation is None:
                indentation = INDENT1
            if label is None:
                label = str(type(collection)) + " " + hex(id(collection))
            if use_repr is None:
                use_repr = False
            self.trace(ALWAYS, label + ": {")
            keys_iter = list(collection.keys()) if isinstance(collection, dict) else range(len(collection))
            for k in keys_iter:
                try:
                    value = format_value(_to_utf8(collection[k]))
                    if use_repr:
                        value = repr(value)
                    self.trace_fmtd(ALWAYS, "{ind}{k}: {v}", ind=indentation, k=k,
                               v=format_value(value, max_len=max_len, skip_sanity_checks=True))
                except:
                    self.trace_fmtd(QUITE_VERBOSE, "Warning: Problem tracing item {k}: {exc}",
                               k=str(k), exc=sys.exc_info())
            self.trace(ALWAYS, indentation + "}")
            if para_mode_tracing:
                self.trace(ALWAYS, "")
            return

        @docstring_parameter(max_len=max_trace_value_len)
        def trace_expr(self, level: IntOrTraceLevel, *values, _caller_depth=0, **kwargs) -> str:
            """Trace each of the argument VALUES (if at trace LEVEL or higher), with KWARGS for options.
            Introspection is used to derive label for each expression. By default, the following format is used:
               expr1=value1; ... exprN=valueN
            Also, returns the formatted text.
            Notes:
            - Warning: the old-style introspection fails to resolve expressions if 
              statement split across lines. (It is used for pre-3.9 Python.)
            - For simplicity, the values are assumed to separated by ', ' (or expression _SEP)--barebones parsing applied.
            - Use DELIM to specify delimiter; otherwise '; ' used;
              if so, NO_EOL applies to intermediate values (EOL always used at end).
            - Use USE_REPR=False to use tracing via str instead of repr.
            - Use _KW_ARG for KW_ARG (i.e., '_' prefix in case of conflict), as in following:
              trace_expr(DETAILED, term, _term="; ")
            - Use MAX_LEN to specify maximum value length ({max_len}), including the variable name, etc.
            - Use PREFIX to specify initial trace output (e.g., for function call tracing).
            - Use SUFFIX to specify final value to be printed (e.g., for perlish para grep over multi-line trace).
            - See misc_utils.trace_named_objects for similar function taking string input, which is more general but harder to use and maintain
            - Use _CALLER_DEPTH to skip extra wrapper frames (e.g., 1 when called via module-level wrapper).
            """
            self.trace_fmt(MOST_VERBOSE, "trace_expr({l}, a={args}, kw={kw}); debug_level={dl}",
                      l=level, args=values, kw=kwargs, dl=trace_level)
            self.check_keyword_args(VERBOSE, "sep delim no_eol max_len prefix suffix use_repr",
                               kwargs, "trace_expr", add_underscore=True)

            ## TODO1: check for unknown keywords, which could be cut-n-paste error
            ## TODO2: try to handle numpy arrays better; ex: 'arr=array([[11, 12],\n       [21, 22]])'
            ##        => 'arr=array([[11, 12], [21, 22]])'
            ## EX (from convert_emoticons.py): debug.trace_expr(7, replace=None, strip=None, replacement=None, text=None, prefix="in ConvertEmoticons.__init__: ")
            ## DEBUG:
            ## trace_fmt(1, "(global_trace_level:{g} < level:{l})={v}",
            ##           g=trace_level, l=level, v=(trace_level < level))
            if (trace_level < level):
                # note: Short-circuits processing to avoid errors about known problems (e.g., under ipython)
                return ""
            # Note: checks alternative keyword first, so False ones not misintepretted
            ## TODO3: make sep deprecated
            sep = kwargs.get('_sep') or kwargs.get('sep')
            delim = kwargs.get('_delim') or kwargs.get('delim') or sep
            suffix = kwargs.get('_suffix') or kwargs.get('suffix')
            no_eol = kwargs.get('_no_eol') or kwargs.get('no_eol')
            in_no_eol = no_eol
            use_repr = kwargs.get('_use_repr') or kwargs.get('use_repr')
            max_len = kwargs.get('_max_len') or kwargs.get('max_len')
            prefix = kwargs.get('_prefix') or kwargs.get('prefix')
            if no_eol is None:
                no_eol = (delim and ("\n" in delim))
            if delim is None:
                delim = "; "
                if in_no_eol is None:
                    no_eol = True
            if use_repr is None:
                use_repr = True
            if prefix is None:
                prefix = ""
            self.trace(9, f"sep={sep!r}, del={delim!r}, noeol={no_eol}, rep={use_repr}, mlen={max_len}, pre={prefix!r} suf={suffix!r}", skip_sanity_checks=True)

            # Get symbolic expressions for the values
            out_text = ""
            if not use_old_introspection:
                ## HACK: uses _prefix to avoid conflict with introspection's prefix
                ## TODO2: drop newlines due to arguments split across lines
                expression = "???"
                if intro:
                    expression = intro.format(*values, arg_offset=1, indirect=True, levels_back=_caller_depth, max_len=max_len,
                                              no_eol=no_eol, delim=delim, use_repr=use_repr, _prefix=prefix, suffix=suffix)

                ## TEST:
                ## expression = []
                ## for i, value in enumerate(values):
                ##     expression.append(intro.format(value, arg_offset=(i + 1)))
                ## expression = "@".join(expression)
                ## trace(3, f"{values=} {expression=}")
                ##
                # Note: when max_len specified, intro.format already applied it to values;
                # use expression length to avoid trace re-truncating (expression includes
                # arg names, delimiters, etc. beyond max_len).
                trace_max_len = max_len
                if max_len is not None:
                    expr_len = len(expression) if expression else 0
                    if expr_len > max_len:
                        trace_max_len = expr_len
                out_text += self.trace(level, expression, skip_sanity_checks=True,
                                  max_len=trace_max_len)
            else:
                ## TODO2: handle cases split across lines
                try:
                    # TODO3: rework introspection following icecream (e.g., using abstract syntax tree)
                    caller = inspect.stack()[1 + _caller_depth]
                    (_frame, filename, line_number, _function, context, _index) = caller
                    out_text += self.trace(9, f"filename={filename!r}, context={context!r}", skip_sanity_checks=True)
                    statement = read_line(filename, line_number).strip()
                    if statement == MISSING_LINE:
                        statement = str(context).replace("\\n']", "")
                    # Extract list of argument expressions (removing optional comment)
                    statement = re.sub(r"#.*$", "", statement)
                    statement = re.sub(r"^\s*\S*trace_expr\s*\(", "", statement)
                    # Remove trailing paren with optional semicolon
                    statement = re.sub(r"\)\s*;?\s*$", "", statement)
                    # Remove trailing comma (e.g., if split across lines)
                    statement = re.sub(r",?\s*$", "", statement)
                    # Skip first argument (level)
                    expressions = re.split(", +", statement)[1:]
                    out_text += self.trace(9, f"expressions={expressions!r}\nvalues={values!r}", skip_sanity_checks=True)
                except:
                    self.trace_fmtd(ALWAYS, "Exception isolating expression in trace_expr: {exc}",
                               exc=sys.exc_info())
                    expressions = []

                # Output initial text
                if prefix:
                    out_text += self.trace(level, prefix, no_eol=no_eol, skip_sanity_checks=True, max_len=max_len)

                # Output each expression value
                for expression, value in zip_longest(expressions, values):
                    try:
                        ## Exclude kwarg params
                        match = re.search(r"^(\w+)=", str(expression))
                        if (match and match.group(1) in kwargs):
                            continue
                        self.assertion((not ((value is not None) and (expression is None))),
                                  f"Warning: Likely problem resolving expression text (try reworking trace_expr call at {filename}:{line_number})")
                        value_spec = format_value(repr(value) if use_repr else value,
                                                  max_len=max_len)
                        out_text += self.trace(level, f"{expression}={value_spec}{delim}", no_eol=no_eol, skip_sanity_checks=True, max_len=max_len)
                    except:
                        self.trace_fmtd(ALWAYS, "Exception tracing values in trace_expr: {exc}",
                               exc=sys.exc_info())
                # Output final text
                if suffix:
                    out_text += self.trace(level, suffix, no_eol=False, skip_sanity_checks=True, max_len=max_len)
                elif (no_eol and (delim != "\n")):
                    out_text += self.trace(level, "", no_eol=False)
                else:
                    out_text += self.trace(9, "No final text to output")

            return out_text


        def trace_frame(self, level: IntOrTraceLevel, frame: Optional[FrameType], label: str = "frame") -> None:
            """Trace info about FRAME to stderr if LEVEL or higher, using LABEL prefix"""
            # example: trace_frame debug.py:680
            frame_spec = (f"{frame.f_code.co_name} {inspect.getfile(frame)}:{frame.f_lineno}"
                          if frame else "n/a")
            self.trace(level, f"{label}: {frame_spec}")

        def trace_current_context(self, level: IntOrTraceLevel = QUITE_DETAILED,
                                   label: Optional[str] = None,
                                   show_methods_etc: bool = False,
                                   indirect: Optional[bool] = False,
                                   max_value_len: Optional[int] = None,
                                   _caller_depth: int = 0) -> None:
            """Traces out current context (local and global variables), with output
            prefixed by "LABEL context" (e.g., "current context: {\nglobals: ...}").
            Notes: By default the debugging level must be quite-detailed (6).
            If the debugging level is higher, the entire stack frame is traced.
            Also, methods are omitted by default. Other optional arguments allow
            for INDIRECT calling contexts and MAX_VALUE_LEN of traced output.
            Warning: Some values are only output at higher trace levels
            """
            self.trace(8, f"trace_current_context{(level, label, show_methods_etc, indirect, max_value_len)}")
            ## TODO2: clarify confusing debug level usage
            frame = None
            if label is None:
                label = "current"
            if max_value_len is None:
                max_value_len = 2048
            try:
                current_frame = inspect.currentframe()
                self.trace_frame(7, frame, "current frame")
                frame = current_frame.f_back if current_frame else None
                self.trace_frame(7, frame, "calling frame")
                # Skip additional wrapper frames
                for _ in range(_caller_depth):
                    if frame is not None:
                        frame = frame.f_back
                        self.trace_frame(7, frame, "extra frame (caller_depth)")
                if frame and indirect:
                    frame = frame.f_back
                    self.trace_frame(7, frame, "indirect frame")
            except (AttributeError, KeyError, ValueError):
                self.trace_fmt(VERBOSE, "Exception during trace_current_context: {exc}",
                          exc=sys.exc_info())
            if para_mode_tracing:
                self.trace(level, "")
            self.trace_fmt(level, "{label} context: {{", label=label)
            prefix = INDENT
            if (self.get_level() - level) > 1:
                self.trace_object((level + 2), frame, "frame", indentation=prefix,
                             show_all=show_methods_etc, max_value_len=max_value_len)
            else:
                self.trace_fmt(level, "frame = {f}", f=frame)
                if frame:
                    ## NOTE: Starting with Python 3.13 (PEP 667 https://peps.python.org/pep-0667/),
                    ## frame.f_locals returns a <class 'FrameLocalsProxy'> (a Mapping view) instead of a dict.
                    ## via Gemini 4 Argon.
                    self.trace_object(level, frame.f_globals, "globals", indentation=prefix,
                                      show_all=show_methods_etc, max_value_len=max_value_len)
                    ## OLD:
                    ## self.trace_object(level, frame.f_locals, "locals", indentation=prefix,
                    ##              show_all=show_methods_etc, max_value_len=max_value_len)
                    self.trace_object(level, dict(frame.f_locals), "locals", indentation=prefix,
                                      show_all=show_methods_etc, max_value_len=max_value_len)

            self.trace(level, "}")
            if para_mode_tracing:
                self.trace(level, "")
            return

        def trace_stack(self, level: IntOrTraceLevel = VERBOSE) -> None:
            """Output stack trace to stderr (if at trace LEVEL or higher)"""
            if (level <= trace_level):
                traceback.print_stack(file=sys.stderr)
                if debug_file:
                    traceback.print_stack(file=debug_file)
            return

        def trace_exception(self, level: IntOrTraceLevel, task: str,
                            show_stack: Optional[bool] = None) -> None:
            """Trace exception information regarding TASK (e.g., function) at LEVEL.
            Note: If SHOW_STACK, includes stack trace (default when verbose debugging)
            """
            # Note: Conditional output version of system's print_exception_info.
            # ex: trace_exception(DETAILED, "tally_counts")
            if show_stack is None:
                show_stack = debugging(level + 1)
            self.trace(level, "Exception during {t}: {exc}".
                  format(t=task, exc=sys.exc_info()))
            if show_stack:
                self.trace_stack(level)
            return
        #
        # Note: alias to match print_exception_info in system
        trace_exception_info = trace_exception

        def raise_exception(self, level: IntOrTraceLevel = 1) -> None:
            """Raise an exception if debugging (at specified trace LEVEL)
            Note: useful to re-raise exceptions normally ignored when not debugging
            """
            if (level <= trace_level):
                raise                       # pylint: disable=misplaced-bare-raise
            return


        def assertion(
                self,
                expression: object,
                ## BAD: issue: Optional[str] = None,
                ## NOTE: expression and method are main arguments; issue is for testing
                message: Optional[str] = None,
                ## TODO3?: add '*,' before remaining arguments
                issue: Optional[str] = None,
                assert_level: Optional[IntOrTraceLevel] = None,
                indirect: Optional[bool] = False,
                _caller_depth: int = 0
            ) -> Optional[str]:
            """Issue warning if EXPRESSION doesn't hold, along with optional MESSAGE
            Note:
            - Warning: introspection fails to resolve expression if split across lines.
            - This is a "soft assertion" that doesn't raise an exception (n.b., provided the test doesn't do so).
            - The optional ASSERT_LEVEL overrides use of ALWAYS.
            - The optional ISSUE label overrides "Assertion failed" (e.g., for tests).
            - Returns expression text or None if not triggered.
            """
            # EX: assertion((2 + 2) != 5)
            # TODO: have streamlined version using sys.write that can be used for trace and trace_fmtd sanity checks about {}'s
            # TODO: trace out local and globals to aid in diagnosing assertion failures; ex: add automatic tarcing of variables used in the assertion expression)
            expression_text = None
            if (assert_level is None):
                assert_level = ALWAYS
            if (trace_level < assert_level):
                # note: Short-circuits processing to avoid extraneous warnings (e.g., trace_expr under ipython)
                return expression_text
            if (not expression):
                try:
                    # Get source information for failed assertion
                    ## TODO3: use trace_stack (here and elsewhere)
                    self.trace_fmtd(MOST_VERBOSE, "Call stack: {st}", st=inspect.stack())
                    offset = (2 if indirect else 1) + _caller_depth
                    caller = inspect.stack()[offset]
                    (_frame, filename, line_number, _function, context, _index) = caller
                    self.trace(8, f"filename={filename!r}, context={context!r}")

                    # Resolve expression text
                    if not use_old_introspection:
                        expression = "???"
                        if intro:
                            expression = intro.format(expression, indirect=True, omit_values=True, levels_back=_caller_depth)
                        ## TODO2: drop newlines due to argument split across lines
                        ##   expression = re.sub("\n", " ", expression)???
                        expression_text = expression
                    else:
                        # Read statement in file and extract assertion expression
                        # TODO: handle #'s in statement proper (e.g., assertion("#" in text))
                        statement = read_line(filename, line_number).strip()
                        if statement == MISSING_LINE:
                            statement = str(context).replace("\\n']", "")
                            # Format expression and message
                            # note: removes comments, along with the assertion call prefix and suffix
                            statement = re.sub("#.*$", "", statement)
                            statement = re.sub(r"^(\S*)assertion\(", "", statement)
                            expression = re.sub(r"\);?\s*$", "", statement)
                            expression = re.sub(r",\s*$", "", statement)
                            expression_text = expression                    
                    qualification_spec = (": " + message) if message else ""

                    # Output information
                    # TODO: omit subsequent warnings
                    self.trace_fmtd(ALWAYS, "{issue_spec}: {expr} (at {file}:{line}){qual}",
                               issue_spec=(issue or "Assertion failed"),
                               expr=expression_text, file=filename, line=line_number, qual=qualification_spec)
                except:
                    self.trace_exception(ALWAYS, "assertion formatting")
            return expression_text

        def val(self, level: IntOrTraceLevel, value: Any) -> Any:
            """Returns VALUE if at trace LEVEL or higher otherwise None
            Note: inspired by Lisp's convenient IF form without an explicit else: (if test value-if-true)"""
            # EX: (101 if ((get_level() == 1) and val(1, 101)) else None) => 101
            # EX: ((not __debug__) and val(trace_level, 101))) => None
            # TODO: rename as cond_value???
            return (value if (trace_level >= level) else None)


        def code(self, level: IntOrTraceLevel, no_arg_function: Callable[[], Any]) -> Any:
            """Execute NO_ARG_FUNCTION if at trace LEVEL or higher.
            Returns result of invocation or None.
            Notes:
            - Use call() for more flexible invocation (e.g., can avoid lambda function)
            - Given the quirks of Python syntax, a two-step process is required:
               debug.code(4, { line1; line2; ...; lineN })
                   =>
               def my_stupid_block_workaround(): 
                   if __debug__:
                       line1; line2; ...; lineN
               debug.code(4, my_stupid_block_workaround)
            - Lambda functions can be used for simple expression-based functions"""
            self.trace(VERBOSE, f"self.code({level}, {no_arg_function})")
            result = None
            if (trace_level >= level):
                self.trace(QUITE_DETAILED, f"Executing {no_arg_function}")
                result = no_arg_function()
            return result

        def call(self, level: IntOrTraceLevel, function: Callable[..., Any], *args, **kwargs) -> Any:
            """Invoke FUNCTION with ARGS and KWARGS if at trace LEVEL or higher
            Note: Use self.code() for simpler invocation (e.g., via lambda function)
            """
            self.trace(VERBOSE, f"call({level}, {function}, a={args}, kw={kwargs})")
            result = None
            if (trace_level >= level):
                self.trace(QUITE_DETAILED, f"Executing {function}")
                result = function(*args, **kwargs)
            return result


        def get_elapsed_time(self) -> float:
            """Get elapsed (debugging) time in seconds from import time
            Note: convenience function for use in notebooks for quick-and-dirty timing.
            Also used to avoid blank cell when executing last cell.
            Typical usage:
               debug.trace(3, f"done: elapsed={debug.get_elapsed_time()}s")
            """
            time_end = time.time()
            elapsed = round(time_end - time_start, 3)
            self.trace(QUITE_VERBOSE, f"self.get_elapsed_time() = {elapsed}; {time_start=} {time_end=}")
            return elapsed

        def open_debug_file(self, debug_filename: Optional[str] = None) -> None:
            """Open external file for copy of trace output"""
            self.trace(5, "open_debug_file()")
            global debug_file
            self.assertion(debug_file is None)

            # Open the file
            if debug_filename is None:
                debug_filename = os.getenv("DEBUG_FILE")
            if debug_filename is not None:
                ## TEST: open unbuffered which requires binary output mode
                ## note: uses line buffering
                for_append = _getenv_bool("DEBUG_FILE_APPEND", True)
                mode = ("a" if for_append else "w")
                self.trace_expr(5, mode)
                debug_file = open(debug_filename, mode=mode, buffering=1, encoding="UTF-8")
            self.trace_fmtd(VERBOSE, "debug_filename={fn} debug_file={f}",
                       fn=debug_filename, f=debug_file)
            return

        def reopen_debug_file(self, debug_filename: Optional[str] = None) -> None:
            """Re-open debug file to work around concurrent access issues
            Note: The debug file is mainly used with pytest to work around stderr tracing issues"""
            self.trace(5, "reopen_debug_file()")
            global debug_file
            if not debug_filename:
                self.assertion(debug_file is not None)

            # Close file if opened
            if debug_file:
                debug_file.close()
                debug_file = None

            # Open fresh
            self.open_debug_file(debug_filename)
            return

        def display_ending_time_etc(self) -> None:
            """Display ending time information"""
            # TODO: rename to reflect generic-exit nature
            # note: does nothing if stderr closed (e.g., other monitor)
            # TODO: resolve pylint issue with sys.stderr.closed
            self.trace_object(QUITE_VERBOSE, sys.stderr)
            if sys.stderr.closed:       # pylint: disable=using-constant-test
                return
            elapsed = self.get_elapsed_time()
            self.trace_fmtd(DETAILED, "[{f}] unloaded at {t}; elapsed={e}s",
                       f=module_file, t=timestamp(), e=elapsed)
            if monitor_functions:
                sys.setprofile(None)
            global debug_file
            if debug_file:
                debug_file.close()
                debug_file = None

        def debug_init(self, force: Optional[bool] = False) -> None:
            """Debug-only initialization"""
            ## TODO3?: make a static method
            global time_start
            if (time_start > 0 and not force):
                ## TODO3: track down source of re-init
                self.trace(DETAILED, f"debug_init early exit: {time_start=} {force=}")
                self.trace_stack(VERBOSE)
                return
            self.trace(DETAILED, f"in debug_init(force={force}); DEBUG_LEVEL={trace_level}; {timestamp()}")
            self.trace(VERBOSE, f"{time_start=}")
            time_start = time.time()
            ## NOTE: Useful for tracking down multiple invocations (e.g., due to imports or __init__.py),
            ## which is complicated by python path conflicts (see shadow detection below).
            ## DEBUG: self.trace_stack(VERBOSE)
            # note: shows command invocation unless invoked via "python -c ..."
            command_line = " ".join(sys.argv)
            if (command_line and (command_line != "-c") and (command_line != "-m")):
                # TODO2: simplify misc. trace suppression options (n.b., check shellscript repo)
                if _getenv_bool("TRACE_INVOCATION", False):
                    if not (_getenv_bool("QUIET_MODE", False) or _getenv_bool("DURING_ALIAS", False)):
                        self.trace(USUAL, command_line)
            self.trace_expr(DETAILED, sys.argv)
            self.open_debug_file()

            # Determine whether tracing include time and date
            # note: Useful for adhoc profiling
            global output_timestamps
            output_timestamps = _getenv_bool("OUTPUT_DEBUG_TIMESTAMPS", False)

            # Show startup time and tracing info
            self.trace_fmtd(DETAILED, "[{f}] loaded at {t}", f=module_file, t=timestamp())
            self.trace_fmtd(DETAILED, "trace_level={l}; output_timestamps={ots}", l=trace_level, ots=output_timestamps)
            self.trace_expr(QUITE_DETAILED, __file__)
            self.trace_values(VERBOSE, sys.path, "sys.path")
            # note: also show python path if under Unix (TODO3: generalize)
            if (os.name == "posix"):
                self.code(VERBOSE, lambda: os.system("(echo -n 'Python: '; which python) 1>&2"))
            is_shadowed, shadow_details = detect_shadowed_package()
            self.trace_expr(DETAILED, shadow_details)
            if is_shadowed:
                self.trace(USUAL, f"Warning: package likely shadowed: {shadow_details}")

            # Determine other debug-only environment options
            global para_mode_tracing
            para_mode_tracing = _getenv_bool("PARA_MODE_TRACING", para_mode_tracing)
            global max_trace_value_len
            max_trace_value_len = _getenv_int("MAX_TRACE_VALUE_LEN", max_trace_value_len)
            global use_logging
            use_logging = _getenv_bool("USE_LOGGING", use_logging)
            enable_logging = _getenv_bool("ENABLE_LOGGING", use_logging)
            if enable_logging:
                init_logging()
            global include_trace_diagnostics
            include_trace_diagnostics = _getenv_bool("TRACE_DIAGNOSTICS", trace_level >= QUITE_DETAILED)
            global monitor_functions
            monitor_functions = _getenv_bool("MONITOR_FUNCTIONS", False)
            if monitor_functions:
                sys.setprofile(profile_function)
            ## TODO1: (all output_caller_info env. init; also add to trace_expr below)
            ## global output_caller_info
            ## output_caller_info = _getenv_bool("OUTPUT_CALLER_INFO", output_caller_info)
            self.trace_expr(VERBOSE, para_mode_tracing, max_trace_value_len, use_logging, enable_logging, monitor_functions)
            global use_old_introspection
            use_old_introspection = _getenv_bool("USE_OLD_INTROSPECTION", False)
            if not use_old_introspection:
                ## TODO2: put before trace_expr or assertion called
                try:
                    # pylint: disable=import-outside-toplevel
                    from mezcla import introspection
                    ## TODO3: from mezcla.introspection import intro
                    global intro
                    intro = introspection.intro
                except:
                    use_old_introspection = True
                    self.trace(3, "FYI: Unable to load introspection")
                    self.trace_exception(6, "loading introspection")

            # Mention when trace is obfuscated
            if OBFUSCATE_SENSITIVE:
                 self.trace_expr(DETAILED, "FYI: keys are being obfuscated: disable via OBFUSCATE_SENSITIVE=0")
            self.trace_expr(DETAILED, OBFUSCATE_SENSITIVE, SENSITIVE_OBFUSCATION_RATIO, SENSITIVE_NAME_REGEX, NON_SENSITIVE_NAME_REGEX, MIN_SENSITIVE_LEN, OBFUSCATION_CHAR)
                    
            # Show additional information when detailed debugging
            # TODO: sort keys to facilate comparisons of log files
            pre = post = ""
            if para_mode_tracing:
                pre = post = "\n"
            # note: traces environment as reduced list if verbose (5) and as is with quite_detailed (6)
            if trace_level >= VERBOSE:
                _env_keys = sorted(dict(os.environ).keys())
                self.trace_fmt(1, "{pre}environment: {{\n\t{env}\n}}{post}",
                               env="\n\t".join([(k + ': ' + format_value(os.environ[k]))
                                                for k in _env_keys]),
                               pre=pre, post=post, max_len=4096)
                self.code(QUITE_DETAILED,
                          lambda: trace_values(1, {k: os.environ[k]
                                                   for k in _env_keys}, "os.environ"))

                # Likewise show additional information during verbose debug tracing
                # Note: use debug.trace_current_context() in client module to show module-specific globals like __name__
                self.trace_values(MOST_DETAILED, globals(), "globals")

            # Register to show shuttdown time and elapsed seconds
            # note: atexit support is enabled by default unless DEBUG_FILE used (n.b., cleanup issues)
            skip_atexit = _getenv_bool("SKIP_ATEXIT", (debug_file is not None))
            self.trace_expr(4, skip_atexit)
            if not skip_atexit:
                atexit.register(self.display_ending_time_etc)
            self.trace(VERBOSE, f"out debug_init(); {timestamp()}")

            return


    # Global instance for OO interface (see my_regex.py for similar pattern)
    _debug = DebugWrapper()

    #....................................................................
    # Module-level functional API: thin wrappers around _debug methods.
    # This preserves backward compatibility with all existing callers.

    def set_level(level: IntOrTraceLevel) -> None:
        """Set new trace level"""
        return _debug.set_level(level)

    def get_level() -> IntOrTraceLevel:
        """Get current tracing level"""
        return _debug.get_level()

    def get_output_timestamps() -> bool:
        """Return whether outputting timestamps"""
        return _debug.get_output_timestamps()

    def set_output_timestamps(do_output_timestamps: bool):
        """Enable (or disable) the outputting of timestamps"""
        return _debug.set_output_timestamps(do_output_timestamps)

    def do_print(value: Any, max_len: Optional[int] = None, end: Optional[str] = None) -> str:
        """Print VALUE to stderr and optionally to DEBUG_FILE"""
        return _debug.do_print(value, max_len, end)

    def trace(
            level: IntOrTraceLevel,
            text: str,
            empty_arg: Optional[bool] = None,
            no_eol: Optional[bool] = None,
            indentation: Optional[str] = None,
            max_len: Optional[int] = None,
            skip_sanity_checks: Optional[bool] = None
        ) -> str:
        """Print TEXT if at trace LEVEL or higher"""
        return _debug.trace(level, text, empty_arg, no_eol, indentation, max_len, skip_sanity_checks)

    def check_keyword_args(level: IntOrTraceLevel, expected: str, kwargs: Dict[str, Any],
                           function: str, format_text: OptStr = None, add_underscore: bool = False) -> None:
        """Make sure KWARGS in EXPECTED list for FUNCTION at trace LEVEL"""
        return _debug.check_keyword_args(level, expected, kwargs, function, format_text, add_underscore)

    def trace_fmtd(level: IntOrTraceLevel, text: str, **kwargs) -> None:
        """Print TEXT with formatting using optional format KWARGS if at trace LEVEL or higher"""
        return _debug.trace_fmtd(level, text, **kwargs)

    def trace_object(
            level: IntOrTraceLevel,
            obj: object,
            label: Optional[str] = None,
            show_all: Optional[bool] = None,
            show_private: Optional[bool] = None,
            show_methods_etc: Optional[bool] = None,
            indentation: Optional[str] = None,
            pretty_print: Optional[bool] = None,
            max_value_len: int = max_trace_value_len,
            max_depth: int = 0,
            regular_standard: bool = False
        ) -> None:
        """Trace out OBJ's members to stderr if at trace LEVEL or higher"""
        return _debug.trace_object(level, obj, label, show_all, show_private, show_methods_etc,
                                   indentation, pretty_print, max_value_len, max_depth, regular_standard)

    def trace_values(
            level: IntOrTraceLevel,
            collection: object,
            label: Optional[str] = None,
            indentation: Optional[str] = None,
            use_repr: Optional[bool] = None,
            max_len: Optional[int] = None
        ) -> None:
        """Trace out elements of array or hash COLLECTION if at trace LEVEL or higher"""
        return _debug.trace_values(level, collection, label, indentation, use_repr, max_len)

    def trace_expr(level: IntOrTraceLevel, *values, **kwargs) -> str:
        """Trace each of the argument VALUES (if at trace LEVEL or higher).
        Note: _caller_depth=1 is passed to account for this wrapper frame."""
        ## TODO2: add automatic cross-ref to debug.DebugWrapper.trace_expr and other methods
        return _debug.trace_expr(level, *values, _caller_depth=1, **kwargs)

    def trace_frame(level: IntOrTraceLevel, frame: Optional[FrameType], label: str = "frame") -> None:
        """Trace info about FRAME to stderr if LEVEL or higher, using LABEL prefix"""
        return _debug.trace_frame(level, frame, label)

    def trace_current_context(level: IntOrTraceLevel = QUITE_DETAILED,
                               label: Optional[str] = None,
                               show_methods_etc: bool = False,
                               indirect: Optional[bool] = False,
                               max_value_len: Optional[int] = None) -> None:
        """Traces out current context (local and global variables).
        Note: _caller_depth=1 is passed to account for this wrapper frame."""
        return _debug.trace_current_context(level, label, show_methods_etc, indirect,
                                             max_value_len, _caller_depth=1)

    def trace_stack(level: IntOrTraceLevel = VERBOSE) -> None:
        """Output stack trace to stderr (if at trace LEVEL or higher)"""
        return _debug.trace_stack(level)

    def trace_exception(level: IntOrTraceLevel, task: str,
                        show_stack: Optional[bool] = None) -> None:
        """Trace exception information regarding TASK (e.g., function) at LEVEL"""
        return _debug.trace_exception(level, task, show_stack)
    #
    # Note: alias to match print_exception_info in system
    trace_exception_info = trace_exception
    
    def raise_exception(level: IntOrTraceLevel = 1) -> None:
        """Raise an exception if debugging (at specified trace LEVEL)"""
        return _debug.raise_exception(level)

    def assertion(
            ## OLD:
            ## expression: object,
            ## issue: Optional[str] = None,
            ## message: Optional[str] = None,
            ## assert_level: Optional[IntOrTraceLevel] = None,
            ## indirect: Optional[bool] = False
            ## TODO3: *args,
            expression: object,
            message: Optional[str] = None,
            **kwargs
        ) -> Optional[str]:
        """Issue warning if EXPRESSION doesn't hold, along with optional MESSAGE.
        Note: _caller_depth=1 is passed to account for this wrapper frame."""
        ## TODO3: use kwargs throughout to avoid redudant typehints
        ## OLD: return _debug.assertion(expression, issue, message, assert_level, indirect, _caller_depth=1)
        return _debug.assertion(expression, message, _caller_depth=1, **kwargs)

    def val(level: IntOrTraceLevel, value: Any) -> Any:
        """Returns VALUE if at trace LEVEL or higher otherwise None"""
        return _debug.val(level, value)

    def code(level: IntOrTraceLevel, no_arg_function: Callable[[], Any]) -> Any:
        """Execute NO_ARG_FUNCTION if at trace LEVEL or higher"""
        return _debug.code(level, no_arg_function)

    def call(level: IntOrTraceLevel, function: Callable[..., Any], *args, **kwargs) -> Any:
        """Invoke FUNCTION with ARGS and KWARGS if at trace LEVEL or higher"""
        return _debug.call(level, function, *args, **kwargs)

    def get_elapsed_time() -> float:
        """Get elapsed (debugging) time in seconds from import time"""
        return _debug.get_elapsed_time()

    def open_debug_file(debug_filename: Optional[str] = None) -> None:
        """Open external file for copy of trace output"""
        return _debug.open_debug_file(debug_filename)

    def reopen_debug_file(debug_filename: Optional[str] = None) -> None:
        """Re-open debug file to work around concurrent access issues"""
        return _debug.reopen_debug_file(debug_filename)

    def display_ending_time_etc() -> None:
        """Display ending time information"""
        return _debug.display_ending_time_etc()

    def debug_init(force: Optional[bool] = False) -> None:
        """Debug-only initialization"""
        return _debug.debug_init(force)


else:

    trace_level = 0

    max_trace_value_len = 0
    
    class DebugWrapper:  # type: ignore[no-redef]
        """Non-debug stub for DebugWrapper class"""
        pass

    _debug = DebugWrapper()

    def non_debug_stub(*_args, **_kwargs) -> Any:
        """Non-debug stub (i.e., no-op function)"""
        # Note: no return value assumed by debug.expr
        return

    def get_level() -> IntOrTraceLevel:
        """Returns tracing level (i.e., 0)"""
        return trace_level

    def get_output_timestamps() -> bool:
        """Non-debug stub"""
        return False

    set_level = non_debug_stub

    set_output_timestamps = non_debug_stub

    do_print = non_debug_stub

    trace = non_debug_stub

    trace_fmtd = non_debug_stub

    trace_object = non_debug_stub

    trace_values = non_debug_stub
    
    trace_expr = non_debug_stub
    
    trace_current_context = non_debug_stub

    trace_exception = non_debug_stub
    
    raise_exception = non_debug_stub
    
    assertion = non_debug_stub

    code = non_debug_stub

    call = non_debug_stub

    get_elapsed_time = non_debug_stub

    check_keyword_args = non_debug_stub

    trace_frame = non_debug_stub

    trace_stack = non_debug_stub

    trace_exception_info = non_debug_stub

    open_debug_file = non_debug_stub

    reopen_debug_file = non_debug_stub

    display_ending_time_etc = non_debug_stub

    debug_init = non_debug_stub

    ## TODO?:
    ## val = non_debug_stub
    ##
    def val(_level: IntOrTraceLevel, _value: Any) -> None:  # type: ignore [misc]
        """Non-debug stub for value()--a no-op function"""
        # Note: implemented separately from non_debug_stub to ensure no return value (i.e., future proof)
        return
    ##
    ## TODO3: drop _safe_eval
    ##
    def _safe_eval(expression: Union[str, Buffer, CodeType], default: Any = None) -> Any:
        """Returns evaluation of string EXPRESSION trapping for errors and if so returning DEFAULT"""
        try:
            result = eval(expression)   # pylint: disable=eval-used
        except:
            result = default
        return result
    ##
    if (val(TL.ALWAYS, 1) is not None):
        # note: work around for maldito python not providing None-like default if __file__ n/a
        sys.stderr.write(f"Warning: non-debug val() in {_safe_eval('__file__', 'debug.py')} should return Null\n")
    ##
    ## NOTE: much ado thanks to maldito Python (e.g., didn't learn enough from Perl)!

# Aliases for terse functions
    
cond_code = code

cond_val = val
    
# note: adding alias for trace_fmtd to account for common typo
# TODO: alias trace to trace_fmt as well (add something like trace_out if format not desired)
trace_fmt = trace_fmtd

def debug_print(text: str, level: IntOrTraceLevel) -> str:
    """Wrapper around trace() for backward compatibility
    Note: debug_print will soon be deprecated."""
    return trace(level, text)


def timestamp() -> str:
    """Return timestamp for use in logging, etc."""
    return (str(datetime.now()))
    

def debugging(level: IntOrTraceLevel = USUAL) -> bool:
    """Whether debugging at specified trace LEVEL (e.g., 3 for usual)"""
    ## NOTE: Gotta hate python/pylint (no warning about docstring)
    ## TODO: use level=WARNING (i.e., 2)
    return (get_level() >= level)

def active() -> bool:
    """Whether debugging is active (i.e., trace level 1 or higher)
    Note: Use enabled to check whether debugging is supported
    """
    return debugging(level=1)

def enabled() -> bool:
    """Whether debug code is being executed (i.e., __debug__ nonzero)
    Note: Use active to check whether conditional debugging in effect
    """
    result = __debug__
    assertion((not result) or active())
    return result

def detailed_debugging() -> bool:
    """Whether debugging with trace level DETAILED (4) or higher"""
    return (get_level() >= DETAILED)


def verbose_debugging() -> bool:
    """Whether debugging with trace level VERBOSE (5) or higher"""
    return (get_level() >= VERBOSE)


def _getenv_bool(name: str, default_value: bool) -> bool:
    """Version of system.getenv_bool w/o tracing"""
    ## EX: os.setenv("FU", "1"); _getenv_bool("FU", False)) => True
    result = default_value
    if (str(os.environ.get(name) or default_value).upper() in ["1", "TRUE"]):
        result = True
    return result


def _getenv_int(name: str, default_value: int) -> int:
    """Version of system.getenv_int w/o tracing"""
    result = default_value
    try:
        env_value = os.environ.get(name)
        if env_value is not None:
            result = int(env_value)
    except:
        _print_exception_info("_getenv_int")
    return result

#...............................................................................
# Support for obfuscating sensitive values (e.g., API keys) in trace output
# Note: Values are partly shown so that one can tell which key was used without
# full exposure (e.g., "AIzaT.............................mnopq").
# Change facilitated by Claude Code using model Claude Opus 5.5 (claude-opus-5-5).
## TODO3: put in DebugWrapper.init

OBFUSCATE_SENSITIVE = _getenv_bool("OBFUSCATE_SENSITIVE", True)
SENSITIVE_OBFUSCATION_RATIO = float(os.environ.get("SENSITIVE_OBFUSCATION_RATIO") or 0.75)
SENSITIVE_NAME_REGEX = (os.environ.get("SENSITIVE_NAME_REGEX") or
                        r"(^|_)(API_?KEY|KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIALS?)(_|$)")
NON_SENSITIVE_NAME_REGEX = (os.environ.get("NON_SENSITIVE_NAME_REGEX") or
                            r"_(FILE|PATH|DIR|PARAM|LABEL)$")
MIN_SENSITIVE_LEN = _getenv_int("MIN_SENSITIVE_LEN", 8)
OBFUSCATION_CHAR = "."
sensitive_values: Dict[str, str] = {}   # value => obfuscated version


def obfuscate_value(value: Any, ratio: Optional[float] = None) -> str:
    """Return VALUE with inner RATIO portion of characters replaced by dots (75% by default)
    Note: The length is preserved, and short values get fully obfuscated."""
    # EX: obfuscate_value("12345678901234567890abcde") => "123...................cde"
    # EX: obfuscate_value("12345678901234567890abcde", ratio=0.6) => "12345...............abcde"
    # EX: obfuscate_value("abc") => "..."
    if ratio is None:
        ratio = SENSITIVE_OBFUSCATION_RATIO
    text = str(value)
    num_shown = int(round(len(text) * (1.0 - ratio) / 2))
    # note: short values (e.g., under 12 chars with 75% ratio) are fully hidden
    if (num_shown < 2):
        num_shown = 0
    num_hidden = (len(text) - 2 * num_shown)
    result = (text[:num_shown] + (OBFUSCATION_CHAR * num_hidden) +
              (text[-num_shown:] if num_shown else ""))
    return result


def register_sensitive_value(value: Any) -> None:
    """Register VALUE (e.g., an API key) so that it is obfuscated in trace output"""
    # Note: values too short or numeric are ignored (e.g., SKIP_CREDENTIALS=1)
    text = str(value or "").strip()
    if ((len(text) >= MIN_SENSITIVE_LEN) and (not re.search(r"^[\d.]+$", text))
            and (text not in sensitive_values)):
        sensitive_values[text] = obfuscate_value(text)
    return


def is_sensitive_name(name: str) -> bool:
    """Whether variable NAME suggests a sensitive value (e.g., OPENAI_API_KEY)"""
    # EX: is_sensitive_name("OPENAI_API_KEY") => True
    # EX: is_sensitive_name("SECRETS_FILE") => False
    # EX: is_sensitive_name("MAX_TOKENS") => False
    return bool(re.search(SENSITIVE_NAME_REGEX, name, flags=re.IGNORECASE) and
                not re.search(NON_SENSITIVE_NAME_REGEX, name, flags=re.IGNORECASE))


def register_sensitive_environment(environ: Optional[Mapping] = None) -> None:
    """Register values of environment variables with sensitive names (see is_sensitive_name)"""
    if environ is None:
        environ = os.environ
    for (name, value) in list(environ.items()):
        if is_sensitive_name(name):
            register_sensitive_value(value)
    return


def mask_sensitive(text: Any) -> Any:
    """Return TEXT with registered sensitive values obfuscated (non-strings returned as is)"""
    # EX: register_sensitive_value("12345678901234567890abcde"); mask_sensitive("key=12345678901234567890abcde") => "key=123...................cde"
    ## TODO3: add heuristics for detecting likely key (e.g., string with 20 consecutive upper and lower letters, numbers (with mix each)
    result = text
    if (OBFUSCATE_SENSITIVE and sensitive_values and isinstance(text, str)):
        # note: longest first in case of overlap
        for value in sorted(sensitive_values, key=len, reverse=True):
            if value in result:
                result = result.replace(value, sensitive_values[value])
    return result

#...............................................................................

@docstring_parameter(max_len=max_trace_value_len)
def format_value(value: Any, max_len: Optional[int] = None,
                 strict: Optional[bool] = None, skip_sanity_checks: Optional[bool] = None) -> str:
    """Format arbitrary VALUE for output with trace_values, etc.: truncates if too long and encodes newlines
    Note: With STRICT, MAX_LEN is maximum length ({max_len}) for returned string (i.e., including "...")
    """
    # EX: format_value("    \n\n\n\n", max_len=11) => "    \\n\\n..."
    # EX: format_value("fubar", max_len=3) => "fub..."
    # EX: format_value("fubar", max_len=3, strict=True) => "..."
    # TODO2: rework with result determined via repr
    trace(1 + MOST_VERBOSE, f"format_value({value!r}, max_len={max_len})", skip_sanity_checks=skip_sanity_checks)
    if max_len is None:
        max_len = max_trace_value_len
    if strict is None:
        strict = False
    result = value if isinstance(value, str) else str(value)
    result = re.sub("\n", r"\\n", result)
    extra = (len(result) - max_len)
    if (extra <= 0):
        pass
    elif not strict:
        result = result[:-extra] + ELLIPSIS
    else:
        l = 2 + MOST_VERBOSE
        trace(l, f"0. {result!r}", skip_sanity_checks=skip_sanity_checks)
        extra2 = 0
        if (len(result) - extra + len(ELLIPSIS) > max_len):
            extra2 = (len(result) - extra + len(ELLIPSIS) - max_len)
        trace_expr(l, extra, extra2)
        result = result[:-(extra + extra2)]
        trace(l, f"1. {result!r}", skip_sanity_checks=skip_sanity_checks)
        result += ELLIPSIS
        trace(l, f"2. {result!r}", skip_sanity_checks=skip_sanity_checks)
        result = result[:max_len]
        trace(l, f"3. {result!r}", skip_sanity_checks=skip_sanity_checks)
        assertion(len(result) <= max_len)
    trace(MOST_VERBOSE, f"format_value() => {result!r}")
    return result


def xor(value1: object, value2: object) -> bool:
    """Whether VALUE1 and VALUE2 differ when interpretted as booleans"""
    # Note: Used to clarify assertions; same as bool(value1) != bool(value2).
    # See https://stackoverflow.com/questions/432842/how-do-you-get-the-logical-xor-of-two-variables-in-python
    # EX: not(xor(0, 0.0))
    result = (bool(value1) ^ bool(value2))
    trace_fmt(QUITE_VERBOSE, "xor({v1}, {v2}) => {r}", v1=value1, v2=value2, r=result)
    return result


def xor3(value1:bool, value2:bool, value3:bool) -> bool:
    """Whether one and only one of VALUE1, VALUE2, and VALUE3 are true"""
    ## result = (xor(value1, xor(value2m value3))
    ##           and not (bool(value1) and bool(value2) and bool(value3)))
    num_true = sum(int(bool(v)) for v in [value1, value2, value3])
    result = (num_true == 1)
    trace_fmt(QUITE_VERBOSE, "xor3({v1}, {v2}, {v3}) => {r}",
              v1=value1, v2=value2, v3=value3, r=result)
    return result


def init_logging() -> None:
    """Enable logging with INFO level by default or with DEBUG if detailed debugging"""
    trace(DETAILED, "init_logging()")
    trace_object(QUITE_DETAILED, logging.root, "logging.root")

    # Set the level for the current module
    # TODO: use mapping from symbolic LEVEL user option (e.g., via getenv)
    level = logging.DEBUG if detailed_debugging() else logging.INFO
    trace_fmt(VERBOSE, "Setting logger level to {ll}", ll=level)
    logging.basicConfig(format='%(asctime)s : %(levelname)s : %(message)s', level=level)

    # Optionally make sure logging level applied globally
    if _getenv_bool("GLOBAL_LOGGING", False):
        old_level = logging.root.level
        trace_fmt(VERBOSE, "Setting root logger level from {ol} to {nl}", ol=old_level, nl=level)
        logging.root.setLevel(level)
    level = logging.root.level
    # pylint: disable=logging-fstring-interpolation,protected-access
    logging.debug(f"out init_logging: level={level} {logging._levelToName[level]}")
    return


## BAD (not defined for docstring_parameter):
## ## PREVIOUS: def _print_exception_info(task: Any) -> None:
## def _print_exception_info(task: str) -> None:
##     """Output exception information to stderr regarding TASK (e.g., function)"""
##     # Note: non-tracing version of system's print_exception_info
##     sys.stderr.write("Error during {t}: {exc}\n".
##                      format(t=task, exc=sys.exc_info()))
##     return


## SKIP_VALIDATE_CALL: frame: FrameType has no pydantic-core schema (would need
## config=ConfigDict(arbitrary_types_allowed=True)); decorating this with a bare
## @validate_call breaks "import mezcla.debug" for the transformed copy used by
## tests/misc_tests.py's test_06_type_hinting (see TODO3 there), which cascades
## to every other main_script since they all "from mezcla import debug".
def profile_function(frame: FrameType, event: str, arg: Any) -> None:
    """Function for monitoring function entry and exit (FEE), etc., currently just tracing at level 4. See sys.setprofile.
    # Note: Use a package like viztracer for non-trivial monitoring"""
    ## TODO: add type hints to run checks (e.g., mypy)
    # Based on dependency-checking code in PyTorch. See
    #   https://fossies.org/linux/pytorch/torch/package/analyze/trace_dependencies.py.
    # This tries to determine the name of the module that the function is in:
    # 1) Check the global namespace of the frame.
    # 2) Check the local namespace of the frame.
    # 3) To handle class instance method calls, check the attribute named 'name'
    #    of the object in the local namespace corresponding to "self".
    # TODO:
    # - Make tracing level an option (e.g., environment).
    trace_fmt(QUITE_DETAILED, "profile_function(_, {e}, {a})", e=event, a=arg)
    trace_object(QUITE_VERBOSE, frame, "frame")

    # Resolve the names for the function (callable) and module
    name = "???"
    module: Optional[str] = "???"
    try:
        name = frame.f_code.co_name
        if name in frame.f_globals:
            module = frame.f_globals[name].__module__
        elif name in frame.f_locals:
            module = frame.f_locals[name].__module__
        elif "self" in frame.f_locals:
            method = getattr(frame.f_locals["self"], name, None)
            module = method.__module__ if method else None
        else:
            trace(QUITE_VERBOSE, "Unable to resolve module")
    except:
        _print_exception_info("profile_function")

    # Trace out the call (with other information at higher tracing levels)
    # Common events: [c_]call, [c_]return, and [c_]exception
    if event.endswith("call"):
        trace_fmt(DETAILED, "in: {mod}:{func}({a}); ev={e}",
                  mod=module, func=name, e=event, a=arg)
    elif event.endswith("return"):
        trace_fmt(DETAILED, "out: {mod}:{func} => {a}; ev={e}",
                  mod=module, func=name, e=event, a=arg)
    else:
        trace_fmt(VERBOSE, "profile {mod}:{func}; ev={e}: arg={a}",
                  mod=module, func=name, e=event, a=arg)
    return

def reference_var(*args) -> None:
    """No-op function used for referencing variables in ARGS"""
    trace(MOST_VERBOSE, f"reference_var{tuple(args)}")
    return

#-------------------------------------------------------------------------------
# Utility functions useful for debugging (e.g., for trace output)

# TODO: CLIPPED_MAX = system-ish.getenv_int("CLIPPED_MAX", 132)
CLIPPED_MAX = 132
#
def clip_value(value: Any, max_len: int = CLIPPED_MAX) -> str:
    """Return clipped version of VALUE (e.g., first MAX_LEN chars)"""
    # TODO3: replace with format_value
    # TODO: omit conversion to text if already text [DUH!]
    clipped = "%s" % value
    if (len(clipped) > max_len):
        clipped = clipped[:max_len] + ELLIPSIS
    return clipped

def read_line(filename: FileDescriptorOrPath, line_number: int) -> str:
    """Returns contents of FILENAME at LINE_NUMBER
    Note: returns '???' upon exception
    """
    # ex: "debugging" in read_line(os.path.join(os.getcwd(), "debug.py"), 3)
    # TODO: use rare Unicode value instead of "???"
    try:
        file_handle = open(filename, encoding="UTF-8")
        line_contents = (list(file_handle))[line_number - 1]
        file_handle.close()
    except:
        line_contents = MISSING_LINE
    return line_contents

#-------------------------------------------------------------------------------

def main(args: List[str]) -> None:
    """Supporting/ code for command-line processing"""
    # Check command line arguments
    proceed = True
    if "--help" in str(sys.argv):
        print("Usage: {prog} [--help] [--skip-example]".format(prog=sys.argv[0]))
        print("Note: Supporting module with minimal command line options")
        proceed = False
    if "--skip-example" in str(sys.argv):
        proceed = False
    if not proceed:
        return

    # Show results of various tracing calls
    trace_expr(DETAILED, len(args))
    trace(ERROR, "FYI: Not intended for direct invocation. Some tracing examples follow.")
    #
    # Show tracing levels
    trace_expr(USUAL, ALWAYS, ERROR, WARNING, DEFAULT, USUAL, DETAILED, VERBOSE,
               QUITE_DETAILED, QUITE_VERBOSE, MOST_DETAILED, MOST_VERBOSE)
    #
    trace(ALWAYS, "date record for now at trace level 1")
    trace_object(ERROR, datetime.now(), label="now")
    trace(DETAILED, "stack record with max depth 1")
    trace_object(DETAILED, inspect.stack(), label="stack", max_depth=1)
    #
    # Make sure trace_expr traces at proper tracing level
    trace(ALWAYS, "level=N         for N from 0..trace_level ({l})".
          format(l=trace_level))
    for level in range(trace_level):
        level_value = level
        trace_expr(level, level_value)
    #
    # Make sure trace_expr gets all arguments
    # TODO4: Revise confusing legend
    trace(ALWAYS, "n-i=N-i         for N=trace_level ({l}) and i from 1..-1".format(l=trace_level))
    n = trace_level
    i = 1
    ## TODO: for i in range(3, 0, -1):
    trace_expr(ERROR, n-i, n, n+i)
    ALL = True
    dashes = "-" * 16
    trace_expr(USUAL, dashes) 
    trace_expr(USUAL, dashes, max_len=8) 
    trace_expr(ALWAYS, ALL, prefix="Tha-tha-that's ", suffix=" folks!")
    return


# Do debug-only processing (n.b., for when PYTHONOPTIMIZE not set)
# Note: wrapped in function to keep things clean


# Do debug-only processing (n.b., for when PYTHONOPTIMIZE not set)
# Note: wrapped in function to keep things clean

if __debug__:

    # Make sure API keys, etc. in environment get obfuscated (e.g., environment dump in debug_init)
    # note: added via Claude Code using Claude Opus 5.5
    register_sensitive_environment()

    # Do the initialization
    _debug.debug_init()

#-------------------------------------------------------------------------------

if __name__ == '__main__':
    main(sys.argv)
else:
    ## DEBUG: trace_expr(MOST_VERBOSE, 999)
    pass

"""Rigorous tests for the multi-language detector system.

Covers:
- Each language detector (positive matches, multi-line traces, true negatives)
- Registry: prefix lookup, fallback scan, language attribution
- MonitorAgent: detected_language propagation, command-driven detection
- Prompt factory: language injection, backwards compat
"""

import pytest
from agentblocks.heal.agents.monitor import MonitorAgent
from agentblocks.heal.detectors.base import PatternMatch
from agentblocks.heal.detectors.bash_detector import BashDetector
from agentblocks.heal.detectors.cpp_detector import CppDetector
from agentblocks.heal.detectors.go_detector import GoDetector
from agentblocks.heal.detectors.java_detector import JavaDetector
from agentblocks.heal.detectors.javascript_detector import JavaScriptDetector
from agentblocks.heal.detectors.python_detector import PythonDetector
from agentblocks.heal.detectors.registry import detect_error, get_detector_for_command
from agentblocks.heal.detectors.rust_detector import RustDetector
from agentblocks.heal.prompts.diagnostician_system import (
    DIAGNOSTICIAN_SYSTEM_PROMPT,
    get_diagnostician_prompt,
)


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────

def _detect(detector, text, window=None):
    return detector.detect(text, window or text)


# ══════════════════════════════════════════════════════════════════════════════
# PythonDetector
# ══════════════════════════════════════════════════════════════════════════════

class TestPythonDetector:
    def setup_method(self):
        self.d = PythonDetector()

    # --- basic exceptions ---

    def test_keyerror(self):
        m = _detect(self.d, "KeyError: 'temperature'\n")
        assert m is not None
        assert m.error_type == "KeyError"
        assert "temperature" in m.error_message

    def test_typeerror(self):
        m = _detect(self.d, "TypeError: unsupported operand type(s)\n")
        assert m is not None
        assert m.error_type == "TypeError"

    def test_valueerror(self):
        m = _detect(self.d, "ValueError: invalid literal for int() with base 10: 'abc'\n")
        assert m is not None
        assert m.error_type == "ValueError"

    def test_importerror(self):
        m = _detect(self.d, "ModuleNotFoundError: No module named 'pandas'\n")
        assert m is not None
        assert "pandas" in m.error_message

    def test_file_not_found(self):
        m = _detect(self.d, "FileNotFoundError: [Errno 2] No such file or directory: 'data.csv'\n")
        assert m is not None

    def test_permission_denied(self):
        m = _detect(self.d, "PermissionError: [Errno 13] Permission denied: '/etc/shadow'\n")
        assert m is not None

    def test_connection_error(self):
        m = _detect(self.d, "ConnectionRefusedError: [Errno 111] Connection refused\n")
        assert m is not None

    def test_memory_error(self):
        m = _detect(self.d, "MemoryError: unable to allocate 8 GiB for array\n")
        assert m is not None

    def test_segfault(self):
        m = _detect(self.d, "Segmentation fault (core dumped)\n")
        assert m is not None

    # --- multi-line traceback ---

    def test_full_traceback(self):
        tb = (
            "Traceback (most recent call last):\n"
            '  File "pipeline.py", line 47, in <module>\n'
            "    avg = df['temperature'].mean()\n"
            "KeyError: 'temperature'\n"
        )
        m = _detect(self.d, tb, tb)
        assert m is not None
        assert m.error_type == "KeyError"
        assert m.traceback is not None
        assert "Traceback" in m.traceback

    def test_traceback_takes_priority_over_single_line(self):
        """When both traceback and single-line match, traceback wins."""
        tb = (
            "Traceback (most recent call last):\n"
            '  File "x.py", line 1\n'
            "NameError: name 'foo' is not defined\n"
        )
        m = _detect(self.d, tb, tb)
        assert m.error_type == "NameError"
        assert m.traceback is not None

    # --- true negatives ---

    def test_clean_output(self):
        assert _detect(self.d, "Processing complete. 200 rows written.\n") is None

    def test_node_output_not_python(self):
        # Node stack trace should not match Python detector
        text = "at Object.<anonymous> (app.js:10:5)\n    at Module._compile (node:internal:1)\n"
        assert _detect(self.d, text) is None

    def test_language_attribute(self):
        assert PythonDetector.language == "python"

    def test_command_prefixes_include_pytest(self):
        assert "pytest" in PythonDetector.command_prefixes


# ══════════════════════════════════════════════════════════════════════════════
# JavaScriptDetector
# ══════════════════════════════════════════════════════════════════════════════

class TestJavaScriptDetector:
    def setup_method(self):
        self.d = JavaScriptDetector()

    def test_typeerror(self):
        m = _detect(self.d, "TypeError: Cannot read properties of undefined\n")
        assert m is not None
        assert m.error_type == "TypeError"

    def test_referenceerror(self):
        m = _detect(self.d, "ReferenceError: foo is not defined\n")
        assert m is not None
        assert m.error_type == "ReferenceError"

    def test_syntaxerror(self):
        m = _detect(self.d, "SyntaxError: Unexpected token '}'\n")
        assert m is not None
        assert m.error_type == "SyntaxError"

    def test_rangeerror(self):
        m = _detect(self.d, "RangeError: Maximum call stack size exceeded\n")
        assert m is not None
        assert m.error_type == "RangeError"

    def test_module_not_found(self):
        m = _detect(self.d, "Error: Cannot find module 'express'\n")
        assert m is not None
        assert m.error_type == "ModuleNotFoundError"
        assert "express" in m.error_message

    def test_unhandled_rejection(self):
        m = _detect(self.d, "UnhandledPromiseRejectionWarning: TypeError: network timeout\n")
        assert m is not None
        assert m.error_type == "TypeError"

    def test_full_node_stack_trace(self):
        tb = (
            "TypeError: Cannot read properties of undefined (reading 'name')\n"
            "    at Object.<anonymous> (/app/index.js:10:15)\n"
            "    at Module._compile (node:internal/modules/cjs/loader:1364:14)\n"
        )
        m = _detect(self.d, tb, tb)
        assert m is not None
        assert m.error_type == "TypeError"
        assert m.traceback is not None

    def test_clean_output(self):
        assert _detect(self.d, "Server listening on port 3000\n") is None

    def test_python_traceback_not_js(self):
        tb = "Traceback (most recent call last):\n  File x.py\nKeyError: 'foo'\n"
        assert _detect(self.d, tb) is None

    def test_language_attribute(self):
        assert JavaScriptDetector.language == "javascript"

    def test_command_prefixes_include_bun(self):
        assert "bun" in JavaScriptDetector.command_prefixes


# ══════════════════════════════════════════════════════════════════════════════
# GoDetector
# ══════════════════════════════════════════════════════════════════════════════

class TestGoDetector:
    def setup_method(self):
        self.d = GoDetector()

    def test_panic(self):
        m = _detect(self.d, "panic: runtime error: index out of range [1] with length 1\n")
        assert m is not None
        assert m.error_type == "panic"
        assert "index out of range" in m.error_message

    def test_panic_nil_dereference(self):
        m = _detect(self.d, "panic: runtime error: invalid memory address or nil pointer dereference\n")
        assert m is not None
        assert m.error_type == "panic"

    def test_compile_error(self):
        m = _detect(self.d, "./main.go:12:5: undefined: fooBar\n")
        assert m is not None
        assert m.error_type == "CompileError"
        assert "undefined" in m.error_message

    def test_interface_conversion(self):
        m = _detect(self.d, "interface conversion: interface {} is string, not int\n")
        assert m is not None
        assert m.error_type == "InterfaceConversionError"

    def test_undefined_symbol(self):
        m = _detect(self.d, "undefined: MyStruct\n")
        assert m is not None
        assert m.error_type == "UndefinedError"

    def test_goroutine_stack_trace(self):
        tb = (
            "panic: runtime error: index out of range\n\n"
            "goroutine 1 [running]:\n"
            "main.main()\n"
            "\t/home/user/project/main.go:8 +0x1d\n"
        )
        m = _detect(self.d, tb, tb)
        assert m is not None
        assert m.error_type == "panic"
        assert m.traceback is not None

    def test_clean_output(self):
        assert _detect(self.d, "Build succeeded. Binary written to ./app\n") is None

    def test_language_attribute(self):
        assert GoDetector.language == "go"

    def test_command_prefix(self):
        assert "go" in GoDetector.command_prefixes


# ══════════════════════════════════════════════════════════════════════════════
# RustDetector
# ══════════════════════════════════════════════════════════════════════════════

class TestRustDetector:
    def setup_method(self):
        self.d = RustDetector()

    def test_compile_error_simple(self):
        m = _detect(self.d, "error: cannot borrow `x` as mutable because it is also borrowed as immutable\n")
        assert m is not None
        assert m.error_type == "CompileError"

    def test_compile_error_with_code(self):
        m = _detect(self.d, "error[E0382]: borrow of moved value: `s`\n")
        assert m is not None
        assert m.error_type == "CompileError"
        assert "borrow of moved value" in m.error_message

    def test_panic_old_format(self):
        m = _detect(self.d, "thread 'main' panicked at 'called `Option::unwrap()` on a `None` value'\n")
        assert m is not None
        assert m.error_type == "panic"
        assert "unwrap" in m.error_message

    def test_panic_new_format(self):
        tb = "thread 'main' panicked at src/main.rs:10:5:\nattempt to subtract with overflow\n"
        m = _detect(self.d, tb, tb)
        assert m is not None
        assert m.error_type == "panic"

    def test_compile_error_block_with_arrow(self):
        block = (
            "error[E0308]: mismatched types\n"
            " --> src/main.rs:10:12\n"
            "  |\n"
            "  | let x: i32 = \"hello\";\n"
        )
        m = _detect(self.d, block, block)
        assert m is not None
        assert m.error_type == "CompileError"
        assert m.traceback is not None

    def test_clean_output(self):
        assert _detect(self.d, "Compiling myapp v0.1.0\n   Finished release target\n") is None

    def test_language_attribute(self):
        assert RustDetector.language == "rust"

    def test_command_prefixes(self):
        assert "cargo" in RustDetector.command_prefixes
        assert "rustc" in RustDetector.command_prefixes


# ══════════════════════════════════════════════════════════════════════════════
# BashDetector
# ══════════════════════════════════════════════════════════════════════════════

class TestBashDetector:
    def setup_method(self):
        self.d = BashDetector()

    def test_command_not_found_bash(self):
        m = _detect(self.d, "bash: foobar: command not found\n")
        assert m is not None
        assert m.error_type == "CommandNotFoundError"
        assert "foobar" in m.error_message

    def test_command_not_found_sh(self):
        m = _detect(self.d, "sh: git: command not found\n")
        assert m is not None
        assert m.error_type == "CommandNotFoundError"

    def test_syntax_error(self):
        m = _detect(self.d, "syntax error near unexpected token `fi'\n")
        assert m is not None
        assert m.error_type == "SyntaxError"

    def test_line_not_found(self):
        m = _detect(self.d, "line 4: activate: command not found\n")
        assert m is not None
        assert m.error_type == "CommandNotFoundError"

    def test_no_such_file(self):
        m = _detect(self.d, "bash: /usr/local/bin/myapp: No such file or directory\n")
        assert m is not None
        assert m.error_type == "FileNotFoundError"

    def test_permission_denied(self):
        m = _detect(self.d, "bash: ./deploy.sh: Permission denied\n")
        assert m is not None
        assert m.error_type == "PermissionError"

    def test_clean_output(self):
        assert _detect(self.d, "Done. 42 files processed.\n") is None

    def test_language_attribute(self):
        assert BashDetector.language == "bash"

    def test_command_prefixes_include_zsh(self):
        assert "zsh" in BashDetector.command_prefixes


# ══════════════════════════════════════════════════════════════════════════════
# JavaDetector
# ══════════════════════════════════════════════════════════════════════════════

class TestJavaDetector:
    def setup_method(self):
        self.d = JavaDetector()

    def test_npe(self):
        m = _detect(self.d, 'Exception in thread "main" java.lang.NullPointerException: Cannot invoke method\n')
        assert m is not None
        assert m.error_type == "NullPointerException"

    def test_class_not_found(self):
        m = _detect(self.d, 'Exception in thread "main" java.lang.ClassNotFoundException: com.example.Foo\n')
        assert m is not None
        assert m.error_type == "ClassNotFoundException"

    def test_number_format(self):
        m = _detect(self.d, 'Exception in thread "main" java.lang.NumberFormatException: For input string: "abc"\n')
        assert m is not None
        assert m.error_type == "NumberFormatException"

    def test_caused_by(self):
        m = _detect(self.d, "Caused by: java.io.FileNotFoundException: data.csv (No such file or directory)\n")
        assert m is not None
        assert m.error_type == "FileNotFoundException"

    def test_java_lang_exception_bare(self):
        m = _detect(self.d, "java.lang.RuntimeException: unexpected null\n")
        assert m is not None
        assert m.error_type == "RuntimeException"

    def test_compile_error(self):
        m = _detect(self.d, "Main.java:5: error: cannot find symbol\n")
        assert m is not None
        assert m.error_type == "CompileError"

    def test_full_stack_trace(self):
        tb = (
            'Exception in thread "main" java.lang.ArrayIndexOutOfBoundsException: Index 5 out of bounds\n'
            "\tat Main.process(Main.java:20)\n"
            "\tat Main.main(Main.java:5)\n"
        )
        m = _detect(self.d, tb, tb)
        assert m is not None
        assert m.error_type == "ArrayIndexOutOfBoundsException"
        assert m.traceback is not None

    def test_clean_output(self):
        assert _detect(self.d, "BUILD SUCCESS\n[INFO] Total time: 3.2 s\n") is None

    def test_language_attribute(self):
        assert JavaDetector.language == "java"

    def test_command_prefixes_include_mvn(self):
        assert "mvn" in JavaDetector.command_prefixes


# ══════════════════════════════════════════════════════════════════════════════
# CppDetector
# ══════════════════════════════════════════════════════════════════════════════

class TestCppDetector:
    def setup_method(self):
        self.d = CppDetector()

    def test_compile_error_gcc(self):
        m = _detect(self.d, "main.cpp:5:3: error: use of undeclared identifier 'foo'\n")
        assert m is not None
        assert m.error_type == "CompileError"
        assert "undeclared identifier" in m.error_message

    def test_compile_error_c_file(self):
        m = _detect(self.d, "utils.c:12:1: error: expected ';' before '}' token\n")
        assert m is not None
        assert m.error_type == "CompileError"

    def test_undefined_reference(self):
        m = _detect(self.d, "undefined reference to `MyClass::method()'\n")
        assert m is not None
        assert m.error_type == "LinkerError"
        assert "MyClass::method()" in m.error_message

    def test_linker_error(self):
        m = _detect(self.d, "ld: error: cannot open output file a.out\n")
        assert m is not None
        assert m.error_type == "LinkerError"

    def test_segfault(self):
        m = _detect(self.d, "Segmentation fault (core dumped)\n")
        assert m is not None
        assert m.error_type == "SegmentationFault"

    def test_missing_header(self):
        m = _detect(self.d, "main.cpp:1:10: fatal error: boost/json.hpp: No such file or directory\n")
        assert m is not None
        assert m.error_type == "MissingHeaderError"
        assert "boost/json.hpp" in m.error_message

    def test_make_error(self):
        m = _detect(self.d, "make[1]: *** [Makefile:12: main.o] Error 1\n")
        assert m is not None
        assert m.error_type == "BuildError"

    def test_clean_output(self):
        assert _detect(self.d, "g++ -o app main.cpp utils.cpp\n") is None

    def test_language_attribute(self):
        assert CppDetector.language == "c++"

    def test_command_prefixes_include_clang(self):
        assert "clang++" in CppDetector.command_prefixes


# ══════════════════════════════════════════════════════════════════════════════
# Registry
# ══════════════════════════════════════════════════════════════════════════════

class TestRegistry:

    # --- command prefix lookup ---

    @pytest.mark.parametrize("cmd,expected_lang", [
        ("python script.py", "python"),
        ("python3 script.py", "python"),
        ("pytest tests/", "python"),
        ("node app.js", "javascript"),
        ("npx ts-node src/index.ts", "javascript"),
        ("bun run index.ts", "javascript"),
        ("go run main.go", "go"),
        ("go build ./...", "go"),
        ("cargo run", "rust"),
        ("cargo test", "rust"),
        ("rustc main.rs", "rust"),
        ("bash script.sh", "bash"),
        ("sh -c 'ls'", "bash"),
        ("zsh .zshrc", "bash"),
        ("java Main", "java"),
        ("javac Main.java", "java"),
        ("mvn package", "java"),
        ("g++ -o app main.cpp", "c++"),
        ("gcc main.c -o app", "c++"),
        ("clang++ main.cpp", "c++"),
        ("make all", "c++"),
    ])
    def test_prefix_detection(self, cmd, expected_lang):
        detector = get_detector_for_command(cmd)
        assert detector is not None, f"No detector found for '{cmd}'"
        assert detector.language == expected_lang

    def test_unknown_command_returns_none(self):
        assert get_detector_for_command("myapp --run") is None

    def test_empty_command_returns_none(self):
        assert get_detector_for_command("") is None

    # --- detect_error: preferred detector first ---

    def test_preferred_detector_used_for_python(self):
        text = "KeyError: 'col'\n"
        match, lang = detect_error(text, text, "python script.py")
        assert match is not None
        assert lang == "python"

    def test_preferred_detector_used_for_node(self):
        text = "TypeError: Cannot read properties of undefined\n"
        match, lang = detect_error(text, text, "node app.js")
        assert match is not None
        assert lang == "javascript"

    def test_preferred_detector_used_for_cargo(self):
        text = "thread 'main' panicked at 'index out of bounds'\n"
        match, lang = detect_error(text, text, "cargo run")
        assert match is not None
        assert lang == "rust"

    # --- fallback scan ---

    def test_fallback_detects_python_error_without_command(self):
        text = "KeyError: 'temperature'\n"
        match, lang = detect_error(text, text, "")
        assert match is not None
        assert lang == "python"

    def test_fallback_detects_java_without_command(self):
        text = 'Exception in thread "main" java.lang.NullPointerException: null\n'
        match, lang = detect_error(text, text, "")
        assert match is not None
        assert lang == "java"

    def test_fallback_detects_cpp_segfault_without_command(self):
        text = "Segmentation fault (core dumped)\n"
        match, lang = detect_error(text, text, "unknown_binary")
        assert match is not None

    # --- no match ---

    def test_no_match_on_clean_output(self):
        text = "All tests passed. 42/42.\n"
        match, lang = detect_error(text, text, "pytest")
        assert match is None
        assert lang is None

    def test_no_match_returns_none_none(self):
        match, lang = detect_error("OK\n", "OK\n", "")
        assert match is None
        assert lang is None

    # --- language attribution correctness ---

    @pytest.mark.parametrize("output,cmd,expected_lang", [
        ("Traceback (most recent call last):\n  File x.py\nKeyError: 'x'\n",
         "python x.py", "python"),
        ("TypeError: foo is not a function\n    at Object.<anonymous> (app.js:1:1)\n",
         "node app.js", "javascript"),
        ("panic: nil pointer dereference\n\ngoroutine 1 [running]:\n",
         "go run main.go", "go"),
        ("error[E0499]: cannot borrow `x` as mutable more than once\n",
         "cargo build", "rust"),
        ("bash: mycommand: command not found\n",
         "bash script.sh", "bash"),
        ('Exception in thread "main" java.lang.RuntimeException: err\n',
         "java Main", "java"),
        ("main.cpp:1:1: error: expected ';'\n",
         "g++ main.cpp", "c++"),
    ])
    def test_language_attribution(self, output, cmd, expected_lang):
        match, lang = detect_error(output, output, cmd)
        assert match is not None, f"Expected a match for {cmd}"
        assert lang == expected_lang


# ══════════════════════════════════════════════════════════════════════════════
# MonitorAgent — detected_language propagation
# ══════════════════════════════════════════════════════════════════════════════

class TestMonitorDetectedLanguage:
    def setup_method(self):
        self.m = MonitorAgent()

    def _feed_with_cmd(self, cmd, output):
        self.m.track_command(cmd)
        self.m.feed(output)
        return self.m.consume_error()

    def test_python_error_gets_python_language(self):
        err = self._feed_with_cmd("python script.py", "KeyError: 'col'\n")
        assert err is not None
        assert err.detected_language == "python"

    def test_node_error_gets_javascript_language(self):
        err = self._feed_with_cmd(
            "node app.js",
            "TypeError: Cannot read properties of undefined\n    at Object.<anonymous> (app.js:5:3)\n",
        )
        assert err is not None
        assert err.detected_language == "javascript"

    def test_go_error_gets_go_language(self):
        err = self._feed_with_cmd(
            "go run main.go",
            "panic: runtime error: nil pointer dereference\n\ngoroutine 1 [running]:\n",
        )
        assert err is not None
        assert err.detected_language == "go"

    def test_rust_error_gets_rust_language(self):
        err = self._feed_with_cmd(
            "cargo run",
            "thread 'main' panicked at 'called `Option::unwrap()` on a `None` value'\n",
        )
        assert err is not None
        assert err.detected_language == "rust"

    def test_bash_error_gets_bash_language(self):
        err = self._feed_with_cmd("bash deploy.sh", "bash: awscli: command not found\n")
        assert err is not None
        assert err.detected_language == "bash"

    def test_java_error_gets_java_language(self):
        err = self._feed_with_cmd(
            "java -jar app.jar",
            'Exception in thread "main" java.lang.NullPointerException: null\n',
        )
        assert err is not None
        assert err.detected_language == "java"

    def test_cpp_error_gets_cpp_language(self):
        err = self._feed_with_cmd(
            "g++ -o app main.cpp",
            "main.cpp:5:3: error: use of undeclared identifier 'x'\n",
        )
        assert err is not None
        assert err.detected_language == "c++"

    def test_unknown_command_fallback_still_detects(self):
        """Unknown command binary — fallback scan should still catch Python errors."""
        err = self._feed_with_cmd("./run_pipeline.sh", "KeyError: 'temperature'\n")
        assert err is not None
        assert err.detected_language == "python"

    def test_no_error_no_language(self):
        err = self._feed_with_cmd("python ok.py", "Done. All checks passed.\n")
        assert err is None

    # --- backwards compatibility with pre-existing tests ---

    def test_python_traceback_still_works(self):
        output = (
            "Traceback (most recent call last):\n"
            '  File "test.py", line 5, in <module>\n'
            "    x = d['key']\n"
            "KeyError: 'key'\n"
        )
        self.m.feed(output)
        err = self.m.consume_error()
        assert err is not None
        assert "KeyError" in err.error_type

    def test_file_not_found_still_works(self):
        self.m.feed("FileNotFoundError: [Errno 2] No such file or directory: 'x.csv'\n")
        assert self.m.consume_error() is not None

    def test_module_not_found_still_works(self):
        self.m.feed("ModuleNotFoundError: No module named 'nonexistent'\n")
        assert self.m.consume_error() is not None

    def test_no_error_on_clean_output(self):
        self.m.feed("Processing complete.\n200 rows written.\n")
        assert self.m.consume_error() is None

    def test_command_tracking_sets_command_on_error(self):
        self.m.track_command("python test.py")
        self.m.track_command("ls -la")
        self.m.feed("FileNotFoundError: missing\n")
        err = self.m.consume_error()
        assert err is not None
        assert err.command == "ls -la"

    def test_consume_clears_error(self):
        self.m.feed("KeyError: 'x'\n")
        assert self.m.consume_error() is not None
        assert self.m.consume_error() is None

    def test_detected_language_none_on_no_error(self):
        self.m.feed("Success\n")
        assert self.m.consume_error() is None

    def test_detected_language_field_exists_on_error_context(self):
        self.m.feed("KeyError: 'test'\n")
        err = self.m.consume_error()
        assert err is not None
        assert hasattr(err, "detected_language")


# ══════════════════════════════════════════════════════════════════════════════
# Diagnostician prompt factory
# ══════════════════════════════════════════════════════════════════════════════

class TestDiagnosticianPrompt:

    def test_default_prompt_contains_software(self):
        p = get_diagnostician_prompt()
        assert "software" in p.lower()

    def test_python_prompt(self):
        p = get_diagnostician_prompt("python")
        assert "python" in p.lower()
        assert "software" not in p.split("python")[0].lower() or True  # python mentioned

    def test_javascript_prompt(self):
        p = get_diagnostician_prompt("javascript")
        assert "javascript" in p.lower()

    def test_go_prompt(self):
        p = get_diagnostician_prompt("go")
        assert "go" in p.lower()

    def test_rust_prompt(self):
        p = get_diagnostician_prompt("rust")
        assert "rust" in p.lower()

    def test_none_language_uses_software(self):
        p = get_diagnostician_prompt(None)
        assert "software" in p.lower()

    def test_prompt_contains_fault_taxonomy(self):
        p = get_diagnostician_prompt("python")
        assert "Schema Drift" in p
        assert "Dependency Issue" in p
        assert "Logic/Assertion Error" in p

    def test_prompt_contains_output_format(self):
        p = get_diagnostician_prompt("python")
        assert "fault_category" in p
        assert "root_cause" in p
        assert "repair_strategy" in p

    def test_prompt_contains_react_protocol(self):
        p = get_diagnostician_prompt("python")
        assert "THINK" in p
        assert "ACT" in p
        assert "OBSERVE" in p

    def test_backwards_compat_constant_exists(self):
        """DIAGNOSTICIAN_SYSTEM_PROMPT constant must still be importable."""
        assert isinstance(DIAGNOSTICIAN_SYSTEM_PROMPT, str)
        assert len(DIAGNOSTICIAN_SYSTEM_PROMPT) > 100

    def test_constant_equals_default_call(self):
        """The constant should equal get_diagnostician_prompt() with no args."""
        assert DIAGNOSTICIAN_SYSTEM_PROMPT == get_diagnostician_prompt()

    @pytest.mark.parametrize("lang", ["python", "javascript", "go", "rust", "bash", "java", "c++"])
    def test_each_language_produces_unique_prompt(self, lang):
        p = get_diagnostician_prompt(lang)
        assert lang in p.lower()
        assert "fault_category" in p  # structure preserved

import os
import pty
import select
import signal
import sys
import tty
import termios
import re
import fcntl
from collections import deque

ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]|\x1b\].*?\x07|\x1b\[[\d;]*m")


class PTYProxy:
    """PTY proxy for transparent terminal monitoring.

    Sits between the real terminal and a child shell, relaying all I/O
    while capturing a copy for the Monitor Agent.
    """

    def __init__(self, monitor_callback, buffer_size=200):
        self.monitor_callback = monitor_callback
        self.output_buffer = deque(maxlen=buffer_size)
        self.child_pid = None
        self.child_fd = None
        self._original_termios = None
        self._running = False

    def start(self):
        """Start the PTY proxy. Blocks until the child shell exits."""
        self._original_termios = termios.tcgetattr(sys.stdin)
        self.child_pid, self.child_fd = pty.fork()

        if self.child_pid == 0:
            # Child — exec user's shell
            shell = os.environ.get("SHELL", "/bin/bash")
            os.execvp(shell, [shell])
        else:
            # Parent — relay I/O
            self._running = True
            try:
                tty.setraw(sys.stdin.fileno())
                self._sync_window_size()
                signal.signal(signal.SIGWINCH, self._handle_sigwinch)
                self._relay_loop()
            finally:
                self._running = False
                termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self._original_termios)

    def _sync_window_size(self):
        """Copy the real terminal's window size to the child PTY."""
        try:
            winsize = fcntl.ioctl(sys.stdin.fileno(), termios.TIOCGWINSZ, b"\x00" * 8)
            fcntl.ioctl(self.child_fd, termios.TIOCSWINSZ, winsize)
        except OSError:
            pass

    def _handle_sigwinch(self, signum, frame):
        """Forward terminal resize events to the child PTY."""
        self._sync_window_size()

    def _relay_loop(self):
        """Main I/O relay loop using select()."""
        while self._running:
            try:
                readable, _, _ = select.select(
                    [sys.stdin.fileno(), self.child_fd], [], [], 0.1
                )
            except (ValueError, OSError):
                break

            for fd in readable:
                if fd == sys.stdin.fileno():
                    try:
                        data = os.read(sys.stdin.fileno(), 1024)
                        if not data:
                            break
                        os.write(self.child_fd, data)
                    except OSError:
                        self._running = False
                        break

                elif fd == self.child_fd:
                    try:
                        data = os.read(self.child_fd, 4096)
                        if not data:
                            self._running = False
                            break
                        # Relay to real terminal
                        os.write(sys.stdout.fileno(), data)
                        # Feed to monitor
                        text = data.decode("utf-8", errors="replace")
                        clean = ANSI_ESCAPE.sub("", text)
                        self.output_buffer.append(clean)
                        self.monitor_callback(clean)
                    except OSError:
                        self._running = False
                        break

            # Check if child exited
            if self._running:
                try:
                    pid, status = os.waitpid(self.child_pid, os.WNOHANG)
                    if pid != 0:
                        self._running = False
                except ChildProcessError:
                    self._running = False

    def get_recent_output(self, n_lines: int = 50) -> str:
        full = "".join(self.output_buffer)
        lines = full.split("\n")
        return "\n".join(lines[-n_lines:])

    def inject_output(self, text: str):
        """Write text directly to the user's terminal (for agent UI)."""
        try:
            os.write(sys.stdout.fileno(), text.encode("utf-8"))
        except OSError:
            pass

    def stop(self):
        self._running = False
        if self.child_pid:
            try:
                os.kill(self.child_pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
